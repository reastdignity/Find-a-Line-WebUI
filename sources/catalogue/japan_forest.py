"""Japan: the Forestry Agency's lidar DEMs of the local bodies' surveys (林野庁加工), 0.5 m, one big tiled GeoTIFF per
quarter of a 1/50000 sheet, read in small windows as a search needs them: one source per prefecture (`mie`)."""

import math
import os
from functools import lru_cache
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from ..credit import Credit
from ..indexes.tilings import FileBlockTiling, FileList
from ..layers.fileblocks import FileBlocks
from ..readers.windows import PIXEL_SLACK
from ..source import Coverage, ReadmeRow, Source
from . import japan

# The Forestry Agency (林野庁, organisation `rinya` on G-Spatial's CKAN, www.geospatial.jp) publishes the airborne lidar
# of local bodies' surveys it processed under the forest GIS forum's specification as DEM (ground), DCHM (canopy
# height), tree species and a CS map: one record per forest planning area (and per disaster survey), its DEM as one
# GeoTIFF per quarter of a 1/50000 sheet of the plane rectangular grid, dem_<zone><row><column><quarter>_2025.tif
# (quarters 1 north-west, 2 north-east, 3 south-west, 4 south-east: 20 x 15 km; 06NE4 = zone VI, x 20 000-40 000,
# y -120 000..-105 000, rf_box), in the listable bucket gsic-opendata (AWS ap-northeast-1, run for G-Spatial by
# AIGID: the bucket's owner is not stated) under ckan/resources/<resource id>/ or, for some files over about 1 GB,
# national-gov/maff/forestry-agency/...: plain unsigned addresses (CKAN's own download link answers 302 to a signed
# one on the same key). The files read so far (2026-11-27): BigTIFF, float32, Deflate with predictor 2, nodata
# -9999, "Area", 0.5 m pixels with their edges on whole metres, tiled 512 x 512, no overviews; the tile offsets and
# byte counts lie in the first 57 KB, so GDAL's open asks a HEAD and three 16 KB ranges and a window then reads
# its tiles, a range per row of tiles (Windows, serial, through /vsicurl/: the recorded test's requests). A file is
# clipped to its data's rows and columns on its quarter (06ME4 starts at y -83 400) and may hold one pixel more to
# the east and south (40 001 x 30 001 px: the next quarter's first column and row). The CRS is read from each
# file's tags into the table (Kitaise's record names EPSG:6675, its files are EPSG:6674). Kitaise's scale and tie
# point carry float noise (0.4999999999999944, 19999.9999999998): within Windows' test of the files' own pixels
# (windows._coincide: 1e-6 relative, 0.01 px), so blocks are read as they are, never resampled. Heights T.P.
# (presumed as for the other Japanese sources: no document names the datum).
RF_BUCKET = "https://gsic-opendata.s3.ap-northeast-1.amazonaws.com"
RF_TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "japan_forest_files.npz")
# The edition in every file's name ("_2025"): the version label a user sees. A file the Agency uploads again in place
# keeps its name and address (Kitaise's keys were all uploaded again on 2026-10-01/02, the research's listing): the
# reader asks no ETag (GDAL's /vsicurl/ reads the live file), so blocks cached from the old file stay and blocks read
# later come from the new one, and a search over both meets the two at block edges; the mask stays the old table's.
# So a record's blocks are cached in a folder stamped with the newest Last-Modified date of its files in the shipped
# table (rf_stamp: <source>/<record>-dem/<edition>-<YYYYMMDD>, Austria's BEV_EDITION pattern): tools/forest_files.py
# reports a replaced file (another size, ETag or address), the table made again moves the record to a new folder, its
# blocks are read again from the new files and with the new mask. The folder of before stays until removed by hand.
RF_EDITION = 2025
QUARTER = (20_000, 15_000)  # a quarter of a 1/50000 sheet, metres (w, h)
RF_RES = 0.5
# Blocks of 500 m (1000 px) on whole multiples from the zone's origin: inside one quarter each (20 000 and 15 000
# are multiples of 500), so a block reads its own quarter's file, and the one-pixel overlap of a neighbour only
# where that file has no data in the block's first column or row (rf_files)
RF_BLOCK_M = 500


def rf_quarter(zone: int, x: float, y: float) -> Optional[str]:
    """The quarter of a 1/50000 sheet holding a point (x, y in the zone's metres): "06NE4"; None outside the scheme."""
    found = japan._sheet_offsets(math.floor(x) - japan.JP_LEFT, japan.JP_TOP - math.ceil(y))
    if found is None:
        return None
    row, column, dx, down = found
    quarter = 1 + (dx >= QUARTER[0]) + 2 * (down >= QUARTER[1])
    return f"{zone:02d}{japan.JP_ROWS[row]}{japan.JP_COLUMNS[column]}{quarter}"


def rf_box(code: str) -> Tuple[int, float, float, float, float]:
    """(zone, left, bottom, right, top) of a quarter's code in the zone's metres; ValueError for no such code."""
    if len(code) != 5 or not code[:2].isdigit() or code[2] not in japan.JP_ROWS or code[3] not in japan.JP_COLUMNS \
            or code[4] not in "1234":
        raise ValueError(f"{code}: no quarter of a 1/50000 sheet")
    q = int(code[4]) - 1
    left = japan.JP_LEFT + japan.JP_COLUMNS.index(code[3]) * 40_000 + q % 2 * QUARTER[0]
    top = japan.JP_TOP - japan.JP_ROWS.index(code[2]) * 30_000 - q // 2 * QUARTER[1]
    return int(code[:2]), left, top - QUARTER[1], left + QUARTER[0], top


def rf_offset(a: float, e: float, c: float, f: float, width: int, height: int, res: float = RF_RES) -> float:
    """A file's worst offset from the blocks' pixels (edges on whole multiples of res from the zone's origin), in
    pixels: per axis the larger of its corner's offset and its far edge's (the corner's plus the pixel size's drift
    over the file's width or height; the block on the next quarter reads the file's last column or row there), the
    larger axis. What windows._coincide compares with a layer's slack at a block's origin (to 1e-7 px: the file's
    pixel against res); the drift inside a block of RF_BLOCK_M is below 3e-4 px for Tokushima's files."""
    def axis(origin: float, step: float, n: int) -> float:
        return max(abs(p - round(p)) for p in (origin / res, (origin + n * step) / res))
    return max(axis(c, a, width), axis(f, e, height))


