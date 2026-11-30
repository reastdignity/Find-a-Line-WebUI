"""Gate B-2a of the USA's OPR task (spec-b2.md A12): where a stack's lower member (usa: USGS's OPR DEMs) fills holes
of its first member (the 1 m DEM), from what a data folder's cache holds. It asks no index and writes nothing into
the data folder (no count table, no row: its counts are taken in memory, its index rows read read-only); only
--fetch-slope downloads, into a folder of its own (--out), never into the cache it reads. Run it when nothing writes
the data folder (no search, row or `cache update` there): without a -wal file beside the index it opens the index as
immutable, which SQLite takes as unchanging (a writer starting meanwhile could show it torn pages), and a -wal left
without its -shm after a crash is not read.

  uv run tools/stack_seams.py squares --lat 40.5446 --lon -111.7794 --radius 3000 --data-dir <scratch>
      every square of the grid the first member does not cover (sources/layers/stack.py Cover): its kind (no
      first-member block listed, a block recorded missing, a partly empty block), whether a block of the lower member
      is cached there, whether it wrote a pixel (a pixel the first member leaves empty and the lower one has), its MB,
      and the mean slope of the 1/3 arc-second DEM over it (cached; else "-"); the squares beside first-member data
      first, steepest first; a cached lower block under an index tile whose first-member answer is not cached is left
      out and named ("answer not cached"); with --json the same as JSON. --fetch-slope --out <folder>: the 1/3
      arc-second tiles it lacks downloaded into <folder> (a cache of its own).
  uv run tools/stack_seams.py seam --crs EPSG:26912 --i 434 --j 4488 --data-dir <scratch> [--lines run.csv]
      [--png out.png]: one square grown by --margin metres: the lower member minus the first where both have data
      (median, p5, p95), the seam (pixels the lower member fills next to the first member's data) and its height step
      (across each pair of 4-neighbours, against the same steps inside the first member's data), the steep pixels
      (helpers.find_significant_slopes at --slope degrees) within 3 pixels of the seam, a run's line anchors (its
      export, `findaline.py export --format csv`) within 3 pixels of it, and a picture.

The listing is a stack's cover as phase 2 takes it, on the cache as it is (the first member's tiles as its cached
answers list them, IndexedTiles.listed_cached: run it after a search or a download there). Heights and slopes are the
cached blocks' own, on their own lattice; the grid of `seam` is the square's UTM zone at 1 m.
"""

import argparse
import json
import math
import os
import sqlite3
import sys
from typing import Dict, List, Optional, Set, Tuple
from urllib.request import pathname2url

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ADJACENT_PX = 3  # the seam's neighbourhood, pixels (A12: "the anchors within 3 pixels of it")


def _stack(source_id: str):
    import sources as src
    stack = src.SOURCES[source_id].nmt
    if not isinstance(stack, src.Stack):
        raise SystemExit(f"{source_id}'s terrain is no stack")
    return stack


def _grid(lat: float, lon: float, radius: float, crs: Optional[str] = None):
    from grid import make_grid, nad83_utm_crs
    from rasterio.warp import transform
    crs = crs or nad83_utm_crs(lat, lon)
    (x,), (y,) = transform("EPSG:4326", crs, [lon], [lat])
    return make_grid((x - radius, y - radius, x + radius, y + radius), 1.0, crs)


def _mean_slope(cache_dir: str, crs: str, box, out: Optional[str] = None) -> Optional[float]:
    """The mean slope (degrees) of the 1/3 arc-second DEM's tiles over a box (crs), from the cache read and out (a
    cache of the tool's own, into which --fetch-slope downloads the tiles neither holds), None without them."""
    import sources as src
    from grid import make_grid
    layer = src.SOURCES["usgs10m"].nmt
    grid = make_grid(box, 10.0, crs)
    files = [f for f in layer.files(grid, cache_dir) if os.path.exists(f)]
    if out is not None and not files:  # its tile through the app's path (one window of USGS's file), into out
        layer.download(grid, out, None, "slope")
        files = [f for f in layer.files(grid, out) if os.path.exists(f)]
    if not files:
        return None
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        z = np.array(src.build_mosaic(files, grid, os.path.join(folder, "z.npy"), "10 m"))
    if not np.isfinite(z).any():
        return None
    dy, dx = np.gradient(z, 10.0)
    slope = np.degrees(np.arctan(np.hypot(dx, dy)))
    return float(np.nanmean(slope))


