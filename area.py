"""
Search areas: where the anchors may be. Both anchors of a line must be inside the
area; the webbing may pass outside it (e.g. over a bay wider than a coastal band).

An area gives the box the working grid has to cover, a boolean mask on that grid,
and its shape for the maps and the orthophoto cache.
- Circle: a centre and a radius (--lat/--lon or --northing/--easting, --radius).
- Polygon: any shape in WGS84 (search areas from files, OSM or drawn in the web app).
An area built from OpenStreetMap (coast, cliffs, osm:<name>, --within osm:<name>) carries the record of what it was
built from (`identity`: the theme tiles with their checksums, the Nominatim answers), gathered where they are read
(Inputs) and written into run.json's `area` block by describe(). An OSM area is a name searched as typed or one
object picked by its type and id (osm:<type>/<id>:<label>, osm.area_spec): such an object's name comes from its
lookup (Polygon.names), never from the label the request carried.
"""

import hashlib
import math
import os
from typing import Dict, Optional, Tuple

import numpy as np
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from shapely.geometry import Point, mapping

from grid import Grid
from messages import Note, UserError

Bounds = Tuple[float, float, float, float]  # left, bottom, right, top
DRAWN = "drawn area"     # what runs record as the --area of a geometry drawn or uploaded in the web app
MAX_VERTICES = 100_000   # positions of such a geometry
MAX_DEPTH = 12           # nesting of its JSON (a MultiPolygon in a Feature of a FeatureCollection: 8)
MAX_NODES = 1_000_000    # JSON values in it, properties included


def _to(crs: str):
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform


def project(geometry, src: str, dst: str):
    """A shapely geometry from one CRS to another (x, y order)."""
    to = Transformer.from_crs(src, dst, always_xy=True).transform
    return shapely.transform(geometry, lambda xy: np.column_stack(to(xy[:, 0], xy[:, 1])))


def outline_checksum(shape) -> str:
    """The sha256 (hex) of an outline as a grid's area mask is burned from it (a shapely geometry in the grid's CRS:
    Grid.area_shape): its WKB in x and y, little-endian, so the same outline gives the same checksum in every process
    and on every system, and any change of it (a vertex moved, a hole) another one. A tiled run keeps it
    (search._cut_of)."""
    return hashlib.sha256(shapely.to_wkb(shape, output_dimension=2, byte_order=1, include_srid=False)).hexdigest()


class Area:
    center: Tuple[float, float]  # (lat, lon), used for names and to centre the maps

    def bounds(self, crs: str) -> Bounds:
        """The box (in crs) the working grid has to cover."""
        raise NotImplementedError

    def mask(self, grid: Grid) -> np.ndarray:
        """True for the pixels of the grid inside the area."""
        raise NotImplementedError

    def shape_wgs84(self):
        """The outline in WGS84 (lon, lat), for the maps."""
        raise NotImplementedError

    def shape_mercator(self):
        """The outline in Web Mercator metres, for the orthophoto tiles."""
        return project(self.shape_wgs84(), "EPSG:4326", "EPSG:3857")

    def describe(self) -> Dict:
        """What run.json records."""
        raise NotImplementedError


class Circle(Area):
    def __init__(self, lat: float, lon: float, radius: float):
        self.center, self.radius = (lat, lon), radius

    def _xy(self, crs: str) -> Tuple[float, float]:
        lat, lon = self.center
        return _to(crs)(lon, lat)

    def bounds(self, crs: str) -> Bounds:
        x, y = self._xy(crs)
        r = self.radius
        return x - r, y - r, x + r, y + r

    def mask(self, grid: Grid) -> np.ndarray:
        x, y = self._xy(grid.crs)
        center_row = (grid.top - y) / grid.res - 0.5
        center_col = (x - grid.left) / grid.res - 0.5
        rows, cols = np.ogrid[:grid.height, :grid.width]
        return (rows - center_row) ** 2 + (cols - center_col) ** 2 <= (self.radius / grid.res) ** 2

    def shape_wgs84(self):
        lat, lon = self.center
        local = f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m"
        return project(Point(0, 0).buffer(self.radius, 128), local, "EPSG:4326")

    def shape_mercator(self):
        # Web Mercator stretches distances by 1/cos(latitude)
        lat, lon = self.center
        x, y = _to("EPSG:3857")(lon, lat)
        return Point(x, y).buffer(self.radius / math.cos(math.radians(lat)))

    def describe(self) -> Dict:
        return {"type": "circle", "lat": self.center[0], "lon": self.center[1], "radius": self.radius}