class RfFile(NamedTuple):
    """A file of the table (tools/forest_files.py): its record and quarter, its key in the bucket, what the bucket
    said of it (size, ETag, Last-Modified), what its tags say (EPSG code, pixel size a and e, the corner c and f,
    width and height, the mask's cell in px: a tiled file's tiles, 512 x 512 px cells for a strip file read whole, a
    strip across the file for a larger one), its data mask (True: the cell holds data), the edition in its name,
    whether every block over it reads its own pixels by the reader's default slack (windows._coincide) and its worst
    offset from the blocks' pixels in pixels (rf_offset), which rf_rows compares with its layer's slack."""
    record: str
    code: str
    key: str
    size: int
    etag: str
    modified: str
    epsg: int
    a: float
    e: float
    c: float
    f: float
    width: int
    height: int
    tile_w: int
    tile_h: int
    mask: Optional[np.ndarray]
    edition: int = RF_EDITION
    on_pixels: bool = True
    offset_px: float = 0.0

    def window(self, box: Tuple[float, float, float, float]) -> Optional[Tuple[int, int, int, int]]:
        """The file's pixels (column, row from, to: c1, r1, c2, r2) under a box (left, bottom, right, top), None when
        none (a pixel only touching the box's edge is not under it). The file's pixels are taken as the reader takes
        them: a pixel whose edge lies off the box's by less than the file's own offset from the blocks' pixels
        (offset_px, and 1e-6 px at least: the tags' float noise, the only tolerance for every file on the pixels) is on
        that edge, so a box beside a file 1-2 cm off its quarter (Tokushima's) meets none of its pixels, as the block
        read there copies none."""
        left, bottom, right, top = box
        tol = max(1e-6, self.offset_px + 1e-7) if self.offset_px < 0.5 else 1e-6  # inf: an old table's, never served
        c1, c2 = math.floor((left - self.c) / self.a + tol), math.ceil((right - self.c) / self.a - tol)
        r1, r2 = math.floor((top - self.f) / self.e + tol), math.ceil((bottom - self.f) / self.e - tol)
        c1, r1, c2, r2 = max(c1, 0), max(r1, 0), min(c2, self.width), min(r2, self.height)
        return (c1, r1, c2, r2) if c1 < c2 and r1 < r2 else None

    def has_data(self, box: Tuple[float, float, float, float]) -> bool:
        """Whether a cell of the mask under a box holds data (a file without a mask: never)."""
        found = self.window(box)
        if found is None or self.mask is None:
            return False
        c1, r1, c2, r2 = found
        return bool(self.mask[r1 // self.tile_h:(r2 - 1) // self.tile_h + 1,
                              c1 // self.tile_w:(c2 - 1) // self.tile_w + 1].any())


@lru_cache(maxsize=None)
def rf_table() -> Tuple[RfFile, ...]:
    """The shipped table (japan_forest_files.npz, tools/forest_files.py)."""
    return load_table(RF_TABLE)


def load_table(path: str) -> Tuple[RfFile, ...]:
    """A table written by tools/forest_files.py save(): its rows with their masks unpacked."""
    with np.load(path) as t:
        bits = np.unpackbits(t["masks"])
        rows = []
        for k in range(len(t["code"])):
            tw, th = int(t["tile_w"][k]), int(t["tile_h"][k])
            mask = None
            if tw and th:
                nx, ny = -(-int(t["width"][k]) // tw), -(-int(t["height"][k]) // th)
                start = int(t["mask_start"][k])
                mask = bits[start:start + nx * ny].astype(bool).reshape(ny, nx)
            on_pixels = bool(t["on_pixels"][k]) if "on_pixels" in t.files else False
            transform = tuple(float(v) for v in t["transform"][k])
            if "offset_px" in t.files:
                offset = float(t["offset_px"][k])
            else:  # a table before the column: the offset of a file on the pixels from its transform, else unknown
                offset = rf_offset(*transform, int(t["width"][k]), int(t["height"][k])) if on_pixels else math.inf
            rows.append(RfFile(str(t["record"][k]), str(t["code"][k]), str(t["key"][k]), int(t["size"][k]),
                               str(t["etag"][k]), str(t["modified"][k]), int(t["epsg"][k]),
                               *transform, int(t["width"][k]), int(t["height"][k]),
                               tw, th, mask, int(t["edition"][k]), on_pixels, offset))
    return tuple(rows)


def rf_stamp(*records: str) -> str:
    """The stamp of the records' state in the shipped table: the newest Last-Modified date of their files, YYYYMMDD
    (the cache folder's, RF_EDITION's comment; a layer over several records: the newest of them all); ValueError for
    a record without files there."""
    from email.utils import parsedate_to_datetime
    dates = []
    for record in records:
        found = [parsedate_to_datetime(r.modified) for r in rf_table() if r.record == record]
        if not found:
            raise ValueError(f"{record}: no file in the table {RF_TABLE}")
        dates += found
    return max(dates).strftime("%Y%m%d")


def rf_rows(records: Sequence[str], zone: int, slack: float = PIXEL_SLACK) -> List[RfFile]:
    """The files of the records in a zone (EPSG:6668 + zone by their tags), the records in their order; a strip file
    is one too (its mask on cells of 512 px from its pixels; a 500 m block of it reads 1 000 rows across the file:
    0.06-0.13 MB at the median, 4.7 MB at most). A file whose offset from the blocks' pixels (offset_px) is not below
    the layer's slack (windows._coincide's test: its blocks would be resampled bilinearly, not read on its own pixels)
    is refused: ValueError. Every file of the other sources lies within 1e-6 px; Tokushima's ten up to 0.0540 px,
    read by tokushima's layer only, with its slack (TS_SLACK)."""
    order = {r: k for k, r in enumerate(records)}
    found = sorted((r for r in rf_table() if r.record in order and r.epsg == 6668 + zone and r.mask is not None),
                   key=lambda r: order[r.record])
    off = [f"{r.record} {r.code} ({r.offset_px:.4f} px)" for r in found if not r.offset_px < slack]
    if off:
        raise ValueError(f"the blocks of {', '.join(off)} would not read the files' own pixels within the layer's slack "
                         f"of {slack:g} px (windows._coincide): their source must say how such files are read")
    return found


def rf_files(records: Sequence[str], zone: int, years: Dict[str, int], block_m: float = RF_BLOCK_M,
             slack: float = PIXEL_SLACK):
    """files(i, j) of FileBlocks for the records' files in a zone: the files with data under block (i, j) by their
    masks (none: no request), the block's own quarter's files first (the records newest first: their order), then
    a neighbour whose extra column or row (a 40 001 x 30 001 px file) reaches into the block, to fill only what the
    own file leaves without data there (Windows reads a file only while the block has holes). Computed at each call
    (about 0.1 ms: the table's rows of the zone, each mask a slice), so a patched table or bucket is seen. slack: the
    layer's (rf_rows)."""
    def files(i: int, j: int) -> FileList:
        box = (i * block_m, j * block_m, (i + 1) * block_m, (j + 1) * block_m)
        own = rf_quarter(zone, box[0] + block_m / 2, box[1] + block_m / 2)
        found = [r for r in rf_rows(records, zone, slack) if r.has_data(box)]
        found.sort(key=lambda r: r.code != own)  # stable: the records' order within each
        return [(f"{r.record}_{r.code}", f"{RF_BUCKET}/{r.key}", years[r.record]) for r in found]
    return files


class RfBlockTiling(FileBlockTiling):
    """A FileBlockTiling over the Agency's files of some records in a zone: a block without a file with data (the
    masks) is no tile (no estimate, no record, no request), and has_data_near answers from the masks."""

    def __init__(self, folder: str, records: Sequence[str], zone: int, years: Dict[str, int],
                 slack: float = PIXEL_SLACK):
        super().__init__(f"EPSG:{6668 + zone}", folder, RF_RES, RF_BLOCK_M,
                         rf_files(records, zone, years, slack=slack))
        self.records, self.zone, self.slack = tuple(records), zone, slack

    def _tiles(self, grid) -> list:
        return [tile for tile in super()._tiles(grid) if self.files(*tile)]

    def has_data_near(self, lat: float, lon: float, cache_dir: str, metres: float = 2000.0) -> Optional[bool]:
        """Whether a tile with data lies within `metres` of the point (a square of 2 x metres around it in the zone's
        CRS), from the masks alone: no request (Source.instead_without_data, Miyagi's rule)."""
        from rasterio.warp import transform
        xs, ys = transform("EPSG:4326", self.crs, [lon], [lat])
        box = (xs[0] - metres, ys[0] - metres, xs[0] + metres, ys[0] + metres)
        return any(r.has_data(box) for r in rf_rows(self.records, self.zone, self.slack))


class RfBlocks(FileBlocks):
    """Blocks of RF_BLOCK_M of the Agency's 0.5 m DEM files of some records in a zone (FileBlocks, read range by
    range: serial, as Austria's big tiled files), the blocks and has_data_near from the shipped table's masks.
    pixel_slack: the reader's (Windows(pixel_slack=)) and the table's test of each file (rf_rows): the default
    everywhere but tokushima's layer (TS_SLACK)."""

    def __init__(self, description: str, folder: str, records: Sequence[str], zone: int, years: Dict[str, int],
                 bytes_per_tile: float, credit: Optional[Credit] = None, pixel_slack: float = PIXEL_SLACK):
        super().__init__(description, folder, f"EPSG:{6668 + zone}", RF_RES, RF_BLOCK_M,
                         rf_files(records, zone, years, slack=pixel_slack), year=max(years.values()),
                         bytes_per_tile=bytes_per_tile, credit=credit, serial=True, pixel_slack=pixel_slack)
        self.index = RfBlockTiling(folder, records, zone, years, pixel_slack)


# The licence (every record's notes, read 2026-11-27): 「本サイトのコンテンツには特段の記載が無い限り公共データ利用規約（第1.0版）
# （PDL1.0）が適用されています」 (CKAN's license_id says ogl, 政府標準利用規約); the record's 「公共データ利用規約（第１.0版）に関する
# 重要情報」 (variant for the local bodies' surveys, 2026-10-01): 「出典：地方公共団体等名称・データ名称（林野庁加工）（当該ページの
# URL）、PDL1.0（規約原文ページの URL）」, and for an edited work, beside it, that it was edited (「…（林野庁加工）（当該ページの URL）を
# もとに●●株式会社が作成」), never as if the local bodies or the Agency had made it. PDL1.0 allows copying, public
# transmission and adaptation, commercial use too, and use under CC BY 4.0. Its sentence on the Survey Act (approval
# under Articles 43 or 44 when the DEM is used for surveying) concerns surveying, not a credit. No request limits
# published (the notes, the important-notes PDF, PDL1.0, G-Spatial's terms https://front.geospatial.jp/about/: Art. 6
# forbids obstructing the servers, no number); who pays the bucket's egress is not stated: two connections at once
PDL = ("PDL 1.0", "https://www.digital.go.jp/resources/open_data/public_data_license_v1.0")
RF_EDITED = "をもとにFind-a-Lineが作成"  # the edited work's sentence (イ), after the source's own credit


def rf_credit(data: str, bodies: str, name: str, record_url: str, approval: str = "") -> Credit:
    """The credit of a record (variant for the local bodies' surveys): 出典：<bodies>・<name>（林野庁加工）<approval>
    （<record>）、PDL1.0（<terms>）, the bodies' names as the record's notes give them, approval a sentence the record
    asks for (Inadani's); the notice says the data were edited, by whom, and that neither the bodies nor the Agency made
    it."""
    return rf_records_credit(data, [(bodies, name, record_url, approval)])


def rf_records_credit(data: str, records: Sequence[Tuple[str, str, str, str]]) -> Credit:
    """The credit of a layer over several records of the local bodies' variant (bodies, name, record URL, approval
    each): every record's own 出典 part as rf_credit writes it, joined by 、 in one 出典, then PDL1.0 once."""
    source = "、".join(f"{bodies}・{name}（林野庁加工）{approval}（{url}）" for bodies, name, url, approval in records)
    return Credit(data, f"出典：{source}、PDL1.0（{PDL[1]}）", *PDL,
                  notice=f"出典：{source}{RF_EDITED}。Edited by Find-a-Line (resampled and combined onto a working "
                         f"grid); not made by the local bodies named nor by the Forestry Agency.")


def rf_agency_credit(data: str, record_url: str) -> Credit:
    """The credit of a record of the Agency's own survey (the important-notes PDF's other variant, h28, r2, r6):
    出典：林野庁（<record>）、PDL1.0（<terms>）; the notice as rf_credit's."""
    source = f"林野庁（{record_url}）"
    return Credit(data, f"出典：{source}、PDL1.0（{PDL[1]}）", *PDL,
                  notice=f"出典：{source}{RF_EDITED}。Edited by Find-a-Line (resampled and combined onto a working "
                         f"grid); not made by the Forestry Agency.")


# LAND_NUMBERS: how the land numbers of the comments on niigata, toyama and h30's borders (from 2026-11-28) are made.
# A prefecture's land is OpenStreetMap's outline (Nominatim's polygon, whole; it reaches into the sea) cut by Natural
# Earth's land of Japan (admin-1 1:10m, the union of the prefectures: only its coast is used); data are the union of
# the files' data cells (the masks); km² in an equal-area projection (EPSG:6933). Natural Earth's own prefecture
# borders are kilometres off along Toyama's, Tottori's and Hyogo's borders, so a number made by them is marked so. The
# numbers of stages 1-2 (mie, yamagata, nagano, hiroshima, okayama's and ishikawa's boxes) are Natural Earth's.

# --- Mie: Kitaise (北伊勢森林計画区) ------------------------------------------------------------------------------------
# The record kitaise_081 (「三重県（北伊勢森林計画区）・樹種ポリゴン/林相識別図/DCHM/DEM/微地形表現図（林野庁加工）」, modified
# 2026-09-08): the lidar of nine surveys of 2013-2023 (the record's data sheet, read by the research of 2026-11-26)
# that the Agency received from MLIT's cadastral survey division, the Tokai Regional Agricultural Administration
# Office's Kiso river land improvement office, Mie Prefecture's forestry division, Tsu city and Komono town. 13 DEM
# files in zone VI (EPSG:6674), 4.95 GB (2026-11-27); they cover the Suzuka range's eastern side from Komono to the
# Nunobiki hills and Tsu's western hills: the data are the forest planning area's forests, the rest of each quarter
# (the Ise plain, the towns, the sea) no data, filled from the fallback. Where no tile with data lies within 2 km of a
# search's centre, --source auto takes europe (instead_without_data, the masks: no request; the user's decision
# "5. a" of 2026-11-27, Miyagi's rule). No neighbour source (Kyoto's and Shiga's are not built)
KS_RECORD = "https://www.geospatial.jp/ckan/dataset/kitaise_081"
KS_ZONE = 6
KS_CRS = "EPSG:6674"
KS_YEARS = {"kitaise": 2023}  # the order of a block's files by record (one record): its newest survey
KS_CREDIT = rf_credit("Forestry Agency DEM 0.5 m, Kitaise forest planning area (Mie; local bodies' surveys, "
                      "processed by the Forestry Agency)",
                      "国土交通省土地・建設産業局地籍整備課、東海農政局木曽川水系土地改良調査管理事務所、三重県森林・林業経営課、"
                      "津市農林水産部林業振興室、菰野町産業観光課",
                      "三重県（北伊勢森林計画区）DEM", KS_RECORD)
# bytes_per_tile: a block of 500 m reads the 2-3 x 2-3 tiles under it (256 m each): 5.5 MB for the 9 tiles of a full
# block of 06NE4 read alone (2026-11-27); range by range (serial) a tile shared with the block beside is read once:
# R100's cold search read 16 blocks, 81 distinct tiles of 37.1 MB by 06NE4's header (2.3 MB a block, the mountains'
# full blocks); over the whole record 4.95 GB for the 3 563 blocks that meet a tile with data (1.4 MB).
# The masks (tools/forest_files.py, made again on 2026-11-27 after the code review): a tile whose byte count is not
# its class's empty size is data; the 1 603 empty-sized tiles beside data tiles (across the files' edges too) were read
# in 876 ranges (2.5 MB) and compared byte for byte with their class's empty tile, and none held data (a tile of one
# constant height compresses to exactly the empty size: the review's finding), so 12 161 of the 51 305 tiles hold
# data, as before. What the rule cannot see: constant ground wholly enclosed by empty tiles is called empty (the 30 m
# source fills it). 890 requests, 4.0 MB, for the 13 files' headers and those tiles.
KS_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Kitaise (terrain)",
                  f"mie/kitaise-dem/{RF_EDITION}-{rf_stamp('kitaise')}", ("kitaise",), KS_ZONE, KS_YEARS,
                  bytes_per_tile=2.3e6, credit=KS_CREDIT)

# Offline boxes (south, north, west, east): bands of 0.05 degrees cut into columns of 0.01 degree, a cell kept when a
# tile with data (the masks of the shipped table, 2026-11-27) meets it, runs of kept cells a box: where the data are,
# not Mie's outline. They hold 1 103 of Mie's 5 819 km² (Natural Earth's admin-1; the data's tiles 785 km²) and 156 km²
# of the neighbours' land along the Suzuka range's ridge and at Iga (Shiga 76, Gifu 69, Nara 11: no source there)
KS_BOXES = tuple(("jp-24", box) for box in (
    (34.40, 34.45, 136.20, 136.26), (34.45, 34.50, 136.20, 136.35), (34.50, 34.55, 136.15, 136.37),
    (34.55, 34.60, 136.16, 136.40), (34.60, 34.65, 136.24, 136.33), (34.60, 34.65, 136.34, 136.43),
    (34.65, 34.70, 136.25, 136.35), (34.70, 34.75, 136.28, 136.38), (34.75, 34.80, 136.31, 136.40),
    (34.80, 34.85, 136.27, 136.41), (34.85, 34.90, 136.27, 136.45), (34.90, 34.95, 136.35, 136.49),
    (34.95, 35.00, 136.38, 136.55), (35.00, 35.05, 136.41, 136.57), (35.05, 35.10, 136.41, 136.55),
    (35.10, 35.15, 136.43, 136.49), (35.15, 35.20, 136.40, 136.49), (35.15, 35.20, 136.52, 136.62),
    (35.20, 35.25, 136.41, 136.57)))

# --- Yamagata: Shonai (庄内森林計画区) -----------------------------------------------------------------------------------
# The record 028_syounai (「山形県（庄内森林計画区）・樹種ポリゴン/林相識別図/DCHM/DEM/微地形表現図（林野庁加工）」, modified
# 2026-09-08): the lidar the Agency received from Yamagata Prefecture's forestry division and Shonai town (the notes'
# 「山形県森林ノミクス課及び庄内町農林課」), surveyed in FY2022 (令和4年度: the record's data sheet, read by the research of
# 2026-11-26; the notes name no year). 17 DEM files in zone X (EPSG:6678), 2.05 GB, three of them one-row strip files
# (10NB1, 10NC4, 10PB3: read whole for their masks, 13.8 MB); the data are the planning area's private forests (the
# Dewa hills, the Asahi range's north-west foot, Chokai's and Gassan's lower slopes; the national forests of the high
# ranges have none), 1 192 km² of data cells. Tobishima's (10MB3) lie off the coast. No neighbour source: Miyagi's sheets lie 21 km from Shonai's data
# (gate 5, the masks against miyagi_sheets.npz)
SY_RECORD = "https://www.geospatial.jp/ckan/dataset/028_syounai"
SY_ZONE = 10
SY_CRS = "EPSG:6678"
SY_YEARS = {"syounai": 2022}
SY_CREDIT = rf_credit("Forestry Agency DEM 0.5 m, Shonai forest planning area (Yamagata; local bodies' surveys, "
                      "processed by the Forestry Agency)", "山形県森林ノミクス課及び庄内町農林課", "山形県（庄内森林計画区）DEM",
                      SY_RECORD)
# bytes_per_tile: what GDAL downloaded in R101's cold search (2026-11-28): 7.59 MB for 12 blocks, 0.63 MB a block
SY_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Shonai (terrain)",
                  f"yamagata/syounai-dem/{RF_EDITION}-{rf_stamp('syounai')}", ("syounai",), SY_ZONE, SY_YEARS,
                  bytes_per_tile=0.63e6, credit=SY_CREDIT)
# Offline boxes: made as mie's, cells of 0.05 x 0.01 degree meeting a cell of data, kept where Yamagata's land is at
# least each neighbouring prefecture's (or none: the sea, Tobishima), runs of kept cells a box. They hold 1 752 of
# Yamagata's 9 244 km² and 12 km² of Niigata's and Akita's land, where Shonai's files hold data: online (Nominatim) a
# centre there is Niigata's or Akita's and runs on europe; offline (the boxes, the first holding it) on yamagata
SY_BOXES = tuple(("jp-06", box) for box in (
    (38.40, 38.45, 139.74, 139.80), (38.45, 38.50, 139.70, 139.72), (38.45, 38.50, 139.74, 139.83),
    (38.50, 38.55, 139.61, 139.74), (38.50, 38.55, 139.75, 139.92), (38.50, 38.55, 139.96, 140.04),
    (38.55, 38.60, 139.54, 139.96), (38.55, 38.60, 139.99, 140.04), (38.60, 38.65, 139.56, 140.01),
    (38.65, 38.70, 139.59, 139.84), (38.65, 38.70, 139.87, 140.00), (38.70, 38.75, 139.65, 139.82),
    (38.70, 38.75, 139.90, 140.01), (38.70, 38.75, 140.03, 140.06), (38.75, 38.80, 139.70, 139.80),
    (38.75, 38.80, 139.95, 140.09), (38.80, 38.85, 139.76, 139.82), (38.80, 38.85, 139.96, 140.12),
    (38.85, 38.90, 139.78, 139.84), (38.85, 38.90, 139.93, 140.13), (38.90, 38.95, 139.80, 139.85),
    (38.90, 38.95, 139.93, 140.15), (38.95, 39.00, 139.82, 139.88), (38.95, 39.00, 139.93, 140.15),
    (39.00, 39.05, 139.84, 139.89), (39.00, 39.05, 139.90, 140.13), (39.05, 39.10, 139.86, 139.98),
    (39.05, 39.10, 140.00, 140.06), (39.10, 39.15, 139.86, 139.89), (39.15, 39.20, 139.52, 139.57),
    (39.20, 39.25, 139.54, 139.57)))


# --- Nagano: Inadani (伊那谷森林計画区) -----------------------------------------------------------------------------------
# The record inatani_067 (「長野県（伊那谷森林計画区）・樹種ポリゴン/DCHM/DEM/微地形表現図（林野庁加工）」, modified 2026-09-08):
# the lidar the Agency received from Nagano Prefecture (the notes' 「長野県森林政策課及び同県森林づくり推進課」), the
# prefecture's 2013 survey (H24 予防治山 contracts 27, 28 and 32: the record's data sheet, read by the research of
# 2026-11-26; the notes name no year), whole decimetres. The notes' important information asks that the credit show
# the data are published by the Agency with the approval of Nagano's forestry department, 「出典明記は、林野庁が長野県林務部
# の承認を得て公開しているデータであることが分かるよう「長野県・微地形表現図マップタイル（長野県林務部長承認（承認番号７森政第51-2号）に基
# づき林野庁作成）」などとしてください。」: a sentence on the record's data as a whole, the map tiles its example, so the DEM's
# credit carries the approval. 23 files in zone VIII (EPSG:6676), 40 000 x 30 000 px (no overlap), 6.39 GB, 3 451 km²
# of data cells: the Ina valley's two flanks, the Central Alps' east foot and the Southern Alps' west foot (the
# record's index has two quarters without files, 08JC2 and 08KC3: Komagatake's Senjojiki lies in 08KC3).
# The stack to come (the user's decision "4 a"): `nagano` will be the prefecture's 2021-22 set (R3-4 50cmDEM) on top,
# this record below it, the 2013-14 set (nagano-dem, the same 2013 contracts processed otherwise) at the bottom, each
# filling the holes of the ones above: then Inadani's pixels give way where the 2021-22 set has data (its coverage of
# the alps is not known), and its holes (6.7 % at the research's sheet 08KC9523) are filled from the 2013 set instead
# of the 30 m model. This layer and its folder are named by the record, so the stack can hold it as it is.
# Neighbours: yamanashi and shizuoka (both ways): Inadani's data cells meet their offline boxes (which stand for
# where their sheets are; measured on the masks, 2026-11-28): Yamanashi's at 0 m in 08KD2 and 08KD3, 73 km² of cells
# within 2 km; Shizuoka's at 0 m in 08LD3, 08MC2-08MC4 and 08MD1, 159 km² within 2 km; so a border gap of either is
# filled from the other
INA_RECORD = "https://www.geospatial.jp/ckan/dataset/inatani_067"
INA_ZONE = 8
INA_CRS = "EPSG:6676"
INA_YEARS = {"inatani": 2013}
INA_CREDIT = rf_credit("Forestry Agency DEM 0.5 m, Inadani forest planning area (Nagano; the prefecture's survey, "
                       "processed by the Forestry Agency)", "長野県森林政策課及び同県森林づくり推進課",
                       "長野県（伊那谷森林計画区）DEM", INA_RECORD,
                       approval="（長野県林務部長承認（承認番号７森政第51-2号）に基づき林野庁作成）")
# bytes_per_tile: what GDAL downloaded in R105's cold search (2026-11-28): 10.83 MB for 16 blocks, 0.68 MB a block
INA_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Inadani (terrain)",
                   f"nagano/inatani-dem/{RF_EDITION}-{rf_stamp('inatani')}", ("inatani",), INA_ZONE, INA_YEARS,
                   bytes_per_tile=0.68e6, credit=INA_CREDIT)
