"""Stack: one layer made of member layers in rank order, the second filling only where the first is empty (a source
with two products of the same grade: the USA's 1 m DEM, then USGS's OPR DEMs where it has holes). It names no
provider: every member is an ordinary layer, and what the stack needs of one is said here.

- **The cover** (cover, Cover): a lower member's block is wanted over a square when the members above have no tile
  there, a tile recorded `missing`, or a cached tile whose count of valid pixels is below its pixels (partly_empty: the
  one rule, the user's "Every partly empty block" of 2026-11-28); a tile listed and not cached yet counts as full.
  Squares are compared on one lattice where the members share it, else by their boxes (another UTM zone, another
  kind of layer): wanted unless full tiles above cover the square's part inside the grid's area. The counts live in
  a table of the members' own index (cache.counts), taken once per file and never outliving it.
- **The download** (sources.layer.download_layers): a stack never enters the pool as itself; its first member is
  downloaded as any layer (phase 1), then each lower member lists its blocks per wanted square only (lower_part ->
  the member's tiles_where: the index tiles holding an uncovered part of the grid, never every answer under the
  grid) and fetches them (phase 2). What cannot be read of a lower member never fails a search: its cached blocks of
  the wanted squares are used, the rest is the fallback's.
- **The mosaic** (sources.mosaic.prepare_layer): the first member's files as they are today, then each lower member's
  cached files of the wanted squares only (lower_files, a listing of its folders: never a block nobody wants, so an
  empty, a warm and a warm cache with unwanted blocks give one mosaic); a run records the first member's entry as
  today and a lower member's only when one of its files wrote a pixel (used_entries), and the land each member gave
  (member masks beside the terrain: filling.terrain_origins).

What a member must have beyond the Layer surface: `tile_box` (a tile's box, or its cached file's header tells it),
`cached_tiles` (the first member, when its index cannot be reached) and, for a lower member, `tiles_where`,
`cached_where`, `estimate_where`, `prune_tiles` (sources.layers.indexed.IndexedTiles over ComposedBlocks).
"""

import functools
import os
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
import rasterio as rio

import cache
from grid import Grid

from ..credit import Credit
from ..layer import Fetched, Layer, count_file
from ..readers.windows import _same_crs

TileBox = Tuple[str, float, float, float, float]  # (crs, left, bottom, right, top) in its CRS

# Square metres of a square's part inside the grid that may stay outside the members above and still count as
# covered: the noise of boxes projected between two CRSs (far below a pixel)
COVER_TOLERANCE_M2 = 0.01
DENSIFY = 21  # points per edge of a box projected into another CRS


def partly_empty(valid: int, pixels: int) -> bool:
    """Whether a cached tile of a member above leaves its square to the members below: the user's "Every partly empty
    block" (2026-11-28), one line to change (the cost and the gain measured: gate B-2a)."""
    return valid < pixels


class StackTile(NamedTuple):
    """A tile of a stack outside the download (which expands a stack into its members): the member's index and its
    own tile."""
    member: int
    tile: Any


class AtLeast(tuple):
    """Layer.estimate's (tiles, to download, MB) of a stack, with `at_least`: the lower members' part is not known
    (spec-b2.md A9: the estimate's sentence says "at least" then)."""
    at_least = False

    def __new__(cls, values, at_least: bool = False):
        out = super().__new__(cls, values)
        out.at_least = at_least
        return out


def members_of(layer: Layer) -> List[Layer]:
    """A stack's members in rank order; any other layer itself (what reaches inside a layer walks these)."""
    return list(layer.members) if isinstance(layer, Stack) else [layer]


@functools.lru_cache(maxsize=256)
def _same_lattice_crs(a: str, b: str) -> bool:
    return _same_crs(a, b)


@functools.lru_cache(maxsize=64)
def _cover_transformer(a: str, b: str):
    from pyproj import Transformer
    return Transformer.from_crs(a, b, always_xy=True)


def _box_polygon(crs: str, left: float, bottom: float, right: float, top: float, to_crs: str):
    """A box of crs as a polygon of to_crs (its edges densified when the CRSs differ)."""
    from shapely.geometry import Polygon, box
    if _same_lattice_crs(str(crs), str(to_crs)):
        return box(left, bottom, right, top)
    t = np.linspace(0.0, 1.0, DENSIFY)[:-1]
    xs = np.concatenate([left + (right - left) * t, np.full(t.size, right), right - (right - left) * t,
                         np.full(t.size, left)])
    ys = np.concatenate([np.full(t.size, bottom), bottom + (top - bottom) * t, np.full(t.size, top),
                         top - (top - bottom) * t])
    x, y = _cover_transformer(str(crs), str(to_crs)).transform(xs, ys)
    return Polygon(zip(x, y)).buffer(0)


