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
`cached_where`, `estimate_where`, `prune_tiles` (sources.layers.indexed.IndexedTiles over ComposedBlocks); a member
may add `has_data_near_why` (OprBlocks: the survey it could not read today), which has_data_near_why passes on.
"""

import functools
import os
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
import rasterio as rio

import cache
import osm
from grid import Grid

from ..credit import Credit
from .. import layer as layer_module
from ..layer import Fetched, Layer, count_file
from ..readers.windows import _same_crs

TileBox = Tuple[str, float, float, float, float]  # (crs, left, bottom, right, top) in its CRS

# Square metres of a square's part inside the grid that may stay outside the members above and still count as
# covered: the noise of boxes projected between two CRSs (far below a pixel)
COVER_TOLERANCE_M2 = 0.01
DENSIFY = 21  # points per edge of a box projected into another CRS
PARTS_KEPT = 8  # the lower members' listings (Stack.lower_part) a stack keeps for the mosaics after their downloads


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
    (spec-b2.md A9: the estimate's sentence says "at least" then), `parts`: each member's (description, tiles,
    to download, MB, at least), for one line per member (search.estimate_search)."""
    at_least = False
    parts: Tuple = ()

    def __new__(cls, values, at_least: bool = False, parts: Sequence = ()):
        out = super().__new__(cls, values)
        out.at_least, out.parts = at_least, tuple(parts)
        return out


def deleted_text(stack: "Stack", removed: int) -> str:
    """The line of W2's delete (a download pass, `country run`'s renewal, `cache update`; the design review's item 7):
    "3DEP source DEMs, OPR (terrain): deleted 12 cached blocks that the 3DEP 1 m DEM (terrain) now covers"."""
    return (f"{', '.join(m.description for m in stack.members[1:])}: deleted {removed} cached "
            f"block{'' if removed == 1 else 's'} that the {stack.members[0].description} now covers")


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
BLIND_ALL: Sequence[TileBox] = (("blind", 0.0, 0.0, 0.0, 0.0),)  # Cover(blind=): the listing above known nowhere


class Cover:
    """What the members above a lower member cover over a grid (cover): their tiles' boxes, each full (cached,
    counted, not partly empty), pending (listed, not cached yet: counts as full) or open (recorded missing, partly
    empty), on the grid's area (its box, within its outline: grid.area_shape). known: no tile pending (the estimate's
    "about"; else "at least"). open_only (the first member's index not reached, spec-b2.md A2 after the core review):
    a square is wanted only where an open tile lies (a cached partly empty block, a `missing` row), never on a guess
    where nothing is known."""

    def __init__(self, grid: Grid, boxes: Sequence[Tuple[TileBox, str]], known: bool, open_only: bool = False,
                 blind: Optional[Sequence[TileBox]] = None):
        from shapely import STRtree
        from shapely.geometry import box
        self.grid, self.known, self.open_only = grid, known, open_only
        # the delete's (cover(cached_only=True)): where the first member's listing is not known (None: nowhere; an
        # empty polygon list never; BLIND_ALL everywhere), no square is deletable
        self.blind_all = blind is BLIND_ALL
        self.blind = [] if blind is None or self.blind_all else [_box_polygon(*b, grid.crs) for b in blind]
        opened = [_box_polygon(*b, grid.crs) for b, s in boxes if s == COVER_OPEN] if open_only else []
        self.opened, self.open_tree = opened, (STRtree(opened) if opened else None)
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
            if self.open_only:  # only where something open is known
                near = [self.opened[k] for k in self.open_tree.query(poly)] if self.open_tree is not None else []
                if not near:
                    return False
                poly = poly.intersection(unary_union(near))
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

    def blind_at(self, crs: str, left: float, bottom: float, right: float, top: float) -> bool:
        """Whether a box meets a part where the listing above is not known (blind: the delete's cover)."""
        if self.blind_all:
            return True
        if not self.blind:
            return False
        poly = _box_polygon(crs, left, bottom, right, top, self.grid.crs)
        return any(poly.intersection(b).area > COVER_TOLERANCE_M2 for b in self.blind)

    def deletable(self, crs: str, left: float, bottom: float, right: float, top: float) -> bool:
        """Whether a lower member's cached square is covered whole by cached, counted, full tiles above (the delete of
        W2: listed and not cached yet never deletes; nor a square meeting a part where the listing above is not
        known: blind)."""
        if self.blind_at(crs, left, bottom, right, top):
            return False
        if self.keys.get(_square_key(crs, left, bottom, right, top)) == COVER_FULL:
            return True
        return not self._left_over(crs, left, bottom, right, top, (COVER_FULL,), False)


