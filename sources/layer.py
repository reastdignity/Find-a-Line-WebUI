"""Layer, one elevation model of a source cached in tiles, and the download of several layers at once."""

import math
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
import rasterio as rio
import requests

import cache
import servicecounts
import settings
from grid import Grid
from progress import progress

from .net import UnreachableHosts, _part, host_slot, tile_lock
from .credit import Credit

DOWNLOAD_THREADS = 8  # tiles of one download (all its layers) at a time; each connection is slow
# How Layer.missing asks whether its tiles' files are there (cache.due_many's `exists`): None, os.path.exists of
# each, for every search; tools/area_download.py sets sources.indexes.versions.existing (one listing of a folder
# for the tiles of a whole area: a question a file took 463 s for Utah's 207 897 tiles on a share, the folders
# 38 s). Set through the module, as DOWNLOAD_THREADS
EXISTING: Optional[Callable[[List[str]], List[bool]]] = None
SERIAL_SQUARE = 4  # blocks a side of the squares of a serial layer, one task of the pool each
VALID_MIN = -500  # metres; anything lower is treated as "no data"


MAX_Z_ERROR = 0.005  # metres: the error bound of the tiles we write (LERC); None writes them lossless (deflate)
REPLACE_SECONDS = 30  # how long reencode retries replacing a tile that another process has open (Windows)


