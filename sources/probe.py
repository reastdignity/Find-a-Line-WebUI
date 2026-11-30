"""The source probe (`findaline.py sources check [ID ...] [--deep]`): whether every source's services
still answer, a few small requests each.

Per source and layer, at the source's sample point (Source.sample) on a tiny grid:
- index: the layer's own index asked (Layer.estimate into a temporary cache): no answer (the
  layer falls back to its cached files, tiles() is None) or no tile there fails; a WCS gets its
  DescribeCoverage, an ArcGIS ImageServer its description (f=json); fixed tilings (1° tiles, our
  own grid tiles, blocks) have no index;
- read: the first tile's file asked for one byte (Range: bytes=0-0); a WCS a GetCoverage of
  16 x 16 pixels; a WMS-R (WmsrTiles) a GetMap of 16 x 16 pixels of the first tile; an ImageServer an
  exportImage of 16 x 16 pixels (a TIFF, not an error); blocks of big fixed files (FileBlocks) a window of
  16 x 16 pixels of the first block's file (one of heights above the ellipsoid also its geoid grid: in the
  cache, or its address answering a HEAD with its size; never downloaded); blocks found through an index
  (LidarBcBlocks) their index asked, then 16 x 16 pixels at the centre of the first block from its newest file;
  a local mirror is looked for on disk; our own tiles on the project's data server (no local folder first)
  get the start check as their index (reach: the server's list of datasets) and one byte of the first tile their
  index lists with data; a product the list does not name is a row of notes ("not published"), not a failure;
  a WCS 1.0.0 in a geographic CRS (GeoWcsTiles) a GetCoverage of
  16 x 16 of its own pixels at the sample (no index: a fixed tiling); a sheet of a geographic grid
  (GeoSheetTiles) the first 8 bytes of its file, which must be a TIFF's (never a range of one byte); a
  plain XYZ file
  (GeoJsonTiles: its server has no Range) the first KB of its text, which must be "x y z" numbers; a member
  of a remote ZIP archive (ZipMemberTiles, PackageTiles) its local header, by a Range of a few hundred bytes (the
  index's estimate read the archives' ends and directories); a tile of an Esri elevation tile cache (LercTiles) the first
  KB of the tile holding the sample at the level of the source's resolution, which must start with the LERC1
  magic (no Range, no index: a fixed tiling);
- --deep: the first tile downloaded (Layer.download_tile into the temporary folder) and checked
  for data;
- the orthophoto: one base tile at the sample, or the WMS's GetCapabilities.

Nothing is written to the cache: index answers and files go to a temporary folder, deleted at
the end; the requests of the probe itself take a slot of their host in the real data folder
(host_slot; its lock files are not data) and wait for their turn where the host has a rate
(net.rate_turn). Sources are probed one after another, each within
TIMEOUT_S (two minutes: swisstopo's STAC pages alone take about 40 s at its rate of 36 a
minute, longer while another search downloads from it). Skipped: a source that cannot be used here (Slovakia without its mirror), one without
a sample point, and nasadem unless named and an OpenTopography key is set (its calls are
limited to 50 a day).
"""

import contextlib
import io
import sys
import math
import os
import re
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from affine import Affine
import rasterio as rio
import requests
from rasterio.warp import transform as warp

import cache
from grid import make_grid

from . import net
from .net import _gdal_http, _remote, host_slot
from .layer import Layer
from .source import OrthoService, Source
from .layers.wcs import WcsTiles
from .indexes.tilings import GeoBox
from .layers.imageserver import ImageServerTiles
from .layers.wmsr import WmsrTiles
from .readers.imageserver import service_error
from .readers import TIFF_MAGIC
from .layers.degree import DegreeTiles, OpenTopographyTiles
from .layers.indexed import IndexedTiles
from .layers.blocks import DegreeBlocks
from .layers.fileblocks import FileBlocks
from .readers.windows import _forget, _read_ranged, _same_crs, _values_on, _wrong_crs
from .vertical import Geoid
from .layers.gridtiles import GridTiles
from .readers.tilebases import MirrorUrlError, NotPublished, grid_tile_name, mirror_url
from .layers.files import FileLayer
from .layers.zipped import ZippedTiles
from .layers.s3blocks import S3Blocks
from .layers.geojson import GeoJsonTiles
from .layers.zipmembers import ZipMemberTiles
from .readers.zipmember import LOCAL_SIZE, ArchiveChanged, local_header, member_name, ranged
from .layers.lidarbc import LidarBcBlocks
from .layers.wcs import GeoWcsTiles
from .layers.geosheets import GeoSheetTiles
from .layers.sheets import WfsFeatureTiles
from .layers.inegi import InegiSheets
from .layers.metricsheets import MetricSheetTiles
from .layers.cartoteca import CartotecaTiles
from .layers.lerc import LercTiles
from .layers.zipsheets import ZipSheetTiles, signed_location
from .layers.packages import PackageTiles
from .indexes.mercator import level_for
from .readers.lerc import LERC1_MAGIC
from .layers.cellsheets import CellSheetTiles
from .layers.s3sheets import S3SheetSets
from .layers.stack import Stack
from .catalogue import SOURCES
from .choose import source_unavailable