# Offline boxes: as Yamagata's: 3 986 of Nagano's 13 695 km², 36 km² of the neighbours' land (Shizuoka 13,
# Yamanashi 11, Aichi 8, Gifu 4). Offline, the first box holding a point wins and the japan family comes first, so
# Yamanashi's and Shizuoka's boxes (cut when Nagano had no source) take some of Nagano's land: on a lattice of 0.005
# degree, points at least 300 m inside Nagano, 478 go to shizuoka and 60 to yamanashi, 23 of Yamanashi's to nagano
# (2026-11-28). Border boxes: Nagano's land within 5 km of Yamanashi and Shizuoka in bands of 0.05 degree, for their
# gap filling only
INA_BOXES = tuple(("jp-20", box) for box in (
    (35.20, 35.25, 137.54, 137.86), (35.25, 35.30, 137.55, 137.94), (35.30, 35.35, 137.57, 138.04),
    (35.35, 35.40, 137.62, 138.11), (35.40, 35.45, 137.61, 138.09), (35.45, 35.50, 137.62, 138.07),
    (35.50, 35.55, 137.64, 138.14), (35.55, 35.60, 137.68, 138.13), (35.60, 35.65, 137.71, 138.12),
    (35.65, 35.70, 137.79, 137.82), (35.65, 35.70, 137.84, 138.15), (35.70, 35.75, 137.84, 138.16),
    (35.75, 35.80, 137.84, 138.18), (35.80, 35.85, 137.83, 138.16), (35.80, 35.85, 138.17, 138.20),
    (35.85, 35.90, 137.84, 138.30), (35.90, 35.95, 137.84, 138.33), (35.95, 36.00, 137.86, 138.37),
    (36.00, 36.05, 137.87, 138.36), (36.05, 36.10, 137.92, 137.98), (36.05, 36.10, 137.99, 138.35),
    (36.10, 36.15, 138.02, 138.25), (36.15, 36.20, 138.05, 138.14)))