def _missing_rows(cache_dir: str, folder: str) -> Set[str]:
    """The paths (relative to the folder's top, with /) its index records "missing", read read-only (the database
    opened immutable unless a write-ahead log is there, which a read-only connection then reads as it is): nothing
    is written, no file made beside it."""
    top, _, inner = folder.partition("/")
    path = os.path.join(cache_dir, top, "index.sqlite")
    if not os.path.exists(path):
        return set()
    wal = os.path.exists(path + "-wal") and os.path.exists(path + "-shm")
    db = sqlite3.connect(f"file:{pathname2url(os.path.abspath(path))}?mode=ro{'' if wal else '&immutable=1'}",
                         uri=True)
    try:
        rows = db.execute("SELECT path FROM files WHERE status = 'missing' AND substr(path, 1, ?) = ?",
                          (len(inner) + 1, inner + "/")).fetchall()
    finally:
        db.close()
    return {os.path.normcase(os.path.join(cache_dir, top, *p.split("/"))) for (p,) in rows}


def _first_listed(first, grid, cache_dir: str) -> Tuple[list, list]:
    """The first member's tiles over the grid as its cached answers list them (no request), and the WGS84 boxes of
    the index tiles whose answer is not cached."""
    import osm
    tiles, unread = first.listed_cached(grid, cache_dir)
    return tiles, [("EPSG:4326", lon, lat, lon + osm.TILE_DEG, lat + osm.TILE_DEG) for lat, lon in unread]


def _first_files(first, grid, cache_dir: str) -> List[str]:
    """The first member's cached files over a grid, as its cached answers list them (no index asked)."""
    return [p for p in (first.tile_path(cache_dir, t) for t in _first_listed(first, grid, cache_dir)[0])
            if os.path.exists(p)]