class Polygon(Area):
    def __init__(self, geometry):
        """geometry: a shapely (Multi)Polygon in WGS84 (lon, lat)."""
        self.geometry = geometry
        centroid = geometry.centroid
        self.center = (centroid.y, centroid.x)
        # The names of the OSM objects it was built from by their type and id (an "osm:<type>/<id>:<label>" --area or
        # --within -> the lookup's display_name: Inputs.names); {} for everything else
        self.names: Dict[str, str] = {}

    def bounds(self, crs: str) -> Bounds:
        return project(self.geometry, "EPSG:4326", crs).bounds

    def mask(self, grid: Grid) -> np.ndarray:
        shape = project(self.geometry, "EPSG:4326", grid.crs)
        return rasterize([(mapping(shape), 1)], out_shape=(grid.height, grid.width),
                         transform=grid.transform, fill=0, dtype="uint8").astype(bool)

    def shape_wgs84(self):
        return self.geometry

    def describe(self) -> Dict:
        described = {"type": "polygon", "spec": getattr(self, "spec", None), "geometry": mapping(self.geometry)}
        if getattr(self, "identity", None):  # built from OpenStreetMap: what it was built from (Inputs)
            described["identity"] = self.identity
        return described


class Inputs:
    """The OpenStreetMap data an area is built from, noted where it is read (region, _near, the box of from_spec):
    the theme tiles (osm.theme_files of the box osm.theme reads) and the stored Nominatim answers. Each area builds
    its own, so an area kept and used again carries its own record."""

    def __init__(self):
        self.tiles, self.answers = set(), {}
        self.names: Dict[str, str] = {}  # an object's spec -> its lookup's display_name (Polygon.names)

    def theme(self, cache_dir: str, theme: str, west: float, south: float, east: float, north: float):
        import osm
        self.tiles.update(osm.theme_files(cache_dir, theme, west, south, east, north))

    def nominatim(self, cache_dir: str, key: str):
        """The stored answer of the table "search" under `key`: a name's (osm.search_key) or an object's
        (osm.lookup_key)."""
        import osm
        self.answers[("search", key)] = osm.stored_answer(cache_dir, "search", key)

    def identity(self, cache_dir: str) -> Optional[Dict]:
        """The area's `identity` (run.json's `area` block): {"paths", "sha256", "nominatim"}, the tiles sorted with
        their stored checksums, the answers sorted by table and query; None when nothing of OSM was read."""
        if not self.tiles and not self.answers:
            return None
        import cache
        paths = sorted(self.tiles)
        return {"paths": paths, "sha256": cache.stored_checksums(cache_dir, paths),
                "nominatim": [self.answers[k] for k in sorted(self.answers)]}


def _metric(geometry) -> str:
    """A local metric CRS (UTM) for a WGS84 geometry."""
    from grid import utm_crs
    c = geometry.centroid
    return utm_crs(c.y, c.x)


def box_bounds(text: str) -> Bounds:
    """(south, west, north, east) of a box "S,W,N,E" in degrees, checked to be a box on the globe."""
    try:
        south, west, north, east = (float(v) for v in text.split(","))
    except ValueError:
        raise UserError(f"{text!r}: expected osm:<name> or S,W,N,E", "box_text")
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):  # NaN fails too
        raise UserError(f"{text!r}: S,W,N,E with -90 <= S < N <= 90 and -180 <= W < E <= 180", "box_range")
    return south, west, north, east