INA_BORDER_BOXES = (
    (35.15, 35.20, 137.72, 137.84), (35.20, 35.25, 137.72, 137.92), (35.25, 35.30, 137.78, 138.02),
    (35.30, 35.35, 137.86, 138.12), (35.35, 35.40, 137.96, 138.14), (35.40, 35.45, 138.03, 138.15),
    (35.45, 35.50, 138.04, 138.16), (35.50, 35.55, 138.05, 138.15), (35.55, 35.60, 138.05, 138.20),
    (35.60, 35.65, 138.08, 138.21), (35.65, 35.70, 138.09, 138.20), (35.70, 35.75, 138.09, 138.22),
    (35.75, 35.80, 138.10, 138.22), (35.80, 35.85, 138.10, 138.29), (35.85, 35.90, 138.13, 138.73),
    (35.90, 35.95, 138.17, 138.73), (35.95, 36.00, 138.26, 138.58), (36.00, 36.05, 138.30, 138.44))

# --- Hiroshima and Okayama: the record h30 (平成30年7月豪雨) -----------------------------------------------------------
# The record h30_7_gouu (「平成30年7月豪雨・DEM/微地形表現図/グラウンドデータ（林野庁加工）」, modified 2026-09-08): after the
# July 2018 rains the Agency's own lidar and Okayama Prefecture's published grid data, the notes:
# 「平成30年７月豪雨（岡山県・広島県）の発災後に林野庁が実施した航空レーザ測量データ及び、岡山県(https://i-box.pref.okayama.jp/datasets/251)が
# 公開したグリッドデータを基に、林野庁が作成したDEM」; its important notes are the local bodies' variant, so the credit names what
# the notes name, 林野庁 and 岡山県, the same wording for both sources (one record). The survey year is the title's, 2018
# (the notes name none). 65 files, 26.32 GB: 24 in zone III (EPSG:6671) over Hiroshima, 41 in zone V (EPSG:6673) over
# Okayama (by the files' tags; the record's list suggests 21 and 44), of them four strip files (03QE1, 03QE3, 03QG2
# one-row Deflate in zone III; 05MB4 uncompressed in zone V), read whole for their masks (22.9 MB, 2026-11-28).
# Zone V's mask cells (256 m) over the neighbours' land (LAND_NUMBERS): Tottori 31.8 km², Hyogo 15.1, Hiroshima 14.6
# (Natural Earth's admin-1, kilometres off along these borders, gave 220, 56 and 13); no cell lies wholly inside
# Tottori or Hyogo. The pixels, read 2026-11-28: in the blocks of three searches on Tottori's border (133.58, 133.70
# and 134.01 E) 23 of 1.4 million valid pixels lay inside Tottori by OpenStreetMap's outline; then one 500 m block at
# each of 16 stations of a code review on the border (at 15 the cells cross it, by Nominatim; 32-230 m inside the cells'
# edge): 9 blocks on Tottori's border (133.37-134.30 E), 5 on Hyogo's (34.89-35.15 N), 2 without any data; in each of
# the 14 with data 4-52 pixels lie inside the neighbour's outline, none deeper than about 0.6 m. Where read, the data
# stop at Okayama's border as OpenStreetMap draws it; between the 19 places read nothing was read (Tottori's border
# from 133.26 to 134.41 E, Hyogo's from 34.78 to 35.15 N). No source is built for Tottori: the user's decision to
# build one ("2. a") rested on 230 km² by Natural Earth's outline, and the user dropped it the same day (2026-11-28)
# once the above was measured; Hyogo has none (the user). Online (Nominatim) a
# centre in Tottori or Hyogo is not okayama's and runs on europe, offline (the boxes) a centre in their and
# Hiroshima's land inside okayama's boxes runs on okayama. Kojima's water (05PD1, the lake west
# of the bay's dike) is in the data, flat at -0.2 to 0.0 m: a search centred on it (radius 400 m, 2026-11-28) found no
# anchor on the water and no line, 61.5 % of its area from the source (the files' tiles without data at sea filled
# from the fallback model).
# The table's run of 2026-11-28: 65 files, 3 762 requests and 30.4 MB; 12 331 empty-sized tiles
# and strips beside data read, none data; every file on the blocks' pixels
H30_RECORD = "https://www.geospatial.jp/ckan/dataset/h30_7_gouu"
H30_YEARS = {"h30": 2018}
H30_CREDIT = rf_credit("Forestry Agency DEM 0.5 m, the July 2018 rains (Hiroshima and Okayama; the Agency's survey and "
                       "Okayama Prefecture's grid data, processed by the Forestry Agency)", "林野庁、岡山県",
                       "平成30年7月豪雨 DEM", H30_RECORD)
