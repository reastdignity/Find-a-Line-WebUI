"""The Forestry Agency's lidar DEM files (林野庁加工; the sources of sources/catalogue/japan_forest.py): a static table of
every file of the chosen records, with each file's data mask, next to the catalogue
(sources/catalogue/japan_forest_files.npz), read by the sources' layers: a block is read only from a file whose mask
holds data under it, and --source auto takes the 30 m source far from any (has_data_near).

Per record (RECORDS: our name -> its CKAN name on www.geospatial.jp), one package_show lists its resources; every
`dem_<zone><row><column><quarter>_<edition>.tif` among them is asked at its plain address in the bucket gsic-opendata
(ckan/resources/<id>/<file>, or the record's own national-gov/... address) for its first HEAD_BYTES (one range; up
to MAX_HEAD_BYTES when its tile arrays lie beyond): the answer gives the file's size, ETag and Last-Modified, the
bytes its tags (read by GDAL from memory: rasterio's MemoryFile). Each file must name the EPSG code of its code's zone
(6668 + zone: the tags decide, never the record's notes), pixels of 0.5 m (1e-6 relative) and lie on its quarter
(sources.catalogue.japan_forest.rf_box, one pixel more and 1 m of slack on every side), or the tool stops.

The data mask, one cell per tile (256 m at 0.5 m): a tile is empty when its byte count is the empty size of its
class (the tiles of one shape of valid pixels: full, the last row, the last column, the corner), or when it has no
bytes (offset or count 0, a sparse tile). A class's empty size is its smallest byte count, decoded (Deflate,
predictor 1 or 2, float32: one range of that tile) and found to hold the file's nodata only; when that smallest tile
holds data, every tile of the class counts as data (a request rather than a lost tile). Kitaise's 06NE4: 1 626 bytes
for a full tile, 1 390 for the last row's (305 rows); a tile with 45 valid pixels is 1 877 bytes (checked by reading
its window, 2026-11-27). A file of strips (one row or a few per strip) gets no mask: the layers leave it out.

Requests: one at a time, at least PAUSE_S apart, under a slot of each host in the data folder; per file one header
range and up to four tile ranges (a few KB). It prints what changed against the table it replaces (files added,
removed, replaced: another size or ETag, a changed mask), so a file the Agency re-published in place shows here; the
cached blocks of such a file are not read again (their folder names the edition only): see the source's comment.

The table written holds the records read (--record, every one it should hold; default SHIPPED).

    uv run tools/forest_files.py [--record kitaise ...] [--out sources/catalogue/japan_forest_files.npz]
                                 [--no-save] [--data-dir <folder>]
"""

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.parse
import warnings
import zlib
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

CKAN = "https://www.geospatial.jp/ckan/api/3/action/package_show"
BUCKET = "https://gsic-opendata.s3.ap-northeast-1.amazonaws.com"
# Our record names and their CKAN names (the organisation rinya). Not Aichi's (owarinishimikawa_078,
# higashimikawa_079) nor Oita's (oita_aerial_laser): held by the user until their files can be downloaded again
RECORDS: Dict[str, str] = {
    "kitaise": "kitaise_081", "syounai": "028_syounai", "h30": "h30_7_gouu", "r6": "r6_noto-peninsula-earthquake",
    "inatani": "inatani_067", "tokushima": "tokushima_aerial_laser", "yoshinokawa": "yoshinokawa_116"}
SHIPPED = ("kitaise",)  # the records of the shipped table
HEAD_BYTES = 65536
MAX_HEAD_BYTES = 2 ** 20
MAX_JSON_BYTES = 5_000_000
MAX_TILE_BYTES = 2 ** 20  # a tile decoded to find a class's empty size (the smallest of its class: a few KB)
PAUSE_S = 1.0
_NAME = re.compile(r"dem_(\d\d[A-Z][A-Z][1-4])_(\d{4})\.tiff?", re.I)

# What a fetch gives: (bytes, total size of the file, ETag, Last-Modified)
Got = Tuple[bytes, int, str, str]
RangeGet = Callable[[str, int, int], Got]