def region(text: str, cache_dir: str, max_km2: Optional[float] = None, whole: bool = False,
           inputs: Optional[Inputs] = None):
    """A WGS84 polygon from "osm:<name>" (Nominatim's search of the name), "osm:<type>/<id>[:<label>]" (that object,
    Nominatim's lookup: osm.area_spec) or "S,W,N,E" (a box in degrees); with max_km2, refused when its bounding box is
    larger (a box before any request); whole: a large outline as it is (osm.search, osm.lookup); inputs: notes the
    stored answer used, and an object's name (its display_name)."""
    from shapely.geometry import box, shape
    import osm
    spec = osm.area_spec(text)
    name = text  # what the refusals name: an OSM area by its name (an object by its lookup's), a box as given
    if spec is not None:
        if spec.osm_id is None:
            found = osm.search(spec.name, cache_dir, whole)
            key, name = osm.search_key(spec.name, whole), spec.name
        else:
            found = osm.lookup(spec.osm_type, spec.osm_id, cache_dir, whole)
            key = osm.lookup_key(spec.osm_type, spec.osm_id, whole)
            name = osm.area_name(text, found.get("display_name"))  # the lookup's name, else the label
            if inputs is not None and found.get("display_name"):
                inputs.names[text] = found["display_name"]
        if inputs is not None:
            inputs.nominatim(cache_dir, key)
        geometry = found and shape(found["geojson"])
        if not geometry or geometry.geom_type not in ("Polygon", "MultiPolygon"):
            if spec.osm_id is not None:  # error.osm_object_not_found: an id not there, or no outline
                given = f"{spec.osm_type}/{spec.osm_id}" + (f" ({name})" if spec.label else "")
                raise UserError(f"OpenStreetMap has no area for {given}. Check the type and the id, or name the area "
                                f"instead: osm:<name>.", "osm_object_not_found", name=name)
            # the words of error.osm_not_found (the user's T16 of map-start)
            raise UserError(f"OpenStreetMap has no area by the name {name}. Check the name or use another one.",
                            "osm_not_found", name=name)
    else:
        south, west, north, east = box_bounds(text)
        geometry = box(west, south, east, north)
    if max_km2 is not None:
        km2 = size_km2(box(*geometry.bounds))
        if km2 > max_km2:
            shown = osm.area_text(text, name if spec is not None and spec.osm_id is not None else None)
            raise UserError(f"{shown}: its bounding box covers {km2:.0f} km², at most {max_km2:g} km² on this site",
                            "region_too_large", name=name, km2=round(km2), max=max_km2)
    return geometry


def _buffered(geometries, metres: float, within=None):
    """Union of the geometries grown by `metres`, clipped to `within` (all WGS84)."""
    from shapely.ops import unary_union
    if not geometries:
        raise UserError("nothing found to build the area from", "area_nothing")
    union = unary_union(geometries)
    crs = _metric(within if within is not None else union)
    grown = project(union, "EPSG:4326", crs).buffer(metres)
    if within is not None:
        grown = grown.intersection(project(within, "EPSG:4326", crs))
    if grown.is_empty:
        raise UserError("the area is empty", "area_empty")
    return project(grown, crs, "EPSG:4326")


def _read_file(path: str) -> list:
    """Geometries (WGS84) of every layer of a GeoJSON, KML, GPX... file."""
    import geopandas as gpd
    import pyogrio
    geometries = []
    for name, _ in pyogrio.list_layers(path):
        frame = gpd.read_file(path, layer=name)
        if len(frame) and frame.crs is not None:
            frame = frame.to_crs("EPSG:4326")
        geometries += [g for g in frame.geometry if g is not None and not g.is_empty]
    return geometries