HI_ZONE, OK_ZONE = 3, 5
HI_CRS, OK_CRS = "EPSG:6671", "EPSG:6673"
# bytes_per_tile: what GDAL downloaded in R102's cold search (2026-11-28): 26.76 MB for 16 blocks, 1.67 MB a block
HI_DTM = RfBlocks("Forestry Agency DEM 0.5 m, July 2018 rains, Hiroshima (terrain)",
                  f"hiroshima/h30-dem/{RF_EDITION}-{rf_stamp('h30')}", ("h30",), HI_ZONE, H30_YEARS,
                  bytes_per_tile=1.67e6, credit=H30_CREDIT)
# bytes_per_tile: what GDAL downloaded in R103's cold search (2026-11-28): 6.62 MB for 12 blocks, 0.55 MB a block
OK_DTM = RfBlocks("Forestry Agency DEM 0.5 m, July 2018 rains, Okayama (terrain)",
                  f"okayama/h30-dem/{RF_EDITION}-{rf_stamp('h30')}", ("h30",), OK_ZONE, H30_YEARS,
                  bytes_per_tile=0.55e6, credit=H30_CREDIT)
# Offline boxes, as Yamagata's (cells meeting data, kept where the prefecture's land is at least each other's):
# Hiroshima's: 3 431 of its 8 301 km², none of the neighbours' land
HI_BOXES = tuple(("jp-34", box) for box in (
    (34.00, 34.05, 132.51, 132.54), (34.05, 34.10, 132.44, 132.57), (34.10, 34.15, 132.38, 132.60),
    (34.15, 34.20, 132.38, 132.58), (34.15, 34.20, 132.63, 132.65), (34.20, 34.25, 132.38, 132.50),
    (34.20, 34.25, 132.51, 132.78), (34.25, 34.30, 132.37, 132.80), (34.25, 34.30, 132.83, 132.87),
    (34.30, 34.35, 132.41, 132.46), (34.30, 34.35, 132.47, 133.09), (34.35, 34.40, 132.46, 133.30),
    (34.40, 34.45, 132.31, 133.30), (34.45, 34.50, 132.30, 133.25), (34.50, 34.55, 132.33, 133.27),
    (34.55, 34.60, 132.37, 133.28), (34.60, 34.65, 132.39, 132.50), (34.60, 34.65, 132.51, 132.53),
    (34.60, 34.65, 132.60, 132.69), (34.60, 34.65, 132.78, 133.24), (34.65, 34.70, 132.87, 133.22),
    (34.70, 34.75, 133.09, 133.20), (34.75, 34.80, 133.12, 133.17)))
# Okayama's: 6 819 of its 6 934 km², 110 km² of the neighbours' (Tottori 77, Hiroshima 19, Hyogo 14), all by Natural
# Earth's admin-1; by LAND_NUMBERS they hold Tottori 30.4, Hiroshima 53.3 and Hyogo 27.6 km²
OK_BOXES = tuple(("jp-33", box) for box in (
    (34.25, 34.30, 133.52, 133.54), (34.30, 34.35, 133.49, 133.55), (34.30, 34.35, 133.56, 133.59),
    (34.35, 34.40, 133.48, 133.60), (34.40, 34.45, 133.47, 133.55), (34.40, 34.45, 133.69, 133.70),
    (34.40, 34.45, 133.74, 133.84), (34.40, 34.45, 133.85, 133.87), (34.40, 34.45, 133.90, 133.94),
    (34.45, 34.50, 133.45, 133.97), (34.45, 34.50, 134.00, 134.03), (34.50, 34.55, 133.44, 134.03),
    (34.55, 34.60, 133.41, 134.17), (34.55, 34.60, 134.18, 134.21), (34.60, 34.65, 133.39, 134.22),
    (34.65, 34.70, 133.38, 134.33), (34.70, 34.75, 133.36, 134.31), (34.75, 34.80, 133.36, 134.31),
    (34.80, 34.85, 133.34, 134.26), (34.85, 34.90, 133.31, 134.26), (34.90, 34.95, 133.31, 134.26),
    (34.95, 35.00, 133.31, 134.26), (35.00, 35.05, 133.28, 134.29), (35.05, 35.10, 133.30, 134.34),
    (35.10, 35.15, 133.38, 134.38), (35.15, 35.20, 133.50, 134.16), (35.15, 35.20, 134.22, 134.39),
    (35.20, 35.25, 133.52, 134.14), (35.25, 35.30, 133.56, 133.78), (35.25, 35.30, 133.86, 134.09),
    (35.30, 35.35, 133.95, 133.99)))
# No neighbour pair: zone III's data (hiroshima) and zone V's (okayama) lie 11.3 km apart at their nearest, no
# data of either within 5 km of the other's (gate 5, the masks), beyond the fill's reach; no other source borders them


# --- Ishikawa: the record r6 (令和6年能登半島地震) ------------------------------------------------------------------------
# The record r6_noto-peninsula-earthquake (「令和6年能登半島地震・DEM/微地形表現図/グラウンドデータ（林野庁加工）」, modified
# 2026-09-08): after the Noto earthquake of 1 January 2024 the Agency's lidar with the GSI, the notes:
# 「令和６年能登半島地震の発災後に林野庁と国土地理院が連携して実施した航空レーザ測量データを基に、林野庁が作成したDEM」; its important
# notes are the Agency's own variant (出典：林野庁（当該ページの URL）、PDL1.0（規約原文ページの URL）). The notes' sentence
# 「公共測量に用いる場合は、別途、国土地理院が保有する成果の使用承認を得てください。」 concerns use in a public survey, not a credit.
# The survey year is the title's, 2024. 32 files: 21 in zone VII (EPSG:6675) over Noto and Kaga's north, of which about
# 419 km² of data cells lie on Toyama's land (07GD1-07GD4, 07HD1-07HD3: `ishikawa` reads them too, a search
# centred in Ishikawa sees them; a centre in Toyama is the source `toyama`'s, below, over the same files), and 11 in
# zone VIII (EPSG:6676) over Nagaoka and around it, the source `niigata` (below). The table's run: 32 files, 2 003
# requests and 11.4 MB; 3 582 empty-sized tiles beside data read, none data; every file on the blocks' pixels
R6_RECORD = "https://www.geospatial.jp/ckan/dataset/r6_noto-peninsula-earthquake"
R6_YEARS = {"r6": 2024}
R6_CREDIT = rf_agency_credit("Forestry Agency DEM 0.5 m, the Noto Peninsula earthquake of 2024 (the Agency's survey "
                             "with the GSI)", R6_RECORD)
ISH_ZONE, ISH_CRS = 7, "EPSG:6675"
# bytes_per_tile: what GDAL downloaded in R104's cold search (2026-11-28): 21.63 MB for 16 blocks, 1.35 MB a block
ISH_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Noto earthquake 2024, Ishikawa (terrain)",
                   f"ishikawa/r6-dem/{RF_EDITION}-{rf_stamp('r6')}", ("r6",), ISH_ZONE, R6_YEARS,
                   bytes_per_tile=1.35e6, credit=R6_CREDIT)
# Offline boxes, as Yamagata's: 2 188 of Ishikawa's 4 113 km², 7 km² of Toyama's land (by Natural Earth's outline; by
# LAND_NUMBERS 10.8 km² of Toyama's, of which 2.8 stay ishikawa's offline with toyama's boxes first, TY_BOXES). Of
# Ishikawa's land with data (2 198.5 km², LAND_NUMBERS) 87.2 km² lie in no offline box, 82.2 with TY_BOXES (measured
# 2026-11-28; where, not mapped: a code review found two such points beside Toyama's border, where Natural Earth's
# line lies over a kilometre west of the real one): a centre there offline runs on europe. No box changed
ISH_BOXES = tuple(("jp-17", box) for box in (
    (36.60, 36.65, 136.60, 136.68), (36.60, 36.65, 136.69, 136.77), (36.65, 36.70, 136.62, 136.78),
    (36.70, 36.75, 136.66, 136.78), (36.75, 36.80, 136.69, 136.82), (36.80, 36.85, 136.72, 136.83),
    (36.80, 36.85, 137.07, 137.08), (36.85, 36.90, 136.74, 136.85), (36.90, 36.95, 136.74, 136.89),
    (36.90, 36.95, 137.04, 137.05), (36.95, 37.00, 136.75, 137.06), (37.00, 37.05, 136.72, 137.06),
    (37.05, 37.10, 136.71, 137.06), (37.10, 37.15, 136.66, 137.07), (37.15, 37.20, 136.66, 136.93),
    (37.15, 37.20, 136.96, 137.06), (37.20, 37.25, 136.67, 137.09), (37.25, 37.30, 136.70, 137.24),
    (37.30, 37.35, 136.71, 137.28), (37.35, 37.40, 136.74, 137.28), (37.40, 37.45, 136.83, 136.92),
    (37.40, 37.45, 136.93, 137.37), (37.45, 37.50, 137.04, 137.37), (37.50, 37.55, 137.14, 137.37)))