def cover(stack: "Stack", k: int, grid: Grid, cache_dir: str, update: Optional[str] = None,
          cached_only: bool = False) -> Cover:
    """The cover of member k (1 or more) by the members above it over a grid, from the cache alone: the first
    member's tiles over the grid (its index's answer, as its download listed them; its cached tiles when the index
    cannot be reached), a later member's cached wanted ones; each tile's state by its index row and its count
    (cache.counts: read from the file once, then stored). The one function phase 2, the mosaic, the estimate and the
    delete use.

    cached_only (the delete, W2; the code review's C1): no index asked, no row read or adopted. The first member's
    tiles are those its index's cached answers list now (listed_cached: the listing a search's mosaic takes), full
    only when cached and counted full: a cached block of another key (a file withdrawn, a new key recorded missing)
    covers nothing; where its answers are not cached or cannot be read, the cover is blind (Cover.deletable: nothing
    is deleted there); a later member's cached tiles by a listing of its folders."""
    boxes: List[Tuple[TileBox, str]] = []
    known, open_only = True, False
    blind: Optional[Sequence[TileBox]] = [] if cached_only else None
    for j in range(k):
        member = stack.members[j]
        if cached_only and j == 0:  # the first member's listing from its cached answers
            listed = getattr(member, "listed_cached", None)
            if listed is not None:
                tiles, unread = listed(grid, cache_dir)
                blind = [("EPSG:4326", lon, lat, lon + osm.TILE_DEG, lat + osm.TILE_DEG) for lat, lon in unread]
            else:  # a layer without an index (sheets on a fixed lattice): its tiles as any search lists them
                tiles = member.tiles(grid)
                if tiles is None:
                    tiles, blind = [], BLIND_ALL
            # a listed tile not cached has no count (cache.counts: a listing of its folder, no question per file),
            # so it is open below: it covers nothing for the delete
        elif cached_only:  # a later member above: its cached tiles alone (a listing of their folders)
            tiles = member.cached_where(grid, None, cache_dir) if hasattr(member, "cached_where") else \
                member.cached_tiles(grid, cache_dir) if hasattr(member, "cached_tiles") else []
        elif j == 0:
            use = getattr(member, "_use", None)
            if use is not None:  # without an update given, the member's own (the mosaic after a --update download)
                use(cache_dir, update if update is not None else getattr(getattr(member, "index", None), "update", None))
            tiles = member.tiles(grid)
            if tiles is None:  # the index cannot be reached: what the cache holds, its files and its `missing` rows,
                # and a square wanted only where one of them is open (spec-b2.md A2, changed after the core review)
                known, open_only = False, True
                tiles = (member.cached_tiles(grid, cache_dir) if hasattr(member, "cached_tiles") else []) + \
                    (member.missing_tiles(grid, cache_dir) if hasattr(member, "missing_tiles") else [])
        else:
            tiles = member.cached_where(grid, cover(stack, j, grid, cache_dir, update), cache_dir)
        paths = [member.tile_path(cache_dir, t) for t in tiles]
        if cached_only:  # what is in the folders is cached; no row read, nothing adopted
            counts = dict(zip(paths, cache.counts(cache_dir, paths, count_file)))
            for tile, path in zip(tiles, paths):
                c = counts.get(path)
                box = member.tile_box(tile) or _header_box(path)
                if box is not None:
                    boxes.append((box, COVER_OPEN if c is None or partly_empty(*c) else COVER_FULL))
            continue
        # an area download asks a whole area's files folder by folder (layer.EXISTING), as its first member's listing
        states = cache.states(cache_dir, paths, member.processing, layer_module.EXISTING)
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
    return Cover(grid, boxes, known, open_only, blind)


def delete_covered(stack: "Stack", grid: Grid, cache_dir: str) -> int:
    """W2 ("Delete at renewal"): the cached blocks of each lower member over the grid whose square the members above
    now cover whole with cached, counted, full blocks (Cover.deletable on cover(cached_only=True): a block listed and
    not cached yet never deletes) are deleted with their rows (cache.forget). Called at the end of a download pass, at
    `cache update`'s end for a source with a stack and at `country run`'s renewal step; never by a search. A usa_opr
    search there fetches such a block again (the user knew, W2). Returns how many."""
    removed = 0
    for k, member in enumerate(stack.members[1:], 1):
        if not hasattr(member, "cached_where"):
            continue
        c = cover(stack, k, grid, cache_dir, cached_only=True)
        doomed = [member.tile_path(cache_dir, t) for t in member.cached_where(grid, None, cache_dir)
                  if member.tile_box(t) is not None and c.deletable(*member.tile_box(t))]
        cache.forget(cache_dir, doomed)
        removed += len(doomed)
    return removed