def _near(theme: str, limit, reach: float, buffer: float, cache_dir: str, inputs: Optional[Inputs] = None):
    """Land and sea within `buffer` of the parts of an OSM theme within `reach` metres of
    `limit` (WGS84), not clipped to it; and the notes about parts a little further away
    (inputs: notes the theme tiles read).

    A named area (osm:Gozo) is the land of an island: clipping the band to it would cut
    off its sea side, the edges of its cliffs and the islets off its coast. The parts
    within `reach` (the longest line) are those a line could reach from the area.
    """
    from shapely.ops import unary_union
    import osm
    crs = _metric(limit)
    zone = project(limit, "EPSG:4326", crs)
    near_zone, far_zone = zone.buffer(reach), zone.buffer(2 * reach)
    far_box = project(far_zone, crs, "EPSG:4326").bounds
    features = osm.theme(theme, *far_box, cache_dir)
    if inputs is not None:
        inputs.theme(cache_dir, theme, *far_box)
    near, beyond = [], []
    for feature in features:
        geometry = project(feature["geometry"], "EPSG:4326", crs)
        part = geometry.intersection(near_zone)
        if not part.is_empty:
            near.append(part)
        rest = geometry.difference(near_zone).intersection(far_zone)
        if not rest.is_empty:
            beyond.append(rest)
    if not near:
        raise UserError(f"no {theme} within {reach:g} m of the area",
                        "no_coast_near" if theme == "coastline" else "no_cliffs_near", reach=reach)
    grown = unary_union(near).buffer(buffer)
    notes = []
    if beyond:
        pieces = list(getattr(unary_union(beyond), "geoms", [unary_union(beyond)]))
        where = project(pieces[0].representative_point(), crs, "EPSG:4326")
        name = "coastline" if theme == "coastline" else "cliffs and crags"
        notes.append(Note(f"{len(pieces)} piece(s) of {name} lie {reach:g}-{2 * reach:g} m from the area and are "
                          f"left out (e.g. at {where.y:.5f}, {where.x:.5f}): a longer --max-length or a box as "
                          f"--within takes them in", "coast_pieces_left_out" if theme == "coastline" else
                          "cliff_pieces_left_out", count=len(pieces), near=reach, far=2 * reach,
                          lat=round(where.y, 5), lon=round(where.x, 5)))
    return project(grown, crs, "EPSG:4326"), notes


def from_shapes(shapes: list, buffer: float, limit=None, label: str = "the area"):
    """One WGS84 geometry from shapes (WGS84): polygons as they are, points and lines grown
    by `buffer` metres, all clipped to `limit` (a WGS84 polygon) if given."""
    from shapely.ops import unary_union
    areas = [g for g in shapes if g.geom_type in ("Polygon", "MultiPolygon")]
    others = [g for g in shapes if g.geom_type not in ("Polygon", "MultiPolygon")]
    parts = areas + ([_buffered(others, buffer)] if others else [])
    geometry = unary_union(parts) if parts else None
    if geometry is None or geometry.is_empty:
        raise UserError(f"{label}: no geometries", "area_no_shapes")
    if limit is not None:
        geometry = geometry.intersection(limit)
    return geometry


def check_geometry(value) -> None:
    """Refuse a drawn or uploaded area (GeoJSON from the web) that is too large or too deeply
    nested, not RFC 7946 GeoJSON (geojson-pydantic), outside the coordinate ranges, or not a
    valid shape (shapely). No GDAL: the data never reaches a file reader."""
    # Size and depth first, without recursion, so nothing below works on a huge or deep object
    stack, positions, nodes = [(value, 1)], 0, 0
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if depth > MAX_DEPTH or nodes > MAX_NODES:
            raise UserError("the geometry is nested too deeply or too large", "geometry_too_large")
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            if item and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in item):
                positions += 1  # a position (or a list of numbers in the properties: counted too)
            else:
                stack.extend((v, depth + 1) for v in item)
    if positions > MAX_VERTICES:
        raise UserError(f"the geometry has {positions} vertices, at most {MAX_VERTICES} are allowed",
                        "geometry_vertices", n=positions, max=MAX_VERTICES)
    import geojson_pydantic as gj
    from geojson_pydantic.geometries import Geometry
    from pydantic import TypeAdapter, ValidationError
    kind = value.get("type") if isinstance(value, dict) else None
    model = {"FeatureCollection": gj.FeatureCollection, "Feature": gj.Feature}.get(kind, Geometry)
    try:
        TypeAdapter(model).validate_python(value)
    except ValidationError as e:
        error = e.errors()[0]
        where = '.'.join(map(str, error['loc']))
        raise UserError(f"the geometry is not GeoJSON: {where}: {error['msg']}", "geometry_not_geojson") from None
    shapes = geometry_shapes(value)
    if not shapes:
        raise UserError("the geometry is empty", "geometry_empty")
    coords = np.vstack([shapely.get_coordinates(g) for g in shapes])
    if not (np.isfinite(coords).all() and (np.abs(coords[:, 0]) <= 180).all() and (np.abs(coords[:, 1]) <= 90).all()):
        raise UserError("the geometry needs finite coordinates: longitude -180 to 180, latitude -90 to 90",
                        "geometry_coordinates")
    from shapely.validation import explain_validity
    for g in shapes:
        if not g.is_valid:
            raise UserError(f"the geometry is not a valid shape: {explain_validity(g)}", "geometry_invalid",
                            reason=explain_validity(g))