def squares(stack, grid, cache_dir: str, slopes: bool = True, out: Optional[str] = None) -> List[Dict]:
    """The squares of the grid the first member does not cover (the module's docstring), as dicts: the cover of
    sources/layers/stack.py made here from the cached answers, the files and the index rows read read-only, the counts
    taken in memory (cover() would ask the index where an answer is not cached, adopt rows and store counts)."""
    from sources import layer as layers
    from sources.layers import stack as st
    first, lower = stack.members[0], stack.members[1]
    tiles, unread = _first_listed(first, grid, cache_dir)
    missing = _missing_rows(cache_dir, first.folder)
    kinds, boxes = {}, []
    with_data = set()
    for tile in tiles:
        box = first.tile_box(tile)
        path = first.tile_path(cache_dir, tile)
        key = (box[0], round(box[1]), round(box[2]))
        if os.path.exists(path):
            valid, pixels = layers.count_file(path)
            if valid:
                with_data.add(key)
            if st.partly_empty(valid, pixels):
                kinds[key] = "partly empty block" if valid else "empty block"
            boxes.append((box, st.COVER_OPEN if st.partly_empty(valid, pixels) else st.COVER_FULL))
        elif os.path.normcase(path) in missing:
            kinds[key] = "missing block"
            boxes.append((box, st.COVER_OPEN))
        else:
            boxes.append((box, st.COVER_PENDING))
    c = st.Cover(grid, boxes, not any(s == st.COVER_PENDING for _, s in boxes), blind=unread)
    size = lower.index.versions.block_m
    out_rows, left_out = [], []
    for block in lower.cached_where(grid, None, cache_dir):
        crs, left, bottom, right, top = lower.tile_box(block)
        if c.blind_at(crs, left, bottom, right, top):
            left_out.append({"crs": crs, "i": block.i, "j": block.j, "kind": "answer not cached",
                             "beside_first": None, "wrote_px": None, "mb": None, "slope": None})
            continue
        if not c.wanted(crs, left, bottom, right, top):
            continue
        key = (crs, round(left), round(bottom))
        beside = any((crs, round(left + dx * size), round(bottom + dy * size)) in with_data
                     for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        path = lower.tile_path(cache_dir, block)
        wrote = _writes(first, lower, block, cache_dir)
        out_rows.append({"crs": crs, "i": block.i, "j": block.j, "kind": kinds.get(key, "no first-member block"),
                         "beside_first": beside, "wrote_px": wrote, "mb": round(os.path.getsize(path) / 1e6, 3),
                         "slope": (round(s, 1) if (s := _mean_slope(cache_dir, crs, (left, bottom, right, top), out))
                                   is not None
                                   else None) if slopes else None})
    out_rows.sort(key=lambda r: (not r["beside_first"], -(r["slope"] or 0)))
    return out_rows + left_out


def _writes(first, lower, block, cache_dir: str) -> int:
    """The pixels of a lower block that fill a pixel the first member leaves empty, on the block's own square."""
    import tempfile
    import sources as src
    from grid import make_grid
    crs, left, bottom, right, top = lower.tile_box(block)
    grid = make_grid((left, bottom, right, top), 1.0, crs)
    with tempfile.TemporaryDirectory() as folder:
        upper = np.array(src.build_mosaic(_first_files(first, grid, cache_dir), grid, os.path.join(folder, "a.npy"),
                                          "first"))
        own = np.array(src.build_mosaic([lower.tile_path(cache_dir, block)], grid, os.path.join(folder, "b.npy"),
                                        "lower"))
    return int((np.isnan(upper) & np.isfinite(own)).sum())


def seam(stack, crs: str, i: int, j: int, cache_dir: str, margin: float = 100.0, slope: float = 45.0,
         lines: Optional[str] = None, png: Optional[str] = None) -> Dict:
    """The seam's numbers at one square (the module's docstring)."""
    import tempfile
    import helpers
    import sources as src
    from grid import make_grid
    first, lower = stack.members[0], stack.members[1]
    size = lower.index.versions.block_m
    grid = make_grid((i * size - margin, j * size - margin, (i + 1) * size + margin, (j + 1) * size + margin), 1.0,
                     crs)
    with tempfile.TemporaryDirectory() as folder:
        m0 = np.array(src.build_mosaic(_first_files(first, grid, cache_dir), grid, os.path.join(folder, "a.npy"),
                                       "first"))
        lower_files = [lower.tile_path(cache_dir, b) for b in lower.cached_where(grid, None, cache_dir)]
        m1 = np.array(src.build_mosaic(lower_files, grid, os.path.join(folder, "b.npy"), "lower"))
    both = np.isfinite(m0) & np.isfinite(m1)
    diff = (m1 - m0)[both]
    stacked = np.where(np.isfinite(m0), m0, m1)
    filled = np.isnan(m0) & np.isfinite(m1)
    steps, inner = [], []
    seam_mask = np.zeros(m0.shape, bool)
    for dy, dx in ((0, 1), (1, 0)):
        a = (slice(0, m0.shape[0] - dy), slice(0, m0.shape[1] - dx))
        b = (slice(dy, m0.shape[0]), slice(dx, m0.shape[1]))
        across = (filled[a] & np.isfinite(m0[b])) | (np.isfinite(m0[a]) & filled[b])
        steps.append(np.abs(stacked[a] - stacked[b])[across])
        seam_mask[a] |= across & filled[a]
        seam_mask[b] |= across & filled[b]
        within = np.isfinite(m0[a]) & np.isfinite(m0[b])
        inner.append(np.abs(m0[a] - m0[b])[within])
    steps = np.concatenate(steps) if steps else np.array([])
    inner = np.concatenate(inner) if inner else np.array([])
    near = _grown(seam_mask, ADJACENT_PX)
    mask = np.ones(m0.shape, bool)
    steep = helpers.find_significant_slopes(np.where(np.isfinite(stacked), stacked, np.nan).astype(np.float32), 1.0,
                                            slope, mask)
    steep_near = int(near[steep[:, 0], steep[:, 1]].sum()) if len(steep) else 0
    anchors = _anchors_near(lines, grid, near) if lines else None
    pct = lambda v, q: round(float(np.percentile(v, q)), 3) if v.size else None  # noqa: E731
    out = {"crs": crs, "i": i, "j": j, "grid_px": [grid.width, grid.height],
           "both_px": int(both.sum()), "diff_median": pct(diff, 50), "diff_p5": pct(diff, 5), "diff_p95": pct(diff, 95),
           "filled_px": int(filled.sum()), "seam_px": int(seam_mask.sum()), "step_pairs": int(steps.size),
           "step_median": pct(steps, 50), "step_p95": pct(steps, 95),
           "step_max": round(float(steps.max()), 3) if steps.size else None,
           "inner_step_median": pct(inner, 50), "inner_step_p95": pct(inner, 95),
           "steep_px_within_3": steep_near, "steep_px": int(len(steep)), "anchors_within_3": anchors}
    if png:
        _picture(png, stacked, m1 - m0, seam_mask, out)
    return out


def _grown(mask: np.ndarray, px: int) -> np.ndarray:
    from scipy.ndimage import binary_dilation
    return binary_dilation(mask, iterations=px) if mask.any() else mask


def _anchors_near(lines: str, grid, near: np.ndarray) -> Optional[Dict]:
    """A run's line anchors (an export CSV: anchor<k>_easting/_northing in the run's CRS, taken as the grid's) within
    the seam's neighbourhood: distinct anchors and the lines that have one."""
    import csv
    seen, lines_near = set(), 0
    with open(lines, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            hit = False
            for k in (1, 2):
                x, y = float(row[f"anchor{k}_easting"]), float(row[f"anchor{k}_northing"])
                c, r = int(math.floor((x - grid.left) / grid.res)), int(math.floor((grid.top - y) / grid.res))
                if 0 <= r < near.shape[0] and 0 <= c < near.shape[1] and near[r, c]:
                    seen.add((round(x, 1), round(y, 1)))
                    hit = True
            lines_near += hit
    return {"anchors": len(seen), "lines": lines_near}


def _picture(path: str, stacked: np.ndarray, diff: np.ndarray, seam_mask: np.ndarray, numbers: Dict):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    dy, dx = np.gradient(np.nan_to_num(stacked, nan=np.nanmean(stacked)))
    shade = np.clip(0.5 + 0.5 * (dx - dy) / (1 + np.hypot(dx, dy)), 0, 1)
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.6))
    axes[0].imshow(shade, cmap="gray")
    ys, xs = np.nonzero(seam_mask)
    axes[0].scatter(xs, ys, s=0.3, c="red")
    axes[0].set_title("The stack's terrain, the seam in red")
    lim = max(0.5, float(np.nanpercentile(np.abs(diff), 98))) if np.isfinite(diff).any() else 1
    im = axes[1].imshow(diff, cmap="RdBu_r", vmin=-lim, vmax=lim)
    fig.colorbar(im, ax=axes[1], label="m")
    axes[1].set_title("OPR minus the 1 m DEM where both have data")
    axes[2].axis("off")
    axes[2].text(0, 1, "\n".join(f"{k}: {v}" for k, v in numbers.items()), va="top", family="monospace", fontsize=9)
    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("squares", help="the squares the first member leaves to the lower one, steepest first")
    s.add_argument("--lat", type=float, required=True)
    s.add_argument("--lon", type=float, required=True)
    s.add_argument("--radius", type=float, default=1000.0)
    s.add_argument("--no-slope", action="store_true", help="no slope (needs the 1/3 arc-second DEM's cached tiles)")
    s.add_argument("--fetch-slope", action="store_true",
                   help="download the 1/3 arc-second DEM's tiles it lacks, into --out (never the cache it reads)")
    s.add_argument("--out", help="the folder --fetch-slope downloads into (a cache of its own; required with it)")
    s.add_argument("--json", action="store_true")
    m = sub.add_parser("seam", help="the numbers and a picture of one square's seam")
    m.add_argument("--crs", required=True)
    m.add_argument("--i", type=int, required=True)
    m.add_argument("--j", type=int, required=True)
    m.add_argument("--margin", type=float, default=100.0)
    m.add_argument("--slope", type=float, default=45.0, help="the steep pixels' threshold, degrees (the default rig's)")
    m.add_argument("--lines", help="a run's lines (findaline.py export --format csv) whose anchors are counted")
    m.add_argument("--png", help="the picture's file")
    for p in (s, m):
        p.add_argument("--source", default="usa")
        p.add_argument("--data-dir", required=True)
    args = parser.parse_args(argv)
    if args.command == "squares" and args.fetch_slope and not args.out:
        parser.error("--fetch-slope needs --out: the tool never downloads into the cache it reads")
    import cache
    cache_dir = os.path.join(cache.data_dir(args.data_dir), "cache")
    stack = _stack(args.source)
    if args.command == "squares":
        out = os.path.abspath(args.out) if args.fetch_slope else None
        if out is not None and os.path.normcase(out) == os.path.normcase(os.path.abspath(cache_dir)):
            parser.error("--out is the cache it reads")
        rows = squares(stack, _grid(args.lat, args.lon, args.radius), cache_dir, slopes=not args.no_slope, out=out)
        if args.json:
            print(json.dumps(rows, indent=1))
        else:
            for r in rows:
                if r["kind"] == "answer not cached":
                    print(f"{r['crs']} {r['i']} {r['j']}  left out: the first member's answer is not cached")
                    continue
                print(f"{r['crs']} {r['i']} {r['j']}  {r['kind']:<22} beside {str(r['beside_first']):<5} "
                      f"wrote {r['wrote_px']:>8} px  {r['mb']:>6.2f} MB  slope {r['slope']}")
            n = sum(r['kind'] != 'answer not cached' for r in rows)
            print(f"{n} square{'' if n == 1 else 's'} the first member leaves to {stack.members[1].description}")
        return 0
    print(json.dumps(seam(stack, args.crs, args.i, args.j, cache_dir, args.margin, args.slope, args.lines, args.png),
                     indent=1))
    return 0


if __name__ == "__main__":
    from progress import utf8_output
    utf8_output()
    sys.exit(main())
