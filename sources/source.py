"""Source: the layers of a data source, its working CRS, orthophoto, credits and fallbacks."""

from dataclasses import dataclass
from typing import Callable, List, NamedTuple, Optional, Tuple

import cache
from grid import utm_crs

from .credit import Credit
from .layer import Layer

# Finest working resolution: finer grids bring nothing for highlines (clearances are
# metres; 0.5 m LiDAR grids are partly interpolated) and cost 4x per halving
MIN_RESOLUTION = 1.0


@dataclass
class OrthoService:
    """A WMS with orthophotos, requested in WGS84, and/or tiles in Web Mercator (see orthophoto.py)."""
    name: str
    url: Optional[str]  # the WMS; None: the base tiles only
    layer: str
    folder: str      # in the cache; tiles go to <folder>/wm256/{z}/{x}/{y}.jpg
    attribution: str
    # Tiles ({z}/{x}/{y} in Web Mercator, up to base_max_zoom, enlarged above it) with full
    # coverage under this service, where it has no imagery and answers with white
    # (geoportal's HighResolution covers only sheets of 10 cm or finer)
    base_url: Optional[str] = None
    base_max_zoom: int = 19
    # Fair use: detailed tiles (zoom 17 and more) for at most this many groups, circles too
    # (--ortho-detail overrides it)
    detail: Optional[int] = None
    # A link for the attribution (a licence page, or the provider's site where its terms ask for a
    # link: basemap.at); the about page and the map show the attribution as a link to it
    attribution_url: Optional[str] = None
    # The WMS version asked: "1.3.0" (EPSG:4326 in its lat-lon axis order), or "1.1.1" for a WMS that
    # takes EPSG:4326 in lon-lat order only (GURS's DOF answers a 1.3.0 request with a white image)
    wms_version: str = "1.3.0"
    # The CRS the WMS is asked in: "EPSG:4326" (the box of a tile in degrees), or "EPSG:3857" for a WMS
    # that serves Web Mercator only (gis.natt.is's mapcache), asked with each tile's own Mercator box
    wms_crs: str = "EPSG:4326"

    @property
    def ttl_days(self) -> Optional[int]:
        """Days between update checks; None for a dated orthophoto that never changes."""
        return cache.TTL_DAYS["live"] if "/live" in self.folder else None


@dataclass(frozen=True)
class Coverage:
    """How the coverage map shows a source (tools/coverage_data.py writes viewer/src/coverage/coverage.json
    from it, tools/coverage_shapes.py the outlines). Sources only used to fill gaps have none.

    The resolution comes from the source (`default_resolution`, then `rest`), whether trees are known from
    its surface layer, the note on gaps from its first fallback."""
    provider: str           # the provider's short name ("GUGiK", "swisstopo")
    added: str              # ISO date the source reached main (the timeline; CI clones are shallow, so not from git)
    # Its areas on the map (ISO 3166-1 alpha-2 or ISO 3166-2, lower case); () = the source's regions, else
    # its countries. One source per area
    areas: Tuple[str, ...] = ()
    partial: bool = False   # its level is reached in parts of its areas only (drawn hatched)
    rest: Tuple[float, ...] = ()  # the coarser resolutions (metres) of the rest of its areas: a mix
    level: Optional[int] = None   # 1 (≤ 1 m), 2 (2-10 m); None: from the default resolution
    survey: str = ""        # years ("2018", "2017–2023" with an en dash), a code of "survey.<code>", "" unknown
    trees: Optional[str] = None   # "yes", "no", "part", "surface" (only a surface model); None: "yes" with a
                                  # surface layer, else "no"
    min_length: Optional[float] = None  # metres: shorter lines are not reliable (note "short")
    # Codes of further notes (locales/coverage "note.<code>"): "smoothed", "whole_m", "old_survey" (its
    # years: `survey`)
    notes: Tuple[str, ...] = ()
    # (south, north, west, east): the part of a country the source covers, its rest drawn at 30 m; None:
    # the source's bbox (France's overseas regions, the Chatham Islands)
    box: Optional[Tuple[float, float, float, float]] = None


class ReadmeRow(NamedTuple):
    """The cells of a source's row in docs/data.md's "Data sources" table (Markdown; tools/source_docs.py)."""
    where: str
    terrain: str
    surface: str = "–"
    ortho: str = "–"