def _write_part(path: str, band: np.ndarray, crs, transform, tags: Optional[Dict[str, str]] = None,
                max_z_error: Optional[float] = MAX_Z_ERROR) -> str:
    """Write a float32 tile to a temporary file next to path (its .part) and return that file's name.
    The profile: GTiff, NaN for no data, tiles of 256 x 256 px, LERC_ZSTD within max_z_error metres (about 40 %
    smaller than deflate, measured on the cache); with max_z_error None deflate with predictor 3, lossless."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = _part(path)
    options = (dict(compress="deflate", predictor=3, tiled=True) if max_z_error is None else
               dict(compress="lerc_zstd", max_z_error=max_z_error, tiled=True, blockxsize=256, blockysize=256))
    with rio.open(tmp, "w", driver="GTiff", height=band.shape[0], width=band.shape[1], count=1,
                  dtype="float32", crs=crs, transform=transform, nodata=np.nan, **options) as dst:
        dst.write(band.astype(np.float32), 1)
        if tags:
            dst.update_tags(**tags)
    return tmp


def _write_tile(path: str, band: np.ndarray, crs: str, transform, tags: Optional[Dict[str, str]] = None,
                max_z_error: Optional[float] = MAX_Z_ERROR):
    """Save a float32 tile as a compressed GeoTIFF (atomically; see _write_part for the profile)."""
    os.replace(_write_part(path, band, crs, transform, tags, max_z_error), path)


def old_encoding(path: str) -> bool:
    """Whether a cached file is a GeoTIFF of one float band that is not LERC-compressed: the encoding our
    tiles had before _write_tile wrote LERC, and that of the providers' files kept as they came. Only the
    header is read; False for a file that is anything else, unreadable, an integer raster or a LERC one (the Slovak
    mirror's tiles). Whether the file is ours to rewrite is the layer's to say (Layer.rewrites)."""
    try:
        with rio.open(path) as src:
            if src.driver != "GTiff" or src.count != 1 or not np.issubdtype(np.dtype(src.dtypes[0]), np.floating):
                return False
            return not (src.tags(ns="IMAGE_STRUCTURE").get("COMPRESSION") or "").upper().startswith("LERC")
    except Exception:  # not a raster, or one rasterio cannot read: left as it is
        return False


def copied_tags(src) -> Dict[str, str]:
    """The tags of a raster to keep when it is written again (not AREA_OR_POINT: GDAL moves a PixelIsPoint
    file's transform by half a pixel when it reads it, so the transform it gives is for pixel areas already)."""
    return {k: v for k, v in src.tags().items() if k != "AREA_OR_POINT"}


def float_band(src) -> np.ndarray:
    """Band 1 of a raster as the mosaic reads it (sources.mosaic._read_band, then _clean): float32, NaN where it is
    masked (its nodata) or below VALID_MIN."""
    band = src.read(1, masked=True)
    values = band.data.astype(np.float32, copy=False)
    mask = np.ma.getmask(band)
    if mask is not np.ma.nomask:
        np.copyto(values, np.nan, where=mask)
    return _clean(values, copy=False)


_NEW: Dict[str, Tuple[int, int]] = {}  # per process: cached files seen not to be in the old encoding, (mtime, size)


def _signature(path: str) -> Optional[Tuple[int, int]]:
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def reencode(cache_dir: str, path: str) -> bool:
    """Write a cached tile of ours again in the current encoding (_write_tile's profile) if it is in the old one
    (old_encoding): under the tile's lock, so another process converting or downloading it waits and then finds
    it done; checked again under the lock. The values: the mosaic's own reading of the file (float_band), the CRS
    exactly as stored (a compound one too), the transform and the tags. The new file replaces the old one
    atomically; where another process has the old one open (Windows refuses) it is tried for REPLACE_SECONDS
    and then given up quietly: the old tile stays, as it was, and the next call converts it. The index row keeps
    its times and gets the file's new sha256 (cache.reencoded). True: converted now."""
    with tile_lock(cache_dir, path):
        if not old_encoding(path):  # converted by another process meanwhile, or gone
            _NEW[path] = _signature(path)
            return False
        try:
            with rio.open(path) as src:
                band, crs, transform, tags = float_band(src), src.crs, src.transform, copied_tags(src)
        except Exception:  # unreadable now: left as it is
            return False
        tmp = _write_part(path, band, crs, transform, tags)
        deadline = time.monotonic() + REPLACE_SECONDS
        while True:
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if time.monotonic() > deadline:
                    os.remove(tmp)
                    return False
                time.sleep(0.2)
        cache.reencoded(cache_dir, path)
        _NEW[path] = _signature(path)
        return True


def reencode_paths(cache_dir: str, paths: Sequence[str], threads: int = 0, quiet: bool = False) -> Tuple[int, int]:
    """Reencode the cached tiles among paths that are in the old encoding, in a pool (results do not depend on
    the number of threads: a tile is converted on its own), a Download bar "re-encoding cached tiles" only when
    there are some. A file seen not to need it is not looked at again by this process while it stays as it was
    (_NEW). Returns (converted, left): left are tiles still in the old encoding, held open by another process."""
    todo = [p for p in paths if _NEW.get(p) is None or _NEW[p] != _signature(p)]
    if not todo:
        return 0, 0
    workers = max(1, threads or DOWNLOAD_THREADS)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        old = []
        for p, is_old in zip(todo, pool.map(old_encoding, todo)):
            if is_old:
                old.append(p)
            else:
                _NEW[p] = _signature(p)
        if not old:
            return 0, 0
        if not quiet:
            progress.download.start("re-encoding cached tiles", len(old), unit="tile")
        converted = 0
        for done in pool.map(lambda p: reencode(cache_dir, p), old):
            converted += done
            if not quiet:
                progress.download.update(1)
        if not quiet:
            progress.download.finish(f"{converted} converted")
        left = sum(pool.map(old_encoding, [p for p in old if _NEW.get(p) != _signature(p)]))
    return converted, left


class Fetched(NamedTuple):
    """What a tile download got: bytes received (0: the service has no data there) and the source."""
    received: int
    url: Optional[str] = None
    etag: Optional[str] = None
    last_modified: Optional[str] = None

    @staticmethod
    def of(response, url: Optional[str] = None) -> "Fetched":
        return Fetched(len(response.content), url or response.url, response.headers.get("ETag"),
                       response.headers.get("Last-Modified"))


def _extent(path: str) -> Tuple[int, float]:
    """Pixels and km² of a cached tile from its header ((0, 0.0) when there is no file or it is not a
    raster), for the counts of the downloaded tiles (servicecounts.tiles)."""
    try:
        with rio.open(path) as src:
            pixels = src.width * src.height
            area = abs(src.transform.a * src.transform.e)
            if src.crs is not None and src.crs.is_geographic:  # degrees: their metres at the tile's latitude
                area *= 111_320.0 ** 2 * math.cos(math.radians((src.bounds.bottom + src.bounds.top) / 2))
            return pixels, pixels * area / 1e6
    except Exception:  # a tile outside the data (no file), or a file rasterio cannot read
        return 0, 0.0


def valid_pixels(band: np.ndarray) -> Tuple[int, int]:
    """(pixels with data, pixels) of a tile's values as the mosaic reads them (NaN and below VALID_MIN: none)."""
    return int(np.count_nonzero(np.isfinite(band) & ~(band < VALID_MIN))), int(band.size)


def count_file(path: str) -> Optional[Tuple[int, int]]:
    """valid_pixels of a cached tile, read (float_band) and left as it is; None for no file or one rasterio cannot
    read."""
    try:
        with rio.open(path) as src:
            return valid_pixels(float_band(src))
    except Exception:  # noqa: BLE001 (not there, not a raster: no count)
        return None


def _clean(band: np.ndarray, zero_is_nodata: bool = False, copy: bool = True) -> np.ndarray:
    """The band as float32 with NaN below VALID_MIN (and at 0 with zero_is_nodata); copy False:
    in place when it is float32 already (an array of the caller's own)."""
    band = band.astype(np.float32, copy=copy)
    band[band < VALID_MIN] = np.nan
    if zero_is_nodata:
        band[band == 0.0] = np.nan
    return band


class Layer:
    """One elevation model of a source, cached in cache/<folder> (see cache.py)."""
    description = ""
    folder = ""
    credit: Optional[Credit] = None  # the source's, unless set for this layer (Source.__post_init__)
    # Whether a run credits its files by the pixels they gave (used_entries gets which files wrote into the mosaic)
    credits_by_pixels = False
    # Correction (east, north) in metres of the layer CRS for data whose service is
    # georeferenced wrongly; applied when tiles are placed on the grid
    shift: Tuple[float, float] = (0.0, 0.0)
    # Heights below this many metres are no data (the sea floor of IGN's overseas RGE ALTI): applied where the tiles
    # are read onto the grid (mosaic.prepare_layer, each file's floor_of), never when one is written, so a tile cached
    # before and one fetched now give the same grid; None: none (every other layer)
    nodata_below: Optional[float] = None
    # Metres added to every height where the tiles are read onto the grid (mosaic.prepare_layer), after the floor,
    # which judges the provider's own heights: a datum's offset (Hong Kong's heights above HKPD, which lies about
    # 1.30 m below mean sea level). The cache keeps the provider's heights; 0: none (every other layer)
    height_offset: float = 0.0
    # Version of what download_tile does with the data; tiles made by another version are fetched again
    processing = 1
    # The secrets the layer's service needs (field names of settings.ServiceKeys, read when used):
    # without them the layer is unavailable (unavailable), as a source without its mirror
    keys: Tuple[str, ...] = ()
    # Whether the cached files are ours to write again in the current encoding: they come from _write_tile (or
    # Download's float files); reencode / cache migrate convert those still in the old one
    rewrites = False
    # Whether a tile's count of valid pixels is stored when it is recorded (cache.store_counts): set by a Stack on its
    # members above the last (sources/layers/stack.py: the cover of the members below), never otherwise, so the index of
    # every other source keeps today's schema
    counted = False

    @property
    def ttl_days(self) -> Optional[int]:
        """Days between update checks; None for a release that never changes (see cache.py)."""
        return cache.TTL_DAYS["live"] if "/live" in self.folder else None

    def floor_of(self, path: str) -> Optional[float]:
        """The floor of one cached file of the layer (heights below it are no data on the grid: prepare_layer gives
        build_mosaic one per file): nodata_below, unless the layer's floor depends on the file (Tokyo's: the Izu
        islands' sheets only, japan.TokyoSheets)."""
        return self.nodata_below

    def tiles(self, grid: Grid) -> list:
        raise NotImplementedError

    def tile_path(self, cache_dir: str, tile) -> str:
        raise NotImplementedError

    def bytes_per_tile(self) -> float:
        return 0

    def missing(self, grid: Grid, cache_dir: str, update: Optional[str]) -> list:
        """Tiles to download: not cached yet, or due for a check with update ("stale" or "all")."""
        tiles = self.tiles(grid)
        due = cache.due_many(cache_dir, [self.tile_path(cache_dir, t) for t in tiles], self.processing, update,
                             self.ttl_days, EXISTING)  # one connection to the index for all of them
        return [t for t, d in zip(tiles, due) if d]

    def estimate(self, grid: Grid, cache_dir: str, update: Optional[str]) -> Tuple[int, int, float]:
        """(tiles, tiles to download, MB to download)."""
        missing = self.missing(grid, cache_dir, update)
        return len(self.tiles(grid)), len(missing), len(missing) * self.bytes_per_tile() / 1e6

    def download_tile(self, tile, path: str) -> Fetched:
        """Download one tile to path (received 0 and no file if the service has no data there)."""
        raise NotImplementedError

    def download(self, grid: Grid, cache_dir: str, update: Optional[str], label: str):
        download_layers([(self, label)], grid, cache_dir, update)

    def to_download(self, grid: Grid, cache_dir: str, update: Optional[str]) -> Tuple[list, Optional[str]]:
        """The tiles download_layers fetches, and the line saying how many there are (None: none)."""
        todo = self.missing(grid, cache_dir, update)
        total = len(self.tiles(grid))
        return todo, f"{self.description}: {total} tiles ({total - len(todo)} cached, {len(todo)} to download)"

    def downloaded(self, grid: Grid, cache_dir: str):
        """What a layer does once its tiles are downloaded (IndexedTiles: deletes older surveys)."""

    def tile_url(self, tile) -> Optional[str]:
        """Where a tile comes from, for the limit per host (host_slot); None: a local copy."""
        return None

    def unavailable(self) -> Optional[str]:
        """Why this layer cannot be used here (e.g. no copy of our own tiles is set up, a key of
        its service not set), or None."""
        missing = settings.missing_keys(self.keys)
        return f"{self.description} needs a key of its service, {missing}" if missing else None

    def reach(self) -> Optional[str]:
        """Why the layer's server does not answer now, or None (answers, or nothing to ask). A request, unlike
        unavailable: asked only by the first planning of a search, an estimate, a country run's main process and
        the probe (choose.source_unreachable; docs/mirror-hosting/spec.md C.3)."""
        return None

    def tile_of(self, path: str):
        """The tile of a cached file (path relative to the cache, with /), or None if it
        is not one of this layer's tiles. Used by update.py for data that can change."""
        return None

    def has_data_near(self, lat: float, lon: float, cache_dir: str) -> Optional[bool]:
        """Whether the layer has data near a point, when its index can tell (None: unknown)."""
        return None

    def tile_box(self, tile) -> Optional[Tuple[str, float, float, float, float]]:
        """A tile's box, (crs, left, bottom, right, top) in its CRS, when the layer knows it without its file (a
        stack's cover of the members below, sources/layers/stack.py); None: not known (its cached file's header
        tells it)."""
        return None

    def prune_tiles(self, cache_dir: str, tiles: list):
        """What downloaded() does, for these tiles only (a stack's lower member, phase 2 of download_layers)."""

    def _download_and_record(self, tile, cache_dir: str, update: Optional[str] = None,
                             if_due: bool = False, role: str = "other") -> int:
        """Download a tile under its lock (tile_lock) and a slot of its host (host_slot); with
        if_due only if it is still due then (another search may have just downloaded it). Counted
        (servicecounts.tiles, as `role`) where the counting is on: the web worker's, for the monitoring, or a
        command-line search's into its counts file."""
        path = self.tile_path(cache_dir, tile)
        asked = time.monotonic()
        with tile_lock(cache_dir, path):
            if if_due and not cache.due(cache_dir, path, self.processing, update, self.ttl_days):
                servicecounts.tiles(self.folder, role, cached=1, waited=time.monotonic() - asked)
                return 0
            with host_slot(cache_dir, self.tile_url(tile)):
                started = time.monotonic()
                fetched = self.download_tile(tile, path)
                seconds = time.monotonic() - started
            # A tile outside the data (e.g. sea) is remembered as missing
            cache.record(cache_dir, path, "ok" if os.path.exists(path) else "missing", fetched.url,
                         fetched.etag, fetched.last_modified, self.source_date(tile), self.processing)
            if self.counted and os.path.exists(path):  # a stack's upper member: its count, the file read back
                counted = count_file(path)
                if counted is not None:
                    cache.store_counts(cache_dir, {path: counted})
        if servicecounts.enabled():
            pixels, km2 = _extent(path)
            servicecounts.tiles(self.folder, role, 1, 0, pixels, km2, fetched.received, seconds,
                                started - asked)
        return fetched.received

    def source_date(self, tile) -> Optional[str]:
        """Date (or year) of the survey in the tile, when the service says it."""
        return None

    def files(self, grid: Grid, cache_dir: str) -> List[str]:
        return [p for p in (self.tile_path(cache_dir, t) for t in self.tiles(grid)) if os.path.exists(p)]

    def used(self, grid: Grid, cache_dir: str, files: Optional[List[str]] = None) -> Dict:
        """What a run records about the data it used (see runs.py). files: those it read, when not every file of the
        layer over the grid (a stack's lower member: its files that wrote a pixel, sources/layers/stack.py)."""
        files, checksums = (self.files(grid, cache_dir) if files is None else files), {}
        info = {"layer": self.description, "folder": self.folder, "files": len(files),
                "fetched": cache.touch(cache_dir, files, checksums),
                "paths": sorted(cache.relative(cache_dir, p) for p in files)}
        if self.credit:
            info["credit"] = self.credit.as_dict()
        info["identity"] = cache.identity_of(info["paths"], checksums)  # every builder of paths fills it
        return info

    def used_entries(self, grid: Grid, cache_dir: str, wrote: Optional[Dict[str, bool]] = None) -> List[Dict]:
        """The entries a run records of the data it used from this layer (sources.used_data): used() alone, or
        one per owner of the files where they are credited apart (Tuscany's sheets: Regione Toscana's CC BY,
        the Ministry's CC BY-SA), each with its own credit. wrote: whether each file wrote a pixel into the
        mosaic (prepare_layer, for a layer with credits_by_pixels)."""
        return [self.used(grid, cache_dir)]


def each_layer(layers: Sequence[Layer], call: Callable[[Layer], Any]) -> list:
    """call(layer) of every layer, each in a thread of its own (what asks a layer's index, which
    may take seconds), each layer once: the answers in the order of `layers`."""
    distinct = list({id(layer): layer for layer in layers}.values())
    with ThreadPoolExecutor(max_workers=max(1, len(distinct))) as pool:
        answers = dict(zip(map(id, distinct), pool.map(call, distinct)))
    return [answers[id(layer)] for layer in layers]


def estimate_layers(layers: Sequence[Layer], grid: Grid, cache_dir: str,
                    update: Optional[str] = None) -> List[Tuple[int, int, float]]:
    """Layer.estimate of every layer over the grid, their indexes asked at the same time (as
    download_layers does): (tiles, tiles to download, MB) in the order of `layers`."""
    return each_layer(layers, lambda layer: layer.estimate(grid, cache_dir, update))


METRES_PER_DEGREE = 111_320.0   # of latitude, and of longitude at the equator


def crs_length(crs, metres: float) -> float:
    """A length in metres on the axes of a CRS: itself for a projected one, degrees for a geographic one (those of
    latitude; a square of that many degrees is narrower in longitude away from the equator, never wider). The
    groups of download_layers are given in metres and laid on the layers' own grids: 3DEP's 1/3 arc-second DEM is
    on EPSG:4269, where 100 000 "metres" taken as degrees put every block of a state into one group (Utah's
    2 385 blocks: one task, 12.7 GB held, nothing written for 25 min; 2026-11-18). A projected CRS is taken to
    be in metres, as every grouped layer of the catalogue is: one in feet would get groups 3.28 times smaller."""
    return metres / METRES_PER_DEGREE if rio.crs.CRS.from_user_input(crs).is_geographic else metres


def squares(layer: Layer, tiles: Sequence, size_m: float) -> List[list]:
    """The tiles of a layer whose index makes block requests (sources/readers/windows.py) in squares of size_m
    on their CRS from 0 (in the CRS's own unit: _tasks converts a group's metres with crs_length), by the centres
    of their requests: each square's tiles in their order, the squares in the order of their first tile."""
    found: Dict[tuple, list] = {}
    for tile in tiles:
        r = layer.index.request(tile)
        x = r.transform.c + r.transform.a * r.shape[1] / 2
        y = r.transform.f + r.transform.e * r.shape[0] / 2
        found.setdefault((str(r.crs), math.floor(x / size_m), math.floor(y / size_m)), []).append(tile)
    return list(found.values())


def download_layers(layers: Sequence[Tuple], grid: Grid, cache_dir: str,
                    update: Optional[str] = None, group_m: Optional[float] = None,
                    on_error: Optional[Callable[[Layer, Sequence, Exception], None]] = None,
                    reencode_cached: bool = True, listed: Optional[Dict[int, Tuple[list, Optional[str]]]] = None,
                    on_lower: Optional[Callable[[Layer, Sequence[str]], None]] = None,
                    on_listed: Optional[Callable[[Layer, list, int], None]] = None,
                    on_lower_failed: Optional[Callable[[Layer, Sequence, Exception], None]] = None):
    """Download what the layers (layer, label) miss over the grid in one pool of DOWNLOAD_THREADS,
    so a slow tile of one layer does not hold the others: one progress bar for all their tiles,
    a line per layer of how many it has. Each tile under its lock and a slot of its host
    (Layer._download_and_record), skipped when another search downloaded it meanwhile. An entry
    (layer, label, grid) takes that layer over a grid of its own instead (the country prefetch: the
    neighbours' tiles over the windows of the border tiles, in the same pool as the source's own); a
    layer named twice keeps its first grid.

    The tiles of a layer reading range by range (`serial`) go to the pool in squares of SERIAL_SQUARE x
    SERIAL_SQUARE, one task each, its tiles one after another: a tile shared by neighbours is then found in
    GDAL's cache of ranges. With group_m (the country prefetch), the tiles of the layers read by windows of big
    files (a layer whose `groups` is true) are downloaded in squares of group_m, each a task that reads every
    file once over its tiles (ComposedLayer._download_group): the same cached files with a fraction of the
    bytes and requests.

    The first task to fail stops the others; a host that could not be connected to (net.Unreachable) fails the
    tasks of its tiles at once, without a request (net.UnreachableHosts), so they end with the same error. With on_error
    it gets (the layer, the task's tiles, the error) instead and the others go on (tools/area_download.py: weeks
    of tiles); what it raises stops them, after the layers'
    `downloaded` (the older surveys of the tiles that did come are pruned: a pass stopped at its 50th failure in a
    row has downloaded thousands) and is then raised from here.

    Last, the tiles of the layers over the grid that are cached in the old encoding (Layer.rewrites,
    old_encoding) are written again in the current one (reencode_paths), so nothing that reads the cache after
    this call sees a tile of ours in the old encoding. Every search, the web worker's download phase, the quick
    lane and the country prefetch come through here; reencode_cached False (tools/area_download.py, which reads no tile)
    leaves it to whatever reads them.

    listed: what Layer.to_download gave for layers the caller asked just before, by id(layer): those are not asked
    again (tools/area_download.py asks for its counts first; the second question cost a whole area's file checks
    once more before the first tile). A tile downloaded by another process meanwhile is still skipped: each is
    checked again under its lock.

    A stack (sources/layers/stack.py) never enters the pool as itself: its first member is downloaded as any layer
    (phase 1: listed= of the stack or of that member holds this phase only), then, after the `downloaded` hooks and
    unless phase 1 was stopped, each lower member lists its blocks per square the members above leave wanted
    (Stack.lower_part, the cover from the cache) and downloads them one by one in a second pool (phase 2), its
    older versions of those blocks pruned. A lower member that cannot be read (an answer or a survey unavailable, a
    block whose read failed) never fails the call: on_lower(member, reasons) gets it (default: one printed line), and
    what is cached of it is used. on_listed(member, tiles, to download): a lower member's listing, before its pool
    (tools/area_download.py: the pass's rows, totals and count of tiles grow by it). A lower member's block that fails
    never reaches on_error (an area download's failures in a row would stop the pass: the code review's C2) but
    on_lower_failed(member, tiles, error), which only records it (the area download's .failed.json); every wanted
    block is tried."""
    # The layers' indexes asked at the same time too (a WFS query of geoportal.gov.pl takes
    # seconds), each layer once; the lines in the order of the layers
    from .layers.stack import Stack  # here: stack.py builds on this module
    entries = [(entry[0], entry[1], entry[2] if len(entry) > 2 else grid) for entry in layers]
    known = dict(listed or {})
    stacks: List[Tuple[Layer, str, Grid]] = []  # each stack once, with its first label and grid
    expanded = []
    for layer, label, own in entries:
        if isinstance(layer, Stack):  # its first member in phase 1, the others in phase 2
            members = layer.members
            if not any(s is layer for s, _, _ in stacks):
                stacks.append((layer, label, own))
            if id(layer) in known:
                known.setdefault(id(members[0]), known[id(layer)])
            layer = members[0]
        expanded.append((layer, label, own))
    grids = {}
    for layer, _, own in expanded:
        grids.setdefault(id(layer), own)
    layers = [(layer, label) for layer, label, _ in expanded]
    distinct = list({id(layer): layer for layer, _ in layers}.values())
    listed = each_layer(distinct, lambda layer: known[id(layer)] if id(layer) in known
                        else layer.to_download(grids[id(layer)], cache_dir, update))
    roles = {id(layer): servicecounts.role_of(label) for layer, label in reversed(layers)}  # the first label's
    todo = []
    for layer, (tiles, line) in zip(distinct, listed):
        if line:
            print(line)
        todo += [(layer, tile) for tile in tiles]
        if servicecounts.enabled():  # the tiles found in the cache (the index may be unreachable: None)
            servicecounts.tiles(layer.folder, roles[id(layer)],
                                cached=len(layer.tiles(grids[id(layer)]) or []) - len(tiles))
    stopped = _pool(todo, layers, roles, cache_dir, update, group_m, on_error)
    for layer, _ in layers:
        layer.downloaded(grids[id(layer)], cache_dir)
    if stopped is not None:
        raise stopped
    lower = []  # (layer, tile) fetched in phase 2
    for stack, label, own in stacks:
        lower += _lower_phase(stack, label, own, cache_dir, update, on_lower_failed, on_lower or _say_not_read,
                              on_listed)
    if reencode_cached:
        fetched = {layer.tile_path(cache_dir, tile) for layer, tile in todo + lower}  # in the current encoding
        paths = [p for layer in distinct if layer.rewrites for p in layer.files(grids[id(layer)], cache_dir)
                 if p not in fetched]
        paths += [p for stack, _, own in stacks if stack.rewrites for p in stack.files(own, cache_dir)
                  if p not in fetched]
        reencode_paths(cache_dir, list(dict.fromkeys(paths)))


def _pool(todo: Sequence[Tuple[Layer, Any]], layers: Sequence[Tuple[Layer, str]], roles: Dict[int, str],
          cache_dir: str, update: Optional[str], group_m: Optional[float],
          on_error: Optional[Callable[[Layer, Sequence, Exception], None]]) -> Optional[Exception]:
    """The tiles of todo in one pool of DOWNLOAD_THREADS (download_layers' docstring): what on_error raised, or
    None; without on_error the first failure is raised."""
    if not todo:
        return None
    stopped: Optional[Exception] = None
    labels = list(dict.fromkeys(label for layer, label in layers if any(t[0] is layer for t in todo)))
    progress.download.start(f"{', '.join(labels)} tiles", len(todo), unit="tile")
    received = 0
    pool = ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS)
    download = UnreachableHosts()  # a host not connected to fails its other tiles at once
    try:
        futures = {}
        for layer, tiles, kind in _tasks(todo, group_m):
            if kind == "group":
                future = pool.submit(download.run, layer._download_group, tiles, cache_dir, update,
                                     roles[id(layer)])
            else:  # a tile, or a square of a serial layer's: one after another
                future = pool.submit(download.run, _download_each, layer, tiles, cache_dir, update,
                                     roles[id(layer)])
            futures[future] = (layer, tiles)
        for future in as_completed(futures):
            layer, tiles = futures[future]
            try:
                received += future.result()
            except Exception as e:
                if on_error is None:
                    raise
                try:
                    on_error(layer, tiles, e)
                except Exception as stop:  # what on_error raises stops the others, after the prune
                    stopped = stop
                    break
                continue
            progress.download.update(len(tiles), MB=f"{received / 1e6:.0f}")
    finally:
        pool.shutdown(cancel_futures=True)  # after an error: the tiles not started yet are not
    if stopped is None:
        progress.download.finish(f"{received / 1e6:.0f} MB")
    return stopped


# What a lower member's block read may fail with and count as "cannot be read" (the user's answer of 2026-11-28: a
# search goes on): a reader's own errors (RuntimeError: windows.py, net.Unreachable) and a request's; anything else
# (a full disk, a bug) still fails the download
LOWER_FAILURES = (RuntimeError, requests.RequestException)


class LowerNotRead(RuntimeError):
    """A stack's lower member could not be read where a caller may not go on without it (lower_not_read: the country
    layer's tile, the user's "The tile fails")."""


def lower_not_read(layer: Layer, reasons: Sequence[str]):
    """download_layers' on_lower for the country layer's tiles (search.Plan.lower_fails): the tile fails."""
    more = f" (and {len(reasons) - 1} more)" if len(reasons) > 1 else ""
    raise LowerNotRead(f"{layer.description} could not be read ({reasons[0]}{more}): the tile fails; a later "
                       f"`country run --retry-failed` counts it again.")


def _say_not_read(layer: Layer, reasons: Sequence[str]):
    """download_layers' default on_lower: one line naming the member and why."""
    more = f" (and {len(reasons) - 1} more)" if len(reasons) > 1 else ""
    print(f"{layer.description} could not be read ({reasons[0]}{more}): its blocks already downloaded are used; the "
          f"rest of its holes come from the coarser data.", flush=True)


def _lower_phase(stack: Layer, label: str, grid: Grid, cache_dir: str, update: Optional[str],
                 on_failed: Optional[Callable[[Layer, Sequence, Exception], None]],
                 on_lower: Callable[[Layer, Sequence[str]], None],
                 on_listed: Optional[Callable[[Layer, list, int], None]] = None) -> List[Tuple[Layer, Any]]:
    """Phase 2 of download_layers for one stack: each lower member in turn lists the blocks the members above leave
    wanted (Stack.lower_part), downloads the due ones one by one (no group: an OPR group would hold every block's
    array, spec-b2.md A3) and prunes its older versions of them; what could not be read goes to on_lower. A block
    that fails (LOWER_FAILURES) goes to on_failed (download_layers' on_lower_failed: recorded, never counted towards
    a stop) and the others are still tried; anything else (a fault of the code, a full disk) is raised. The (layer,
    tile) fetched."""
    role = servicecounts.role_of(label)
    fetched = []
    for k, member in enumerate(stack.members[1:], 1):
        why = member.unavailable()
        if why:
            on_lower(member, [why])
            continue
        tiles, _, reasons = stack.lower_part(k, grid, cache_dir, update)
        reasons = list(reasons)
        due = cache.due_many(cache_dir, [member.tile_path(cache_dir, t) for t in tiles], member.processing, update,
                             member.ttl_days)
        todo = [(member, tile) for tile, d in zip(tiles, due) if d]
        if tiles:
            print(f"{member.description}: {len(tiles)} tile{'' if len(tiles) == 1 else 's'} "
                  f"({len(tiles) - len(todo)} cached, {len(todo)} to download)")
        if servicecounts.enabled():
            servicecounts.tiles(member.folder, role, cached=len(tiles) - len(todo))
        if on_listed is not None:  # an area download: its counts and totals grow by this member's tiles
            on_listed(member, tiles, len(todo))
        failures: List[Exception] = []

        def failed(layer, tiles_, error):
            from .readers.windows import NoSurveyRule  # here: the readers build on this module
            if not isinstance(error, LOWER_FAILURES) or isinstance(error, NoSurveyRule):  # a fault of the code
                raise error
            failures.append(error)
            if on_failed is not None:
                on_failed(layer, tiles_, error)
        stopped = _pool(todo, [(member, label)], {id(member): role}, cache_dir, update, None, failed)
        if stopped is not None:  # a fault of the code (failed() raised it), never a block that could not be read
            raise stopped
        member.prune_tiles(cache_dir, tiles)
        fetched += todo
        if failures:
            reasons.append(f"{len(failures)} of its blocks could not be read: {cache.clean_error(failures[0])}")
        if reasons:
            on_lower(member, reasons)
    return fetched


def _tasks(todo: Sequence[Tuple[Layer, Any]], group_m: Optional[float]) -> List[Tuple[Layer, list, str]]:
    """The tasks of download_layers' pool: (layer, tiles, kind), "tile" one tile each, "square" a serial layer's
    squares of SERIAL_SQUARE blocks, "group" with group_m the squares of the layers that read in groups (after
    the tiles' tasks, each layer's in the order of todo)."""
    tasks, by_layer = [], {}
    for layer, tile in todo:
        if group_m and getattr(layer, "groups", False):
            kind = "group"
        elif getattr(layer, "serial", False):
            kind = "square"
        else:
            tasks.append((layer, [tile], "tile"))
            continue
        by_layer.setdefault((id(layer), kind), (layer, kind, []))[2].append(tile)
    for layer, kind, tiles in by_layer.values():
        if kind == "group":   # given in metres, laid on the layer's own grid
            size = crs_length(layer.index.request(tiles[0]).crs, group_m)
        else:
            r = layer.index.request(tiles[0])
            size = abs(r.transform.a) * r.shape[1] * SERIAL_SQUARE
        tasks += [(layer, square, kind) for square in squares(layer, tiles, size)]
    return tasks


def _download_each(layer: Layer, tiles: Sequence, cache_dir: str, update: Optional[str], role: str) -> int:
    """Layer._download_and_record of the tiles, one after another."""
    return sum(layer._download_and_record(tile, cache_dir, update, True, role) for tile in tiles)


def _hemi(value: int, positive: str, negative: str, digits: int) -> str:
    return f"{positive if value >= 0 else negative}{abs(value):0{digits}d}"