TIMEOUT_S = 120         # per source (the turns of hosts with a rate included: net.HOST_RATES_OF)
REQUEST_TIMEOUT_S = 30  # per request of the probe itself
GRID_HALF_M = 50        # the tiny grid: this many metres around the sample, at least two pixels
ORTHO_ZOOM = 15         # the zoom of the orthophoto's base tile asked for

# How each kind of layer is probed; a new kind needs its entry (tests/test_probe.py)
STRATEGIES: Sequence[Tuple[type, str]] = (
    (GeoJsonTiles, "text"),  # before IndexedTiles, of which it is one
    (ZipMemberTiles, "zip"),  # the same
    (PackageTiles, "zip"),  # the same: a member's local header
    (LidarBcBlocks, "blocks"),  # before IndexedTiles and S3Blocks, of which it is one: never a byte range 0-0
    (WfsFeatureTiles, "zipfile"),  # before IndexedTiles, of which it is one: the first KB, never a byte range 0-0
    (CartotecaTiles, "cartoteca"),  # the same, its URL from a GetFeatureInfo first
    (WcsTiles, "wcs"), (OpenTopographyTiles, "api"), (IndexedTiles, "index"), (DegreeTiles, "tiles"),
    (DegreeBlocks, "tiles"), (FileBlocks, "window"), (GridTiles, "tiles"), (FileLayer, "file"),
    (WmsrTiles, "getmap"), (ImageServerTiles, "imageserver"), (ZippedTiles, "tiles"), (S3Blocks, "index"),
    (GeoWcsTiles, "geowcs"), (GeoSheetTiles, "sheet"), (InegiSheets, "zipfile"), (MetricSheetTiles, "sheet"),
    (LercTiles, "lerc"), (ZipSheetTiles, "zipsheets"))
# Sheets composed from whole ZIPs (Tokyo's table, Shizuoka's bucket listing): the first KB of the first file of the
# first sheet, never a byte range 0-0. The first class a layer is an instance of decides (strategy), S3SheetSets is an
# IndexedTiles, whose "index" strategy would read a byte range 0-0 of its ZIP: so it goes first, before IndexedTiles
STRATEGIES = ((S3SheetSets, "sheetset"),) + STRATEGIES + ((CellSheetTiles, "sheetset"),)
# A stack (layers/stack.py) is probed by its first member at the source's sample: a lower member fills only where the
# first is empty, which the sample point is not (usa's OPR member is probed as usa_opr's terrain, at its own sample)
STRATEGIES = ((Stack, "stack"),) + STRATEGIES
WINDOW_PX = 16          # the window read of a FileBlocks layer
OK, FAILED, NONE, SKIPPED = "ok", "FAIL", "-", "skip"


class _PerThread(io.TextIOBase):
    """sys.stdout during a probe: what a thread captures (_captured) goes to its buffer, the rest
    through. contextlib.redirect_stdout would also take the table's lines while the thread of a
    source that ran out of time still prints."""

    def __init__(self, out):
        self.out, self.buffers = out, {}

    def write(self, text: str) -> int:
        buffer = self.buffers.get(threading.get_ident())
        return (buffer or self.out).write(text)

    def flush(self):
        if not getattr(self.out, "closed", False):  # also called when this is collected, maybe after out was closed
            self.out.flush()


@contextlib.contextmanager
def _captured(buffer: io.StringIO):
    """What this thread prints, into buffer (the reason a layer gives for not using its index)."""
    out = sys.stdout
    if not isinstance(out, _PerThread):
        with contextlib.redirect_stdout(buffer):
            yield
        return
    out.buffers[threading.get_ident()] = buffer
    try:
        yield
    finally:
        out.buffers.pop(threading.get_ident(), None)


def strategy(layer: Layer) -> Optional[str]:
    return next((name for cls, name in STRATEGIES if isinstance(layer, cls)), None)


@dataclass
class Row:
    """One line of the table: a layer (or the orthophoto) of a source."""
    source: str
    what: str              # terrain, surface, orthophoto
    index: str = NONE
    read: str = NONE
    seconds: float = 0.0
    notes: List[str] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return FAILED in (self.index, self.read)