def _square_key(crs: str, left: float, bottom: float, right: float, top: float) -> tuple:
    return str(crs).upper(), round(left, 3), round(bottom, 3), round(right, 3), round(top, 3)


def _header_box(path: str) -> Optional[TileBox]:
    try:
        with rio.open(path) as src:
            return (src.crs.to_string(), *src.bounds) if src.crs is not None else None
    except Exception:  # noqa: BLE001 (unreadable: no box)
        return None


COVER_FULL, COVER_PENDING, COVER_OPEN = "full", "pending", "open"


class Cover:
    """What the members above a lower member cover over a grid (cover): their tiles' boxes, each full (cached,
    counted, not partly empty), pending (listed, not cached yet: counts as full) or open (recorded missing, partly
    empty), on the grid's area (its box, within its outline: grid.area_shape). known: no tile pending (the estimate's
    "about"; else "at least")."""

    def __init__(self, grid: Grid, boxes: Sequence[Tuple[TileBox, str]], known: bool):
        from shapely import STRtree
        from shapely.geometry import box
        self.grid, self.known = grid, known
        area = box(*grid.bounds)
        if grid.area_shape is not None:
            area = area.intersection(grid.area_shape)
        self.area = area
        self.keys: Dict[tuple, str] = {}
        rank = {COVER_OPEN: 0, COVER_PENDING: 1, COVER_FULL: 2}
        for b, state in boxes:  # the same square twice (two files of one block): the fuller state
            k = _square_key(*b)
            if rank[state] > rank.get(self.keys.get(k), -1):
                self.keys[k] = state
        covering = [(b, s) for b, s in boxes if s != COVER_OPEN]
        self.states = [s for _, s in covering]
        self.polygons = [_box_polygon(*b, grid.crs) for b, _ in covering]
        self.tree = STRtree(self.polygons) if self.polygons else None

    def _left_over(self, crs: str, left: float, bottom: float, right: float, top: float, states: tuple,
                   clip: bool) -> bool:
        from shapely import unary_union
        poly = _box_polygon(crs, left, bottom, right, top, self.grid.crs)
        if clip:
            poly = poly.intersection(self.area)
        if poly.is_empty or poly.area <= COVER_TOLERANCE_M2:
            return False
        if self.tree is None:
            return True
        near = [self.polygons[k] for k in self.tree.query(poly) if self.states[k] in states]
        if not near:
            return True
        return poly.difference(unary_union(near)).area > COVER_TOLERANCE_M2

    def uncovered(self, crs: str, left: float, bottom: float, right: float, top: float) -> bool:
        """Whether a part of this box inside the grid's area is not covered by the full and pending tiles above."""
        return self._left_over(crs, left, bottom, right, top, (COVER_FULL, COVER_PENDING), True)

    def wanted(self, crs: str, left: float, bottom: float, right: float, top: float) -> bool:
        """Whether a lower member's square is wanted: on the lattice of a tile above, unless that tile is full or
        pending; else unless full and pending tiles cover its part inside the grid's area (nothing inside: not
        wanted)."""
        if self.keys.get(_square_key(crs, left, bottom, right, top)) in (COVER_FULL, COVER_PENDING):
            return False
        return self.uncovered(crs, left, bottom, right, top)

    def deletable(self, crs: str, left: float, bottom: float, right: float, top: float) -> bool:
        """Whether a lower member's cached square is covered whole by cached, counted, full tiles above (the delete of
        W2: listed and not cached yet never deletes)."""
        if self.keys.get(_square_key(crs, left, bottom, right, top)) == COVER_FULL:
            return True
        return not self._left_over(crs, left, bottom, right, top, (COVER_FULL,), False)


def cover(stack: "Stack", k: int, grid: Grid, cache_dir: str, update: Optional[str] = None) -> Cover:
    """The cover of member k (1 or more) by the members above it over a grid, from the cache alone: the first
    member's tiles over the grid (its index's answer, as its download listed them; its cached tiles when the index
    cannot be reached), a later member's cached wanted ones; each tile's state by its index row and its count
    (cache.counts: read from the file once, then stored). The one function phase 2, the mosaic, the estimate and the
    delete use."""
    boxes: List[Tuple[TileBox, str]] = []
    known = True
    for j in range(k):
        member = stack.members[j]
        if j == 0:
            use = getattr(member, "_use", None)
            if use is not None:  # without an update given, the member's own (the mosaic after a --update download)
                use(cache_dir, update if update is not None else getattr(getattr(member, "index", None), "update", None))
            tiles = member.tiles(grid)
            if tiles is None:  # the index cannot be reached: what the cache holds (spec-b2.md A2)
                known = False
                tiles = member.cached_tiles(grid, cache_dir) if hasattr(member, "cached_tiles") else []
        else:
            tiles = member.cached_where(grid, cover(stack, j, grid, cache_dir, update), cache_dir)
        paths = [member.tile_path(cache_dir, t) for t in tiles]
        states = cache.states(cache_dir, paths, member.processing)
        ok = [p for p, s in zip(paths, states) if s == "ok"]
        counts = dict(zip(ok, cache.counts(cache_dir, ok, count_file)))
        for tile, path, state in zip(tiles, paths, states):
            if state == "ok":
                c = counts.get(path)
                state = COVER_OPEN if c is None or partly_empty(*c) else COVER_FULL
            elif state == "missing":
                state = COVER_OPEN
            else:
                state, known = COVER_PENDING, False
            box = member.tile_box(tile) or (_header_box(path) if state != COVER_PENDING else None)
            if box is not None:
                boxes.append((box, state))
    return Cover(grid, boxes, known)