def geometry_shapes(value) -> list:
    """The shapes (WGS84) of a GeoJSON geometry, Feature or FeatureCollection; collections are taken apart."""
    from shapely.geometry import shape
    if value["type"] == "FeatureCollection":
        geometries = [f["geometry"] for f in value["features"]]
    elif value["type"] == "Feature":
        geometries = [value["geometry"]]
    else:
        geometries = [value]
    shapes = [shape(g) for g in geometries if g is not None]
    flat = []
    while shapes:
        g = shapes.pop(0)
        if g.geom_type == "GeometryCollection":
            shapes[:0] = list(g.geoms)
        elif not g.is_empty:
            flat.append(g)
    return flat


def from_geometry(value, buffer: float, within: str, cache_dir: str,
                  max_region_km2: Optional[float] = None) -> "Polygon":
    """The search area of a geometry drawn or uploaded in the web app (checked by
    check_geometry): polygons as they are, points and lines grown by `buffer`, clipped to
    the box or OSM area `within` if given (at most max_region_km2, see region), as for a
    file of --area."""
    inputs = Inputs()
    limit = region(within, cache_dir, max_region_km2, inputs=inputs) if within else None
    geometry = from_shapes(geometry_shapes(value), buffer, limit, DRAWN)
    if geometry.is_empty:
        raise UserError(f"{DRAWN}: the area is empty", "area_empty")
    area = Polygon(geometry)
    area.spec = {"area": DRAWN, "buffer": buffer, "within": within}
    area.notes = []
    area.identity = inputs.identity(cache_dir)  # within osm:<name>: its answer; else none
    area.names = inputs.names
    return area


def from_spec(spec: str, buffer: float, within: str, cache_dir: str, reach: float = 0.0,
              max_region_km2: Optional[float] = None, whole: bool = False) -> "Polygon":
    """The search area of --area (with --buffer and --within):
    coast    land and sea within `buffer` of the OSM coastline
    cliffs   within `buffer` of OSM cliffs (natural=cliff) and crags (climbing=crag)
    <file>   polygons of a GeoJSON/KML/GPX file as they are, points and lines grown by `buffer`
    osm:<name>  the area of a named OpenStreetMap object (Nominatim)
    osm:<type>/<id>[:<label>]  the area of that OpenStreetMap object (a pick of the web app's pickers; region)
    For coast and cliffs, `within osm:<name>` (or an object) takes the coastline or cliffs within `reach`
    metres of that area (the longest line: islets off its coast, its sea side and cliff
    edges stay in); a box S,W,N,E clips the band. Notes for the user are in area.notes.
    With max_region_km2, a `within` or osm:<name> larger than that (its bounding box) is
    refused before the OSM themes in it are fetched. whole: the outline of an osm:<name> never
    simplified (osm.search), for the country layer.
    """
    import os
    import osm
    inputs = Inputs()
    limit = region(within, cache_dir, max_region_km2, inputs=inputs) if within else None
    notes = []
    if spec in ("coast", "cliffs"):
        if limit is None:
            raise UserError(f"--area {spec} needs --within (osm:<name> or S,W,N,E)", "within_missing")
        theme = "coastline" if spec == "coast" else "cliff"
        if within.startswith("osm:"):
            geometry, notes = _near(theme, limit, reach, buffer, cache_dir, inputs)
        else:
            features = osm.theme(theme, *limit.bounds, cache_dir)
            inputs.theme(cache_dir, theme, *limit.bounds)
            geometry = _buffered([f["geometry"] for f in features], buffer, limit)
    elif spec.startswith("osm:"):
        geometry = region(spec, cache_dir, max_region_km2, whole, inputs)
        if limit is not None:
            geometry = geometry.intersection(limit)
    elif os.path.exists(spec):
        geometry = from_shapes(_read_file(spec), buffer, limit, spec)
    else:
        raise UserError(f"--area {spec!r}: expected coast, cliffs, osm:<name> or an existing file", "bad_area")
    if geometry.is_empty:
        raise UserError(f"--area {spec}: the area is empty", "area_empty")
    area = Polygon(geometry)
    area.spec = {"area": spec, "buffer": buffer, "within": within}
    area.notes = notes
    area.identity = inputs.identity(cache_dir)  # what of OSM it was built from; None for a file without osm:
    area.names = inputs.names
    return area