def _http(url: str, params=None, headers: Optional[Dict] = None) -> Tuple[int, str, bytes]:
    """GET (streamed): status, content type and the first KB of the body (from several chunks: MapServer
    sends its XML declaration alone first). Patched by the tests."""
    with requests.get(url, params=params, headers={**cache.http_headers(), **(headers or {})},
                      timeout=REQUEST_TIMEOUT_S, stream=True, verify=net.verify(url)) as response:
        body = b""
        for chunk in response.iter_content(1024):
            body += chunk
            if len(body) >= 1024:
                break
        return response.status_code, response.headers.get("content-type", ""), body[:1024]


def _ask(cache_dir: str, url: str, params=None, headers: Optional[Dict] = None) -> Tuple[int, str, bytes]:
    with host_slot(cache_dir, url):
        net.rate_turn(url)
        return _http(url, params, headers)


def _grid(source: Source):
    lat, lon = source.sample
    crs = source.working_crs(lat, lon)
    (x,), (y,) = warp("EPSG:4326", crs, [lon], [lat])
    res = source.default_resolution
    half = max(GRID_HALF_M, 2 * res)
    return make_grid((x - half, y - half, x + half, y + half), res, crs, source.grid_origin)


def _first_url(layer: Layer, tile) -> Optional[str]:
    url = layer.tile_url(tile)
    if isinstance(layer, GridTiles) and url:
        url = f"{url}/{grid_tile_name(*tile[1:])}"  # tile_url gives the base (a host or the mirror); (res, i, j)
    return url


def _read(cache_dir: str, url: Optional[str]) -> str:
    """One byte of a file, or that a local copy exists; raises with the reason."""
    if not url:
        raise RuntimeError("no address for the first tile")
    if not url.startswith(("http://", "https://")):
        if not os.path.exists(url):
            raise RuntimeError(f"{url} does not exist")
        return "local copy"
    status, kind, _ = _ask(cache_dir, url, headers={"Range": "bytes=0-0"})
    if status not in (200, 206):
        raise RuntimeError(f"HTTP {status} for {cache.clean_url(url)}")
    return ""


def _xyz_head(cache_dir: str, layer: GeoJsonTiles, tile) -> str:
    """The first KB of a tile's plain XYZ file (no Range: the stream is closed after it); raises unless it
    is text/plain whose first line holds three numbers (an outdated link answers an HTML page)."""
    url = layer.index.request(tile).url
    status, kind, body = _ask(cache_dir, url)
    first = body.split(b"\n", 1)[0].split()
    try:
        numbers = len([float(v) for v in first]) == 3
    except ValueError:
        numbers = False
    if status != 200 or not kind.startswith("text/plain") or not numbers:
        text = " ".join(body[:200].decode("utf-8", "replace").split())
        raise RuntimeError(f"HTTP {status} {kind} {text}")
    return ""


def _zip_head(cache_dir: str, layer: IndexedTiles, tile) -> str:
    """The first KB of a tile's whole ZIP file (no Range: the stream is closed after it); raises unless it starts
    with a ZIP's local file header (a missing file answers 404, an error page HTML)."""
    url = layer.index.request(tile).url
    status, kind, body = _ask(cache_dir, url)
    if status != 200 or not body.startswith(b"PK"):
        text = " ".join(body[:200].decode("utf-8", "replace").split())
        raise RuntimeError(f"HTTP {status} {kind} {text}")
    return ""


def _zip_url_head(cache_dir: str, url: Optional[str]) -> str:
    """The first KB of a whole ZIP file at url (no Range); raises unless it starts with a ZIP's local file header."""
    if not url:
        raise RuntimeError("no address for the first tile")
    status, kind, body = _ask(cache_dir, url)
    if status != 200 or not body.startswith(b"PK"):
        text = " ".join(body[:200].decode("utf-8", "replace").split())
        raise RuntimeError(f"HTTP {status} {kind} {text}")
    return ""


def _cartoteca_head(cache_dir: str, layer: CartotecaTiles, tile) -> str:
    """The first tile's URL from a GetFeatureInfo (written to the probe's own folder only), then the first KB of its
    ZIP (no Range); raises unless one names it and the file starts with a ZIP's local file header."""
    request = layer.index.request(tile)
    with host_slot(cache_dir, layer.index_url):
        urls = layer.reader.resolve(request)
    if not (urls or {}).get(layer.kind):
        raise RuntimeError(f"no GetFeatureInfo names {request.name}")
    status, kind, body = _ask(cache_dir, urls[layer.kind])
    if status != 200 or not body.startswith(b"PK"):
        text = " ".join(body[:200].decode("utf-8", "replace").split())
        raise RuntimeError(f"HTTP {status} {kind} {text}")
    return f"{request.name} ({urls.get('owner')})"