class Stack(Layer):
    """Member layers in rank order (the module's docstring): the first as it is, each later one only where the members
    above leave a square wanted. names: what a run's terrain line calls each member (None: the source's name; the
    first member's is the source's)."""
    credits_by_pixels = True  # its lower members are recorded by the files that wrote (used_entries)

    def __init__(self, *members: Layer, names: Optional[Sequence[Optional[str]]] = None):
        if len(members) < 2:
            raise ValueError("a stack has two members or more")
        first = members[0]
        for name in ("shift", "height_offset"):
            if any(getattr(m, name) != getattr(first, name) for m in members):
                raise ValueError(f"the members of a stack share their {name} (build_mosaic takes one)")
        self.members = tuple(members)
        self.names = tuple(names) if names is not None else (None,) * len(members)
        self.description, self.folder, self.native_res = first.description, first.folder, first.native_res
        self.shift, self.height_offset = first.shift, first.height_offset
        self._credit: Optional[Credit] = None
        self._cache_dir: Optional[str] = None
        for member in members[:-1]:
            member.counted = True

    # The Layer surface, by the members

    @property
    def credit(self) -> Optional[Credit]:
        return self._credit or self.members[0].credit

    @credit.setter
    def credit(self, value: Optional[Credit]):
        self._credit = value

    @property
    def processing(self) -> int:
        return self.members[0].processing

    @property
    def ttl_days(self) -> Optional[int]:
        return self.members[0].ttl_days

    @property
    def rewrites(self) -> bool:
        return any(m.rewrites for m in self.members)

    @property
    def keys(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(k for m in self.members for k in m.keys))

    def _of(self, tile) -> Tuple[Layer, Any]:
        if isinstance(tile, StackTile):
            return self.members[tile.member], tile.tile
        return self.members[0], tile

    def member_of(self, path: str) -> int:
        """The member whose folder holds a cached file (0 when none does)."""
        normal = os.path.normcase(os.path.normpath(path))
        for k, member in enumerate(self.members):
            folder = os.path.normcase(os.path.normpath(member.folder)) if member.folder else None
            if folder and (os.sep + folder + os.sep) in normal:
                return k
        return 0

    def floor_of(self, path: str) -> Optional[float]:
        return self.members[self.member_of(path)].floor_of(path)

    def tiles(self, grid: Grid) -> list:
        return self.tiles_over(grid, self._cache_dir) if self._cache_dir else \
            [StackTile(0, t) for t in (self.members[0].tiles(grid) or [])]

    def tiles_over(self, grid: Grid, cache_dir: str) -> List[StackTile]:
        """The first member's tiles over the grid (its cached ones when its index cannot be reached), then each lower
        member's cached tiles of the wanted squares (no request)."""
        self._cache_dir = cache_dir
        first = self.members[0]
        tiles = first.tiles(grid)
        if tiles is None:
            tiles = first.cached_tiles(grid, cache_dir) if hasattr(first, "cached_tiles") else []
        out = [StackTile(0, t) for t in tiles]
        for k, member in enumerate(self.members[1:], 1):
            out += [StackTile(k, t) for t in member.cached_where(grid, cover(self, k, grid, cache_dir), cache_dir)]
        return out

    def tile_path(self, cache_dir: str, tile) -> str:
        member, own = self._of(tile)
        return member.tile_path(cache_dir, own)

    def tile_of(self, path: str):
        for k, member in enumerate(self.members):
            tile = member.tile_of(path)
            if tile is not None:
                return StackTile(k, tile)
        return None

    def tile_box(self, tile) -> Optional[TileBox]:
        member, own = self._of(tile)
        return member.tile_box(own)

    def bytes_per_tile(self) -> float:
        return self.members[0].bytes_per_tile()

    def tile_url(self, tile) -> Optional[str]:
        member, own = self._of(tile)
        return member.tile_url(own)

    def download_tile(self, tile, path: str) -> Fetched:
        member, own = self._of(tile)
        return member.download_tile(own, path)

    def _download_and_record(self, tile, cache_dir: str, update: Optional[str] = None,
                             if_due: bool = False, role: str = "other") -> int:
        member, own = self._of(tile)
        return member._download_and_record(own, cache_dir, update, if_due, role)

    def source_date(self, tile) -> Optional[str]:
        member, own = self._of(tile)
        return member.source_date(own)

    def missing(self, grid: Grid, cache_dir: str, update: Optional[str]) -> list:
        """The first member's tiles to download (a lower member's come only after its download: phase 2)."""
        self._cache_dir = cache_dir
        return self.members[0].missing(grid, cache_dir, update)

    def to_download(self, grid: Grid, cache_dir: str, update: Optional[str]) -> Tuple[list, Optional[str]]:
        """Phase 1's listing (download_layers takes it for the first member: tools/area_download.py's listed=)."""
        self._cache_dir = cache_dir
        return self.members[0].to_download(grid, cache_dir, update)

    def estimate(self, grid: Grid, cache_dir: str, update: Optional[str]) -> Tuple[int, int, float]:
        """The first member's estimate, then each lower member's blocks over the squares known to be wanted whose
        answers are cached (estimate_where: no request, no survey measured); at_least when a lower member's part is
        not known (a tile above not cached yet, the first member's index not reached, a needed answer not cached)."""
        self._cache_dir = cache_dir
        n, missing, mb = self.members[0].estimate(grid, cache_dir, update)
        at_least = False
        for k, member in enumerate(self.members[1:], 1):
            c = cover(self, k, grid, cache_dir, update)
            wanted, due, unknown = member.estimate_where(grid, c, cache_dir)
            n, missing, mb = n + wanted, missing + due, mb + due * member.bytes_per_tile() / 1e6
            at_least = at_least or unknown or not c.known
        return AtLeast((n, missing, mb), at_least)

    def downloaded(self, grid: Grid, cache_dir: str):
        self.members[0].downloaded(grid, cache_dir)

    def files(self, grid: Grid, cache_dir: str) -> List[str]:
        """The first member's files as today, then each lower member's cached files of the wanted squares
        (lower_files): never a block nobody wants."""
        self._cache_dir = cache_dir
        files = list(self.members[0].files(grid, cache_dir))
        for k in range(1, len(self.members)):
            files += self.lower_files(k, grid, cache_dir)
        return files

    def lower_files(self, k: int, grid: Grid, cache_dir: str) -> List[str]:
        member = self.members[k]
        return [member.tile_path(cache_dir, t)
                for t in member.cached_where(grid, cover(self, k, grid, cache_dir), cache_dir)]

    def lower_part(self, k: int, grid: Grid, cache_dir: str, update: Optional[str] = None) -> Tuple[list, list, list]:
        """Member k's blocks the members above leave wanted over the grid, listed per wanted square (phase 2 of
        download_layers): (tiles, the cached tiles of squares whose answers could not be read, why)."""
        self._cache_dir = cache_dir
        return self.members[k].tiles_where(grid, cover(self, k, grid, cache_dir, update), cache_dir, update)

    def used(self, grid: Grid, cache_dir: str, files: Optional[List[str]] = None) -> Dict:
        return self.members[0].used(grid, cache_dir)

    def used_entries(self, grid: Grid, cache_dir: str, wrote: Optional[Dict[str, bool]] = None) -> List[Dict]:
        """The first member's entry exactly as today (every file of it over the grid), then one per lower member whose
        files wrote a pixel (wrote: prepare_layer's), with those files only and the member's own credit."""
        entries = [self.members[0].used(grid, cache_dir)]
        for k, member in enumerate(self.members[1:], 1):
            files = [p for p, gave in (wrote or {}).items() if gave and self.member_of(p) == k]
            if files:
                entries.append(member.used(grid, cache_dir, files))
        return entries

    def has_data_near(self, lat: float, lon: float, cache_dir: str) -> Optional[bool]:
        """True when a member has data near the point, asked in rank order, the next only when the members above say
        False; None (not known) from a member keeps the source, as it does today."""
        for member in self.members:
            near = member.has_data_near(lat, lon, cache_dir)
            if near is not False:
                return near
        return False

    def unavailable(self) -> Optional[str]:
        return self.members[0].unavailable()

    def reach(self) -> Optional[str]:
        return self.members[0].reach()

    def name_of(self, k: int, source_name: str) -> str:
        """What a run's terrain line calls member k (spec-b2.md A6: "USGS 3DEP (lidar source DEMs, OPR)")."""
        return self.names[k] or (source_name if k == 0 else self.members[k].description)