@dataclass
class Source:
    id: str
    name: str
    description: str
    nmt: Layer
    nmpt: Optional[Layer] = None
    countries: Tuple[str, ...] = ()
    # ISO 3166-2 codes in lower case (gb-wls, it-bz): --source auto takes the source only where the
    # centre lies in one of them (and its country is one of countries), before the sources of its
    # country without regions, whatever the order of SOURCES (choose.choose_source); () = the countries
    regions: Tuple[str, ...] = ()
    crs: Optional[str] = None       # working CRS; None = UTM zone of the search centre
    default_resolution: Optional[float] = None  # None: the terrain data's own, at least MIN_RESOLUTION
    ortho: Optional[OrthoService] = None
    note: str = ""                  # licence or quality note printed at the start
    fallback: Optional[str] = "europe"  # source that fills gaps in the data on land
    # Sources that fill, in turn, what the fallback left (Alaska: its IfSAR, then 1/3″)
    more_fallbacks: Tuple[str, ...] = ()
    # Sources of the neighbouring countries or regions that fill, in turn, the gaps on land at the
    # border before the fallback (filling.fill_from_neighbours: only where their rough boxes,
    # rough_boxes, reach such a gap, and only when available)
    neighbours: Tuple[str, ...] = ()
    bbox: Optional[Tuple[float, float, float, float]] = None  # (south, north, west, east) for --source auto
    grid_origin: Tuple[float, float] = (0.0, 0.0)  # pixel edges of the data in the working CRS (grid.make_grid)
    # The constant a provider wrote into its terrain model over the sea instead of leaving it without
    # data (LVermGeo SH's North Sea: 1.30 m): inside the sea zone, pixels of that value count as
    # water (filling.fill_water, within SEA_FILL_EPS); their heights stay. None: no such fill
    sea_fill: Optional[float] = None
    # Licences and notices of the data; a source with one credit gives it to its layers,
    # one with more sets each layer's own (europe: FABDEM and Copernicus)
    credits: Tuple[Credit, ...] = ()
    # The working CRS of a centre when crs is None (the USA: NAD83 / UTM, the CRS of the 1 m tiles)
    local_crs: Callable[[float, float], str] = utm_crs
    # The source --source auto takes instead when the terrain layer has no data near the
    # centre, within 2 km (Alaska: its IfSAR where no lidar reaches into the search's circle or area: data_in_extent)
    instead_without_data: Optional[str] = None
    # With instead_without_data: the code of the text (locales/en.json "error.<code>") with which --source auto stops
    # when the terrain layer cannot say whether it has data near the centre (an index answer not had): the search
    # does not go on. A part its layer could not read today (Stack.has_data_near_why: a survey whose measurement
    # failed) keeps the source where its terrain has cached blocks within 2 km or, with data_in_extent, in the search's
    # circle or area (Stack.cached_near), else takes
    # instead_without_data with the warning error.lidar_survey_not_read (choose.Reason). None: the source is kept
    # when it is not known (usa: most of its land has the 1 m DEM). alaska: the user's "Stop with a message" (wave
    # B-3), its own sentence
    stop_when_not_known: Optional[str] = None
    # With instead_without_data: --source auto keeps the source only when a file's box of its terrain reaches into
    # the search's own circle or area (plan_search's shape, the shape itself: versions.SearchShape), not within 2 km
    # of the centre; a failing day's cached blocks are counted by the same rule (Stack.cached_near). alaska: the
    # user's "Look at the search's own area" (wave B-3); False: 2 km, as every other source
    data_in_extent: bool = False
    # Its row in docs/data.md's "Data sources" table (tools/source_docs.py)
    listing: Optional[ReadmeRow] = None
    # Rough boxes (country code, (south, north, west, east)) for the country of a point when it
    # cannot be looked up (offline): choose.OFFLINE_BOXES, in the order of SOURCES. A region's
    # code (gb-wls) gives its country and that region; a source with regions has region boxes only
    offline: Tuple[Tuple[str, Tuple[float, float, float, float]], ...] = ()
    # More rough boxes (south, north, west, east) of the source's land along its borders, for the
    # filling of a neighbour's border gaps only (rough_boxes): the offline boxes keep off the
    # neighbours' land where they can (the first box holding a point wins), so they stop short of
    # the border, and a gap beyond them never asked this source (Czechia's held 20-42 % of its land
    # within 5 km of its neighbours: the Saxon grid got 30 m data at Hrensko). These may hold a
    # neighbour's land: a gap there asks this source and finds nothing. Never used to choose a
    # source. tools/border_study.py boxes measures every declared pair
    border_boxes: Tuple[Tuple[float, float, float, float], ...] = ()
    # (lat, lon) of a point with data in every layer, for the source probe (sources/probe.py) and
    # tools/check_source.py; None: no such point (alaska: the probe would try its stack's 1 m DEM, which has no data
    # there, and usa's row, the same layer object, would repeat the failure)
    sample: Optional[Tuple[float, float]] = None
    # How the coverage map shows it; None: not on the map (a source only used to fill gaps)
    coverage: Optional[Coverage] = None
    # The surface model's obstacles are told from the terrain's own rock (obstacles.py): every
    # surface model of a survey's points; not FABDEM + Copernicus, whose difference is by
    # construction the trees and buildings FABDEM removed (on the same pixels)
    obstacles: bool = True
    # The fallbacks fill the surface model's gaps only where they fill the terrain's too
    # (filling.fill_gaps' surface_with_terrain, read from the search's own source): a surface gap
    # over the source's own terrain stays empty (the lines there "not measured", the search warns)
    # instead of taking the fallback's 30 m surface. spain: MDS05 holds no data over land MDT05
    # covers (Ceuta, Melilla); False: every surface gap filled once the terrain has any gap
    fallback_surface_with_terrain: bool = False

    def __post_init__(self):
        if self.default_resolution is None:
            self.default_resolution = max(float(self.nmt.native_res), MIN_RESOLUTION)
        for layer in (self.nmt, self.nmpt):
            if layer is not None and layer.credit is None and len(self.credits) == 1:
                layer.credit = self.credits[0]

    @property
    def licence(self) -> str:
        """The licences of the source's data ("" for local files)."""
        return "; ".join(dict.fromkeys(f"{c.data}: {c.licence}" if len(self.credits) > 1 else c.licence
                                       for c in self.credits))

    @property
    def attribution(self) -> str:
        """The notice its data must be shown with ("" for local files)."""
        return "; ".join(dict.fromkeys(c.attribution for c in self.credits))

    def covers(self, lat: float, lon: float) -> bool:
        if self.bbox is None:
            return True
        south, north, west, east = self.bbox
        return south <= lat <= north and west <= lon <= east

    def coverage_boxes(self) -> List[Tuple[float, float, float, float]]:
        """Where the source has data, roughly, as (south, north, west, east) boxes: its offline boxes
        and its bbox, without the border boxes, which may hold a neighbour's land. The download of a
        whole area (tools/area_download.py plan_of) clips its outline to them: the USA's outline holds
        Hawaii and the islands far off the 1 m DEM's boxes, where every tile would be asked for and
        found missing; a neighbour's land inside a border box would be asked for the same way. [] for
        a source without any: nothing clipped."""
        return [box for _, box in self.offline] + ([self.bbox] if self.bbox else [])

    def rough_boxes(self) -> List[Tuple[float, float, float, float]]:
        """Where the source may have data, roughly, as (south, north, west, east) boxes: its offline
        boxes, its bbox and its border boxes. A border gap of a neighbour's grid asks this source
        only inside them (filling.neighbour_window); [] for a source without any, which may fill
        any border gap."""
        return self.coverage_boxes() + list(self.border_boxes)

    def map_areas(self) -> Tuple[str, ...]:
        """Its areas on the coverage map (ISO 3166-1 alpha-2 or 3166-2, lower case; catalogue.AREA_NAMES names
        each for Nominatim): its coverage's, else its regions, else its countries (tools/coverage_data.py; the
        territory of its layer, country.territory_specs). () for a gap filler without countries."""
        own = self.coverage.areas if self.coverage is not None else ()
        return tuple(own or self.regions or self.countries)

    def working_crs(self, lat: float, lon: float) -> str:
        return self.crs or self.local_crs(lat, lon)

    @property
    def fallbacks(self) -> List[str]:
        """The sources that fill gaps on land, in turn."""
        return [self.fallback, *self.more_fallbacks] if self.fallback else []