def size_km2(geometry) -> float:
    """Area of a WGS84 geometry in km²."""
    return project(geometry, "EPSG:4326", _metric(geometry)).area / 1e6


KM_PER_DEGREE = 111.2  # of latitude; of longitude times the cosine of the latitude


def rough_km2(geometry) -> float:
    """About the km² of a WGS84 geometry of any extent (the parts of a country's outline left out of a
    download: a UTM zone of the whole would distort it): each part's area in square degrees times
    KM_PER_DEGREE² and the cosine of its latitude."""
    return float(sum(part.area * KM_PER_DEGREE ** 2 * math.cos(math.radians(part.centroid.y))
                     for part in shapely.get_parts(geometry)))


def clip_to_boxes(geometry, boxes: list):
    """A WGS84 geometry cut to the union of boxes (south, north, west, east): the part inside them and
    about the km² left out (rough_km2). No boxes: the geometry as it is and 0."""
    if not boxes:
        return geometry, 0.0
    cover = shapely.union_all([shapely.box(west, south, east, north) for south, north, west, east in boxes])
    dropped = geometry.difference(cover)
    return geometry.intersection(cover), 0.0 if dropped.is_empty else rough_km2(dropped)


def clip_outline_file(path: str, boxes: list, out_path: str) -> Tuple[str, float]:
    """The GeoJSON Feature of an outline (WGS84) clipped to boxes (clip_to_boxes) and written as a Feature
    to out_path (its folder made): that path and the km² left out; without boxes, or with nothing left
    out, `path` itself and 0 (nothing written)."""
    import json
    from shapely.geometry import shape
    with open(path, encoding="utf-8") as f:
        feature = json.load(f)
    geometry = shape(feature["geometry"] if feature.get("type") == "Feature" else feature)
    clipped, dropped = clip_to_boxes(geometry, boxes)
    if not boxes or dropped == 0.0:
        return path, 0.0
    if clipped.is_empty:  # a tool run by hand (tools/area_download.py): no code of the message catalogue
        raise ValueError("the area lies entirely outside the source's coverage boxes")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    properties = dict(feature.get("properties") or {}, clipped_km2=round(dropped, 1))
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"type": "Feature", "properties": properties, "geometry": mapping(clipped)}, f)
    return out_path, dropped


OUTLINE_TOLERANCE_M = 50.0  # simplification of the outline of a search kept with its job (outline_geojson),
OUTLINE_TOLERANCE_SHARE = 1 / 200  # at most this share of the square root of its area: small areas keep theirs
OUTLINE_DECIMALS = 6        # degrees in its text (about 0.1 m)


def outline_geojson(area: Area) -> str:
    """The outline of a search's area as GeoJSON geometry text in WGS84 (lon, lat), simplified to
    about OUTLINE_TOLERANCE_M metres (less for small areas, OUTLINE_TOLERANCE_SHARE: 50 m would cut a
    circle of 500 m by a tenth) in a local metric CRS: what jobs.sqlite keeps for the coverage
    of the site (jobs.area_outline, docs/monitoring.md F17). A part that would vanish keeps its
    exact shape."""
    shape = area.shape_wgs84()
    crs = _metric(shape)
    metric = project(shape, "EPSG:4326", crs)
    tolerance = min(OUTLINE_TOLERANCE_M, metric.area ** 0.5 * OUTLINE_TOLERANCE_SHARE)
    simple = metric.simplify(tolerance, preserve_topology=True)
    if simple.is_empty or not simple.is_valid:
        simple = metric
    back = project(simple, crs, "EPSG:4326")
    back = shapely.transform(back, lambda xy: np.round(xy, OUTLINE_DECIMALS))
    if not back.is_valid:
        back = shapely.make_valid(back)
    return shapely.to_geojson(back)
