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


class RfFile(NamedTuple):
    """A file of the table (tools/forest_files.py): its record and quarter, its key in the bucket, what the bucket
    said of it (size, ETag, Last-Modified), what its tags say (EPSG code, pixel size a and e, the corner c and f,
    width and height, the tile size: 0 for strips), its data mask (True: the tile holds data; None for strips), the
    edition in its name and whether every block over it reads its own pixels (windows._coincide)."""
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

    def window(self, box: Tuple[float, float, float, float]) -> Optional[Tuple[int, int, int, int]]:
        """The file's pixels (column, row from, to: c1, r1, c2, r2) under a box (left, bottom, right, top), None when
        none (a pixel only touching the box's edge is not under it; float noise of the tags within 1e-6 px)."""
        left, bottom, right, top = box
        c1, c2 = math.floor((left - self.c) / self.a + 1e-6), math.ceil((right - self.c) / self.a - 1e-6)
        r1, r2 = math.floor((top - self.f) / self.e + 1e-6), math.ceil((bottom - self.f) / self.e - 1e-6)
        c1, r1, c2, r2 = max(c1, 0), max(r1, 0), min(c2, self.width), min(r2, self.height)
        return (c1, r1, c2, r2) if c1 < c2 and r1 < r2 else None

    def has_data(self, box: Tuple[float, float, float, float]) -> bool:
        """Whether a tile under a box holds data by the mask (a file without a mask, strips: never)."""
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
            rows.append(RfFile(str(t["record"][k]), str(t["code"][k]), str(t["key"][k]), int(t["size"][k]),
                               str(t["etag"][k]), str(t["modified"][k]), int(t["epsg"][k]),
                               *(float(v) for v in t["transform"][k]), int(t["width"][k]), int(t["height"][k]),
                               tw, th, mask, int(t["edition"][k]),
                               bool(t["on_pixels"][k]) if "on_pixels" in t.files else False))
    return tuple(rows)


def rf_stamp(record: str) -> str:
    """The stamp of a record's state in the shipped table: the newest Last-Modified date of its files, YYYYMMDD
    (the cache folder's, RF_EDITION's comment); ValueError for a record without files there."""
    from email.utils import parsedate_to_datetime
    dates = [parsedate_to_datetime(r.modified) for r in rf_table() if r.record == record]
    if not dates:
        raise ValueError(f"{record}: no file in the table {RF_TABLE}")
    return max(dates).strftime("%Y%m%d")


def rf_rows(records: Sequence[str], zone: int) -> List[RfFile]:
    """The files of the records in a zone (EPSG:6668 + zone by their tags), the records in their order; a strip file
    is one too (its mask's cells are its strips; a 500 m block of it reads 1 000 rows across the file: 0.06-0.13 MB at
    the median, 4.7 MB at most). A file whose blocks would not read its own pixels (on_pixels False: Tokushima's,
    0.49999987 m with corners 1-2 cm off) is refused: ValueError, until its source says how such files are read."""
    order = {r: k for k, r in enumerate(records)}
    found = sorted((r for r in rf_table() if r.record in order and r.epsg == 6668 + zone and r.mask is not None),
                   key=lambda r: order[r.record])
    off = [f"{r.record} {r.code}" for r in found if not r.on_pixels]
    if off:
        raise ValueError(f"the blocks of {', '.join(off)} would not read the files' own pixels (windows._coincide): "
                         f"their source must say how such files are read")
    return found


def rf_files(records: Sequence[str], zone: int, years: Dict[str, int], block_m: float = RF_BLOCK_M):
    """files(i, j) of FileBlocks for the records' files in a zone: the files with data under block (i, j) by their
    masks (none: no request), the block's own quarter's files first (the records newest first: their order), then
    a neighbour whose extra column or row (a 40 001 x 30 001 px file) reaches into the block, to fill only what the
    own file leaves without data there (Windows reads a file only while the block has holes). Computed at each call
    (about 0.1 ms: the table's rows of the zone, each mask a slice), so a patched table or bucket is seen."""
    def files(i: int, j: int) -> FileList:
        box = (i * block_m, j * block_m, (i + 1) * block_m, (j + 1) * block_m)
        own = rf_quarter(zone, box[0] + block_m / 2, box[1] + block_m / 2)
        found = [r for r in rf_rows(records, zone) if r.has_data(box)]
        found.sort(key=lambda r: r.code != own)  # stable: the records' order within each
        return [(f"{r.record}_{r.code}", f"{RF_BUCKET}/{r.key}", years[r.record]) for r in found]
    return files


class RfBlockTiling(FileBlockTiling):
    """A FileBlockTiling over the Agency's files of some records in a zone: a block without a file with data (the
    masks) is no tile (no estimate, no record, no request), and has_data_near answers from the masks."""

    def __init__(self, folder: str, records: Sequence[str], zone: int, years: Dict[str, int]):
        super().__init__(f"EPSG:{6668 + zone}", folder, RF_RES, RF_BLOCK_M, rf_files(records, zone, years))
        self.records, self.zone = tuple(records), zone

    def _tiles(self, grid) -> list:
        return [tile for tile in super()._tiles(grid) if self.files(*tile)]

    def has_data_near(self, lat: float, lon: float, cache_dir: str, metres: float = 2000.0) -> Optional[bool]:
        """Whether a tile with data lies within `metres` of the point (a square of 2 x metres around it in the zone's
        CRS), from the masks alone: no request (Source.instead_without_data, Miyagi's rule)."""
        from rasterio.warp import transform
        xs, ys = transform("EPSG:4326", self.crs, [lon], [lat])
        box = (xs[0] - metres, ys[0] - metres, xs[0] + metres, ys[0] + metres)
        return any(r.has_data(box) for r in rf_rows(self.records, self.zone))


class RfBlocks(FileBlocks):
    """Blocks of RF_BLOCK_M of the Agency's 0.5 m DEM files of some records in a zone (FileBlocks, read range by
    range: serial, as Austria's big tiled files), the blocks and has_data_near from the shipped table's masks."""

    def __init__(self, description: str, folder: str, records: Sequence[str], zone: int, years: Dict[str, int],
                 bytes_per_tile: float, credit: Optional[Credit] = None):
        super().__init__(description, folder, f"EPSG:{6668 + zone}", RF_RES, RF_BLOCK_M,
                         rf_files(records, zone, years), year=max(years.values()), bytes_per_tile=bytes_per_tile,
                         credit=credit, serial=True)
        self.index = RfBlockTiling(folder, records, zone, years)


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


def rf_credit(data: str, bodies: str, name: str, record_url: str) -> Credit:
    """The credit of a record (variant for the local bodies' surveys): 出典：<bodies>・<name>（林野庁加工）（<record>）、PDL1.0
    （<terms>）; the notice says the data were edited, by whom, and that neither the bodies nor the Agency made it."""
    source = f"{bodies}・{name}（林野庁加工）（{record_url}）"
    return Credit(data, f"出典：{source}、PDL1.0（{PDL[1]}）", *PDL,
                  notice=f"出典：{source}{RF_EDITED}。Edited by Find-a-Line (resampled and combined onto a working "
                         f"grid); not made by the local bodies named nor by the Forestry Agency.")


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
]
