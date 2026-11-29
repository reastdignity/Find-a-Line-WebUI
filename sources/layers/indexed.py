"""IndexedTiles: files found through an index of the service, the newest survey per sheet or tile."""

import os
from typing import Dict, List, Optional, Tuple

from grid import Grid

import requests

from ..composed import ComposedLayer
from ..indexes.cached import CachedIndex, merge_items


class _CachedAnswers:
    """An index read from its cached answers only (IndexedTiles.listed_cached): answers() as the index's own (its
    extra versions merged, its items read), an answer that is not cached or cannot be read giving none, its tile
    noted in `unread`; every other attribute the index's."""

    def __init__(self, index: CachedIndex, unread: List[Tuple[float, float]]):
        self._index, self._unread = index, unread

    def __getattr__(self, name):
        return getattr(self._index, name)

    def answers(self, cache_dir: str, lat: float, lon: float, update: Optional[str] = None) -> List[Dict]:
        index = self._index
        sheets = index._cached_sheets(index.index_path(cache_dir, lat, lon))
        if sheets is not None:
            try:
                return index.read_items(cache_dir, merge_items(sheets, index.extra(cache_dir, lat, lon)))
            except requests.RequestException:
                pass
        self._unread.append((lat, lon))
        return []


class IndexedTiles(ComposedLayer):
    """Files found through an index of the service (a CachedIndex): one per sheet or tile and
    survey, the newest survey of each used (NewestPerSheet), or blocks composed from every
    file over them (ComposedBlocks).

    The index answers are cached per 0.25° tile (osm.tiles) in
    <top folder>/sheet-index/<prefix>/<tile>.json with every listed version and its
    extent (in index_crs), so a search in a known place asks the index nothing. Without
    the index (offline) and without its cached answer, the cached files over the area
    are used. An update asks the index again and replaces older surveys (update.py).

    Subclasses build the index (a listing and a version policy) and the reader.
    """
    index_crs = ""  # CRS of the extents in the cached index answers
    index: CachedIndex
    renews = False  # whether sources/renewal.py asks its index again (TnmBlocks)
    update_ttl_days: Optional[float] = None  # days after which `cache update` asks an answer again (None: the index's)

    def __init__(self, description: str, index_url: str, prefix: str, folder: str,
                 native_res: float, bytes_per_tile: float):
        self.description, self.index_url, self.prefix = description, index_url, prefix
        self.folder, self.native_res, self._bytes = folder, native_res, bytes_per_tile

    def index_path(self, cache_dir: str, lat: float, lon: float) -> str:
        """The cached index answer of one 0.25° tile."""
        return self.index.index_path(cache_dir, lat, lon)

    def update_index_tile(self, cache_dir: str, lat: float, lon: float) -> Tuple[int, int, int]:
        """Ask the index again for one tile and download the newer versions of the cached
        tiles there (the older files are deleted). Returns (new tiles, MB, deleted)."""
        todo, keep = self.index.update_tile(cache_dir, lat, lon)
        received = sum(self._download_and_record(t, cache_dir) for t in todo)
        return len(todo), received / 1e6, self.index.prune(cache_dir, keep)

    def _use(self, cache_dir: str, update: Optional[str] = None):
        """What tiles() needs (it gets only the grid)."""
        self.index.use(cache_dir, update)

    def missing(self, grid: Grid, cache_dir: str, update: Optional[str]) -> list:
        self._use(cache_dir, update)
        if self.tiles(grid) is None:
            return []
        return super().missing(grid, cache_dir, update)

    def estimate(self, grid: Grid, cache_dir: str, update: Optional[str]) -> Tuple[int, int, float]:
        self._use(cache_dir, update)
        if self.tiles(grid) is None:
            return len(self.index.cached(grid, cache_dir)), 0, 0.0
        return super().estimate(grid, cache_dir, update)

    def to_download(self, grid: Grid, cache_dir: str, update: Optional[str]) -> Tuple[list, Optional[str]]:
        self._use(cache_dir, update)
        if self.tiles(grid) is None:
            return [], None  # the index cannot be reached: the cached files are used
        return super().to_download(grid, cache_dir, update)

    def downloaded(self, grid: Grid, cache_dir: str):
        sheets = self.tiles(grid)
        if sheets is not None:
            pruned = self.index.prune(cache_dir, sheets)
            if pruned:
                print(f"{self.description}: {pruned} older surveys replaced by newer ones (deleted)")

    def files(self, grid: Grid, cache_dir: str) -> List[str]:
        self._use(cache_dir, self.index.update)
        if self.tiles(grid) is None:
            return [self.tile_path(cache_dir, s) for s in self.index.cached(grid, cache_dir)]
        return super().files(grid, cache_dir)

    def source_date(self, tile) -> Optional[str]:
        return str(tile.year)

    def used(self, grid: Grid, cache_dir: str, files: Optional[List[str]] = None) -> Dict:
        files = self.files(grid, cache_dir) if files is None else files
        info = super().used(grid, cache_dir, files)
        years = [int(os.path.basename(p).split("_", 1)[0]) for p in files]
        info["survey_years"] = [min(years), max(years)] if years else None
        return info

    # As a member of a stack (sources/layers/stack.py), through the index's versions (ComposedBlocks)

    def tile_box(self, tile) -> Optional[Tuple[str, float, float, float, float]]:
        box = getattr(self.index.versions, "box", None)
        return box(tile) if box is not None else None

    def cached_tiles(self, grid: Grid, cache_dir: str) -> list:
        """The cached tiles over a grid, as files() takes them when the index cannot be reached."""
        return self.index.cached(grid, cache_dir)

    def listed_cached(self, grid: Grid, cache_dir: str) -> Tuple[list, List[Tuple[float, float]]]:
        """The tiles over a grid as the index's cached answers list them, asking nothing (tiles() as a search's
        listing has them, from the answers there are, whatever their age): (tiles, the index tiles, south-west
        corners, whose answer is not cached or cannot be read now, taken as listing nothing). A stack's delete
        (stack.cover(cached_only=True), the code review's C1) and tools/stack_seams.py."""
        unread: List[Tuple[float, float]] = []
        return self.index.versions.query(_CachedAnswers(self.index, unread), grid, cache_dir, None), unread

    def missing_tiles(self, grid: Grid, cache_dir: str) -> list:
        """The tiles over a grid the cache's index records "missing" (ComposedBlocks.missing_where), [] for a layer
        whose versions cannot tell: a stack's cover when this index cannot be reached."""
        missing = getattr(self.index.versions, "missing_where", None)
        return missing(cache_dir, grid) if missing is not None else []

    def tiles_where(self, grid: Grid, cover, cache_dir: str, update: Optional[str]) -> Tuple[list, list, List[str]]:
        """A lower member's blocks over a grid where the cover wants them, listed per wanted square
        (ComposedBlocks.query_where): (blocks, cached blocks of squares not read, why)."""
        self._use(cache_dir, update)
        return self.index.versions.query_where(self.index, grid, cache_dir, update, cover)

    def cached_where(self, grid: Grid, cover, cache_dir: str) -> list:
        """A lower member's cached blocks over a grid where the cover wants them (no answer read)."""
        return self.index.versions.cached_where(cache_dir, grid, cover)

    def estimate_where(self, grid: Grid, cover, cache_dir: str) -> Tuple[int, int, bool]:
        return self.index.versions.estimate_where(self.index, grid, cache_dir, cover)

    def prune_tiles(self, cache_dir: str, tiles: list):
        """downloaded() for the given tiles only (a lower member: never its tiles over a whole grid)."""
        pruned = self.index.prune(cache_dir, tiles)
        if pruned:
            print(f"{self.description}: {pruned} older surveys replaced by newer ones (deleted)")