def delete_covered_everywhere(stack: "Stack", cache_dir: str,
                              bbox: Optional[Tuple[float, float, float, float]] = None) -> int:
    """delete_covered over every cached folder of the lower members' blocks (`cache update`: no grid of its own), each
    folder of ten blocks a side its own grid; bbox (west, south, east, north): only the folders meeting it."""
    from rasterio.warp import transform_bounds
    from grid import make_grid
    removed = 0
    for member in stack.members[1:]:
        versions = getattr(getattr(member, "index", None), "versions", None)
        root = os.path.join(cache_dir, member.folder)
        if versions is None or not os.path.isdir(root):
            continue
        size = versions.block_m * 10
        for zone in sorted(os.listdir(root)):
            if not zone.startswith("epsg") or not os.path.isdir(os.path.join(root, zone)):
                continue
            crs = zone.upper().replace("EPSG", "EPSG:")
            for name in sorted(os.listdir(os.path.join(root, zone))):
                try:
                    fi, fj = (int(v) for v in name.split("_"))
                except ValueError:
                    continue
                box = (fi * size, fj * size, (fi + 1) * size, (fj + 1) * size)
                if bbox is not None:
                    w, s, e, n = transform_bounds(crs, "EPSG:4326", *box)
                    if w > bbox[2] or e < bbox[0] or s > bbox[3] or n < bbox[1]:
                        continue
                removed += delete_covered(stack, make_grid(box, versions.block_m, crs), cache_dir)
    return removed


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
        self._parts: Dict[tuple, Tuple[list, list, list]] = {}  # lower_part's listing per member and grid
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

    def of(self, tile) -> Tuple[Layer, Any]:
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

    def tiles(self, grid: Grid) -> Optional[list]:
        """None when the first member's index cannot be reached (as such a layer's: an area download's row stops, the
        core review's F4); else the first member's tiles over the grid (the whole stack's: tiles_over)."""
        first = self.members[0].tiles(grid)
        if first is None:
            return None
        return self.tiles_over(grid, self._cache_dir) if self._cache_dir else [StackTile(0, t) for t in first]

    def tiles_over(self, grid: Grid, cache_dir: str) -> List[StackTile]:
        """The first member's tiles over the grid (its cached ones when its index cannot be reached), then each lower
        member's tiles of the wanted squares that are cached (lower_tiles)."""
        self._cache_dir = cache_dir
        first = self.members[0]
        tiles = first.tiles(grid)
        if tiles is None:
            tiles = first.cached_tiles(grid, cache_dir) if hasattr(first, "cached_tiles") else []
        out = [StackTile(0, t) for t in tiles]
        for k in range(1, len(self.members)):
            out += [StackTile(k, t) for t in self.lower_tiles(k, grid, cache_dir)]
        return out

    def tile_path(self, cache_dir: str, tile) -> str:
        member, own = self.of(tile)
        return member.tile_path(cache_dir, own)

    def tile_of(self, path: str):
        for k, member in enumerate(self.members):
            tile = member.tile_of(path)
            if tile is not None:
                return StackTile(k, tile)
        return None

    def tile_box(self, tile) -> Optional[TileBox]:
        member, own = self.of(tile)
        return member.tile_box(own)

    def bytes_per_tile(self) -> float:
        return self.members[0].bytes_per_tile()

    def tile_url(self, tile) -> Optional[str]:
        member, own = self.of(tile)
        return member.tile_url(own)

    def download_tile(self, tile, path: str) -> Fetched:
        member, own = self.of(tile)
        return member.download_tile(own, path)

    def _download_and_record(self, tile, cache_dir: str, update: Optional[str] = None,
                             if_due: bool = False, role: str = "other") -> int:
        member, own = self.of(tile)
        return member._download_and_record(own, cache_dir, update, if_due, role)

    def source_date(self, tile) -> Optional[str]:
        member, own = self.of(tile)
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
        first = self.members[0]
        n, missing, mb = first.estimate(grid, cache_dir, update)
        parts, at_least = [(first.description, n, missing, mb, False)], False
        for k, member in enumerate(self.members[1:], 1):
            c = cover(self, k, grid, cache_dir, update)
            wanted, due, unknown = member.estimate_where(grid, c, cache_dir)
            part_mb = due * member.bytes_per_tile() / 1e6
            n, missing, mb = n + wanted, missing + due, mb + part_mb
            parts.append((member.description, wanted, due, part_mb, unknown or not c.known))
            at_least = at_least or unknown or not c.known
        return AtLeast((n, missing, mb), at_least, parts)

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
        """The files of lower_tiles that are there: what a mosaic over the grid places of member k."""
        member = self.members[k]
        paths = [member.tile_path(cache_dir, t) for t in self.lower_tiles(k, grid, cache_dir)]
        return [p for p in paths if os.path.exists(p)]

    def lower_tiles(self, k: int, grid: Grid, cache_dir: str) -> list:
        """Member k's tiles over the grid (spec-b2.md A5, after the core review's F1): of the wanted squares, the
        blocks its index lists now (a mosaic places those cached, lower_files: never a cached block of another key,
        a file USGS withdrew, a survey the rules leave out, a new key recorded missing; those recorded missing are
        counted as the tiles without data), and, only for a square whose answers could not be read that day, the
        cached blocks as they lie in its folder. The listing is phase 2's of this grid (lower_part, kept for it),
        else asked now (from the cached answers when they are fresh)."""
        listed, unread, _ = self._parts.get(self._part_key(k, grid, cache_dir)) or self.lower_part(k, grid, cache_dir)
        return list(listed) + list(unread)

    @staticmethod
    def _part_key(k: int, grid: Grid, cache_dir: str) -> tuple:
        return k, cache_dir, str(grid.crs), tuple(grid.bounds), grid.res, id(grid.area_shape)

    def lower_part(self, k: int, grid: Grid, cache_dir: str, update: Optional[str] = None) -> Tuple[list, list, list]:
        """Member k's blocks the members above leave wanted over the grid, listed per wanted square (phase 2 of
        download_layers): (tiles, the cached tiles of squares whose answers could not be read, why). Kept for the
        grid (the mosaic after the download places these: lower_tiles), the last few grids only."""
        self._cache_dir = cache_dir
        part = self.members[k].tiles_where(grid, cover(self, k, grid, cache_dir, update), cache_dir, update)
        if len(self._parts) >= PARTS_KEPT:
            self._parts.pop(next(iter(self._parts)))
        self._parts[self._part_key(k, grid, cache_dir)] = part
        return part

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

    def has_data_near(self, lat: float, lon: float, cache_dir: str,
                      extent: Optional[Tuple[float, float, float, float]] = None) -> Optional[bool]:
        """True when a member has data near the point, asked in rank order, the next only when the members above say
        False; None (not known) from a member keeps the source, as it does today. extent (west, south, east, north;
        WGS84: a search's own box, wave B-3): each member asked whether its data reach into it instead (None: near
        the point, as before)."""
        for member in self.members:
            near = (member.has_data_near(lat, lon, cache_dir) if extent is None else
                    member.has_data_near(lat, lon, cache_dir, extent=extent))
            if near is not False:
                return near
        return False

    def has_data_near_why(self, lat: float, lon: float, cache_dir: str,
                          extent: Optional[Tuple[float, float, float, float]] = None) -> Tuple[Optional[bool], Optional[str]]:
        """has_data_near's answer and, beside a None, the part a member could not read today (its own
        has_data_near_why: OPR's survey whose measurement failed today), else None (an answer was not had): the source
        choice of a source that stops when it is not known tells the two apart (choose.choose_source, wave B-3).
        extent: as has_data_near's."""
        for member in self.members:
            why = getattr(member, "has_data_near_why", None)
            if why:
                near, part = why(lat, lon, cache_dir) if extent is None else why(lat, lon, cache_dir, extent=extent)
            else:
                near, part = (member.has_data_near(lat, lon, cache_dir) if extent is None else
                              member.has_data_near(lat, lon, cache_dir, extent=extent)), None
            if near is not False:
                return near, part if near is None else None
        return False, None

    def cached_near(self, lat: float, lon: float, cache_dir: str,
                    extent: Optional[Tuple[float, float, float, float]] = None) -> bool:
        """Whether a member (any: the 1 m DEM's blocks count as OPR's do) holds a cached block within 2 km of the point,
        or with extent one reaching into the search's own box, by its own cached_near (the cache's folders alone, no
        request); False for members without it. The source choice on a day a survey cannot be measured
        (choose.choose_source, wave B-3)."""
        return any((member.cached_near(lat, lon, cache_dir) if extent is None else
                    member.cached_near(lat, lon, cache_dir, extent=extent)) for member in self.members
                   if getattr(member, "cached_near", None))

    def unavailable(self) -> Optional[str]:
        return self.members[0].unavailable()

    def reach(self) -> Optional[str]:
        return self.members[0].reach()

    def delete_covered(self, grid: Grid, cache_dir: str) -> int:
        """delete_covered (W2) over a grid: a download pass's end, `country run`'s renewal step."""
        return delete_covered(self, grid, cache_dir)

    def delete_covered_everywhere(self, cache_dir: str, bbox: Optional[Tuple[float, float, float, float]] = None) -> int:
        """delete_covered_everywhere (W2): `cache update`'s end."""
        return delete_covered_everywhere(self, cache_dir, bbox)

    def name_of(self, k: int, source_name: str) -> str:
        """What a run's terrain line calls member k (spec-b2.md A6: "USGS 3DEP (lidar source DEMs, OPR)")."""
        return self.names[k] or (source_name if k == 0 else self.members[k].description)