# --- Niigata: the record r6's zone VIII files (Nagaoka and around it) -----------------------------------------------
# r6's 11 files in zone VIII (EPSG:6676 by their tags; 08DE4, 08EE1-08EE4, 08EF1, 08EF3, 08FE1, 08FE2, 08FE4, 08FF1;
# 5.28 GB): 1 295.6 km² of data cells, 1 286.1 of them on Niigata's land (10.2 % of it; LAND_NUMBERS). By Nominatim's
# municipality at a data cell of each 0.05 degree square with data (2026-11-28) they lie in Nagaoka (about 900 km²),
# Sanjo, Ojiya, Mitsuke, Uonuma, Tokamachi, Izumozaki, Minamiuonuma, Tsubame, Yahiko, Kashiwazaki, Kariwa and, at
# the northern end, Niigata city (its Nishikan ward, about 5 km²). 9.5 km² of cells lie off Natural Earth's coast
# along 08DE4, 08EE1 and 08EE2; seven 500 m windows there were read (2026-11-28): Teradomari's breakwater (two: 1.7
# and 2.2 % data, 0.01-5.45 m, the most common heights 5.0 and 4.2 m), the shore and its slopes where Natural Earth's
# coast lies inland of the real one (30 and 65 % data, -1.0 to 175 m; 2.3 % and a few pixels in two more), one
# without data; no flat water at sea level in any, the sea itself no data. The record names no other survey: the
# year is its title's, 2024; the credit is r6's (the
# Agency's own variant), as ishikawa's. No neighbour source: the data lie 114 km from zone VII's (toyama, ishikawa)
# and 126 km from Inadani's (nagano), beyond the fill's reach (the masks, 2026-11-28). Shonai's zone X data in
# Niigata's north (10PB1) stay yamagata's (a layer reads one zone): a centre there is niigata's region but has no data
# of niigata near it, so --source auto takes europe, as before. Ground, not surface (the blocks of two searches
# against FABDEM and Copernicus on 893 forested gentle 30 m pixels: +0.90 m and -8.69 m, 5 x 5 m roughness 0.13 m)
NG_ZONE, NG_CRS = 8, "EPSG:6676"
# bytes_per_tile: what GDAL downloaded in R107's cold search (2026-11-28): 18.19 MB for 16 blocks, 1.14 MB a block
# (the first place tried, at Yamakoshi: 23.40 MB, 1.46 MB a block)
NG_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Noto earthquake 2024, Niigata (terrain)",
                  f"niigata/r6-dem/{RF_EDITION}-{rf_stamp('r6')}", ("r6",), NG_ZONE, R6_YEARS,
                  bytes_per_tile=1.14e6, credit=R6_CREDIT)
# Offline boxes, as Yamagata's (cells of 0.05 x 0.01 degree meeting a data cell, kept where Niigata's land is at least
# each other prefecture's, a cell without land where the nearest land is Niigata's; the same boxes by either
# outline): 1 668 km² of Niigata's land (LAND_NUMBERS), all 1 286.1 km² of its land with data, none of the neighbours'
NG_BOXES = tuple(("jp-15", box) for box in (
    (37.15, 37.20, 138.79, 138.89), (37.20, 37.25, 138.66, 138.76), (37.20, 37.25, 138.79, 138.91),
    (37.25, 37.30, 138.63, 138.77), (37.25, 37.30, 138.79, 138.94), (37.30, 37.35, 138.63, 138.98),
    (37.35, 37.40, 138.67, 139.11), (37.40, 37.50, 138.68, 139.18), (37.50, 37.55, 138.72, 139.16),
    (37.55, 37.60, 138.71, 139.03), (37.60, 37.65, 138.73, 138.89), (37.60, 37.65, 138.96, 139.01),
    (37.65, 37.70, 138.75, 138.83), (37.70, 37.75, 138.78, 138.82)))

# --- Toyama: r6's zone VII files again, a layer of its own ------------------------------------------------------------
# The user's decision "2. a" of 2026-11-28: a small source of what r6 holds in Toyama, over the same 21 files of zone
# VII as ishikawa (EPSG:6675) in a layer of its own name and folder: a block along the border may be cached in both
# folders (accepted); ISH_DTM, its folder and rows stay as they were. 418.8 km² of zone VII's data cells lie on
# Toyama's land (9.8 % of it; LAND_NUMBERS: Natural Earth's admin-1, off by kilometres along this border, gave 478),
# files 07GD1-07GD4, 07HD1-07HD3, the hills of Himi, Oyabe and Takaoka's west along
# Ishikawa's border. The files are ishikawa's, checked there for ground (no new
# read); the year is r6's title's, 2024; the credit r6's object. No neighbour pair: ishikawa reads the same files
# (a pair would fill from identical data), niigata's data lie 114 km away
# No regression entry (the user's rule of 2026-11-15): three places of radius 400 m gave no line (2026-11-28; the
# steepest windows of a Copernicus GLO-30 screen, 36.8036, 136.8369, whose centre Nominatim puts in Ishikawa, and
# 36.7869, 136.8753, then the roughest window of the files' headers away from the border, 36.7289, 136.8922): the
# Himi and Oyabe hills are rounded, forested slopes without walls (145, 18 and 0 anchors with an open direction).
# bytes_per_tile: what GDAL downloaded in toyama's two cold searches there: 52.17 MB for 32 blocks, 1.63 MB a block
TY_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Noto earthquake 2024, Toyama (terrain)",
                  f"toyama/r6-dem/{RF_EDITION}-{rf_stamp('r6')}", ("r6",), ISH_ZONE, R6_YEARS,
                  bytes_per_tile=1.63e6, credit=R6_CREDIT)
# Offline boxes: as Yamagata's, but in bands of 0.01 degree (not 0.05), cut by OpenStreetMap's outlines (not Natural
# Earth's) and before ishikawa's in SOURCES (the first box holding a point wins), so that Toyama's land beside
# Ishikawa's, where both sources read the same files, goes to toyama. By LAND_NUMBERS: of Toyama's 418.8 km² of land
# with data 411.6 go to toyama, 2.8 still to ishikawa, 4.5 to no box (of Toyama's land, 10.8 km² lay in ishikawa's
# boxes, 2.8 still do); they hold 436 km² of Toyama's land and 6.4 of Ishikawa's (1.1 of it ishikawa's offline before,
# now toyama's: the same files either way). An area download (tools/area_download.py: a source's outline clipped to
# its boxes) so leaves out about 7 km² of Toyama's land with data (the 4.5 in no box and the 2.8 in ishikawa's), as
# Yamanashi's leaves out about 3 % along its borders
TY_BOXES = tuple(("jp-16", box) for box in (
    (36.62, 36.63, 136.78, 136.84), (36.63, 36.64, 136.80, 136.86), (36.64, 36.65, 136.80, 136.87),
    (36.65, 36.66, 136.81, 136.88), (36.66, 36.68, 136.82, 136.89), (36.68, 36.69, 136.82, 136.91),
    (36.69, 36.71, 136.81, 136.92), (36.71, 36.72, 136.79, 136.93), (36.72, 36.73, 136.79, 136.94),
    (36.73, 36.74, 136.82, 136.96), (36.74, 36.75, 136.84, 136.97), (36.75, 36.76, 136.85, 136.99),
    (36.76, 36.77, 136.85, 137.06), (36.77, 36.78, 136.85, 137.07), (36.78, 36.81, 136.85, 137.08),
    (36.81, 36.82, 136.85, 137.06), (36.82, 36.83, 136.86, 137.04), (36.83, 36.84, 136.86, 137.02),
    (36.84, 36.85, 136.86, 137.01), (36.85, 36.86, 136.86, 137.00), (36.86, 36.87, 136.87, 137.00),
    (36.87, 36.88, 136.88, 137.00), (36.88, 36.89, 136.88, 137.01), (36.89, 36.90, 136.88, 137.02),
    (36.90, 36.91, 136.88, 137.03), (36.91, 36.92, 136.89, 137.04), (36.92, 36.93, 136.90, 137.04),
    (36.93, 36.94, 136.92, 137.05), (36.94, 36.95, 136.93, 137.05), (36.95, 36.96, 136.98, 137.06),
    (36.96, 36.97, 136.99, 137.00), (36.96, 36.97, 137.03, 137.04)))