def dem_resources(package: dict) -> List[Tuple[str, str, int]]:
    """(code, key in the bucket, edition) of every DEM GeoTIFF of a record's package_show answer ("result"), sorted by
    code; a DEM file whose address is in neither the bucket nor CKAN's download of a resource is an error."""
    found = []
    for r in package["resources"]:
        url = (r.get("url") or "").split("?")[0]
        base = urllib.parse.unquote(url.rsplit("/", 1)[-1])
        match = _NAME.fullmatch(base)
        if not match:
            continue
        if url.startswith(BUCKET + "/") or url.startswith("https://gsic-opendata.s3.amazonaws.com/"):
            key = url.split(".amazonaws.com/", 1)[1]
        elif "/ckan/dataset/" in url and "/download/" in url:
            key = f"ckan/resources/{r['id']}/{base}"
        else:
            raise ValueError(f"{base}: an address in neither the bucket nor CKAN's download: {url}")
        found.append((match.group(1).upper(), urllib.parse.unquote(key), int(match.group(2))))
    return sorted(found)


def skipped_dems(package: dict) -> List[str]:
    """The names of a record's resources that look like DEM files (dem_..._<year>) but whose address dem_resources
    does not take: Yoshinokawa's 14 files behind CKAN's own download (www.geospatial.jpdem_04fe4_2025.tif, answering
    500 and absent from the bucket's listing on 2026-11-27)."""
    taken = {code for code, _, _ in dem_resources(package)}
    return sorted(r["name"] for r in package["resources"]
                  if re.fullmatch(r"dem_\w+_\d{4}(\.tiff?)?", r.get("name") or "", re.I)
                  and r["name"].split("_")[1].upper() not in taken)