def _zip_header(cache_dir: str, layer: ZipMemberTiles, tile) -> str:
    """The local file header of the first tile's member, by one Range of its fixed part, its name and 64 bytes
    (never the member's data); raises unless it is the member's (the archive was replaced, or moved: a 404)."""
    request = layer.index.request(tile)
    last = request.offset + LOCAL_SIZE + len(request.member.encode("utf-8")) + 63
    with host_slot(cache_dir, request.url):
        try:
            body, total, _ = ranged(request.url, request.offset, last, REQUEST_TIMEOUT_S)
        except ArchiveChanged as e:
            raise RuntimeError(str(e)) from None
    _, name_length, _ = local_header(body)
    if member_name(body[LOCAL_SIZE:LOCAL_SIZE + name_length], request.flags) != request.member:
        raise RuntimeError(f"the local header at {request.offset} is not {request.member}'s")
    if total is not None and request.length and total != request.length:
        raise RuntimeError(f"the archive has {total} bytes, its directory was read from {request.length}")
    return f"member {request.member.rsplit('/', 1)[-1]} ({request.size / 1e6:.1f} MB)"


def _window(cache_dir: str, layer: FileBlocks, tile, centre: bool = False) -> str:
    """WINDOW_PX x WINDOW_PX pixels at the top left of a block (or at its centre: the files of an index's
    blocks cover parts of them), from its first file; raises with the reason. A read GDAL could not complete
    although it returned (net.gdal_errors: what it could not fetch comes back as nodata or zeros) fails with
    GDAL's error, never as a share of the window."""
    request = layer.index.request(tile)
    transform = request.transform
    if centre:
        rows, cols = request.shape
        transform = transform * Affine.translation((cols - WINDOW_PX) // 2, (rows - WINDOW_PX) // 2)
    if not request.files:
        raise RuntimeError("no file for the first block")
    name, url, _ = request.files[0]
    force_crs, warp = getattr(layer.reader, "force_crs", False), getattr(layer.reader, "warp", None)
    slack = getattr(layer.reader, "pixel_slack", None)  # the layer's test of the files' own pixels (Windows)
    if getattr(layer.reader, "ranged", False) and url.startswith(("http://", "https://")):
        with host_slot(cache_dir, url):  # our own range requests (Windows(ranged=True)), each taking its turn
            values = _read_ranged(url, request.crs, transform, (WINDOW_PX, WINDOW_PX), name, "window", force_crs,
                                  warp, slack)
        if values is None:
            raise RuntimeError(f"{name} not found")
        share = float(np.isfinite(values).mean())
        if not share:
            raise RuntimeError(f"no data in a window of {name}")
        return f"window {100 * share:.0f}% with data"
    try:
        # One connection's host asks its ranges one after another (net.single_connection), the open retried
        # net.OPEN_RETRIES times, its reads RETRIES (net.open_gdal)
        with host_slot(cache_dir, url), _gdal_http(net.single_connection(url)), net.gdal_errors() as errors:
            net.rate_turn(url)  # the window read counts as one request (net.HOST_RATES_OF)
            with net.open_gdal(_remote(url)) as remote:
                if _wrong_crs(remote, request.crs, force_crs, warp):
                    raise RuntimeError(f"{name} is in {remote.crs.to_string()}, not {request.crs}")
                values = _values_on(remote, request.crs, transform, (WINDOW_PX, WINDOW_PX), warp, slack)
        if errors:
            raise RuntimeError(f"{name} not read completely: " + "; ".join(dict.fromkeys(errors)))
    except (RuntimeError, rio.errors.RasterioError):
        _forget(url)  # not the short answer again from GDAL's cache, should this process read it later
        raise
    share = float(np.isfinite(values).mean())
    if not share:
        raise RuntimeError(f"no data in a window of {name}")
    return f"window {100 * share:.0f}% with data"


def _geoid(cache_dir: str, geoid: Geoid) -> str:
    """The geoid grid of a layer of heights above the ellipsoid: in the data folder's cache, or else at its address
    with its size (a HEAD: nothing downloaded; the first search that needs it downloads it). Made the grid a
    --deep read uses when it is cached; raises with the reason when its address does not answer as expected."""
    path = geoid.located(cache_dir)
    if path:
        geoid.grid = path
        return f"{geoid.name} grid cached"
    with host_slot(cache_dir, geoid.url):
        net.rate_turn(geoid.url)
        response = requests.head(geoid.url, headers=cache.http_headers(), timeout=REQUEST_TIMEOUT_S,
                                 allow_redirects=True, verify=net.verify(geoid.url))
    size = int(response.headers.get("content-length") or 0)
    if response.status_code != 200 or size != geoid.size:
        raise RuntimeError(f"{geoid.name} grid: HTTP {response.status_code}, {size} bytes ({geoid.size} expected)")
    return f"{geoid.name} grid not cached ({geoid.size / 1e6:.0f} MB, downloaded by the first search)"


def _coverage(cache_dir: str, layer: WcsTiles, lat: float, lon: float) -> Tuple[str, str]:
    """DescribeCoverage, then a GetCoverage of 16 x 16 pixels at the point, as the layer's reader
    asks them (its WCS version, its parameters and keys: WcsReader.describe_params, coverage_params)."""
    status, _, body = _ask(cache_dir, layer.url, layer.reader.describe_params())
    if status != 200 or b"Exception" in body:
        raise RuntimeError(f"DescribeCoverage: HTTP {status} {body[:200].decode('utf-8', 'replace').strip()}")
    (x,), (y,) = warp("EPSG:4326", layer.crs, [lon], [lat])
    x, y = x - layer.shift[0], y - layer.shift[1]  # where the service puts the data
    res = layer.fetch_res or layer.native_res
    half = 8 * res
    status, kind, body = _ask(cache_dir, layer.url, layer.reader.coverage_params(x - half, y - half, x + half,
                                                                                y + half, res))
    if status != 200 or "xml" in kind.split(";")[0]:
        raise RuntimeError(f"GetCoverage: HTTP {status} {body[:200].decode('utf-8', 'replace').strip()}")
    return OK, OK


def _geo_coverage(cache_dir: str, layer: GeoWcsTiles, lat: float, lon: float) -> Tuple[str, str]:
    """A GetCoverage of 16 x 16 of the coverage's own pixels at the point, as the layer's reader asks it (the box of
    those pixels in the tile holding the point); no index (a fixed tiling)."""
    tiling = layer.index
    (dx, dy), (west, north) = tiling.pixel, tiling.corner
    (x,), (y,) = warp("EPSG:4326", layer.crs, [lon], [lat])
    col, row = int((x - west) / dx) - 8, int((north - y) / dy) - 8
    box = GeoBox(west + col * dx, north - (row + 16) * dy, west + (col + 16) * dx, north - row * dy, 16, 16)
    status, kind, body = _ask(cache_dir, layer.url, layer.reader.coverage_params(box))
    if status != 200 or body[:4] not in TIFF_MAGIC:
        raise RuntimeError(f"GetCoverage: HTTP {status} {body[:200].decode('utf-8', 'replace').strip()}")
    return NONE, OK


def _lerc_tile(source: Source, layer: LercTiles) -> Tuple[int, int, int]:
    """The tile of an Esri elevation tile cache holding the sample, at the level of the source's default resolution."""
    lat, lon = source.sample
    level = level_for(source.default_resolution, lat, layer.max_level)
    n = 2 ** level
    row = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return level, row, int((lon + 180) / 360 * n)


def _lerc_head(cache_dir: str, source: Source, layer: LercTiles) -> Tuple[str, str]:
    """The first KB of the tile holding the sample (no Range: the stream is closed after it), which must start with
    the LERC1 magic; no index (a fixed tiling)."""
    url = layer.reader.url(_lerc_tile(source, layer))
    status, kind, body = _ask(cache_dir, url)
    if status != 200 or not body.startswith(LERC1_MAGIC):
        raise RuntimeError(f"HTTP {status} {kind} for {cache.clean_url(url)}"
                           + (", not a LERC1 tile" if status == 200 else ""))
    return NONE, OK


def _zip_sheet_header(cache_dir: str, layer: ZipSheetTiles, tile) -> str:
    """The local file header of the first sheet's first member, by one Range of its fixed part, its name and 64
    bytes on the address its archive's link sends to now (never the member's data); raises unless it is the
    member's."""
    member = tile.members[0]
    with host_slot(cache_dir, member.url):
        url = signed_location(member.url)
        last = member.offset + LOCAL_SIZE + len(member.member.encode("utf-8")) + 63
        try:
            body, total, _ = ranged(url, member.offset, last, REQUEST_TIMEOUT_S)
        except ArchiveChanged as e:
            raise RuntimeError(str(e)) from None
    _, name_length, _ = local_header(body)
    if member_name(body[LOCAL_SIZE:LOCAL_SIZE + name_length], member.flags) != member.member:
        raise RuntimeError(f"the local header at {member.offset} is not {member.member}'s")
    if total is not None and member.length and total != member.length:
        raise RuntimeError(f"the archive has {total} bytes, its directory was read from {member.length}")
    return f"sheet {tile.sheet}, member {member.member.rsplit('/', 1)[-1]} ({member.size / 1e6:.1f} MB)"


def _tiff_head(cache_dir: str, url: Optional[str]) -> str:
    """The first 8 bytes of a file (a Range of 8, never of one byte), which must be a TIFF's; raises with the
    reason. A server answering the Range with the whole file is read for its first KB only (_http)."""
    if not url:
        raise RuntimeError("no address for the first tile")
    status, _, body = _ask(cache_dir, url, headers={"Range": "bytes=0-7"})
    if status not in (200, 206) or body[:4] not in TIFF_MAGIC:
        not_tiff = ", not a TIFF" if status in (200, 206) else ""
        raise RuntimeError(f"HTTP {status} for {cache.clean_url(url)}{not_tiff}")
    return ""


def _getmap(cache_dir: str, layer: WmsrTiles, tile) -> str:
    """A GetMap of WINDOW_PX x WINDOW_PX pixels at the top left of the first tile, as the layer's reader
    asks it (WmsrReader.getmap_params); raises with the reason when the answer is no GeoTIFF. A transient
    answer (wmsr.TRANSIENT: IGN forgets a layer for a second or two now and then) is asked again, up to
    net.RETRIES times."""
    request = layer.index.request(tile)
    res = (request.right - request.left) / request.width
    small = request._replace(right=request.left + WINDOW_PX * res, bottom=request.top - WINDOW_PX * res,
                             width=WINDOW_PX, height=WINDOW_PX)
    for attempt in range(net.RETRIES):
        status, kind, body = _ask(cache_dir, layer.url, layer.reader.getmap_params(small))
        text = body.decode("utf-8", "replace")
        if not (status in (502, 503, 504) or "LayerNotDefined" in text) or attempt == net.RETRIES - 1:
            break
        net._sleep(attempt)
    if status != 200 or body[:4] not in TIFF_MAGIC:
        report = re.search(r"<ServiceException(\s[^>]*)?>([^<]*)", text)  # its code and text, not the XML's header
        text = " ".join(g for g in report.groups() if g).strip() if report else text[:200].strip()
        raise RuntimeError(f"GetMap: HTTP {status} {kind} {text}")
    return ""


def _image_service(cache_dir: str, layer: ImageServerTiles, lat: float, lon: float) -> Tuple[str, str]:
    """The service's description (f=json), then an exportImage of 16 x 16 pixels at the point on the
    layer's pixels, as its reader asks it (ImageServerReader.export_params): a TIFF, never an error (ArcGIS
    sends those with HTTP 200 as an image)."""
    status, _, body = _ask(cache_dir, layer.url, {"f": "json"})
    if status != 200 or not body.lstrip().startswith(b"{") or b'"error"' in body:
        raise RuntimeError(f"description: HTTP {status} {body[:200].decode('utf-8', 'replace').strip()}")
    (x,), (y,) = warp("EPSG:4326", layer.crs, [lon], [lat])
    res, (ox, oy) = layer.native_res, layer.origin
    left, bottom = math.floor((x - ox) / res - 8) * res + ox, math.floor((y - oy) / res - 8) * res + oy
    reader = layer.readers[layer.crs]  # a layer with zones: its default CRS
    status, _, body = _ask(cache_dir, reader.export_url,
                           reader.export_params(left, bottom, left + 16 * res, bottom + 16 * res, res))
    if status != 200 or body[:4] not in TIFF_MAGIC:
        raise RuntimeError(f"exportImage: HTTP {status} {service_error(body)[1]}")
    return OK, OK


def _deep(cache_dir: str, layer: Layer, tile, folder: str) -> str:
    path = os.path.join(folder, "deep", "tile.tif")
    with host_slot(cache_dir, layer.tile_url(tile)):
        fetched = layer.download_tile(tile, path)
    if not os.path.exists(path):
        raise RuntimeError(f"the first tile has no data ({fetched.received} bytes)")
    with rio.open(path) as raster:
        values = raster.read(1, masked=True).filled(np.nan).astype(np.float32)
    share = float(np.isfinite(values).mean())
    os.remove(path)
    if not share:
        raise RuntimeError("the first tile has no data")
    return f"tile {fetched.received / 1e6:.1f} MB, {100 * share:.0f}% with data"


def _remote_grid_tiles(cache_dir: str, source: Source, layer: GridTiles, row: Row, deep: bool, folder: str) -> Row:
    """Our own tiles read from the project's data server (no local folder first): the index column is the start
    check (layer.reach: the data server's list of datasets; a product it does not name is a row of notes, not a
    failure); the read is one byte of the first tile the product's index lists with data, the sample's tiles
    first (a tile the index lists as null is not on the server), with --deep that tile downloaded and checked."""
    why = layer.reach()
    if isinstance(why, NotPublished):  # nothing is broken: the data server does not publish it (U50); not a failure
        row.notes.append(why)
        return row
    if why:
        row.index = FAILED
        row.notes.append(why)
        return row
    row.index = OK
    try:
        base = layer.remote_base()
        tiles, _ = layer.readers[layer.native_res].remote_index(base)
        sample = [f"{t[1]}_{t[2]}" for t in layer.tiles(_grid(source)) if t[0] == layer.native_res]
        key = next((k for k in sample + list(tiles) if tiles.get(k)), None)
        if key is None:
            raise RuntimeError("its index lists no tile with data")
        tile = tuple(map(int, key.split("_")))
        if deep:
            row.notes.append(_deep(cache_dir, layer, (layer.native_res, *tile), folder))
        else:
            _read(cache_dir, f"{base}/{grid_tile_name(*tile)}")
        row.read = OK
    except (requests.RequestException, RuntimeError, ValueError, OSError, rio.errors.RasterioError) as e:
        row.read = FAILED
        row.notes.append(cache.clean_error(e))
    return row


def probe_layer(source: Source, layer: Layer, what: str, cache_dir: str, folder: str, deep: bool) -> Row:
    """Index and read of one layer; errors go into the notes."""
    if strategy(layer) == "stack":
        row = probe_layer(source, layer.members[0], what, cache_dir, folder, deep)
        row.notes.append(f"the first of a stack of {len(layer.members)} ({', '.join(m.description for m in layer.members[1:])} "
                         f"below)")
        return row
    row = Row(source.id, what)
    start = time.monotonic()
    kind = strategy(layer)
    lat, lon = source.sample
    try:
        if kind is None:
            raise RuntimeError(f"no probe for a {type(layer).__name__}")
        if kind == "file":
            return row
        if kind in ("wcs", "imageserver", "geowcs"):
            try:
                ask = {"wcs": _coverage, "imageserver": _image_service, "geowcs": _geo_coverage}[kind]
                row.index, row.read = ask(cache_dir, layer, lat, lon)
            except (requests.RequestException, RuntimeError) as e:
                row.index = FAILED
                row.notes.append(cache.clean_error(e))
            if deep and row.read == OK:
                tiles = layer.tiles(_grid(source))
                row.notes.append(_deep(cache_dir, layer, tiles[0], folder))
            return row
        if kind == "lerc":
            try:
                row.index, row.read = _lerc_head(cache_dir, source, layer)
            except (requests.RequestException, RuntimeError) as e:
                row.read = FAILED
                row.notes.append(cache.clean_error(e))
            if deep and row.read == OK:
                row.notes.append(_deep(cache_dir, layer, _lerc_tile(source, layer), folder))
            return row
        if isinstance(layer, GridTiles) and layer.remote_base():
            return _remote_grid_tiles(cache_dir, source, layer, row, deep, folder)
        grid = _grid(source)
        printed = io.StringIO()
        try:
            with _captured(printed):
                layer.estimate(grid, os.path.join(folder, "cache"), None)
            tiles = layer.tiles(grid)
        except (requests.RequestException, RuntimeError, ValueError, OSError) as e:
            tiles = None
            printed.write(cache.clean_error(e))
        if kind in ("index", "text", "zip", "blocks", "zipfile", "cartoteca", "zipsheets") or (
                kind == "sheetset" and isinstance(layer, IndexedTiles)):
            row.index = OK if tiles else FAILED
            if not tiles:
                row.notes.append(printed.getvalue().strip() or "no tile at the sample point")
                return row
        elif not tiles:
            row.read = FAILED
            row.notes.append(printed.getvalue().strip() or "no tile at the sample point")
            return row
        if kind == "api" and not deep:
            row.notes.append("read only with --deep (the key's calls are limited)")
            return row
        try:
            geoid = getattr(layer, "geoid", None)
            if geoid is not None:
                row.notes.append(_geoid(cache_dir, geoid))
            if deep:
                row.notes.append(_deep(cache_dir, layer, tiles[0], folder))
            elif kind in ("window", "blocks"):
                row.notes.append(_window(cache_dir, layer, tiles[0], centre=kind == "blocks"))
            elif kind == "getmap":
                _getmap(cache_dir, layer, tiles[0])
            elif kind == "text":
                _xyz_head(cache_dir, layer, tiles[0])
            elif kind == "zipfile":
                _zip_head(cache_dir, layer, tiles[0])
            elif kind == "sheetset":
                _zip_url_head(cache_dir, layer.tile_url(tiles[0]))
            elif kind == "cartoteca":
                row.notes.append(_cartoteca_head(cache_dir, layer, tiles[0]))
            elif kind == "zip":
                row.notes.append(_zip_header(cache_dir, layer, tiles[0]))
            elif kind == "zipsheets":
                row.notes.append(_zip_sheet_header(cache_dir, layer, tiles[0]))
            elif kind == "sheet":
                _tiff_head(cache_dir, _first_url(layer, tiles[0]))
            else:
                note = _read(cache_dir, _first_url(layer, tiles[0]))
                if note:
                    row.notes.append(note)
            row.read = OK
        except (requests.RequestException, RuntimeError, ValueError, OSError, rio.errors.RasterioError) as e:
            row.read = FAILED
            row.notes.append(cache.clean_error(e))
        return row
    finally:
        row.seconds = time.monotonic() - start


def _ortho_tile(ortho: OrthoService, lat: float, lon: float) -> str:
    z = min(ORTHO_ZOOM, ortho.base_max_zoom)
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return ortho.base_url.format(z=z, x=x, y=y)


def probe_ortho(source: Source, cache_dir: str) -> Row:
    row = Row(source.id, "orthophoto")
    start = time.monotonic()
    ortho = source.ortho
    try:
        if ortho.base_url:
            url = _ortho_tile(ortho, *source.sample)
            status, kind, _ = _ask(cache_dir, url)
            if status != 200 or "image" not in kind:
                raise RuntimeError(f"base tile: HTTP {status} {kind}")
        else:
            status, _, body = _ask(cache_dir, ortho.url, {"SERVICE": "WMS", "REQUEST": "GetCapabilities"})
            if status != 200 or b"Capabilit" not in body:
                raise RuntimeError(f"GetCapabilities: HTTP {status}")
        row.read = OK
    except (requests.RequestException, RuntimeError) as e:
        row.read = FAILED
        row.notes.append(cache.clean_error(e))
    row.seconds = time.monotonic() - start
    return row


def skip_reason(source: Source, named: bool, key: Optional[str]) -> Optional[str]:
    """Why a source is not probed, or None."""
    if source.sample is None:
        return "no sample point with data"
    if isinstance(source.nmt, OpenTopographyTiles) and not (named and key):
        return "only when named, with an OpenTopography key (50 calls a day)"
    return source_unavailable(source)


def probe_source(source: Source, cache_dir: str, folder: str, deep: bool,
                 done: Dict[int, Row]) -> List[Row]:
    """The rows of a source; a layer or orthophoto probed already (shared by sources) is not asked again."""
    rows = []
    for what, part in (("terrain", source.nmt), ("surface", source.nmpt), ("orthophoto", source.ortho)):
        if part is None:
            continue
        if id(part) in done:
            first = done[id(part)]
            rows.append(Row(source.id, what, first.index, first.read, 0.0, [f"as {first.source}"]))
            continue
        row = probe_ortho(source, cache_dir) if what == "orthophoto" else \
            probe_layer(source, part, what, cache_dir, folder, deep)
        done[id(part)] = row
        rows.append(row)
    return rows


def _within(fn: Callable[[], List[Row]], seconds: float) -> Optional[List[Row]]:
    """fn's result, or None when it takes longer (left running in a daemon thread)."""
    result: List = []
    thread = threading.Thread(target=lambda: result.append(fn()), daemon=True)
    thread.start()
    thread.join(seconds)
    return result[0] if result else None


def run(cache_dir: str, ids: Sequence[str] = (), deep: bool = False, key: Optional[str] = None,
        sources: Optional[Dict[str, Source]] = None, timeout: float = TIMEOUT_S) -> int:
    """Probe the sources (all, or those of ids), print the table; the exit code (1: something failed)."""
    sources = SOURCES if sources is None else sources
    unknown = [i for i in ids if i not in sources]
    if unknown:
        raise ValueError(f"unknown source: {', '.join(unknown)} (one of {', '.join(sources)})")
    OpenTopographyTiles.api_key = key or OpenTopographyTiles.api_key
    try:
        mirror_url()  # a FINDALINE_MIRROR_URL that is neither an address nor off: its text alone, exit code 1
    except MirrorUrlError as e:
        print(e, file=sys.stderr)
        return 1
    folder = tempfile.mkdtemp(prefix="findaline-probe-")
    done: Dict[int, Row] = {}
    checked = failed = skipped = 0
    out = sys.stdout
    sys.stdout = _PerThread(out)
    print(f"{'Source':<15} {'Layer':<11} {'Index':<5} {'Read':<5} {'Time':>6}  Note")
    try:
        for sid in ids or list(sources):
            source = sources[sid]
            why = skip_reason(source, sid in ids, key)
            if why:
                skipped += 1
                print(f"{sid:<15} {'':<11} {SKIPPED:<5} {SKIPPED:<5} {'':>6}  {cache.clean_error(why)}")
                continue
            checked += 1
            rows = _within(lambda source=source: probe_source(source, cache_dir, folder, deep, done), timeout)
            if rows is None:
                rows = [Row(sid, "", FAILED, FAILED, timeout, [f"no answer within {timeout:g} s"])]
            failed += any(r.failed for r in rows)
            for r in rows:
                print(f"{r.source:<15} {r.what:<11} {r.index:<5} {r.read:<5} {r.seconds:>5.1f}s  "
                      + "; ".join(cache.clean_error(n) for n in r.notes))
    finally:
        sys.stdout = out
        shutil.rmtree(folder, ignore_errors=True)
    print(f"\n{checked} checked, {failed} failed, {skipped} skipped")
    return 1 if failed else 0