# --- Tokushima: the records tokushima_aerial_laser (那賀・海部川森林計画区) and yoshinokawa_116 (吉野川森林計画区) --------
# Two records of the prefecture's lidar the Agency received from Tokushima Prefecture's forestry promotion division
# (both notes: 「林野庁が徳島県林業振興課から提供を受けた航空レーザ測量成果…」, read 2026-11-28), each with the local bodies'
# variant of the important notes, so one credit names both records in one 出典 (rf_records_credit). The data sheets
# (データ諸元.pdf, read 2026-11-28): Naka-Kaifugawa surveyed in FY2018-2020 (平成30年度～令和2年度: Kito and the old
# villages around it, Kaiyo, Kaminaka and Aioi, Minami, Mugi, parts of Naka and Anan), Yoshinokawa in FY2019-2022
# (令和元年度～令和4年度; FY2019 Nishi-Iya, Higashi-Iya and Kamiyama). Where the data lie, by Nominatim's municipality at
# a data cell of each 0.05 degree square with data (2026-11-28): Naka-Kaifugawa's in Naka (about 610 km²), Kaiyo,
# Minami, Anan and Mugi, a few km² in Katsuura, Kamiyama, Kamikatsu and Mima; Yoshinokawa's 04GE4 in Miyoshi (Iya,
# about 230 km²), its 04GG1 in Tokushima city's south-west (about 110 km²), Kamiyama, Sanagochi, Komatsushima,
# Katsuura, Ishii and Kamikatsu. Kochi: the data cells (256 m) meeting Kochi's land straddle the prefecture line, the
# pixels stop at it: 12 blocks of 500 m read along the whole border (9 of the own record's files from 04HF1's west to
# 04HF4's coast, 3 of 04GE4's), OpenStreetMap's outlines of both prefectures (Nominatim's polygons): in 11 blocks with
# data the valid pixels inside Kochi lie at most 3.3 m beyond Tokushima's outline (0.1 m in 10 of them), 0.0-0.3 % of
# each block's part in Kochi; the twelfth (Takegashima's coast) has none there (2026-11-28). Built from the 12 files
# that can be downloaded
# (the user's decision "1a" of 2026-11-27): Tokushima's own ten and Yoshinokawa's 04GE4 (Iya) and 04GG1; Yoshinokawa's
# 14 others answered 500 at CKAN's download and 404 at the bucket (2026-11-27 and 28: tools/forest_files.py reports
# them missing) and the 30 m source fills their area. All twelve in zone IV (EPSG:6672 by their tags), 9.67 GB, 28 633
# data cells: 1 845.8 km², 1 822.5 of them on Tokushima's land (43.8 % of it; LAND_NUMBERS), 13.9 km² of cells over
# Kochi's land (cells straddling the line: their pixels stop at it, above) and 9.5 off Natural Earth's coast. One
# layer over both records (a
# source has one nmt): the records in the order of their newest survey (Yoshinokawa FY2022 first; they touch with under
# 0.01 % in common, and no quarter is in the table twice: Yoshinokawa's 04GG3 is among its missing files), the folder
# naming both and stamped with the newest date of them all (rf_stamp of both records).
# Tokushima's own ten files have a pixel of 0.49999987 m (0.499999871586 x 0.499999875208 by their tags) and corners
# 0.65-2.2 cm west and 0.86-1.6 cm north of whole metres, off the blocks' pixels: the reader's default test (0.01 px)
# would resample every block of them bilinearly. The user's decision "3. a" of 2026-11-28, in the option's words: "On
# their own pixels: no height changes, positions off by at most 2.7 cm." Measured (rf_offset, the table's offset_px;
# tests/test_japan_forest.py pins them): at the worst 2.70 cm per axis (0.054001 px, 04GG4's and 04HG2's east edge); as a
# distance 3.14 cm at 04HG2's far corner, where the file holds no data; over the table's data cells at most 2.43 cm per
# axis and under 2.73 cm as a distance (an upper bound: a data cell's 512 px measured at their corners). The user
# accepted them the same day ("4. a": under 2.73 cm as a distance where the files hold data, 3.14 cm only at an empty
# corner).
# TS_SLACK is the smallest round value above the ten files' largest offset (0.054001 px: the block east of 04GG4 reads
# its 40 001st column exactly that far off, and windows._coincide's test is strict): 0.055 px, 2.75 cm of ground. It is
# the tolerance, not the offset (tests/test_japan_forest.py pins the table's offsets below 0.0541 px), and rf_rows
# refuses a file of this layer that is not below 0.055 px. Yoshinokawa's two files lie on the blocks' pixels (offset
# 0 px), so the slack changes nothing for them. tools/check_source.py's alignment check compares the cached blocks,
# which lie on the grid by construction, so it cannot see the files' offset: the table and the tests hold it.
TS_RECORD = "https://www.geospatial.jp/ckan/dataset/tokushima_aerial_laser"
YS_RECORD = "https://www.geospatial.jp/ckan/dataset/yoshinokawa_116"
TS_ZONE, TS_CRS = 4, "EPSG:6672"
TS_RECORDS = ("yoshinokawa", "tokushima")  # newest survey first (rf_files keeps the records' order)
TS_YEARS = {"yoshinokawa": 2022, "tokushima": 2020}  # each record's newest survey (fiscal years)
TS_SLACK = 0.055
TS_CREDIT = rf_records_credit(
    "Forestry Agency DEM 0.5 m, Naka-Kaifugawa and Yoshinokawa forest planning areas (Tokushima; the prefecture's "
    "surveys, processed by the Forestry Agency)",
    [("徳島県林業振興課", "徳島県（那賀・海部川森林計画区）DEM", TS_RECORD, ""),
     ("徳島県林業振興課", "徳島県（吉野川森林計画区）DEM", YS_RECORD, "")])
# bytes_per_tile: what GDAL downloaded in two cold searches (2026-11-28): R106's on Yoshinokawa's 04GE4, 28.39 MB for
# 16 blocks, and one on Tokushima's 04GF3 and 04HF1 (33.8119, 134.1361), 11.44 MB for 12: 39.83 MB for 28, 1.42 MB a
# block. Ground, not surface (the blocks of searches against FABDEM and Copernicus on forested gentle 30 m pixels):
# Tokushima's record -5.23 m and -14.09 m on 1 105 pixels, Yoshinokawa's (04GG1) +2.14 m and -9.60 m on 393. The cells
# off Natural Earth's coast (9.5 km², up to 1.6 km out, by Takegashima's islet in 04HF4): six 500 m blocks read, one
# without data, the others 3.7-51 % data, the shore, the islet and their rocks (-1.4 to 94.6 m), flat patches near sea
# level of at most 2 251 m², none
# bordering no data or a steep pixel; the sea itself no data
TS_DTM = RfBlocks("Forestry Agency DEM 0.5 m, Tokushima (terrain)",
                  f"tokushima/tokushima-yoshinokawa-dem/{RF_EDITION}-{rf_stamp(*TS_RECORDS)}", TS_RECORDS, TS_ZONE,
                  TS_YEARS, bytes_per_tile=1.42e6, credit=TS_CREDIT, pixel_slack=TS_SLACK)
# Offline boxes: as Yamagata's (cells of 0.05 x 0.01 degree meeting a data cell), cut by OpenStreetMap's outlines
# (LAND_NUMBERS): a cell kept where Tokushima's land is at least each neighbour's (Kochi, Kagawa, Ehime, Hyogo,
# Wakayama), a cell without land where the nearest land is Tokushima's. They hold 2 240 km² of Tokushima's land, 1 791.8
# of its 1 822.5 km² with data (30.7 in no box; where, not mapped) and 23.9 km² of Kochi's land, where the files hold
# no data beyond a few metres from the line (the Kochi blocks above; no source there: offline a centre there runs on
# tokushima, which finds data within 2 km only near the line)
TS_BOXES = tuple(("jp-36", box) for box in (
    (33.50, 33.55, 134.31, 134.33), (33.55, 33.60, 134.19, 134.38), (33.60, 33.65, 134.16, 134.40),
    (33.65, 33.70, 134.17, 134.52), (33.70, 33.75, 134.06, 134.58), (33.75, 33.80, 134.06, 134.68),
    (33.80, 33.85, 133.86, 133.94), (33.80, 33.85, 134.03, 134.69), (33.85, 33.90, 134.08, 134.61),
    (33.85, 33.95, 133.71, 133.94), (33.90, 33.95, 134.22, 134.32), (33.90, 33.95, 134.36, 134.58),
    (33.95, 34.05, 134.36, 134.59), (34.05, 34.10, 134.38, 134.59)))