def _classes(src) -> Dict[Tuple[int, int], List[Tuple[int, int, int, int]]]:
    """The tiles of an open tiled file by the shape of their valid pixels: (rows, cols) -> [(x, y, offset, size)];
    a tile GDAL names no offset or size for gets 0 (a sparse tile, or one whose entries lie beyond the bytes at hand:
    file_row reads more first)."""
    th, tw = src.block_shapes[0]
    nx, ny = -(-src.width // tw), -(-src.height // th)
    found: Dict[Tuple[int, int], List[Tuple[int, int, int, int]]] = {}
    for y in range(ny):
        for x in range(nx):
            offset = src.get_tag_item(f"BLOCK_OFFSET_{x}_{y}", "TIFF", bidx=1)
            size = src.get_tag_item(f"BLOCK_SIZE_{x}_{y}", "TIFF", bidx=1)
            shape = (min(th, src.height - y * th), min(tw, src.width - x * tw))
            found.setdefault(shape, []).append((x, y, int(offset or 0), int(size or 0)))
    return found


def _unnamed(src) -> int:
    """How many tiles or strips of an open file GDAL names no offset for (sparse, or beyond the bytes at hand)."""
    th, tw = src.block_shapes[0]
    return sum(src.get_tag_item(f"BLOCK_OFFSET_{x}_{y}", "TIFF", bidx=1) is None
               for y in range(-(-src.height // th)) for x in range(-(-src.width // tw)))


def decode_tile(raw: bytes, shape: Tuple[int, int], tile: Tuple[int, int], predictor: int,
                little: bool) -> np.ndarray:
    """A Deflate tile of float32 (predictor 1 or 2) as its valid pixels (shape of rows, columns)."""
    th, tw = tile
    words = np.frombuffer(zlib.decompress(raw), dtype="<u4" if little else ">u4")
    if words.size != th * tw:
        raise ValueError(f"a tile of {words.size} values, not {th} x {tw}")
    words = words.reshape(th, tw)
    if predictor == 2:
        words = np.cumsum(words, axis=1, dtype=words.dtype)
    return words.view("<f4" if little else ">f4")[:shape[0], :shape[1]]


def data_mask(src, read: Callable[[int, int], bytes], little: bool) -> Tuple[np.ndarray, Dict]:
    """The mask of an open tiled file (True: the tile holds data) and per class (rows, cols) its empty size (None:
    none found), the empty size of each class established by decoding its smallest tile (read(offset, size))."""
    st = src.tags(ns="IMAGE_STRUCTURE")
    if st.get("COMPRESSION") != "DEFLATE" or st.get("PREDICTOR", "1") not in ("1", "2") or src.dtypes[0] != "float32":
        raise ValueError(f"no mask rule for {st.get('COMPRESSION')}, predictor {st.get('PREDICTOR')}, {src.dtypes[0]}")
    predictor = int(st.get("PREDICTOR", "1"))
    th, tw = src.block_shapes[0]
    mask = np.ones((-(-src.height // th), -(-src.width // tw)), dtype=bool)
    nodata = src.nodata
    empties = {}
    for shape, tiles in _classes(src).items():
        present = [t for t in tiles if t[2] > 0 and t[3] > 0]
        for x, y, offset, size in tiles:
            if offset <= 0 or size <= 0:
                mask[y, x] = False  # sparse: GDAL reads nodata
        empty = None
        if present:
            x, y, offset, size = min(present, key=lambda t: t[3])
            if size > MAX_TILE_BYTES:
                raise ValueError(f"the smallest tile of class {shape} is {size} bytes")
            values = decode_tile(read(offset, size), shape, (th, tw), predictor, little)
            if (np.isnan(values).all() if nodata is None or np.isnan(nodata) else (values == nodata).all()):
                empty = size
                for x, y, offset, size in present:
                    if size == empty:
                        mask[y, x] = False
        empties[shape] = empty
    return mask, empties


def file_row(record: str, code: str, key: str, edition: int, head: Got, read: Callable[[int, int], bytes],
             more: Optional[Callable[[int], Got]] = None) -> Dict:
    """A file's row of the table from its first bytes (head; more(n): its first n bytes when the tile arrays lie
    beyond them); ValueError when its tags do not fit its code (CRS, pixel size, place)."""
    import rasterio
    from rasterio.io import MemoryFile
    from sources.catalogue.japan_forest import QUARTER, RF_RES, rf_box
    zone, left, bottom, right, top = rf_box(code)
    data, size, etag, modified = head
    while True:
        try:
            with warnings.catch_warnings(), rasterio.Env(), MemoryFile(data) as mem:
                # a header cut before its geokeys opens without a transform: read more (below), not a warning
                warnings.simplefilter("ignore", rasterio.errors.NotGeoreferencedWarning)
                with mem.open() as src:
                    if more is not None and len(data) < MAX_HEAD_BYTES and (src.crs is None or _unnamed(src)):
                        raise EOFError("tags or tile entries beyond the bytes at hand")  # a strip file's arrays first
                    epsg = src.crs.to_epsg() if src.crs else None
                    if epsg != 6668 + zone:
                        raise ValueError(f"{record} {code}: its tags name {src.crs}, not EPSG:{6668 + zone} of "
                                         f"zone {zone}")
                    t = src.transform
                    if abs(t.a - RF_RES) > RF_RES * 1e-6 or abs(-t.e - RF_RES) > RF_RES * 1e-6 or t.b or t.d:
                        raise ValueError(f"{record} {code}: pixels of {t.a} x {-t.e} m, not {RF_RES} m")
                    far_x, far_y = t.c + src.width * t.a, t.f + src.height * t.e
                    slack = RF_RES + 1.0
                    if not (left - slack <= t.c and far_x <= right + slack and bottom - slack <= far_y
                            and t.f <= top + slack and t.c < far_x and far_y < t.f):
                        raise ValueError(f"{record} {code}: the file ({t.c}, {far_y})-({far_x}, {t.f}) does not lie on "
                                         f"its quarter ({left}, {bottom})-({right}, {top})")
                    th, tw = src.block_shapes[0]
                    tiled = bool(src.profile.get("tiled", False))
                    mask, empties = data_mask(src, read, data[:2] == b"II") if tiled else (None, {})
                    return {"record": record, "code": code, "key": key, "edition": edition, "size": size,
                            "etag": etag, "modified": modified, "epsg": epsg,
                            "transform": (t.a, t.e, t.c, t.f), "width": src.width, "height": src.height,
                            "tile_w": tw if mask is not None else 0, "tile_h": th if mask is not None else 0,
                            "mask": mask, "empties": empties, "strip_rows": None if mask is not None else th,
                            "compression": src.tags(ns="IMAGE_STRUCTURE").get("COMPRESSION"), "tiled": tiled}
        except (EOFError, rasterio.errors.RasterioIOError) as e:
            if more is None or len(data) >= MAX_HEAD_BYTES:
                raise ValueError(f"{record} {code}: the header does not fit in {len(data)} bytes ({e})")
            data, more = more(MAX_HEAD_BYTES)[0], None  # once: what is still unnamed then is sparse


def save(path: str, rows: Sequence[Dict]):
    """The table: one entry per file, sorted by record and code, the masks packed as bits in one array."""
    rows = sorted(rows, key=lambda r: (r["record"], r["code"]))
    bits, starts, at = [], [], 0
    for r in rows:
        starts.append(at)
        if r["mask"] is not None:
            bits.append(r["mask"].ravel())
            at += r["mask"].size
    np.savez_compressed(
        path, record=np.array([r["record"] for r in rows]), code=np.array([r["code"] for r in rows]),
        key=np.array([r["key"] for r in rows]), edition=np.array([r["edition"] for r in rows], dtype=np.int16),
        size=np.array([r["size"] for r in rows], dtype=np.int64), etag=np.array([r["etag"] for r in rows]),
        modified=np.array([r["modified"] for r in rows]), epsg=np.array([r["epsg"] for r in rows], dtype=np.int32),
        transform=np.array([r["transform"] for r in rows], dtype=np.float64).reshape(len(rows), 4),
        width=np.array([r["width"] for r in rows], dtype=np.int32),
        height=np.array([r["height"] for r in rows], dtype=np.int32),
        tile_w=np.array([r["tile_w"] for r in rows], dtype=np.int32),
        tile_h=np.array([r["tile_h"] for r in rows], dtype=np.int32),
        mask_start=np.array(starts, dtype=np.int64),
        masks=np.packbits(np.concatenate(bits) if bits else np.zeros(0, dtype=bool)))


def load(path: str) -> Dict[Tuple[str, str], Dict]:
    """A saved table by (record, code) (empty when there is none): size, etag, modified, epsg, mask."""
    if not os.path.exists(path):
        return {}
    from sources.catalogue.japan_forest import load_table
    return {(r.record, r.code): {"size": r.size, "etag": r.etag, "modified": r.modified, "epsg": r.epsg,
                                 "mask": r.mask, "key": r.key} for r in load_table(path)}


def changes(old: Dict[Tuple[str, str], Dict], new: Dict[Tuple[str, str], Dict]) -> List[str]:
    """What a new table changes against the old one, as lines: files added, removed, replaced (another size, ETag or
    address), masks changed (the tiles with data now and before)."""
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    replaced = sorted(k for k in set(old) & set(new)
                      if any(old[k][f] != new[k][f] for f in ("size", "etag", "key")))
    masked = []
    for k in sorted(set(old) & set(new)):
        a, b = old[k]["mask"], new[k]["mask"]
        if (a is None) != (b is None) or a is not None and (a.shape != b.shape or (a != b).any()):
            masked.append((k, None if a is None else int(a.sum()), None if b is None else int(b.sum())))
    name = lambda ks: [f"{r} {c}" for r, c in ks[:10]]  # noqa: E731
    return [f"files added: {len(added)} {name(added)}", f"files removed: {len(removed)} {name(removed)}",
            f"files replaced (size, ETag or address): {len(replaced)} {name(replaced)}",
            f"masks changed: {len(masked)} {[(f'{r} {c}', a, b) for (r, c), a, b in masked[:10]]}"]


class Fetcher:
    """The tool's requests: one at a time, PAUSE_S apart, each under a slot of its host in the data folder, our
    User-Agent, every answer capped."""

    def __init__(self, cache_dir: str):
        self.cache_dir, self.last, self.requests, self.bytes = cache_dir, 0.0, 0, 0

    def _wait(self):
        time.sleep(max(0.0, self.last + PAUSE_S - time.monotonic()))
        self.last = time.monotonic()

    def json(self, url: str) -> dict:
        import cache
        from sources import net
        self._wait()
        with net.host_slot(self.cache_dir, url):
            with net.session().get(url, headers=cache.http_headers(), timeout=120, stream=True) as response:
                if response.status_code != 200:
                    raise RuntimeError(f"{url}: HTTP {response.status_code}")
                data = response.raw.read(MAX_JSON_BYTES + 1, decode_content=True)
        self.requests, self.bytes = self.requests + 1, self.bytes + len(data)
        if len(data) > MAX_JSON_BYTES:
            raise RuntimeError(f"{url}: more than {MAX_JSON_BYTES} bytes")
        return json.loads(data)

    def range(self, url: str, first: int, last: int) -> Got:
        import cache
        from sources import net
        self._wait()
        headers = {**cache.http_headers(), "Range": f"bytes={first}-{last}"}
        with net.host_slot(self.cache_dir, url):
            with net.session().get(url, headers=headers, timeout=120, stream=True) as response:
                if response.status_code != 206:
                    raise RuntimeError(f"{url}: HTTP {response.status_code} for a range")
                data = response.raw.read(last - first + 2)
                total = int((response.headers.get("Content-Range") or "/0").rsplit("/", 1)[-1])
                etag = (response.headers.get("ETag") or "").strip('"')
                modified = response.headers.get("Last-Modified") or ""
        self.requests, self.bytes = self.requests + 1, self.bytes + len(data)
        if len(data) != min(last, total - 1) - first + 1:
            raise RuntimeError(f"{url}: {len(data)} bytes for the range {first}-{last}")
        return data, total, etag, modified


def record_rows(record: str, package: dict, get: RangeGet, report=print) -> List[Dict]:
    """The rows of a record's DEM files (its package_show "result"), each file asked through get(url, first, last)."""
    rows = []
    skipped = skipped_dems(package)
    if skipped:
        report(f"{record}: {len(skipped)} DEM files without a plain address in the bucket, left out: {skipped}")
    for code, key, edition in dem_resources(package):
        url = f"{BUCKET}/{key}"
        head = get(url, 0, HEAD_BYTES - 1)
        row = file_row(record, code, key, edition, head, lambda offset, size: get(url, offset, offset + size - 1)[0],
                       lambda n: get(url, 0, n - 1))
        rows.append(row)
        report(f"{record} {code}: EPSG:{row['epsg']} {row['width']} x {row['height']} px, {row['size']} bytes, "
               + (f"tiles {row['tile_w']} x {row['tile_h']}, {int(row['mask'].sum())} of {row['mask'].size} "
                  f"with data, empty sizes {dict(sorted(row['empties'].items()))}" if row["mask"] is not None
                  else f"strips of {row['strip_rows']} rows, {row['compression']}: no mask"))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--record", action="append", choices=sorted(RECORDS),
                        help=f"a record to read (repeatable; default: {', '.join(SHIPPED)})")
    parser.add_argument("--out", default=os.path.join(HERE, "sources", "catalogue", "japan_forest_files.npz"))
    parser.add_argument("--no-save", action="store_true", help="print the rows and changes only")
    parser.add_argument("--data-dir", help="the data folder whose host slots the requests take (default: the app's)")
    args = parser.parse_args(argv)
    import cache
    cache_dir = os.path.join(cache.data_dir(args.data_dir), "cache")
    cache.check_layout(cache_dir)  # a new cache is marked first: the host slots' lock files would make it unusable
    fetch = Fetcher(cache_dir)
    rows = []
    for record in args.record or SHIPPED:
        package = fetch.json(f"{CKAN}?id={urllib.parse.quote(RECORDS[record])}")["result"]
        rows += record_rows(record, package, fetch.range)
    new = {(r["record"], r["code"]): r for r in rows}
    for line in changes({k: v for k, v in load(args.out).items() if k[0] in {r for r, _ in new}}, new):
        print(line)
    print(f"{len(rows)} files, {sum(r['size'] for r in rows) / 1e9:.2f} GB; {fetch.requests} requests, "
          f"{fetch.bytes} bytes")
    if not args.no_save:
        save(args.out, rows)
        print(f"written {args.out}")


if __name__ == "__main__":
    from progress import utf8_output
    utf8_output()  # redirected output in UTF-8, not the Windows code page
    main()