SOURCES: List[Source] = [
    Source(
        id="mie", name="Mie (Forestry Agency lidar 0.5 m)",
        description="Mie Prefecture, the Kitaise forest planning area: the Forestry Agency's DEM 0.5 m "
                    "(terrain) of the local bodies' lidar surveys of 2013-2023, JGD2011 / Japan Plane Rectangular "
                    "CS VI; the forests only, no surface model",
        nmt=KS_DTM, countries=("jp",), regions=("jp-24",), crs=KS_CRS, credits=(KS_CREDIT,),
        listing=ReadmeRow("Mie (JP), the Kitaise forests", "Forestry Agency DEM 0.5 m, Kitaise (2013-2023)", "–",
                          "–"),
        offline=KS_BOXES, sample=(35.0217, 136.4281),  # Gozaisho, the Fujiuchi wall (R100)
        # Where no tile with data lies within 2 km of the centre (the Ise plain, Yokkaichi, Tsu's centre, the south
        # of Mie), --source auto takes europe
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from the lidar of MLIT, the Tokai Regional Agricultural "
             "Administration Office, Mie Prefecture, Tsu city and Komono town, PDL 1.0. Terrain only (no surface "
             "model: trees and buildings are not in the data). Nine surveys of 2013-2023 of the Kitaise forest "
             "planning area's forests (the Suzuka range's eastern side, the hills west of Tsu); the plain, the towns "
             "and the sea have no data and are filled from the fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-27", partial=True, survey="2013–2023")),
    Source(
        id="yamagata", name="Yamagata (Forestry Agency lidar 0.5 m)",
        description="Yamagata Prefecture, the Shonai forest planning area: the Forestry Agency's DEM 0.5 m (terrain) "
                    "of the local bodies' lidar survey of FY2022, JGD2011 / Japan Plane Rectangular CS X; the forests "
                    "only, no surface model",
        nmt=SY_DTM, countries=("jp",), regions=("jp-06",), crs=SY_CRS, credits=(SY_CREDIT,),
        listing=ReadmeRow("Yamagata (JP), the Shonai forests", "Forestry Agency DEM 0.5 m, Shonai (FY2022)", "–", "–"),
        offline=SY_BOXES, sample=(38.6013, 139.7778),  # the Asahi range's north-west foot (R101)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from the lidar of Yamagata Prefecture and Shonai town, PDL 1.0. "
             "Terrain only (no surface model: trees and buildings are not in the data). The Shonai forest planning "
             "area's private forests, surveyed in FY2022; the high ranges' national forests, the plain, the towns and "
             "the sea have no data and are filled from the fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2022")),
    Source(
        id="nagano", name="Nagano (Forestry Agency lidar 0.5 m, Inadani)",
        description="Nagano Prefecture, the Inadani forest planning area: the Forestry Agency's DEM 0.5 m (terrain) "
                    "of the prefecture's lidar survey of 2013, JGD2011 / Japan Plane Rectangular CS VIII; the forests "
                    "only, no surface model",
        nmt=INA_DTM, countries=("jp",), regions=("jp-20",), crs=INA_CRS, credits=(INA_CREDIT,),
        listing=ReadmeRow("Nagano (JP), the Inadani forests", "Forestry Agency DEM 0.5 m, Inadani (2013)", "–", "–"),
        offline=INA_BOXES, border_boxes=INA_BORDER_BOXES, neighbours=("yamanashi", "shizuoka"),
        sample=(35.7448, 137.8643),  # the Central Alps' east slope (R105)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from Nagano Prefecture's lidar of 2013, published with the approval "
             "of Nagano's forestry department, PDL 1.0. Terrain only (no surface model: trees and buildings are not "
             "in the data). The Inadani forest planning area's forests (the Ina valley, the Central and Southern "
             "Alps' lower slopes); the rest of Nagano, the high alps and the towns have no data and are filled from "
             "the fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2013")),
    Source(
        id="hiroshima", name="Hiroshima (Forestry Agency lidar 0.5 m)",
        description="Hiroshima Prefecture: the Forestry Agency's DEM 0.5 m (terrain) of its lidar after the July 2018 "
                    "rains, JGD2011 / Japan Plane Rectangular CS III; the surveyed areas only, no surface model",
        nmt=HI_DTM, countries=("jp",), regions=("jp-34",), crs=HI_CRS, credits=(H30_CREDIT,),
        listing=ReadmeRow("Hiroshima (JP), where the 2018 rains were surveyed", "Forestry Agency DEM 0.5 m, July 2018 "
                          "rains (2018)", "–", "–"),
        offline=HI_BOXES, sample=(34.5400, 132.4017),  # the Ota river's valley at Asa-cho Kuji (R102)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from its own lidar after the July 2018 rains and Okayama Prefecture's "
             "grid data, PDL 1.0. Terrain only (no surface model: trees and buildings are not in the data). Surveyed "
             "in 2018 over the areas the rains struck; the rest of Hiroshima has no data and is filled from the "
             "fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2018")),
    Source(
        id="okayama", name="Okayama (Forestry Agency lidar 0.5 m)",
        description="Okayama Prefecture: the Forestry Agency's DEM 0.5 m (terrain) of its lidar after the July 2018 "
                    "rains and the prefecture's grid data, JGD2011 / Japan Plane Rectangular CS V; no surface model",
        nmt=OK_DTM, countries=("jp",), regions=("jp-33",), crs=OK_CRS, credits=(H30_CREDIT,),
        listing=ReadmeRow("Okayama (JP), where the 2018 rains were surveyed", "Forestry Agency DEM 0.5 m, July 2018 "
                          "rains (2018)", "–", "–"),
        offline=OK_BOXES, sample=(34.8181, 133.3989),  # below the Nariwa river's dam (R103)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from its own lidar after the July 2018 rains and Okayama Prefecture's "
             "grid data, PDL 1.0. Terrain only (no surface model: trees and buildings are not in the data). Surveyed "
             "in 2018. Parts of the coast, the towns and "
             "the sea have no data and are filled from the fallback model; the water of Kojima's lake is in the data "
             "at about 0 m.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2018")),
    Source(  # before ishikawa: offline its boxes win on Toyama's land beside Ishikawa's (TY_BOXES)
        id="toyama", name="Toyama (Forestry Agency lidar 0.5 m)",
        description="Toyama Prefecture, the hills along Ishikawa's border: the Forestry Agency's DEM 0.5 m (terrain) "
                    "of its lidar of 2024, JGD2011 / Japan Plane Rectangular CS VII; no surface model",
        nmt=TY_DTM, countries=("jp",), regions=("jp-16",), crs=ISH_CRS, credits=(R6_CREDIT,),
        listing=ReadmeRow("Toyama (JP), along Ishikawa's border", "Forestry Agency DEM 0.5 m, Noto earthquake (2024)",
                          "–", "–"),
        offline=TY_BOXES, sample=(36.7289, 136.8922),  # Oyabe's hills (no regression entry: TY_DTM's comment)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from its lidar with the GSI after the Noto Peninsula earthquake of "
             "2024, PDL 1.0. Terrain only (no surface model: trees and buildings are not in the data). Surveyed in "
             "2024 over Noto and Kaga's north, the data reaching into Toyama along Ishikawa's border (the hills of "
             "Himi, Oyabe and Takaoka's west), about a tenth of Toyama; the rest of Toyama and the sea have no data "
             "and are filled from the fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2024")),
    Source(
        id="ishikawa", name="Ishikawa (Forestry Agency lidar 0.5 m, Noto)",
        description="Ishikawa Prefecture, the Noto peninsula and Kaga's north: the Forestry Agency's DEM 0.5 m "
                    "(terrain) of its lidar after the 2024 earthquake, JGD2011 / Japan Plane Rectangular CS VII; no "
                    "surface model",
        nmt=ISH_DTM, countries=("jp",), regions=("jp-17",), crs=ISH_CRS, credits=(R6_CREDIT,),
        listing=ReadmeRow("Ishikawa (JP), Noto", "Forestry Agency DEM 0.5 m, Noto earthquake (2024)", "–", "–"),
        offline=ISH_BOXES, sample=(37.3658, 136.7806),  # the coast at Kami-Ozawa, Wajima (R104)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from its lidar with the GSI after the Noto Peninsula earthquake of "
             "2024, PDL 1.0. Terrain only (no surface model: trees and buildings are not in the data). Surveyed in "
             "2024 over Noto and Kaga's north, the data reaching into Toyama along the border; the towns, the sea and "
             "the rest of Ishikawa have no data and are filled from the fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2024")),
    Source(
        id="niigata", name="Niigata (Forestry Agency lidar 0.5 m)",
        description="Niigata Prefecture, Nagaoka and the hills around it: the Forestry Agency's DEM 0.5 m (terrain) of "
                    "its lidar of 2024, JGD2011 / Japan Plane Rectangular CS VIII; no surface model",
        nmt=NG_DTM, countries=("jp",), regions=("jp-15",), crs=NG_CRS, credits=(R6_CREDIT,),
        listing=ReadmeRow("Niigata (JP), Nagaoka and around it", "Forestry Agency DEM 0.5 m, Noto earthquake (2024)", "–",
                          "–"),
        offline=NG_BOXES, sample=(37.7133, 138.8008),  # a gully between Mt. Kakuda and Mt. Yahiko (R107)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from its lidar with the GSI after the Noto Peninsula earthquake of "
             "2024, PDL 1.0. Terrain only (no surface model: trees and buildings are not in the data). Surveyed in "
             "2024 over Nagaoka and the hills around it (from Tokamachi, Ojiya and Kashiwazaki's east to Sanjo and the "
             "Yahiko hills), about a tenth of Niigata; the rest of Niigata, the towns and the sea have no data and are "
             "filled from the fallback model.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2024")),
    Source(
        id="tokushima", name="Tokushima (Forestry Agency lidar 0.5 m)",
        description="Tokushima Prefecture, the south (the Naka-Kaifugawa forest planning area), Iya and the hills "
                    "from Kamiyama to Tokushima city: the Forestry Agency's DEM 0.5 m (terrain) of the prefecture's "
                    "lidar surveys of FY2018-2022, JGD2011 / Japan Plane Rectangular CS IV; the forests only, no "
                    "surface model",
        nmt=TS_DTM, countries=("jp",), regions=("jp-36",), crs=TS_CRS, credits=(TS_CREDIT,),
        listing=ReadmeRow("Tokushima (JP), the south, Iya and the hills from Kamiyama to Tokushima city",
                          "Forestry Agency DEM 0.5 m, Naka-Kaifugawa and Yoshinokawa (FY2018-2022)", "–", "–"),
        offline=TS_BOXES, sample=(33.8778, 133.8502),  # Iya (Yoshinokawa's 04GE4)
        instead_without_data="europe",
        note="Data: Forestry Agency (processed) from Tokushima Prefecture's lidar, PDL 1.0. Terrain only (no surface "
             "model: trees and buildings are not in the data). The Naka-Kaifugawa forest planning area (Naka, Kaiyo, "
             "Minami, Mugi and Anan's hills; surveyed in FY2018-2020) and, of the Yoshinokawa area, the two files that "
             "can be downloaded (Iya in Miyoshi, and the hills of Kamiyama, Sanagochi and Tokushima city's south-west; "
             "FY2019-2022); the rest of Tokushima, the plains, the towns and the sea have no data and are filled from "
             "the fallback model. The ten Naka-Kaifugawa files lie slightly off the working grid: they are read on "
             "their own pixels, heights unchanged, so positions there may be off by up to about 3 cm.",
        coverage=Coverage(provider="Forestry Agency", added="2026-11-28", partial=True, survey="2018–2022")),
]
