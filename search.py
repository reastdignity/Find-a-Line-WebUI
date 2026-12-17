"""
A search as a library: from SearchParams to a saved run, without terminal input.

    plan = plan_search(params, paths, on_event)   # source, grid, resolution
    estimate = estimate_search(plan)               # what would be downloaded, disk use
    data = prepare_data(plan)                      # step 1: download, mosaics, water, gaps
    lines = find_lines(plan, data)                 # steps 2-4: anchors, lines, profiles, groups
    result = save_run(plan, lines)                 # step 5: the run and the map
    download_orthophoto(plan, orthophoto_lines(plan, lines), confirm)  # for offline use of the map
    # or all of it: run_search(params, paths, on_event, confirm)

Large areas (--area) are computed in square tiles (search_lines): each tile is a grid
with an overlap of --max-length around its core, and a line belongs to the tile whose
core holds its first anchor (the one with the smaller x, then y), so no line is found
twice. Each finished tile is saved in the run folder (tiles/<k>.table.pkl.gz); the same
command after an interruption finds the unfinished run and skips those tiles.

Messages go to on_event(kind, text) with kind "info" or "warning"; progress goes
through progress.py (progress.subscribe). Questions (an expensive run, orthophoto
downloads) go to confirm(kind, text) -> bool; without it the answer is yes.
A search that cannot go on raises SearchError with the message for the user.

Optional limits (settings.Limits, the web worker's; None, as on the command line, checks
nothing) refuse a search before its costly work: plan_search checks the request values,
the size of the `within` box and of a Nominatim area before OpenStreetMap is asked for
their themes, the area (a circle's too) and its bounding box before any other service is
asked, the bounding box of the grid, the pixels of the grid or of a tile, and the tiles;
check_estimate the download; _lines the anchors and lines found, after the lines estimated
from a sample before the pairs (sample_estimate, _estimate_check; where the early check
checks, never on the command line).
"""

import contextlib
import dataclasses
import gc
import glob
import gzip
import hashlib
import io
import json
import logging
import math
import os
import pickle
import shutil
import threading
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

import numpy as np
import psutil
import requests

import area as ar
import cache
import coast
import grid as gd
import helpers as sh
import hypsometry as hy
import linestore
import mapping as mp
import messages
import obstacles
import orthophoto as ortho
import osm
import runs as rn
import sag as sg
import samelines
import sources as src
from settings import Limits
import params as pm
from params import SearchParams
from progress import progress

# Ask before continuing when a run looks this expensive
CONFIRM_DOWNLOAD_MB = 500
CONFIRM_DISK_GB = 4
CONFIRM_MINUTES = 30
ORTHO_SECONDS_PER_TILE = 0.3  # measured download rate with orthophoto.DOWNLOAD_THREADS
ORTHO_DETAIL = 50  # groups of an area with detailed orthophoto, unless the service or --ortho-detail says
# The memory of a search (memory_needed): its grids, this many bytes per pixel (terrain,
# surface, water, gaps, masks, temporaries), its lines, this many bytes per line (a line being
# checked in step 3, one of step 4 with its coordinates, values and group, one of a tile done
# already, or one being saved in step 5), and the profiles a circle keeps for every line, this
# many bytes per point.
# Measured 2026-11-03 (tools/perf_profile.py --cores 7, the RSS of a stage less the start's over
# the grid's pixels; docs/performance.md, round 3, wave 2): step 1 peaks at the medians of the
# surface pair's gap filling, 32 B per pixel on Windows (the Gozo coast's 50 Mpx tile, the
# memory-mapped grids read so far included) and 38 where a neighbour's data fills a border over
# half the grid first (a Tatras circle of 43.6 Mpx at 1 m); step 2 (the slopes, the prominence's
# union-find and the drop over the anchors' windows) at 25 with dense anchors (swiss-long, 2.5 %
# of the pixels; the Tatras' 2.65 million, 6.1 %), step 3 at 16; was 100 before the temporaries
# of step 1 were cut
PIXEL_BYTES = 50
# The access mark (--access, access.py) of the search's whole grid: in memory at once when ACCESS_WINDOW_BYTES per
# pixel of the grid fit the search's memory (Plan.memory, else the memory free), else in blocks (access.block_grid):
# ACCESS_AREA_BYTES per pixel of the whole grid, ACCESS_FIXED_BYTES once and ACCESS_WINDOW_BYTES per pixel of a
# block's window (the block and access.margin_px around it); blocks at least ACCESS_BLOCK_MIN_M wide. Each counts the
# working set the stage adds above its start in a search's own order (step 1 just run in the process;
# docs/performance.md, "The access grid's memory"). At once 43 B per pixel of the grid on whole metres (the Gozo
# coast), 29 on float heights (the Tatras), measured 2026-11-15. In blocks (measured 2026-11-25): ACCESS_AREA_BYTES
# the file pages the blocks hold beyond their window, step 1's water and covered grids and the mark's own grid, 3.0 B
# per pixel at the last block (the grid-wide masks are bits in files, in no working set); ACCESS_FIXED_BYTES the
# grid-wide pass's own memory, 73-117 MB (its file pages, 2.0-2.1 B per pixel, are under ACCESS_AREA_BYTES); and
# 27-46 B per pixel of the largest window (2026-11-15)
ACCESS_AREA_BYTES = 4
ACCESS_FIXED_BYTES = 140_000_000
ACCESS_WINDOW_BYTES = 50
ACCESS_BLOCK_MIN_M = 500
# The access grid's blocks side by side (access_way: from memory where the grid fits at once, in files there only
# where no way from memory is taken, in files where it does not fit; docs/search-limits/spec.md 5.5 and 5.7;
# docs/performance.md, "The access grid's memory"), measured
# 2026-12-03 with tools/perf_access.py `ways` on six grids of 6.8 to 126 Mpx at 1, 2, 4 and 7 workers.
# ACCESS_MEMORY_AREA_BYTES: blocks from memory hold the grid-wide judgements in memory, at most
# 22.2 B a pixel of the grid measured (whole metres; 19.1 on float heights). The work, in units of one window
# pixel's walk on one worker: ACCESS_ONCE_WORK a pixel of the grid at once (the smallest of the grids' medians),
# ACCESS_PASS_WORK a pixel of the grid in the grid-wide part before the blocks (from memory on float heights and on
# whole metres; in files: the largest of the grids' medians of each kind), ACCESS_CONTENTION a window pixel's work
# with n workers at once (the median over the blocks of all grids together: 1.48 at 7 workers, single grids'
# medians up to 1.68; between the measured counts linearly, beyond the last on its slope). ACCESS_GAIN_MARGIN: a way
# side by side is taken only when its predicted seconds are at most (1 - the margin) times today's way's; at 0.20
# a pick as wrong as the worst measured over predicted (1.25: the steep square's blocks of 3 837 px from memory at
# 4 workers, one heavy block of four) is still not slower than today, 0.80 x 1.25 = 1.00 (the user's, 2026-12-06).
# 2026-12-09 and 10: on 38 timings of one block a worker measured over predicted was up to 1.28 (a timing from memory;
# in files at most 1.25), the median 1.13; at the margin a pick measured 1.28 over its prediction is 0.80 x 1.28 =
# 1.024 of today's way in the stage, and at the files' own worst 0.80 x 1.25 = 1.00 (docs/performance.md, "Blocks
# in files where the grid fits at once"). The margin and the model are unchanged (docs/search-limits/spec.md 5.7)
ACCESS_MEMORY_AREA_BYTES = 24
ACCESS_ONCE_WORK = 1.009
ACCESS_PASS_WORK = {("memory", False): 0.140, ("memory", True): 0.448, ("blocks", None): 0.228}
ACCESS_CONTENTION = ((1, 1.0), (2, 1.11), (4, 1.26), (7, 1.48))
ACCESS_GAIN_MARGIN = 0.20
# Disk per pixel of the whole grid in the work folder while the access grid is made in blocks: the mark's files at
# most, access.npy (uint8) and the masks' bits (in the pass the bits and the regions' tables): 1.38 B measured, 1.83
# in a made-up worst case of the pass
ACCESS_DISK_BYTES = 2
# The lines: the largest per-line peak of a search's process tree with a margin. Measured 2026-11-15 (the line-volume
# task, part 5.1; docs/performance.md, "The memory constant"): full searches of 0.7-3.5 million lines, one at a time
# on this PC, the process tree sampled every 0.2 s, 7 cores and a compute slot's tiles. The peak is step 5, while
# saving's children write the text files: they memory-map the same hand-over files (about 220 B a line), so the
# working sets summed count those pages once per child (595 MiB + 1 063 B a line, as part P4's 1 082 B), a container
# once (inferred, not measured on Linux). Counted as the unique sets of the processes (USS) plus the hand-over files
# once (tools/perf_slot_memory.py): 399 MiB + 440 B a line without the square rule (438-470 B a line between runs),
# 649-762 B a kept line with it (its kept lines carry a larger hand-over and more representatives' profiles per line),
# so 900 B. The store (linestore.write, after the children) moves no peak. With the square rule step 3 holds the
# reducer's rows: 181-287 B a row measured, at most 1.275 rows a kept line, below a kept line's cost. The fixed part
# (the process, its imports: about 0.4 GB) is not in memory_needed. Before, by the traced heap of one process
# (tools/perf_lines_memory.py, 2026-11-01): steps 3-5 at most 389 B a line, so 450. Since store wave 4 (2026-11-17)
# step 5 writes no text files and starts no children (saving.py is gone): the peak can only be lower, so the
# constant stays (it may refuse a little early, never too late) until it is measured again. Measured again 2026-12-09
# (the search-limits task; docs/performance.md, "The memory a kept line takes"), the unique sets summed, single runs:
# the slopes between two runs of a pair, on Windows 361-383 B a line without the square rule (a fit of 191 MiB +
# 356 B), 590 and 870 B a kept line with it (541 and 546 outside mapping.view_columns; a fit of 421 MiB + 573 B); in
# a Linux container shaped as the worker's, one pair each, 360 B without the rule and 835 B with it (740 outside
# view_columns). By the reading of 2026-12-06 (the peak above step 2's peak, a kept line) Windows' rule runs read at
# most 640 B, the Linux container's two rule runs 979 and 881 B; read against the unique sets at step 2's END they
# give 992 and 973 B there (on Windows up to 1 057 B, on the 2026-12-06 circle). The whole peaks of the two Linux
# rule runs lay 0.07-0.12 GiB above memory_needed, less than the process's own start (the fixed part, left out by
# design). Whether Linux's glibc keeps the heap after step 3 is inferred, not measured apart. So 1 000 B, the user's
# choice of 2026-12-09 (900 from 2026-11-15): it covers the largest reading of the 2026-12-06 way
LINE_BYTES = 1000
# The sectors of a run's spots at saving (mapping.view_columns): Ward's clustering (grouping.ward_linkage, SciPy's
# linkage computed in place) holds the condensed distances of every pair of at most mapping.SECTOR_WARD_SPOTS spots,
# about this many bytes times the spots squared (8 B a pair, n²/2 pairs). Measured 2026-12-06 (docs/performance.md,
# "The sectors' term"): an extra peak of 401.1 MB at 10 000 spots, 100.3-100.4 MB at 5 000 and 16.1 MB at 2 000,
# each a little above 4 B times the spots squared (400, 100 and 16 MB; the excess is there with pdist alone, not
# placed further); counted as 4, the user's choice of 2026-12-06 (SciPy's linkage with its copy of the distances: 8,
# its measured 802.2 MB likewise a little above). memory_needed counts it by the lines (a run has at most as many spots
# as lines): WARD_SPOT_BYTES x min(lines, SECTOR_WARD_SPOTS)², at most 0.37 GiB
WARD_SPOT_BYTES = 4
# A profile takes up to PROFILE_POINTS points (its max_points, the anchors and the smallest
# clearances): as lists of Python floats (helpers.line_profile) 64-100 B per point; as arrays
# (lineprofiles.line_profiles, wave 3) 51-77 B per point at the peak of computing them, 21-30 B
# held. Kept at 100 B (30 % over the peak): CIRCLE_PROFILES_BYTES / PROFILE_POINT_BYTES (5
# million points) decides which circles keep every profile, so the two change only together
PROFILE_POINT_BYTES = 100
PROFILE_POINTS = 203
# A circle keeps the profile of every line (the map opened from disk shows each) while they take
# at most this; above, only the representatives' as an area does (a map served by the app computes
# the others when they are opened): about 26 000 lines of 1 m at most, R9's 85 671 at 5 m
CIRCLE_PROFILES_BYTES = 500e6
# The size of a search before its pairs (docs/line-volume/spec-search.md section 2): where the early check
# checks (_samples: the web worker's line limit or a compute slot's memory; never the command line), the lines
# are estimated after step 2 from a sample of this share of every tile core's units (sample_estimate: the
# anchors with an open direction, or with the square rule its squares, counting the lines kept), and the search
# is refused at once over REFUSE_FACTOR times a limit, goes on with a note that it is close from ACCEPT_FACTOR
# times it (_estimate_check). Measured in the line-volume task, 5 seeds a case, the production kernel (parts P4
# and M2): at 2 % the cases of a million lines or more within x1.34 (anchors, the lines found) and x1.19 (squares,
# the lines kept), the band wrong for 1 estimate of 390 and 0 of 485; the user chose 2 % (2026-11-15)
SAMPLE_FRACTION = 0.02
REFUSE_FACTOR = 1.25
ACCEPT_FACTOR = 0.8
# Tiles of large areas: the grids of one tile may use this share of the free memory (the rest
# is for the lines of the tiles, which _check_lines refuses over the budget)
TILE_MEMORY_SHARE = 0.5
# A tile (its core with the overlap) has at most this many pixels whatever the memory: a PC
# with much memory would otherwise take one tile of hundreds of Mpx, whose grids alone hold
# gigabytes, to save little work (the overlap's share of a tile falls slowly once the core is a
# few overlaps wide: a 7 000 m core with 1 302 m of overlap, 92 Mpx at 1 m, computes 1.9 pixels
# per pixel of the core; 14 000 m, 280 Mpx, 1.4). A tile of 100 Mpx holds about 3.2 GB of grids
# at the 32 B per pixel measured (the user's choice of 2026-11-03 over 64 Mpx)
TILE_PX_MAX = 100e6
DOWNLOAD_MB_PER_S = 5  # for the time estimate of area searches
MAX_MEASURED_PX = 6000  # the longest line measured on the map, in pixels (profile_of_line builds a square grid around it)
# The terrain of the 3D view around a line (patch_of_line, docs/3d-view-contract.md): PATCH_BLOCK·n + 1
# samples on a side (the page meshes it in chunks of Martini(513)), at least PATCH_SIDE_MIN metres and
# the line's length + PATCH_SIDE_MARGIN; at most MAX_MEASURED_PX (the quick lane's largest grid)
PATCH_BLOCK = 512
PATCH_SIDE_MIN = 1536
PATCH_SIDE_MARGIN = 500
PATCH_NO_DATA = -32768  # the int16 value of a sample without data
# The uncertain shore (sources.filling.shore_segments) of a search this long or longer gets a warning
SHORE_WARN_M = 100
SHORE_FILE = "shore.json"  # a tiled search's shore in its run folder (search_lines: resuming keeps it)
# The fallbacks' share of the search area's land (sources.filling.terrain_origins) from which a search warns
FALLBACK_WARN_SHARE = 0.10
ORIGINS_FILE = "terrain_sources.json"  # a tiled search's terrain_origins in its run folder (as SHORE_FILE)
# A tiled search's record of the data used (src.used_data after step 1: run.json's "data" and credits) in its run
# folder, written whole (_keep_used): read back by a resumed search that has no tile left (search_lines), and
# compared with the record of a session with tiles left ({"data", "mixed"}: run.json's identity "mixed", C6)
USED_FILE = "data_used.json"
PATCH_ROWS = 512  # rows encoded at a time (float64 temporaries of a block only)
# The reach of a fixed anchor (reach_of_anchor, docs/3d-view-contract.md, "/api/reach"): every sample of the
# patch is a target while at most REACH_FULL_TARGETS lie within the run's limits, else every second one;
# the numba kernel on REACH_THREADS threads, REACH_PART targets at a time; clearances in steps of
# REACH_QUANTUM metres in the low 7 bits of a byte, the high bit set for a line over trees or buildings
REACH_FULL_TARGETS = 300_000
REACH_THREADS = 2
REACH_PART = 1 << 18
REACH_QUANTUM = 0.5
REACH_STEPS_MAX = 127
REACH_TREES = 0x80
REACH_ROWS = 256  # lattice rows whose limits are tested at a time
# The trees and buildings of the 3D view (canopy_of_line): the obstacle surface less the terrain, in steps of
# CANOPY_QUANTUM metres (a byte), nothing below CANOPY_MIN_HEIGHT
CANOPY_QUANTUM = 0.5
CANOPY_MIN_HEIGHT = 1.0
# The memory a download phase's process takes at its peak (slot_memory keeps it free for each
# download slot): measured 2026-10-31 at 120 MiB after the imports, 240-400 MiB when it downloads
# (Montserrat at 1 m, 2 WCS tiles of 32 MB per layer; El Capitan, 3DEP blocks), and GDAL's cache of
# ranges that the layers reading range by range fill (sources.net.RANGE_CACHE_BYTES)
DOWNLOAD_PROCESS_BYTES = 512 * 2 ** 20 + 256 * 2 ** 20
CGROUP_ROOT = "/sys/fs/cgroup"  # cgroup v2 of this process inside a container (its own namespace)

OnEvent = Callable[[str, str], None]
Confirm = Callable[[str, str], bool]


class SearchError(messages.Coded, Exception):
    """The search cannot go on; the message is meant for the user: str() the command line's (option
    names), with a code the web page's text from the catalogue (messages.Coded: "error.<code>")."""

    def __init__(self, text: str, code: Optional[str] = None, **params):
        super().__init__(text)
        self.code, self.params = code, params

    @classmethod
    def of(cls, error: BaseException, text: Optional[str] = None, code: Optional[str] = None,
           **params) -> "SearchError":
        """A SearchError from another error: its code and parameters if it has them (a UserError of
        params.py, area.py, settings.py), else `code` and `params`; the text `text` or the error's."""
        inner = messages.user_error(error)
        if inner is not None and inner.code:
            code, params = inner.code, inner.params
        return cls(text if text is not None else cache.clean_error(error), code, **params)


@dataclass
class Paths:
    """The data folder (see cache.py) and the work folder of this search."""
    data: str
    work: str

    @property
    def cache(self) -> str:
        return os.path.join(self.data, "cache")

    @property
    def runs(self) -> str:
        return os.path.join(self.data, "runs")


@dataclass
class Plan:
    params: SearchParams
    paths: Paths
    area: ar.Area
    source: src.Source
    grid: gd.Grid
    resolution: float
    group_distance: float
    nmpt: Optional[str]
    rigging: sg.Rigging
    layers: List[src.Layer]
    emit: OnEvent
    crs: str
    center_xy: tuple
    limits: Optional["Limits"] = None  # what the web worker allows; None: no limits
    # Large areas: (core bounds, tile grid) per tile, with cores of tile_core metres; None: one grid
    tiles: Optional[List[Tuple[tuple, gd.Grid]]] = None
    tile_core: Optional[float] = None
    tile_label: str = ""  # "Tile 3/15 · " while a tile of a large area is computed
    # A tile's plan: the grid of the whole search (the world water polygons are read once for it)
    search_grid: Optional[gd.Grid] = None
    owner: Optional[int] = None  # the user of the web app's job (None: the local app, the command line)
    # The memory the search may use (_check_lines): its compute slot's budget, or the memory free
    # when a search with limits was planned; None: not checked
    memory: Optional[int] = None
    # The compute slot's budget as plan_search was given it (its `memory`; None: none given, the command line and a
    # worker with one compute slot): a kept tile size of a tiled run over what it allows is not taken up (_open_run)
    budget: Optional[int] = None
    # Stop checking the pairs found at the limit of lines or of the memory (_early_check):
    # Limits.lines_early_stop of the server, also for a user without limits (the web worker sets it)
    early_stop: bool = True
    # Rewrite the runs folder's list (runs.write_index: runs.js) after saving the run: not on the
    # public site (the web worker clears it), where nothing reads it (web.py makes each user's
    # runs.js) and it grows with every run of the site
    index_runs: bool = True
    # The counts of the line search (jobs.FUNNEL_STEPS) added by _lines and find_valid_lines; the
    # tiles get the same dict (dataclasses.replace), so it sums over them. A tile of a resumed search
    # that was saved already adds nothing
    funnel: Dict[str, int] = field(default_factory=dict)
    # How obstacles are told from the terrain's own rock (obstacles.RULE, recorded in run.json);
    # None: the surface model as it is (no surface model, a source without the rule, runs before it)
    obstacles: Optional[Dict] = None
    # Whether the grid may hold a border of the source's data (Source.neighbours fill the gaps
    # there): the country layer sets False for a tile whose grid lies inside the country's outline,
    # whose area mask is then full without burning the outline and whose coverage is not counted
    # (prepare_data in strips)
    border: bool = True
    # The count mode across a border (the country layer's border tiles, count_tile; docs/country-precompute/
    # contract.md section 6, "The borders"): the metres beyond the area's outline within which anchors on a
    # neighbour's data or the source's own data pair with the anchors inside (Data.partner); None: off, every
    # anchor inside the outline (the search, a study area, a tile inside the country)
    partners: Optional[float] = None
    # The declared neighbours' territories in the plan's CRS (sources.filling.Territory: country.py's
    # neighbours.geojson, read once per worker): which one a partner pixel lies in names its partner
    # (resolve_partners); None or []: every partner PARTNER_UNKNOWN (a source without neighbours)
    territories: Optional[List] = None
    # The access mark asked (--access) but left out (_check_access): "memory", the search's grid too wide for the
    # access grid even in its smallest blocks; the run records it (run.json's and the heads' "access_skipped").
    # None: the mark made, or not asked
    access_skipped: Optional[str] = None
    # The source choice's coded notes ([{"code", "params"}]: sources.choose.Reason.warning, today only
    # lidar_survey_not_read), stored with the run (run.json's and the head's "source_notes"); a web job's compute phase
    # gets them from its download phase (jobs.run_phase: source_notes.json, as the tile size)
    source_notes: List[Dict] = field(default_factory=list)
    # A stack's lower member that cannot be read in step 1's download (sources/layers/stack.py; OPR in usa): False
    # (a search, a job, a profile: the user's "Go on, as today", one printed line), True (the country layer's tile:
    # "The tile fails", LowerNotRead raised, the count's attempts and `country run --retry-failed`)
    lower_fails: bool = False

    @property
    def access_on(self) -> bool:
        """Whether this search marks the anchors' access: --access and not left out (Plan.access_skipped)."""
        return bool(self.params.access) and self.access_skipped is None

    @property
    def end_zone(self) -> float:
        """The no-fall zone at the ends, metres (--end-zone; 0: off): helpers.end_zone_rule."""
        return float(self.params.end_zone)

    @property
    def lift(self) -> float:
        """The A-frames' height at both anchors, metres (--anchor-lift; 0: none)."""
        return float(self.params.anchor_lift)

    @property
    def square(self) -> float:
        """The side of the anchor squares of the square rule, metres (--same-line-square on this
        resolution: samelines.side; 0: off, every line is kept)."""
        p = self.params
        return samelines.side(p.same_line_square, self.resolution) if p.same_line_square else 0.0


STEPS = 5


def _step(plan: Plan, n: int, title: str):
    """Start a step of the search: a message, and the step the progress bars belong to."""
    plan.emit("info", f"\nStep {n}: {title[0].upper() + title[1:]}...")
    progress.set_step(f"{plan.tile_label}Step {n}/{STEPS}: {title}")


@dataclass
class Estimate:
    download_mb: float
    work_gb: float
    reasons: List[str] = field(default_factory=list)  # why the run looks expensive
    # download_mb a lower bound: a stack's lower member's part not known (sources/layers/stack.py AtLeast); the
    # refusals then say "at least" (check_estimate, jobs.py's daily limit: the user's answer of 2026-11-29)
    at_least: bool = False


@dataclass
class Data:
    """Step 1 results: memory-mapped grids in the work folder."""
    elevation: np.ndarray
    surface: Optional[np.ndarray]
    water: Optional[np.ndarray]
    filled: Optional[np.ndarray]
    slope: Optional[np.ndarray]
    # Pixels filled from the national data of a neighbour (Source.neighbours): not "filled gaps"
    # of less precise data (filled), but a seam of two surveys where they meet
    joined: Optional[np.ndarray] = None
    # The search area on the grid (plan.area.mask(grid), computed once in step 1); None: computed
    # where needed
    mask: Optional[np.ndarray] = None
    # The heights of the land with data of the search area (of a tile's core), hypsometry.py
    terrain: Optional[hy.Histogram] = None
    # The area of a tiled search (prepare_data(strips=True) with plan.tiles): the histogram of
    # each tile's core, in the order of plan.tiles (terrain is their sum)
    tile_terrain: Optional[List[hy.Histogram]] = None
    # The filled gaps and the shore faces taken from the surface model (sources.filling.fill_shore_from_surface):
    # what a line's filled_m counts. The faces are no seam (filled): the anchors at a cliff's top edge stand
    # right next to its face, and the surface model is the terrain's own survey there
    covered: Optional[np.ndarray] = None

    def filled_pixels(self) -> Optional[np.ndarray]:
        """The pixels of filled data a line's filled_m counts: the gaps and the shore faces."""
        return self.covered if self.covered is not None else self.filled
    # The uncertain shore (sources.filling.shore_segments): the segments for the run's files
    # (prepare_data(shore="segments")), or the kinds on the grid for the 3D view's patch
    # (shore="kinds", uint8 memory-mapped); None without water filling or when not asked
    shore: Optional[Dict] = None
    shore_kinds: Optional[np.ndarray] = None
    # Where the terrain of the search area's land came from (sources.filling.terrain_origins): the source's
    # own data, the neighbours', the fallbacks' with their regions; None when nothing was filled or not counted
    terrain_sources: Optional[Dict] = None
    # The count mode across a border (Plan.partners): the partner of each pixel, uint8 memory-mapped
    # (sources.filling.resolve_partners: 0 inside the outline, beyond the reach and on the pixels of no
    # partner, 1-6 a neighbour of Source.neighbours, 7 the source's own data where none's boxes reach);
    # the anchors where it is not 0 pair only with the anchors inside. None: Plan.partners off
    partner: Optional[np.ndarray] = None
    # The access mark (--access, access.py): every pixel's answer (uint8: access.CANNOT 0 "hard access", UNSURE 1
    # "cannot tell", CAN 2 "can walk"), computed once on the whole search grid (_access_grid; a tile takes its
    # window, _tile_data); None: the option off
    access: Optional[np.ndarray] = None


@dataclass
class Lines:
    """Steps 2-4 results: every valid line (with the profiles it keeps) and the groups ("spots")."""
    results: sh.LineTable
    spot_groups: mp.Groups
    # The terrain of the whole search area (hypsometry.statistics), None when not known
    terrain: Optional[Dict] = None
    # The uncertain shore of the whole search area (sources.filling.shore_segments), None when not known
    shore: Optional[Dict] = None
    # Where the terrain of the search area's land came from (sources.filling.terrain_origins), None when not known
    terrain_sources: Optional[Dict] = None


@dataclass
class Result:
    results: sh.LineTable
    spot_groups: mp.Groups
    meta: Dict
    run: Dict
    map_path: Optional[str]


def _print(kind: str, text: str):
    print(text)


def plan_search(params: SearchParams, paths: Paths, on_event: Optional[OnEvent] = None,
                with_margin: bool = True, limits: Optional[Limits] = None, memory: Optional[int] = None,
                tiled: bool = True, reach: bool = False, source_id: Optional[str] = None) -> Plan:
    """Choose the source and the grid, and describe the search. The grid covers the area
    and _margin around it, unless with_margin is False (a profile needs no anchor values).
    With limits, a search over them is refused (SearchError) before anything costly.
    `memory`: the bytes this search may use (a compute slot of the web worker: slot_memory),
    for its tiles and Plan.memory, with or without limits; None: the memory free now (with
    limits; without them Plan.memory stays None). tiled=False: an area gets no tiles (its grid
    has its area_shape; the country layer cuts it into fixed_tiles itself).
    reach: the first planning of a search (the command line's, a web job's download phase) and an
    estimate also ask whether the project's data server answers (choose_source(reach=True): a source whose
    copy does not answer is unavailable now); every other planning never does. source_id: the source a
    job's first phase chose (jobs.source), which a later phase takes as named instead of choosing again;
    params.source stays as the user gave it (the search's hash, a tiled area's resume, run.json). Ignored
    with an elevation file; None chooses as before."""
    emit = on_event or _print
    src.used_data.clear()  # several searches may run in one process
    cache.check_layout(paths.cache)
    _check_params(limits, params)
    region_km2 = limits.region_km2_max if limits else None
    if params.area is not None or params.geometry is not None:
        try:
            if params.geometry is not None:  # drawn or uploaded in the web app
                area = ar.from_geometry(params.geometry, params.buffer, params.within, paths.cache, region_km2)
            else:
                area = ar.from_spec(params.area, params.buffer, params.within, paths.cache, params.max_length,
                                    region_km2)
        except (ValueError, requests.RequestException) as e:
            raise SearchError.of(e, f"Area: {cache.clean_error(e)}", "area_failed", reason=cache.clean_error(e))
        if limits and limits.area_km2_max and ar.size_km2(area.geometry) > limits.area_km2_max:
            km2 = ar.size_km2(area.geometry)
            raise SearchError(f"The area covers {km2:.1f} km², at most "
                              f"{limits.area_km2_max:g} km² on this site: draw a smaller one, or a smaller --buffer",
                              "area_too_large", km2=round(km2, 1), max=limits.area_km2_max)
        center_lat, center_lon = area.center
    else:
        if params.lat is not None:
            center_lat, center_lon = params.lat, params.lon
        else:
            center_lat, center_lon = mp.pl1992_to_wgs84(params.easting, params.northing)
        area = ar.Circle(center_lat, center_lon, params.radius)
        km2 = math.pi * params.radius ** 2 / 1e6
        if limits and limits.area_km2_max and km2 > limits.area_km2_max:
            raise SearchError(f"The circle covers {km2:.1f} km², at most {limits.area_km2_max:g} km² on this site: "
                              f"a smaller --radius", "circle_too_large", km2=round(km2, 1), max=limits.area_km2_max)
    _check_box(limits, *_area_box(area))  # before the source is chosen (its country) and any data

    chosen = source_id if source_id in src.SOURCES and not params.elevation_file else None
    try:
        # shape: the search's own circle or area, which auto asks of a source with data_in_extent (alaska)
        # instead of 2 km around the centre
        source, reason = src.choose_source(chosen or params.source, center_lat, center_lon, paths.cache,
                                           params.elevation_file, params.surface_file, reach=reach and not chosen,
                                           shape=area.shape_wgs84())
    except ValueError as e:
        raise SearchError.of(e, code="no_source", reason=cache.clean_error(e))
    if chosen:
        reason = "chosen when the search started"
    src.OpenTopographyTiles.api_key = params.opentopo_key
    nmpt = params.nmpt_mode
    if nmpt and source.nmpt is None:
        emit("info", f"Note: {source.name} has no surface model (trees/buildings), NMPT check is off")
        nmpt = None
    resolution = params.resolution or source.default_resolution
    # the slope threshold not given: the default of this grid (45°, 35° at 30 m); every reader from here on (the
    # limits, the printed line, step 2, the advice, run.json, the hash) sees the number
    params = pm.with_slope(params, resolution)
    _check_params(limits, params, resolution)  # the source's resolution when none was given
    group_distance = params.group_distance or max(20.0, 2 * resolution)
    native = source.nmt.native_res
    if isinstance(source.nmt, src.WcsTiles) and source.nmt.fetch_res is None and resolution < native:
        raise SearchError(f"--resolution cannot be finer than the {source.name} data ({native:g} m)",
                          "resolution_finer_than_data", source=source.name, native=native)

    crs = source.working_crs(center_lat, center_lon)
    x, y = ar._to(crs)(center_lon, center_lat)
    margin = _margin(params, resolution) if with_margin else 0.0
    left, bottom, right, top = area.bounds(crs)
    grid = gd.make_grid((left - margin, bottom - margin, right + margin, top + margin), resolution, crs,
                        source.grid_origin)
    if limits and limits.bbox_km_max:  # the box the data, the indexes and OpenStreetMap are asked for
        from rasterio.warp import transform_bounds
        _check_box(limits, *transform_bounds(crs, "EPSG:4326", *grid.bounds))
    tiles = core = None
    max_px = limits.grid_mpx_max * 1e6 if limits and limits.grid_mpx_max else None
    if isinstance(area, ar.Polygon):
        grid.area_shape = ar.project(area.geometry, "EPSG:4326", crs)
        if tiled:
            if limits:  # the whole grid first: its advice fits a wide box, the tiles' does not
                _check_box_grid(grid, limits)
            core = tile_core_size(params, resolution, max_px, memory)
            if limits:
                _check_tiles(grid, params, resolution, core, limits)
            tiles = _tiles(grid, params, resolution, source.grid_origin, core)
    elif max_px and grid.width * grid.height > max_px:
        mpx = math.ceil(grid.width * grid.height / 1e6)  # rounded up: a refused grid never reads at its limit
        raise SearchError(f"The grid would have {mpx} million pixels, at most "
                          f"{limits.grid_mpx_max:g} million on this site: a smaller --radius or a coarser "
                          f"--resolution", "circle_grid_too_large", mpx=mpx, max=limits.grid_mpx_max)
    rigging = sg.Rigging(params.pretension, params.stretch, params.webbing_weight,
                         params.athlete_mass, params.fall_zone)
    layers = [source.nmt] + ([source.nmpt] if nmpt else [])

    lines = ["=" * 60, "Find-a-Line - Highline Location Finder", "=" * 60,
             f"Centre: {center_lat:.6f}, {center_lon:.6f} (WGS84) / E {x:.0f}, N {y:.0f} ({crs})",
             f"Data: {source.name} ({reason}) - {source.description}"]
    if source.note:
        lines.append(f"Note: {src.dated(source.note, datetime.now().year)}")  # the year of a run made now
    if isinstance(area, ar.Circle):
        lines.append(f"Radius: {params.radius:.0f}m, resolution: {resolution:g}m ({grid.width} x {grid.height} px)")
    else:
        lines.append(f"Area: {_area_text(params, getattr(area, 'names', None))}, {ar.size_km2(area.geometry):.2f} km², "
                     f"resolution: {resolution:g}m ({grid.width} x {grid.height} px, "
                     + (f"{len(tiles)} tiles)" if tiles else "one grid)"))
    if resolution < native * 0.99:
        lines.append(f"Note: the resolution is finer than the data ({native:g} m), which is interpolated")
    lines += [f"Length constraints: {params.min_length:g}m - {params.max_length:g}m",
              f"Anchor height difference: at most {params.max_anchor_diff:g}% of the length "
              f"and {params.max_anchor_diff_m:g}m",
              f"Slope threshold: {params.slope_threshold:g} degrees"]
    lo, hi = params.min_elevation, params.max_elevation
    if lo is not None and hi is not None:
        lines.append(f"Anchor elevation: {lo:g}–{hi:g} m a.s.l.")
    elif lo is not None:
        lines.append(f"Anchor elevation: at least {lo:g} m a.s.l.")
    elif hi is not None:
        lines.append(f"Anchor elevation: at most {hi:g} m a.s.l.")
    lines.append(f"NMPT (trees/buildings): {nmpt or 'not used'}")
    if params.model == "sag":
        lines.append(f"Clearance model: sag estimator ({params.pretension:g} kN, {params.stretch:g}% @ 10 kN, "
                     f"{params.webbing_weight:g} g/m, athlete {params.athlete_mass:g} kg, "
                     f"fall zone {params.fall_zone:g} m)")
    else:
        lines.append("Clearance model: maximum elevation formula")
    if params.end_zone or params.anchor_lift:  # unset: the lines of before
        lines.append(f"Ends: no-fall zone {params.end_zone:g} m, A-frames {params.anchor_lift:g} m")
    lines.append("=" * 60)
    for line in lines:
        emit("info", line)
    for note in getattr(area, "notes", []):
        emit("warning", note)
    if getattr(reason, "warning", None):  # the source choice's own (sources.choose.Reason: Alaska's survey not read)
        emit("warning", reason.warning)
    plan = Plan(params, paths, area, source, grid, resolution, group_distance, nmpt, rigging, layers,
                emit, crs, (x, y), limits, tiles, core,
                memory=memory if memory is not None else available_memory() if limits else None, budget=memory,
                early_stop=limits.lines_early_stop if limits else True,
                obstacles=dict(obstacles.RULE) if nmpt and source.obstacles and obstacles.RULE else None)
    # stored with the run (save_run); a later phase of a job is given them (jobs.run_phase)
    plan.source_notes = [dict(n) for n in getattr(reason, "notes", [])]
    _check_access(plan)
    return plan


def _check_params(limits: Optional[Limits], params: SearchParams, resolution: Optional[float] = None):
    """The bounds of the request values again (the web checks them first): the worker refuses a
    request that skipped them (Limits.check_params, on the validated values)."""
    if limits:
        try:
            limits.check_params(params, resolution, allowed=False, min_resolution=src.MIN_RESOLUTION)
        except ValueError as e:
            raise SearchError.of(e, str(e))


def _area_box(area: ar.Area) -> Tuple[float, float, float, float]:
    """(west, south, east, north) of an area in degrees (a circle's from its radius)."""
    if isinstance(area, ar.Circle):
        lat, lon = area.center
        dlat = area.radius / 111320
        dlon = dlat / max(math.cos(math.radians(min(abs(lat) + dlat, 89.9))), 0.01)
        return lon - dlon, lat - dlat, lon + dlon, lat + dlat
    return area.geometry.bounds


def _check_box(limits: Optional[Limits], west: float, south: float, east: float, north: float):
    """Refuse a search whose bounding box (WGS84) has a side over Limits.bbox_km_max: two small
    areas far apart, a huge circle. Data, sheet indexes and Overpass are asked over the box."""
    if not limits or not limits.bbox_km_max:
        return
    lat = 0.0 if south <= 0 <= north else min(abs(south), abs(north))  # where the box is widest
    width = (east - west) * 111.32 * math.cos(math.radians(lat))
    height = (north - south) * 110.57
    if max(width, height) > limits.bbox_km_max:
        # a side over the limit rounded up, so it never reads at the limit; a side within it rounded, never above
        # the limit (a fractional one: 74.55 reads 74 under 74.6)
        width, height = (math.ceil(km) if km > limits.bbox_km_max else min(round(km), math.floor(limits.bbox_km_max))
                         for km in (width, height))
        raise SearchError(f"The search spans {width} × {height} km (its bounding box), at most "
                          f"{limits.bbox_km_max:g} km on a side on this site: a smaller area, or areas far apart "
                          f"as separate searches", "box_too_large", width=width, height=height,
                          max=limits.bbox_km_max)


def _check_box_grid(grid: gd.Grid, limits: Limits):
    """Refuse an area whose whole grid (its bounding box at the resolution, with the margin) has more
    pixels than Limits.box_mpx_max: step 1 of a tiled search holds and writes that grid, its empty
    parts too, whatever the tiles."""
    pixels = grid.width * grid.height
    if limits.box_mpx_max and pixels > limits.box_mpx_max * 1e6:
        mpx = math.ceil(pixels / 1e6)  # rounded up: a refused grid never reads at its limit
        raise SearchError(f"The box around the area would have {mpx} million pixels with its margin, at most "
                          f"{limits.box_mpx_max:g} million on this site: search parts of it one by one, or a coarser "
                          f"--resolution", "box_grid_too_large", mpx=mpx, max=limits.box_mpx_max)


def _check_tiles(grid: gd.Grid, params: SearchParams, res: float, core: float, limits: Limits):
    """Refuse an area whose tiles (with their overlap) would be over the pixel limit, or that would
    take more tiles than allowed; the tiles over the bounding box are counted, before _tiles. An
    area within one core is one grid (_tiles): its own pixels count."""
    margin = _margin(params, res)
    width, height = grid.width * res - 2 * margin, grid.height * res - 2 * margin
    count = 1 if max(width, height) <= core else math.ceil(width / core) * math.ceil(height / core)
    side = (core + 2 * _overlap(params, res)) / res
    pixels = grid.width * grid.height if count == 1 else side * side
    if limits.grid_mpx_max and pixels > limits.grid_mpx_max * 1e6:
        mpx = math.ceil(pixels / 1e6)  # rounded up: a refused grid never reads at its limit
        raise SearchError(f"A {'grid' if count == 1 else 'tile'} would have {mpx} million pixels with "
                          f"its overlap, at most {limits.grid_mpx_max:g} million on this site: a shorter "
                          f"--max-length, a smaller --prominence-span or a coarser --resolution", "grid_too_large",
                          mpx=mpx, max=limits.grid_mpx_max)
    if limits.tiles_max and count > limits.tiles_max:
        raise SearchError(f"The area spans {count} tiles of {core:g} m, at most {limits.tiles_max} on this site: "
                          f"a smaller area, a shorter --max-length, a smaller --prominence-span or a coarser "
                          f"--resolution", "too_many_tiles", n=count, max=limits.tiles_max)


def check_estimate(plan: Plan, estimate: Estimate):
    """Refuse a search whose download is over the limit of plan.limits."""
    limits = plan.limits
    if limits and limits.download_mb_max and estimate.download_mb > limits.download_mb_max:
        about = "At least" if estimate.at_least else "About"
        raise SearchError(f"{about} {estimate.download_mb:.0f} MB to download, at most {limits.download_mb_max:g} MB "
                          f"on this site: a smaller area or a coarser --resolution (or --nmpt off)",
                          "download_too_large_at_least" if estimate.at_least else "download_too_large",
                          mb=round(estimate.download_mb), max=limits.download_mb_max)


def _area_text(params: SearchParams, names: Optional[Dict[str, str]] = None) -> str:
    """E.g. "coast ±100 m within osm:Gozo", "osm:Gozo", "area.geojson", "drawn area". An OSM object picked by its type
    and id shows as "osm:<its name>" (osm.area_text; names: the area's Polygon.names, its lookups' names)."""
    a, names = params.area, names or {}
    if params.geometry is not None:
        text = ar.DRAWN
    elif a in ("coast", "cliffs"):
        text = f"{a} ±{params.buffer:g} m"
    else:
        text = osm.area_text(a, names.get(a)) if a.startswith("osm:") else os.path.basename(a)
    return text + (f" within {osm.area_text(params.within, names.get(params.within))}" if params.within else "")


def _margin(params: SearchParams, res: float) -> float:
    """Terrain around the anchors that their prominence and drop look at (terrain.py):
    the grid covers this much around the area, so the values do not depend on its edge."""
    return math.ceil(max(params.prominence_span, params.drop_radius) / res) * res


def _overlap(params: SearchParams, res: float) -> float:
    """Margin around a tile core: the longest line, the terrain around its far anchor
    (_margin), plus pixels for the slope at the edge."""
    return math.ceil(params.max_length / res) * res + _margin(params, res) + 2 * res


@dataclass
class CgroupLimits:
    """What a container (cgroup v2; v1's CPU quota) lets this process use; None: no limit."""
    memory: Optional[int] = None  # bytes still free below memory.max
    cpus: Optional[int] = None  # CPUs the quota of cpu.max (or v1's cpu.cfs_quota_us) and the affinity allow


def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="ascii") as f:
            return f.read().strip()
    except (OSError, ValueError):
        return None


def _v1_quota(root: str) -> Optional[str]:
    """cgroup v1's CPU quota as v2's cpu.max would say it ("<quota> <period>"), or None: no v1 quota found, or none
    set (-1 or 0)."""
    for folder in ("cpu", "cpu,cpuacct"):
        quota = _read(os.path.join(root, folder, "cpu.cfs_quota_us"))
        period = _read(os.path.join(root, folder, "cpu.cfs_period_us"))
        if quota is None or period is None:
            continue
        try:
            if int(quota) <= 0 or int(period) <= 0:
                return None
        except ValueError:
            return None
        return f"{quota} {period}"
    return None


def cgroup_limits(root: Optional[str] = None) -> CgroupLimits:
    """Memory and CPU limits of a container (Docker's mem_limit and cpus), from the
    cgroup v2 files under root. Where v2's cpu.max is absent, the CPU quota of cgroup v1
    (cpu.cfs_quota_us over cpu.cfs_period_us in root's cpu or cpu,cpuacct folder; -1 or 0:
    none), rounded as v2's; v1's memory files are not read, so its memory stays None.
    Missing files (Windows, macOS, no container) or "max" mean no limit; nothing changes
    outside a container then."""
    root = root or CGROUP_ROOT
    limits = CgroupLimits()
    limit, used = _read(os.path.join(root, "memory.max")), _read(os.path.join(root, "memory.current"))
    if limit and limit != "max" and used:
        try:
            used_bytes = int(used)
            # The page cache that may be dropped counts as free, as in docker stats
            for line in (_read(os.path.join(root, "memory.stat")) or "").splitlines():
                key, _, value = line.partition(" ")
                if key == "inactive_file":
                    used_bytes -= int(value)
            limits.memory = max(0, int(limit) - max(0, used_bytes))
        except ValueError:
            pass
    quota = (_read(os.path.join(root, "cpu.max")) or _v1_quota(root) or "max").split()
    if quota[0] != "max":
        try:
            period = int(quota[1]) if len(quota) > 1 else 100000
            limits.cpus = max(1, math.ceil(int(quota[0]) / period))
        except ValueError:
            pass
    if hasattr(os, "sched_getaffinity") and limits.cpus is not None:
        limits.cpus = min(limits.cpus, len(os.sched_getaffinity(0)))
    return limits


def memory_needed(pixels: float, lines: float, profile_points: float = 0) -> float:
    """Bytes a search needs for grids of this many pixels, this many lines and profiles of this
    many points in all: a tile's grids (steps 1-3), its lines and those of the tiles done already
    at their process tree's peak (step 5's saving, LINE_BYTES), a circle's profiles of every line,
    and Ward's clustering of the run's spots into sectors at saving (WARD_SPOT_BYTES times the
    square of min(lines, mapping.SECTOR_WARD_SPOTS): the spots are at most the lines). With no lines
    only the grids (the quick lane's reserve of slot_memory, the tiles' side). The process itself
    (its imports, about 0.4 GB) is not counted. lines_fitting is its only inversion."""
    spots = min(lines, mp.SECTOR_WARD_SPOTS)
    return (pixels * PIXEL_BYTES + lines * LINE_BYTES + profile_points * PROFILE_POINT_BYTES
            + WARD_SPOT_BYTES * spots ** 2)


def lines_fitting(memory: float, pixels: float = 0, points_per_line: float = 0) -> int:
    """The most lines that fit into `memory` bytes with grids of this many pixels and profiles of
    this many points a line (a circle's mean profile; 0: none), as memory_needed counts them, the
    sectors' term included: the n with need(n) <= memory < need(n + 1), need(n) =
    memory_needed(pixels, n, n * points_per_line); 0 when not even one line fits. The "fits" of the
    refusals and of memory_warning: the only inversion of memory_needed."""
    def need(n: int) -> float:
        return memory_needed(pixels, n, n * points_per_line)

    if need(1) > memory:
        return 0
    rest = memory - pixels * PIXEL_BYTES
    line_bytes = LINE_BYTES + points_per_line * PROFILE_POINT_BYTES
    cap = mp.SECTOR_WARD_SPOTS
    if need(cap) <= memory:  # the term grows no more: line_bytes a line
        n = int((rest - WARD_SPOT_BYTES * cap ** 2) // line_bytes)
    else:  # below the cap: WARD_SPOT_BYTES n² + line_bytes n <= rest
        n = int((math.sqrt(line_bytes ** 2 + 4 * WARD_SPOT_BYTES * rest) - line_bytes) / (2 * WARD_SPOT_BYTES))
    n = max(1, n)
    while n > 1 and need(n) > memory:  # either formula's float roundings, against memory_needed's own
        n -= 1
    while need(n + 1) <= memory:
        n += 1
    return n


def profile_points(lines: sh.LineTable) -> int:
    """The points of the profiles of these lines (helpers.line_profile: every pixel between the
    anchors and both anchors, at most PROFILE_POINTS)."""
    steps = np.abs(lines.columns["a2"] - lines.columns["a1"]).max(axis=1) if len(lines) else np.zeros(0)
    return int(np.minimum(steps + 1, PROFILE_POINTS).sum())


def memory_warning(limits: Optional[Limits], budget: Optional[int] = None) -> Optional[str]:
    """A warning when the largest search the limits allow (a tile of grid_mpx_max pixels and
    lines_max lines) needs more memory than is free now (the container's limit in the worker),
    or than `budget` (one compute slot's: slot_memory)."""
    if not limits or not limits.lines_max:
        return None
    free = available_memory() if budget is None else budget
    pixels = (limits.grid_mpx_max or 0) * 1e6
    need = memory_needed(pixels, limits.lines_max)
    if need <= free:
        return None
    fits = lines_fitting(free, pixels)
    room = "free" if budget is None else f"for each of {limits.compute_slots} compute slots"
    return (f"WARNING: the largest search the limits allow ({limits.lines_max} lines, grids of "
            f"{pixels / 1e6:g} million pixels) needs about {need / 2 ** 30:.1f} GiB, {free / 2 ** 30:.1f} GiB "
            f"{room}: such searches are refused for memory; FINDALINE_LIMIT_LINES_MAX={fits} would fit"
            + ("" if budget is None else " (or fewer FINDALINE_LIMIT_COMPUTE_SLOTS)"))


def available_memory() -> int:
    """Free memory in bytes: the machine's, or less when a container limits it."""
    free = psutil.virtual_memory().available
    limit = cgroup_limits().memory
    return free if limit is None else min(free, limit)


def slot_memory(limits: Limits, total: Optional[int] = None) -> Optional[int]:
    """The memory budget of one compute slot of the web worker (limits.compute_slots of them), in
    bytes: `total` (the memory free at the worker's start, the container's limit) less what the
    quick lane may take (a profile measured on the map: a grid of MAX_MEASURED_PX squared pixels)
    and the download slots' processes (DOWNLOAD_PROCESS_BYTES each), shared by the compute slots.
    None with one compute slot: its search takes the memory free when it starts, as before."""
    if limits.compute_slots <= 1:
        return None
    total = available_memory() if total is None else total
    reserve = memory_needed(MAX_MEASURED_PX ** 2, 0) + limits.download_slots * DOWNLOAD_PROCESS_BYTES
    return max(0, int((total - reserve) // limits.compute_slots))


def compute_room(limits: Limits, total: Optional[int] = None) -> Optional[int]:
    """The memory the compute slots share, in bytes: what slot_memory divides among them (`total` less the
    quick lane's and the download slots' reserve), for the worker's shared budget (Jobs.claim: a search starts
    when what it reserves fits beside the searches computing). None with one compute slot, as slot_memory. It
    sizes nothing of a search: each still gets slot_memory's share, so its tiles never follow the queue."""
    if limits.compute_slots <= 1:
        return None
    total = available_memory() if total is None else total
    reserve = memory_needed(MAX_MEASURED_PX ** 2, 0) + limits.download_slots * DOWNLOAD_PROCESS_BYTES
    return max(0, int(total - reserve))


def line_threads(params: SearchParams) -> Optional[int]:
    """Threads of the line search: --threads, or at most the CPUs of a container's
    quota (numba itself takes the affinity, and NUMBA_NUM_THREADS when it is set, as
    compose.yaml sets it to the quota: then all of them); None leaves the default of
    find_valid_lines (CPU count - 1)."""
    if params.threads:
        return params.threads
    cpus = cgroup_limits().cpus
    if cpus is None:
        return None
    import numba
    spare = 0 if "NUMBA_NUM_THREADS" in os.environ else 1
    return max(1, min(cpus, numba.config.NUMBA_NUM_THREADS - spare))


STRIP_THREADS_MAX = 8  # step 1's strips: at most this many threads, also with a larger --threads or quota


def usable_cpus() -> int:
    """The CPUs this process may run on: its affinity (psutil; Linux and Windows), else os.cpu_count(); at least 1.
    Not numba's threads: NUMBA_NUM_THREADS does not move it."""
    try:
        return max(1, len(psutil.Process().cpu_affinity()))
    except (AttributeError, NotImplementedError, OSError, psutil.Error):
        return max(1, os.cpu_count() or 1)


def strip_threads(params: SearchParams) -> int:
    """The threads of step 1's strips of a tiled search's area (prepare_data(threads=); docs/search-limits/spec.md
    5.6): the line search's (line_threads: --threads, or a container's quota), else the CPU count less one
    (usable_cpus); at most STRIP_THREADS_MAX whatever --threads or a quota gives (the user's words, 2026-12-03 and
    2026-12-08: each strip thread holds its own strip's arrays, so the extra memory has a ceiling); never fewer than
    one. The line search's own threads are not capped."""
    threads = line_threads(params)
    if threads is None:
        threads = usable_cpus() - 1
    return max(1, min(STRIP_THREADS_MAX, int(threads)))


def tile_core_size(params: SearchParams, res: float, max_px: Optional[float] = None,
                   memory: Optional[int] = None) -> float:
    """Side of a tile core in metres: --tile-size, or what the free memory (or `memory`, a compute
    slot's budget) allows and max_px, the pixels a tile may have with its overlap (a site's
    limit; TILE_PX_MAX at most either way); in steps of 500 m, so the tiles stay the same when
    the free memory changes a little."""
    if params.tile_size:
        core = params.tile_size
    else:
        free = available_memory() if memory is None else memory
        side_px = math.sqrt(free * TILE_MEMORY_SHARE / memory_needed(1, 0))
        side_px = min(side_px, math.sqrt(min(max_px or TILE_PX_MAX, TILE_PX_MAX)))
        core = max(500.0, math.floor((side_px * res - 2 * _overlap(params, res)) / 500) * 500)
    return max(res, math.floor(max(core, 10 * res) / res) * res)


def _tiles(grid: gd.Grid, params: SearchParams, res: float, origin, core: float) -> Optional[list]:
    """(core bounds, grid with overlap) of each tile under the area; None if one grid will do."""
    from shapely.geometry import box
    # Cores over the area (the grid without its _margin); the margin is for the overlaps
    margin = _margin(params, res)
    g_left, g_bottom, g_right, g_top = grid.bounds
    left, bottom, right, top = g_left + margin, g_bottom + margin, g_right - margin, g_top - margin
    if max(right - left, top - bottom) <= core:
        return None
    overlap = _overlap(params, res)
    tiles = []
    for j in range(math.ceil((top - bottom) / core)):
        for i in range(math.ceil((right - left) / core)):
            c = (left + i * core, max(bottom, top - (j + 1) * core), min(right, left + (i + 1) * core), top - j * core)
            if not grid.area_shape.intersects(box(*c)):
                continue
            tiles.append((c, tile_grid(grid, c, overlap, res, origin)))
    return tiles


def tile_grid(grid: gd.Grid, core: tuple, overlap: float, res: float, origin) -> gd.Grid:
    """The grid of a tile: its core (bounds) with overlap around it, clipped to the search's grid,
    on the source's pixel edges (origin), with the area's outline."""
    g_left, g_bottom, g_right, g_top = grid.bounds
    ext = (max(g_left, core[0] - overlap), max(g_bottom, core[1] - overlap),
           min(g_right, core[2] + overlap), min(g_top, core[3] + overlap))
    tile = gd.make_grid(ext, res, grid.crs, origin)
    tile.area_shape = grid.area_shape
    return tile


@dataclass
class FixedTile:
    """A tile of the country layer: a core at whole multiples of its size in the plan's CRS."""
    name: str                                # "E<left>_N<bottom>": the core's corner in whole metres of the CRS
    core: Tuple[float, float, float, float]  # left, bottom, right, top
    grid: gd.Grid                            # the core with _overlap around it, clipped to plan.grid


def fixed_tiles(plan: Plan, core_m: float) -> List[FixedTile]:
    """The tiles of an untiled plan (plan_search(tiled=False)) on a fixed lattice: square cores of
    core_m at whole multiples of core_m in plan.crs (so a band's tiles never depend on the area's
    edge), only those intersecting the area (plan.grid.area_shape), never clipped; each grid is
    the core with _overlap around it, clipped to plan.grid (tile_grid). Rows from the north, west
    to east."""
    from shapely.geometry import box
    grid, res = plan.grid, plan.resolution
    shape = grid.area_shape if grid.area_shape is not None else box(*grid.bounds)
    left, bottom, right, top = shape.bounds
    overlap = _overlap(plan.params, res)
    tiles = []
    for j in range(math.floor(top / core_m), math.floor(bottom / core_m) - 1, -1):
        for i in range(math.floor(left / core_m), math.floor(right / core_m) + 1):
            core = (i * core_m, j * core_m, (i + 1) * core_m, (j + 1) * core_m)
            cell = box(*core)
            if not shape.intersects(cell) or shape.touches(cell):  # no area in common
                continue
            tiles.append(FixedTile(f"E{round(core[0])}_N{round(core[1])}", core,
                                   tile_grid(grid, core, overlap, res, plan.source.grid_origin)))
    return tiles


def estimate_search(plan: Plan) -> Estimate:
    """What the search would download and how much disk its working grids take."""
    p, emit = plan.params, plan.emit
    download_mb = 0.0
    # The layers' indexes asked at the same time (as download_layers does: a WFS query of
    # geoportal.gov.pl takes seconds), each layer once; the lines in the order of the layers
    estimated = src.layer.estimate_layers(plan.layers, plan.grid, plan.paths.cache, p.update)
    # A stack whose lower members' part is not known yet (sources/layers/stack.py, AtLeast): "at least" where the
    # sentence says "about" (the user's answer of 2026-11-28); no other layer has it
    at_least = any(getattr(e, "at_least", False) for e in estimated)
    for layer, counted in zip(plan.layers, estimated):
        n_tiles, n_missing, mb = counted
        download_mb += mb
        # a stack: one line per member, each under its own name, as its download prints them
        for name, n_part, missing_part, mb_part, unknown in getattr(counted, "parts", ()) or \
                [(layer.description, n_tiles, n_missing, mb, False)]:
            if unknown and not n_part and not missing_part:  # nothing of a lower member's part counted (the user's
                # answer of 2026-11-29, section 53: one sentence true whether the first member's index, a first-member
                # block or the lower member's own answer is what is missing)
                emit("info", f"{name}: not known before the download")
                continue
            amount = f"at least {mb_part:.0f}" if unknown else f"~{mb_part:.0f}"
            emit("info", f"{name}: {n_part} tiles, {missing_part} to download ({amount} MB)")
    about = "at least" if at_least else "about"
    if p.water == "fill" and p.coastline == "world" and coast.world_file(plan.paths.cache) is None:
        download_mb += coast.WORLD_MB
        emit("info", f"OpenStreetMap water polygons (world): one download of ~{coast.WORLD_MB} MB")
    work = plan.grid.width * plan.grid.height * work_bytes(plan)
    if plan.tiles:
        # The area's grids with step 1's temporaries, and the copies of one tile at a time (the
        # largest one's: a tile's folder is removed before the next tile's are made)
        largest = max((t for _, t in plan.tiles), key=lambda t: t.width * t.height)
        work += plan.grid.width * plan.grid.height * AREA_TEMP_BYTES + largest.width * largest.height * tile_bytes(plan)
    if plan.access_on:  # the access grid in blocks at most (_access_grid): its files in the work folder
        work += plan.grid.width * plan.grid.height * ACCESS_DISK_BYTES
    work_gb = work / 1e9
    estimate = Estimate(download_mb, work_gb, at_least=at_least)
    if isinstance(plan.area, ar.Polygon):  # areas are always confirmed: they can be large
        minutes = f"{download_mb / DOWNLOAD_MB_PER_S / 60:.0f} min"
        estimate.reasons.append(
            f"area of {ar.size_km2(plan.area.geometry):.2f} km² in {len(plan.tiles) if plan.tiles else 1} "
            f"tile(s); {about} {download_mb:.0f} MB to download ({'at least ' if at_least else '~'}{minutes})")
    elif download_mb > CONFIRM_DOWNLOAD_MB:
        estimate.reasons.append(f"{about} {download_mb:.0f} MB to download ({plan.source.name})")
    if work_gb > CONFIRM_DISK_GB:
        estimate.reasons.append(f"working grids take about {work_gb:.1f} GB of disk in {plan.paths.work}")
    return estimate


def work_bytes(plan: Plan) -> int:
    """The bytes per pixel that step 1 (prepare_data) writes into the work folder at most: float32
    the terrain (nmt.npy) and surface models (nmpt.npy), the surface of the obstacles (obstacles.npy),
    a slope file (slope.npy) and each fallback's terrain and surface (gap_nmt.npy, gap_nmpt.npy,
    gap1_nmt.npy ...: made only where there are gaps, counted always); uint8 the water body mask
    (wbm.npy); bool the water (water.npy), the shore faces from the surface model with the gaps
    (covered.npy, with a surface model and the water filled) and the pixels filled by each fallback
    (filled.npy, filled1.npy ...) and by each neighbour (joined0.npy ..., joined.npy). The neighbours'
    own grids (border0_nmt.npy ...) cover the gaps at the border only and are not counted.
    The area of a tiled search writes the same, but some leave during step 1, each after its last reader
    (OWN_GRIDS: the fallbacks' and neighbours' grids, wbm.npy, each neighbour's mask joined0.npy ..., each later
    fallback's mask filled1.npy ..., and nmpt.npy where obstacles.npy stands in for it),
    so the folder holds less than this from the end of step 1 to the last tile: estimate_search's disk figure stays
    an upper bound (tests/test_offline.py::test_work_estimate_counts_the_grids_written)."""
    p, source = plan.params, plan.source
    surface = bool(plan.nmpt)
    floats = 1 + surface + (surface and bool(plan.obstacles)) + bool(p.slope_file)
    masks = _water_mask(plan) + (p.water == "fill") + (p.water == "fill" and surface)
    if _fills_gaps(plan):
        floats += len(source.fallbacks) * (1 + surface)
        masks += len(source.fallbacks) + (len(source.neighbours) + 1 if source.neighbours else 0)
        # bool: a stack's lower members' pixels in the terrain (nmt.member1.npy ...: sources/mosaic.member_masks)
        nmt = getattr(source, "nmt", None)
        masks += len(nmt.members) - 1 if isinstance(nmt, src.Stack) else 0
    return 4 * floats + masks


# Bytes per pixel of the area that step 1 in strips (prepare_data(strips=True)) holds in temporary
# boolean grids of the work folder at most at one time, on top of work_bytes: the area mask, the
# shore zone, and the gaps and the matched pixels of the pair of grids being filled
AREA_TEMP_BYTES = 4


def tile_bytes(plan: Plan) -> int:
    """The bytes per pixel of a tile's copies of the area's grids (search_lines: _tile_data): float32
    the terrain, the surface (or the obstacles) and a slope file; bool the water, the filled, the
    joined and the covered masks (the gaps with the shore faces) when the search makes them; uint8 the access
    grid's window with --access."""
    p, source = plan.params, plan.source
    floats = 1 + bool(plan.nmpt) + bool(p.slope_file)
    masks = (p.water == "fill") + (_fills_gaps(plan) and (bool(source.fallback) + bool(source.neighbours)))
    masks += p.water == "fill" and bool(plan.nmpt)
    masks += plan.access_on
    return 4 * floats + masks


def _water_mask(plan: Plan) -> bool:
    """Whether the search needs the Copernicus water body mask."""
    return plan.params.water == "fill" or _fills_gaps(plan)


def _fills_gaps(plan: Plan) -> bool:
    """Whether the search fills gaps on land (from neighbours at a border, then fallbacks)."""
    return plan.params.fill_gaps == "on" and bool(plan.source.fallback or plan.source.neighbours)


def _download_layers(plan: Plan):
    """The tiles of the search's layers (terrain, surface, the water mask) in one pool."""
    layers = list(zip(plan.layers, ("terrain", "surface")))
    if _water_mask(plan):
        layers.append((src.WATER_MASK, "water mask"))
    src.download_layers(layers, plan.grid, plan.paths.cache, plan.params.update,
                        on_lower=src.layer.lower_not_read if plan.lower_fails else None)


def download_data(plan: Plan):
    """Download what the search area needs into the cache, without building grids.

    The web worker does this for the next job while the current one computes; the
    search itself then finds the data cached. Gap filling data is left to the search
    (whether it is needed shows only on the grid).
    """
    p, grid, cache_dir = plan.params, plan.grid, plan.paths.cache
    coastline = None
    if p.water == "fill" and p.coastline == "overpass" and coast.world_file(cache_dir) is None:
        # The coastline's theme tiles (from the extracts, or Overpass: up to minutes) in a thread
        # alongside the tiles' pool: it shares only the cache's index and servicecounts with it,
        # both safe between threads (osm's limits are file locks and SQLite); a daemon, so a
        # failed download of the tiles does not wait for it
        coastline = _Background(lambda: osm.theme("coastline", *coast._grid_bbox_wgs84(grid), cache_dir, p.update))
    # The run's name too (_run_name: two Nominatim lookups of a circle or a drawn area, 1-3 s in
    # their queue, more when it is busy): their answers land in osm's cache, where step 5 (or the
    # run folder of a tiled area) finds them; a failure is cached as well and never fails the download
    name = _Background(lambda: _run_name(plan))
    try:
        _download_layers(plan)
        if coastline is not None:
            try:
                coastline.result()
            except requests.RequestException:
                pass  # the search falls back to the Copernicus mask with a warning
    except RuntimeError as e:
        raise SearchError.of(e, f"Download failed: {e}", "download_failed", reason=cache.clean_error(e))
    try:
        name.result()
    except Exception:
        pass


class _Background:
    """A call in a daemonic thread of its own; result() waits for it and returns its value or
    raises its exception."""

    def __init__(self, call: Callable):
        self._value = self._error = None
        self._thread = threading.Thread(target=self._run, args=(call,), daemon=True)
        self._thread.start()

    def _run(self, call: Callable):
        try:
            self._value = call()
        except BaseException as e:  # handed to result()
            self._error = e

    def result(self):
        self._thread.join()
        if self._error is not None:
            raise self._error
        return self._value


def _core_window(grid, core: tuple) -> Tuple[slice, slice]:
    """The rows and columns of grid whose pixel centres lie in core (left, bottom, right, top),
    half-open like a line's first anchor in _lines: the cores of a tiled search lie on pixel
    edges, so their windows split the area's pixels between the tiles."""
    left, bottom, right, top = core
    x, _ = grid.pixel_to_xy(0, np.arange(grid.width))
    _, y = grid.pixel_to_xy(np.arange(grid.height), 0)
    span = lambda inside: (slice(int(inside[0]), int(inside[-1]) + 1) if inside.size else slice(0, 0))
    return (span(np.flatnonzero((bottom <= y) & (y < top))), span(np.flatnonzero((left <= x) & (x < right))))


def _area_mask_rows(area: ar.Area, grid: gd.Grid, path: str, rows: int, full: bool = False) -> np.ndarray:
    """area.mask(grid) into a boolean grid memory-mapped at path: a circle's pixels by the same
    test in strips of rows, a polygon burned into the mapping (sources.filling.rasterize_into).
    full: the grid lies inside the area (Plan.border False), so every pixel is set without a burn."""
    out = src.filling.new_mask(path, (grid.height, grid.width))
    if full:
        for r0, r1, _, _ in src.filling.strips(grid.height, rows):
            out[r0:r1] = True
        return out
    if isinstance(area, ar.Polygon):
        return src.filling.rasterize_into([ar.project(area.geometry, "EPSG:4326", grid.crs)], grid, out)
    x, y = area._xy(grid.crs)
    center_row = (grid.top - y) / grid.res - 0.5
    center_col = (x - grid.left) / grid.res - 0.5
    for r0, r1, _, _ in src.filling.strips(grid.height, rows):
        r, c = np.ogrid[r0:r1, :grid.width]
        out[r0:r1] = (r - center_row) ** 2 + (c - center_col) ** 2 <= (area.radius / grid.res) ** 2
    return out


def _share_rows(numerator: Callable[[int, int], np.ndarray], denominator: Callable[[int, int], np.ndarray],
                height: int, rows: int, threads: int = 1) -> float:
    """numerator's pixels among denominator's, both masks given by rows [r0, r1), summed in strips
    (the mean of a boolean selection as one grid takes it: the counts' quotient); 0.0 of nothing.
    threads: the strips' counts side by side (filling.imap_strips; numerator and denominator only read, each
    its own rows; whole numbers summed)."""
    above = below = 0
    counts = lambda part: (int(numerator(part[0], part[1]).sum()), int(denominator(part[0], part[1]).sum()))
    for a, b in src.filling.imap_strips(counts, src.filling.strips(height, rows), threads):
        above += a
        below += b
    return above / below if below else 0.0


def data_names(source, elevation_path: str) -> str:
    """What the console's line "Elevation data: X% of the search area from ..." names (the user's answer of
    2026-11-29): for a source whose terrain is a stack, the members whose files gave pixels to the mosaic at
    elevation_path (mosaic.members_wrote), by their terrain-line names joined by " and "; with no member's pixels, and
    for every other source, the source's name."""
    if not isinstance(source.nmt, src.Stack):
        return source.name
    gave = src.mosaic.members_wrote.get(elevation_path, ())
    return " and ".join(source.nmt.name_of(k, source.name) for k in gave) or source.name


def _terrain_sources(plan: Plan, elevation_path: str, mask, joined_path: Optional[str], joined: list,
                     steps: List[str], filled: list, wbm, sea_zone, rows: Optional[int],
                     threads: int = 1) -> Optional[Dict]:
    """Where the terrain of the search area's land came from after the gap filling
    (sources.filling.terrain_origins), with an info line of the shares and a warning
    (terrain_fallback) when the fallbacks gave FALLBACK_WARN_SHARE of it or more; None when nothing
    was filled."""
    if not any(px for _, px in joined + filled):
        return None
    source = plan.source
    progress.compute.start("terrain origins", 1, unit="step")
    # A stack's lower members that wrote pixels (sources/layers/stack.py): each its own share of the land
    members = [(source.nmt.name_of(k, source.name), source.nmt.members[k].native_res, path)
               for k, path in src.mosaic.member_masks(elevation_path, source.nmt)]
    origins = src.filling.terrain_origins(
        elevation_path, mask, plan.grid, (source.name, source.nmt.native_res), joined_path,
        [n.name for n, px in joined if px], steps, [(f.name, f.nmt.native_res) for f, _ in filled],
        wbm=wbm, sea_zone=sea_zone, sea_value=source.sea_fill, rows=rows, members=members, threads=threads)
    progress.compute.update(1)
    progress.compute.finish()
    plan.emit("info", "Terrain of the search area's land: " + ", ".join(
        f"{100 * layer['share']:.1f}% {layer['name']}" for layer in origins["layers"]))
    share = origins["fallback_share"]
    if share >= FALLBACK_WARN_SHARE:
        names = " and ".join(layer["name"] for layer in origins["layers"] if layer["role"] == "fallback")
        # a stack: every member that could have given the land (the design review's F1), else the source's name
        own = " or ".join(source.nmt.name_of(k, source.name) for k in range(len(source.nmt.members))) \
            if isinstance(source.nmt, src.Stack) else source.name
        plan.emit("warning", messages.Note(
            f"{100 * share:.0f}% of the land in the search area has no {own} data; its heights come from "
            f"{names}, which is coarser.\nLines there are less exact, and some may be missing.",
            "terrain_fallback", percent=round(100 * share), source=own, fallback=names))
    return origins


def prepare_data(plan: Plan, core: Optional[tuple] = None, statistics: bool = True, strips: bool = False,
                 shore: str = "segments", threads: int = 1) -> Data:
    """Step 1: download what is missing and build the grids (terrain, surface, water, gaps).

    statistics: count the heights of the land with data in the search area (Data.terrain,
    hypsometry.py), within core (a tile's bounds) when given.
    strips: the grids made in strips of rows of about filling.STRIP_PX pixels (the area of a
    tiled search, search_lines: its masks memory-mapped in the work folder, one int32 array of
    labels of the whole grid at a time), the same values as the whole grid at once; with
    plan.tiles the heights are counted per tile core (Data.tile_terrain).
    shore: the uncertain shore after the water filling (sources.filling.shore_rows): "segments" into
    Data.shore (the run's files), "kinds" into Data.shore_kinds (the 3D view's patch), "none" (a profile,
    the country layer's tiles).
    threads: the strips' independent passes side by side on that many threads (search_lines: strip_threads), the
    same values; only for the area of a tiled search (strips with plan.tiles): one grid, a country tile, a profile
    and the partner zone stay at one thread whatever is passed (docs/search-limits/spec.md 5.6).
    """
    p, grid, source, emit = plan.params, plan.grid, plan.source, plan.emit
    cache_dir, work = plan.paths.cache, plan.paths.work
    rows = src.filling.strip_rows(grid.width) if strips else None
    temporary = lambda name: os.path.join(work, name)  # a mask of step 1 in strips, removed after its use
    # The area of a tiled search: step 1's own grids (OWN_GRIDS) leave the folder after their last reader, since
    # the folder is kept until the last tile; one grid, a country tile (no plan.tiles) and every call without strips
    # keep them (a profile at a tile's edge reads its own nmpt.npy and wbm.npy)
    own = rows is not None and bool(plan.tiles)
    threads = max(1, int(threads)) if own else 1
    _step(plan, 1, f"downloading elevation data ({source.name})")
    try:
        _download_layers(plan)
        # A stack's member masks (sources/layers/stack.py) only where the run's terrain sources are counted
        elevation_path = src.prepare_layer(source.nmt, grid, cache_dir, os.path.join(work, "nmt.npy"), "terrain",
                                           p.update, download=False, rows=rows,
                                           masks=_fills_gaps(plan) and shore == "segments")
        progress.compute.start("area coverage", 1, unit="step")
        if rows is None:
            mask = plan.area.mask(grid)
            with_data = float(np.isfinite(np.load(elevation_path, mmap_mode="r")[mask]).mean()) if mask.any() else 0.0
        else:
            mask = _area_mask_rows(plan.area, grid, temporary("mask.npy"), rows, full=not plan.border)
            with_data = None  # its line alone needs it, and a tile inside the country has no reader for that
            if plan.border:
                z = np.load(elevation_path, mmap_mode="r")
                with_data = _share_rows(lambda r0, r1: np.isfinite(z[r0:r1]) & mask[r0:r1],
                                        lambda r0, r1: mask[r0:r1], grid.height, rows, threads)
                del z
        progress.compute.update(1)
        progress.compute.finish()
        if with_data is not None:
            emit("info", f"Elevation data: {100 * with_data:.2f}% of the search area from "
                         f"{data_names(source, elevation_path)}")
        # The count mode across a border: the zone beyond the outline within reach, its pixels of the source's
        # own data marked before any filling (the neighbours' marked as they fill, resolved after the filling)
        zone = partner = partner_path = None
        if plan.partners and plan.border:
            progress.compute.start("partner zone", 1, unit="step")
            zone = src.filling.partner_zone(mask, plan.partners, grid.res,
                                            src.filling.new_mask(temporary("zone.npy"), (grid.height, grid.width))
                                            if rows is not None else None, rows)
            partner_path = os.path.join(work, "partner.npy")
            partner = src.filling.partner_grid(elevation_path, zone, partner_path, rows or grid.height)
            progress.compute.update(1)
            progress.compute.finish()
        surface_path = None
        if plan.nmpt:
            surface_path = src.prepare_layer(source.nmpt, grid, cache_dir, os.path.join(work, "nmpt.npy"), "surface",
                                             p.update, download=False, rows=rows)
        # Order matters: where the sea is, then gaps on land (outside the sea), then the water
        water_path = filled_path = covered_path = joined_path = sea_zone = wbm = terrain = tile_terrain = None
        terrain_sources = None
        face_path = shore_segments = shore_kinds_path = None
        if p.water == "fill":
            wbm = src.water_body_mask(grid, cache_dir, os.path.join(work, "wbm.npy"), p.update, download=False,
                                      rows=rows)
            if rows is None:
                sea, coast_source, warning = coast.sea_mask(grid, cache_dir, p.coastline, wbm == src.OCEAN, p.update,
                                                            extent=plan.search_grid)
            else:
                sea, coast_source, warning = coast.sea_mask_rows(
                    grid, cache_dir, p.coastline, lambda r0, r1: wbm[r0:r1] == src.OCEAN, p.update,
                    np.lib.format.open_memmap(temporary("sea.npy"), mode="w+", dtype=bool, shape=wbm.shape), rows,
                    extent=plan.search_grid)
            emit("info", f"Coastline: {coast_source}")
            if coast_source.startswith("OpenStreetMap"):
                coast_entry = {"layer": coast_source, "credit": src.OSM_CREDIT.as_dict()}
                coast_identity = coast.identity(grid, cache_dir, coast_source)  # the world file's or the tiles'
                if coast_identity is not None:
                    coast_entry["identity"] = coast_identity
                src.used_data.append(coast_entry)
            if warning:
                emit("warning", warning)
            progress.compute.start("shore zone", 1, unit="step")
            if rows is None:
                sea_zone = src.near(sea, p.shore_buffer, grid.res)
            else:
                sea_zone = src.filling.near_rows(lambda r0, r1: sea[r0:r1], p.shore_buffer, grid.res,
                                                 src.filling.new_mask(temporary("sea_zone.npy"), wbm.shape), rows,
                                                 threads)
            del sea  # only the zone is used from here on
            if rows is not None:
                src.filling.remove_grid(temporary("sea.npy"))
            progress.compute.update(1)
            progress.compute.finish()
        elif _fills_gaps(plan):
            # Without --water fill the sea stays without data; keep the gap filling off it too
            wbm = src.water_body_mask(grid, cache_dir, os.path.join(work, "wbm.npy"), p.update, download=False,
                                      rows=rows)
            progress.compute.start("shore zone", 1, unit="step")
            if rows is None:
                sea_zone = src.near(wbm == src.OCEAN, src.SHORE_BUFFER, grid.res)
            else:
                sea_zone = src.filling.near_rows(lambda r0, r1: wbm[r0:r1] == src.OCEAN, src.SHORE_BUFFER, grid.res,
                                                 src.filling.new_mask(temporary("sea_zone.npy"), wbm.shape), rows,
                                                 threads)
            progress.compute.update(1)
            progress.compute.finish()
        if statistics:
            # The source's own terrain, before any filling (filled pixels are NaN still)
            progress.compute.start("terrain statistics", 1, unit="step")
            z = np.load(elevation_path, mmap_mode="r")
            if strips and plan.tiles:  # each tile's core: the tiles' files and resuming as before
                tile_terrain = [hy.land_histogram(z, mask, wbm, sea_zone, _core_window(grid, c), sea_value=source.sea_fill)
                                for c, _ in plan.tiles]
                terrain = sum(tile_terrain, hy.Histogram.empty())
            else:
                terrain = hy.land_histogram(z, mask, wbm, sea_zone, _core_window(grid, core) if core is not None else None,
                                            sea_value=source.sea_fill)
            del z
            progress.compute.update(1)
            progress.compute.finish()
        if p.water != "fill":
            made, wbm = wbm is not None, None  # used for the zone and the statistics only
            if made and own:
                src.filling.remove_grid(os.path.join(work, "wbm.npy"))  # its last readers are done, its view closed
        if _fills_gaps(plan):
            # The neighbours' national data at a border first, then the fallbacks
            joined_path, joined = src.filling.fill_from_neighbours(
                elevation_path, surface_path, grid, [src.SOURCES[n] for n in source.neighbours] if plan.border else [],
                cache_dir, os.path.join(work, "joined.npy"), p.update, exclude=sea_zone, rows=rows,
                partner=partner, on_lower=src.layer.lower_not_read if plan.lower_fails else None, remove_mosaics=own,
                threads=threads)
            if own:  # each neighbour's mask (joined<n>.npy): its last readers, the union and the partner mark, are done
                _remove_steps(work, "joined", range(len(source.neighbours) if plan.border else 0))
            filled, steps = [], []
            if source.fallback:
                filled_path, filled = src.fill_gaps_chain(elevation_path, surface_path, grid,
                                                          [src.SOURCES[f] for f in source.fallbacks], cache_dir,
                                                          os.path.join(work, "filled.npy"), p.update, exclude=sea_zone,
                                                          rows=rows, steps=steps,
                                                          surface_with_terrain=source.fallback_surface_with_terrain,
                                                          remove_mosaics=own, threads=threads)
            for fallback, filled_px in joined + filled:
                if filled_px:
                    emit("info", f"Filled {filled_px * plan.resolution ** 2 / 1e6:.2f} km² of gaps in the data "
                                 f"from {fallback.name}")
            if with_data is not None and shore == "segments":  # a run's search (not a country's tile, a profile)
                terrain_sources = _terrain_sources(plan, elevation_path, mask, joined_path, joined, steps, filled,
                                                   wbm, sea_zone, rows, threads)
            if own:  # the later fallbacks' masks (filled<n>.npy): their last readers, the union and the terrain
                _remove_steps(work, "filled", range(1, len(steps)))  # sources, are done; filled.npy stays (Data)
        if partner_path:
            progress.compute.start("partner territories", 1, unit="step")
            src.filling.resolve_partners(partner, zone, plan.territories or [], grid, rows or grid.height,
                                         temporary("territory.npy") if rows is not None else None)
            progress.compute.update(1)
            progress.compute.finish()
            del zone, partner  # closed before the zone's file is removed (Windows); Data reads the grid again
            if rows is not None:
                src.filling.remove_grid(temporary("zone.npy"))
        bare = bare_path = None
        if p.water == "fill":
            if surface_path:
                # The shore faces the terrain model lacks (no ground returns on a sea cliff's face) from the
                # surface model, downwards from the terrain's data edge; the rest of the zone is the sea below
                face_path, face_px = src.fill_shore_from_surface(elevation_path, surface_path, grid, sea_zone,
                                                                 os.path.join(work, "face.npy"), sea_value=source.sea_fill,
                                                                 rows=rows, threads=threads)
                if face_px:
                    emit("info", f"Filled {face_px * plan.resolution ** 2:.0f} m² of shore faces without terrain data "
                                 f"from {source.nmpt.description if source.nmpt else 'the surface model'}")
                    # Filled data with the gaps' for filled_m and the map's filter (Data.covered), but no seam:
                    # the anchors at the cliff's top edge stand right next to its face
                    covered_path = os.path.join(work, "covered.npy")
                    shutil.copyfile(face_path, covered_path)  # the face mask itself stays for the shore below
                    if filled_path is not None:
                        src.filling._or_rows(covered_path, filled_path, rows or grid.height)
                else:
                    src.filling.remove_grid(face_path)  # an empty mask: nothing to count
                    face_path = None
            if surface_path and plan.obstacles:
                if rows is None:
                    bare = np.isnan(np.load(elevation_path, mmap_mode="r"))  # filled as water below
                else:
                    bare_path = temporary("bare.npy")  # fill_water writes what it filled there
            water_path = src.fill_water(elevation_path, surface_path, grid, wbm, sea_zone,
                                        os.path.join(work, "water.npy"), sea_value=source.sea_fill, rows=rows,
                                        bare_path=bare_path, threads=threads)
            del wbm
            if own:
                src.filling.remove_grid(os.path.join(work, "wbm.npy"))  # its last reader was the water filling
            if bare is not None:
                bare &= np.load(water_path)  # water the terrain model lacked: no obstacles there
            elif bare_path:
                bare = np.load(bare_path, mmap_mode="r")
            if shore != "none":
                # The uncertain shore: the faces from the surface model and the sea fill standing in for
                # a cliff's foot (the terrain model ends above the water); segments for the run's files,
                # or the kinds on the grid for the 3D view's patch
                progress.compute.start("uncertain shore", 1, unit="step")
                if shore == "kinds":
                    shore_path = os.path.join(work, "shore.npy")
                    kinds = np.lib.format.open_memmap(shore_path, mode="w+", dtype=np.uint8, shape=(grid.height, grid.width))
                    z, wet = np.load(elevation_path, mmap_mode="r"), np.load(water_path, mmap_mode="r")
                    face = np.load(face_path, mmap_mode="r") if face_path else None
                    for r0, r1, _, _ in src.filling.strips(grid.height, rows or grid.height):
                        kinds[r0:r1] = src.filling.shore_rows(z, wet, face, r0, r1)
                    kinds.flush()
                    del kinds, z, wet, face
                    shore_kinds_path = shore_path
                    progress.compute.update(1)
                    progress.compute.finish()
                else:
                    shore_segments = src.filling.shore_segments(elevation_path, water_path, face_path, grid, rows=rows,
                                                                threads=threads)
                    totals = shore_segments["totals"]
                    progress.compute.update(1)
                    progress.compute.finish(f"{totals['surface_m'] + totals['sea_m']} m")
                    if totals["surface_m"] + totals["sea_m"] >= SHORE_WARN_M:
                        emit("warning", messages.Note(
                            f"the terrain model has no data at the foot of about {totals['surface_m'] + totals['sea_m']} m "
                            "of shore (the map shows where); lines ending or passing there are less certain",
                            "shore_uncertain", surface=totals["surface_m"], sea=totals["sea_m"]))
            if face_path:
                src.filling.remove_grid(face_path)
        del sea_zone
        if rows is not None:
            src.filling.remove_grid(temporary("sea_zone.npy"))
    except RuntimeError as e:
        raise SearchError.of(e, f"Download failed: {e}", "download_failed", reason=cache.clean_error(e))
    elevation = np.load(elevation_path, mmap_mode="r")
    surface = np.load(surface_path, mmap_mode="r") if surface_path else None
    if surface is not None:
        progress.compute.start("surface coverage", 1, unit="step")
        if rows is None:
            land = mask & ~np.isnan(elevation)
            no_surface = (np.isnan(surface) & land).sum() / max(land.sum(), 1)
        else:
            land = lambda r0, r1: mask[r0:r1] & ~np.isnan(elevation[r0:r1])
            no_surface = _share_rows(lambda r0, r1: np.isnan(surface[r0:r1]) & land(r0, r1), land, grid.height, rows,
                                     threads)
        progress.compute.update(1)
        progress.compute.finish()
        if no_surface > 0.01:
            emit("warning", messages.Note(f"no surface model (trees, buildings) for {no_surface:.0%} of the search "
                                          "area.\nLines there are checked against the bare terrain only: trees and "
                                          "buildings under\nthem are not marked.", "no_surface",
                                          percent=round(100 * no_surface)))
    if surface is not None and plan.obstacles:
        # Trees and buildings, not the terrain's own rock (obstacles.py): what every line is checked against
        obstacles_path = os.path.join(work, "obstacles.npy")
        out = np.lib.format.open_memmap(obstacles_path, mode="w+", dtype=np.float32, shape=surface.shape)
        obstacles.obstacle_surface(elevation, surface, plan.resolution, out, bare=bare, threads=threads,
                                   **plan.obstacles)
        src.mosaic.flush_grid(out)
        del out, bare
        if bare_path:
            src.filling.remove_grid(bare_path)
        surface = np.load(obstacles_path, mmap_mode="r")  # the last view of nmpt.npy closed
        if own:
            src.filling.remove_grid(surface_path)  # its last reader was the obstacles' surface
    slope = None
    if p.slope_file:
        slope_path = src.load_slope_file(p.slope_file, grid, os.path.join(work, "slope.npy"))
        slope = np.load(slope_path, mmap_mode="r")
    if own:
        _remove_own_grids(work, surface_replaced=surface_path is not None and bool(plan.obstacles))
    return Data(elevation, surface,
                np.load(water_path, mmap_mode="r") if water_path else None,
                np.load(filled_path, mmap_mode="r") if filled_path else None, slope,
                np.load(joined_path, mmap_mode="r") if joined_path else None, mask, terrain, tile_terrain,
                covered=np.load(covered_path, mmap_mode="r") if covered_path else None, shore=shore_segments,
                shore_kinds=np.load(shore_kinds_path, mmap_mode="r") if shore_kinds_path else None,
                partner=np.load(partner_path, mmap_mode="r") if partner_path else None, terrain_sources=terrain_sources)


# The grids of the area's step 1 that only step 1 reads (prepare_data of a tiled search removes each after its last
# reader): the fallbacks' and the neighbours' mosaics (the gap filling's input), the water body mask (the sea zone,
# the statistics, the water filling), each neighbour's and each later fallback's mask of the pixels it filled (their
# unions joined.npy and filled.npy stay: Data) and, when the obstacles' surface stands in for it in Data.surface,
# nmpt.npy
OWN_GRIDS = ("gap*_nmt.npy", "gap*_nmpt.npy", "border*_nmt.npy", "border*_nmpt.npy", "wbm.npy", "joined[0-9]*.npy",
             "filled[0-9]*.npy")


def _remove_steps(work: str, name: str, numbers) -> None:
    """The masks <name><n>.npy of the work folder for each n given that exists (filling.remove_grid: a view still
    held on Windows leaves it to _remove_own_grids at the end of step 1)."""
    for n in numbers:
        path = os.path.join(work, f"{name}{n}.npy")
        if os.path.exists(path):
            src.filling.remove_grid(path)


def _remove_own_grids(work: str, surface_replaced: bool) -> List[str]:
    """The fall-back of prepare_data's removals for the area of a tiled search: any of step 1's own grids (OWN_GRIDS,
    and nmpt.npy with surface_replaced) still in the work folder at the end of step 1 (a removal that failed at its
    last reader, a view Windows still held) is removed now, every view of it closed by then; one still held stays for
    the folder's removal (filling.remove_grid). Each found is named in the log after the attempt, with what happened
    (logger "search", INFO); returns their names. None found is the rule (tests/test_offline.py)."""
    names = list(OWN_GRIDS) + (["nmpt.npy"] if surface_replaced else [])
    found = sorted({os.path.basename(path) for name in names
                    for path in glob.glob(os.path.join(glob.escape(work), name))})
    for name in found:
        path = os.path.join(work, name)
        src.filling.remove_grid(path)
        logging.getLogger("search").info("step 1: %s found at the end, not after its last reader: %s", name,
                                         "still held, left for the folder's removal" if os.path.exists(path)
                                         else "removed")
    return found


def find_lines(plan: Plan, data: Data) -> Lines:
    """Steps 2-4 of one grid: anchors, line search, coordinates and profiles, groups."""
    results, groups = _lines(plan, data)
    return Lines(results, groups, hy.statistics(data.terrain, plan.resolution), data.shore, data.terrain_sources)


def _lines(plan: Plan, data: Data, core: Optional[tuple] = None, before: int = 0) -> Tuple[sh.LineTable, mp.Groups]:
    """Steps 2-4: the lines and their groups; with core (bounds), only lines whose first
    anchor (smaller x, then y) lies in it. before: the lines of the tiles done already, which
    count towards the limit of lines with these (held in memory together in step 4).

    Every line gets its metres over water and over filled gaps. Circles keep the profile
    of every line (the map shows each) while they fit into CIRCLE_PROFILES_BYTES; areas (and
    larger circles) only that of the line shown for each group, as the profiles of millions
    of lines would take long and fill the memory.

    One grid with the estimate (_samples) estimates its lines after step 2 (sample_estimate,
    _estimate_check); its pass stops as soon as the refusal is certain and work is left
    (_stop_limit), refused with _refuse_stopped's codes.
    """
    # The kernels (numba) only inside the functions that run them (here, _anchors, _pair_search,
    # count_tile and line_coordinates): the download phase and the quick lane, which import this
    # module too, never load numba and llvmlite (their time and memory)
    import lineprofiles as lp

    p, grid, emit = plan.params, plan.grid, plan.emit
    found = _anchors(plan, data, quiet=core is not None)
    if found is None:  # a tile of a large area: nothing here
        return sh.LineTable.empty(), mp.Groups.each_alone(0)
    if core is None and _samples(plan):  # the size before the pairs (a tiled search's: search_lines)
        progress.set_step(f"Step 3/{STEPS}: estimating the lines")  # a phase of its own on the page (useJobs.ts)
        table = _sag_table(dataclasses.astuple(plan.rigging), p.min_length, p.max_length) if p.model == "sag" else None
        pixels = grid.width * grid.height
        limit, stopped = _stop_limit(plan, pixels), None
        try:  # stopped as soon as the refusal is certain and work is left (sample_estimate's stop)
            estimate, variance, _, _ = sample_estimate(plan, data, found, None, table, 0,
                                                       stop=None if limit is None else (0.0, limit))
        except _EstimateStopped as over:
            stopped = over.lower
        if stopped is not None:
            _refuse_stopped(plan, stopped, pixels)
        _estimate_check(plan, estimate, math.sqrt(variance), pixels)
    if plan.access_on and data.access is None:  # one grid's access grid, after the anchors' limit and the estimate
        data.access = _access_grid(plan, data)

    # Step 3: Compare each promising anchor to every other anchor
    _step(plan, 3, "evaluating anchor pairs")
    sag_table = None
    if p.model == "sag":
        key = (dataclasses.astuple(plan.rigging), p.min_length, p.max_length)
        if key not in _SAG_TABLES:  # once per process: the tiles of an area share it
            emit("info", "Precomputing the sag estimator for all line lengths...")
        sag_table = _sag_table(*key)
    valid_lines = _pair_search(plan, data, found, core, sag_table,
                               check=_early_check(plan, before, grid.width * grid.height))
    points = profile_points(valid_lines) if isinstance(plan.area, ar.Circle) else 0
    every_profile = 0 < points * PROFILE_POINT_BYTES <= CIRCLE_PROFILES_BYTES
    if points and not every_profile:
        emit("info", f"Profiles of the line shown for each spot only: those of all {len(valid_lines)} lines "
                     f"would take about {points * PROFILE_POINT_BYTES / 1e6:.0f} MB")
    _check_lines(plan, before + len(valid_lines), grid.width * grid.height, points if every_profile else 0)
    if not valid_lines and core is None:
        raise SearchError("No lines found matching elevation requirements.", "no_lines")

    # Step 4: coordinates, water and gaps, groups, profiles
    _step(plan, 4, "coordinates, groups and profiles")
    results = line_coordinates(valid_lines, grid, plan.nmpt, plan.resolution, data.water, data.filled_pixels(), core)
    del valid_lines  # the same table (in place)
    if data.access is not None:  # --access: each anchor's answer, as water_m (the lines of the core only)
        _access_columns(plan, results, data)
    _fixed_order(plan, results)
    _count(plan, "lines", len(results))
    a1, a2 = results.columns["a1"], results.columns["a2"]
    groups = mp.group_lines(results, plan.group_distance, p.group_by)
    wanted = np.arange(len(results)) if every_profile else np.unique(groups.rep)
    progress.compute.start("line profiles", len(wanted), unit="line")
    batch = lp.line_profiles(a1[wanted], a2[wanted], data.elevation, plan.resolution, data.surface,
                             sag_table=sag_table, water=data.water, filled=data.filled_pixels(),
                             on_part=progress.compute.update, end_zone=plan.end_zone,
                             lift=plan.lift)  # helpers.line_profile of each, in parallel
    results.profiles.update(zip(wanted.tolist(), map(batch.__getitem__, range(len(wanted)))))
    progress.compute.finish()
    del a1, a2
    return results.without_pixels(), groups  # nothing reads the pixels from here on


def at_seams(gaps: np.ndarray, anchors: np.ndarray) -> np.ndarray:
    """Which anchors ([row, col]) lie at a seam of the mask `gaps` (filled gaps, a neighbour's
    data): binary_dilation(gaps) & ~binary_erosion(gaps) of scipy with a 3 x 3 structure, read
    at the anchors only. The dilation is "a gap within the anchor's 3 x 3 neighbourhood", the
    erosion "all 9 pixels gaps" with the outside of the grid as no gap (border_value 0): an
    anchor is at a seam when its neighbourhood, clipped at the grid's edges, holds a gap and
    either a pixel that is not a gap or a place outside the grid. Nine gathers at the anchors
    instead of two operations over the whole grid (tests/test_units.py::test_seams_as_before)."""
    h, w = gaps.shape
    rows, cols = anchors[:, 0], anchors[:, 1]
    any_gap = np.zeros(len(anchors), dtype=bool)
    all_gaps = np.ones(len(anchors), dtype=bool)
    for dr in (-1, 0, 1):
        r = rows + dr
        r_in = (r >= 0) & (r < h)
        r = np.clip(r, 0, h - 1)
        for dc in (-1, 0, 1):
            c = cols + dc
            gap = np.asarray(gaps[r, np.clip(c, 0, w - 1)], dtype=bool) & r_in & (c >= 0) & (c < w)
            any_gap |= gap
            all_gaps &= gap
    return any_gap & ~all_gaps


@dataclass
class Anchors:
    """Step 2's results: the anchors ([row, col]), their prominence and drop (terrain.py; None: not
    computed: the count mode's and the tiled estimate's, _anchors(deferred=True); _pair_search leaves them to the
    lines, linesearch.LazyAnchorValues, or with no_values to none), and the mask of the strong ones
    (--min-prominence; None: every anchor)."""
    anchors: np.ndarray
    prominence: Optional[np.ndarray]
    drop: Optional[np.ndarray]
    strong: Optional[np.ndarray]


def _anchor_values(plan: Plan, data: Data, anchors: np.ndarray, crop: bool = False) -> Tuple[np.ndarray, np.ndarray]:
    """How far each anchor stands out (terrain.py): its prominence and its drop. crop: on the part of
    the grid around these anchors only (a few anchors of a tile: the count mode's lines)."""
    import terrain  # numba: only when computing (test_search_imports_numba_only_to_compute)

    progress.compute.start("anchor prominence and drop", 2, unit="step")
    prom = terrain.prominence(data.elevation, anchors, plan.resolution, plan.params.prominence_span, crop=crop)
    progress.compute.update(1)
    drop = terrain.drop(data.elevation, anchors, plan.resolution, plan.params.drop_radius, crop=crop)
    progress.compute.finish()
    return prom, drop


def _with_partners(mask: np.ndarray, partner: np.ndarray) -> np.ndarray:
    """The area mask with the pixels of a partner (Data.partner not 0): where a count across a border
    takes its anchors, a boolean array of the grid built strip by strip."""
    out = np.empty(mask.shape, dtype=bool)
    for r0, r1, _, _ in src.filling.strips(mask.shape[0], src.filling.strip_rows(mask.shape[1])):
        out[r0:r1] = np.asarray(mask[r0:r1], dtype=bool) | (np.asarray(partner[r0:r1]) != 0)
    return out


def _anchors(plan: Plan, data: Data, quiet: bool = False, deferred: bool = False) -> Optional[Anchors]:
    """Step 2: the steep pixels of the area (not at the seams of filled gaps or a neighbour's
    data) within the elevation band (--min/--max-elevation), with their prominence and drop and
    the limits on them; with Data.partner (the count mode across a border) also those of the zone
    beyond the outline where it is not 0 (the partner anchors: the same values, seams and limits).
    Too few anchors: None when quiet (a tile, a count), else SearchError. limits.anchors_max
    refuses too many either way. deferred: prominence and drop left to the
    lines when no limit needs them (a count: most tiles of a country have no line, and most anchors of
    one with lines are in none; _pair_search computes those of the lines' anchors; the estimate's pass
    of a tiled search, _estimate_tiles, whose sample never reads them: _pair_search(no_values=True))."""
    p, grid, emit = plan.params, plan.grid, plan.emit
    _step(plan, 2, "finding significant slopes")
    area = plan.area.mask(grid) if data.mask is None else data.mask
    if data.partner is not None:  # the count mode across a border: the partner anchors beyond the outline too
        area = _with_partners(area, data.partner)
    anchors = sh.find_significant_slopes(data.elevation, plan.resolution, p.slope_threshold, area, data.slope,
                                         threads=line_threads(p))
    del area
    for seams in (data.filled, data.joined):
        if seams is not None:  # slopes across the edge of a filled gap mix two surveys: not reliable anchors there
            anchors = anchors[~at_seams(seams, anchors)]
    emit("info", f"Found {len(anchors)} potential anchors to evaluate")
    _count(plan, "anchors", len(anchors))
    # --min-elevation / --max-elevation: both anchors of a line within the band, so anchors
    # outside it are no partners either (compared in float32, the grid's type)
    banded = False
    if p.min_elevation is not None or p.max_elevation is not None:
        z = data.elevation[anchors[:, 0], anchors[:, 1]]
        inside = np.ones(len(anchors), dtype=bool)
        if p.min_elevation is not None:
            inside &= z >= np.float32(p.min_elevation)
        if p.max_elevation is not None:
            inside &= z <= np.float32(p.max_elevation)
        if not inside.all():
            banded = True
            anchors = anchors[inside]
            emit("info", f"Anchors within the elevation limits: {len(anchors)}")
    if plan.limits and plan.limits.anchors_max and len(anchors) > plan.limits.anchors_max:
        raise SearchError(f"{len(anchors)} anchors, at most {plan.limits.anchors_max} on this site: a higher "
                          f"--slope-threshold, narrower --min-elevation/--max-elevation, a coarser --resolution "
                          f"or a smaller area", "too_many_anchors", n=len(anchors), max=plan.limits.anchors_max)
    if len(anchors) < 2:
        if quiet:
            return None
        if banded:
            raise SearchError("Not enough steep terrain within the elevation limits. Try a wider "
                              "--min-elevation/--max-elevation or a lower --slope-threshold.",
                              "no_anchors_in_elevation_range")
        raise SearchError("Not enough steep terrain. Try a lower --slope-threshold or a larger --radius.",
                          "no_steep_terrain")

    if deferred and p.min_prominence is None and p.min_prominence_both is None and p.min_drop is None:
        return Anchors(anchors, None, None, None)
    # How far each anchor stands out (terrain.py); the limits for both anchors leave anchors out
    prom, drop = _anchor_values(plan, data, anchors)
    keep = np.ones(len(anchors), dtype=bool)
    if p.min_prominence_both is not None:
        keep &= prom >= p.min_prominence_both
    if p.min_drop is not None:
        keep &= drop >= p.min_drop
    if not keep.all():
        emit("info", f"Anchors left after the prominence and drop limits: {int(keep.sum())}")
        anchors, prom, drop = anchors[keep], prom[keep], drop[keep]
    # --min-prominence: one anchor of each line; the others stay as partners
    strong = None if p.min_prominence is None else prom >= p.min_prominence
    if len(anchors) < 2 or (strong is not None and not strong.any()):
        if quiet:
            return None
        raise SearchError("No anchors stand out enough. Try a lower --min-prominence, --min-prominence-both "
                          "or --min-drop.", "no_prominent_anchors")
    return Anchors(anchors, prom, drop, strong)


def _pair_search(plan: Plan, data: Data, found: Anchors, core: Optional[tuple], sag_table,
                 check: Optional[Callable[[int], None]] = None,
                 sink: Optional[Callable[[sh.LineTable], None]] = None,
                 first: Optional[np.ndarray] = None, directions: Optional[tuple] = None,
                 no_values: bool = False) -> Optional[sh.LineTable]:
    """Step 3's line search (linesearch.find_valid_lines) with the arguments of the plan: with
    core (bounds), pairs only from the anchors in it (the overlap is for partners); with first (a
    boolean per anchor, not with Data.partner), pairs only from those anchors instead, each line from
    its first anchor (smaller x, then y): sample_estimate's sample of the core. With the square rule
    (Plan.square; not with a sink, the count mode) the evaluated parts go to a reducer that keeps one
    line per pair of anchor squares (samelines.BestPerSquarePair: the lines of this grid's core only), so
    the found lines are never held; `check` then gets the kept lines so far, and the table returned
    has the column samelines.COLUMN (the found lines each line stands for). The reducer and each part's
    end values work on a thread of their own behind a queue of two parts (samelines.Behind), while the
    next pairs are searched: nothing there may start a numba kernel, so a caller's sink never goes
    behind it, and `check` is called on that thread. With Data.partner
    (the count mode across a border) the pairs also start from the partner anchors (the first-anchor
    mask: the core's anchors and the partners), and find_valid_lines' partner marks the partners and
    the country's anchors outside the core: a partner pairs only with the country's anchors in the
    core, so the tile whose core holds a line's anchor in the country finds it, once. directions:
    _open_directions of these anchors (the estimate's sample), handed to find_valid_lines instead of
    computing them again. no_values: when step 2 left prominence and drop out (found.prominence None),
    the lines carry none (find_valid_lines' anchor_values None): the estimate's sample, which only counts
    lines and never reads them."""
    import linesearch as ls

    p, grid = plan.params, plan.grid
    anchors = found.anchors
    if first is not None:  # a sample of the core's anchors (sample_estimate)
        if data.partner is not None:
            raise ValueError("_pair_search: no sample across a border (Data.partner)")
        first = np.asarray(first, dtype=bool)
    elif core is not None:  # pairs only from the anchors in the core: the overlap is for partners
        left, bottom, right, top = core
        x, y = grid.pixel_to_xy(anchors[:, 0], anchors[:, 1])
        first = (left <= x) & (x < right) & (bottom <= y) & (y < top)
    marked = None
    if data.partner is not None:
        partners = np.asarray(data.partner[anchors[:, 0], anchors[:, 1]]) != 0
        if partners.any():
            marked = partners if first is None else partners | ~first
            first = None if first is None else first | partners
            marked = marked.astype(np.uint8)
    _count(plan, "grids", 1)
    _count(plan, "anchors_kept", len(anchors))  # what the line search gets
    # Deferred (the count mode): the values of the anchors of each part's lines, then of every useful
    # anchor once lines come in many parts (linesearch.LazyAnchorValues; terrain.py gives a subset the
    # values it has among all the anchors, bit for bit)
    values = (ls.LazyAnchorValues(lambda idx: np.column_stack(_anchor_values(plan, data, anchors[idx], crop=True)),
                                  len(anchors))
              if found.prominence is None else np.column_stack([found.prominence, found.drop]))
    if no_values and found.prominence is None:  # a sample counts lines: their values are never computed
        values = None
    # With an end zone or A-frames the buckets of the zone and the core, from which the A-frame heights
    # each line needs follow (helpers.lift_values: the columns END_VALUES, in the table and in each part
    # handed to a sink); the margins are dropped then. At 0 / 0 no buckets: the columns of before
    ends = bool(plan.end_zone or plan.lift)
    zones = ((0.0, plan.end_zone) if plan.end_zone else (0.0,)) if ends else ()
    delta = sh.end_delta(sag_table) if ends else 0.0

    def end_values(table: sh.LineTable):
        margins = table.columns.pop("zone_margins", np.zeros((len(table), len(zones))))  # none: an empty table
        table.columns.pop("zone_margins_nmpt", None)  # the surface's: reject and mark decided already
        needed, no_zone = sh.lift_values(margins, delta, plan.lift)
        del margins
        table.columns.update(zip(sh.END_VALUES, (needed, no_zone)))

    def ended(part: sh.LineTable):
        end_values(part)
        sink(part)

    reducer = behind = None
    if plan.square and sink is None:
        reducer = samelines.BestPerSquarePair(plan.square, grid, core, check)
        check = None  # find_valid_lines takes a sink or a check: the reducer asks the check

        def reduce_part(part: sh.LineTable):
            if ends:
                end_values(part)
            reducer(part)

        # The end values and the reducer of each part on a thread of their own, while the next pairs are searched.
        # Nothing behind this queue may start a numba kernel, parallel or not (samelines.Behind): the square
        # rule's reducer and its end values only, never a sink handed in by a caller
        sink = behind = samelines.Behind(reduce_part)
    try:
        lines = ls.find_valid_lines(data.elevation, data.surface, anchors, plan.resolution,
                                    p.min_length, p.max_length, plan.nmpt, line_threads(p),
                                    sag_table, p.max_anchor_diff / 100, p.max_anchor_diff_m, first,
                                    p.high_above, sh.LineLimits(p.min_height, p.min_mean_height,
                                                                p.min_high_share, p.max_wall_angle),
                                    values, found.strong, stats=plan.funnel, check=check,
                                    sink=ended if ends and sink is not None and behind is None else sink,
                                    end_zone=plan.end_zone, lift=plan.lift, zones=zones, partner=marked,
                                    directions=directions)
    except SearchError:
        if reducer is not None:  # the reducer's check stopped the search: the bar of the pairs is still open
            behind.stop()  # the reducer is read only when its thread has ended
            progress.compute.finish(f"{reducer.counts()['kept']} kept, stopped")
        raise
    finally:
        if behind is not None:
            behind.stop()  # whatever ended the search, no thread is left
    if reducer is not None:
        counts = reducer.counts()
        lines = reducer.table()
        if ends and sh.END_VALUES[0] not in lines.columns:  # no line at all: the empty table's columns, in order
            count = lines.columns.pop(samelines.COLUMN)
            end_values(lines)
            lines.columns[samelines.COLUMN] = count
        if counts["found"]:
            plan.emit("info", f"Square rule: {counts['kept']} of {counts['found']} lines kept, one per pair of "
                              f"{plan.square:g} m anchor squares")
        return lines.reorder(np.argsort(-lines.columns["length"], kind="stable"))  # longest first, as without
    if ends and sink is None:
        end_values(lines)
    return lines


def count_tile(plan: Plan, data: Data, core: Optional[tuple], sink: Callable[[sh.LineTable], None],
               sag_table=None) -> Dict[str, int]:
    """Steps 2 and 3 of a tile in count mode (the country layer): the valid lines go to sink part
    by part (linesearch.find_valid_lines(sink=)), each part with "a1", "a2", the LINE_VALUES, with an
    end zone or A-frames the END_VALUES ("lift_needed", "lift_no_zone": as _lines' table has them), and
    "water_px" (int64: linesearch.covered_pixels of data.water), and nothing is kept. The same
    anchors, first mask (core), line limits and arguments as _lines; no step 4 (the sink decides
    which first anchors lie in core), no "no steep terrain"/"no lines" errors (an empty grid hands
    the sink nothing), no _early_check or _check_lines (limits.anchors_max stays). The model "sag"
    uses sag_table, or when None the EnvelopeTable of plan.rigging and the lengths built once per
    process (_sag_table, as _lines': 1-3 s a tile before 2026-11-15). Returns plan.funnel with this
    call's counts added.

    With Data.partner (Plan.partners: a border tile of a country) the anchors of the zone beyond the
    outline pair with those inside (_anchors, _pair_search), and a line across the border is found
    only by the tile whose core holds its anchor in the country (the sink keeps it whatever its first
    anchor in pixel order: countcube.TileCounter skips the core's test of a line with a border); each
    part then also has "partner" (uint8: Data.partner at the anchor outside the outline, 0 for a line
    inside) and "border" (int8: 0 inside, 1 when the anchor in the country is the first by (lon, lat),
    the line's cell, else 2: _BorderSides)."""
    import linesearch as ls

    p, emit = plan.params, plan.emit
    found = _anchors(plan, data, quiet=True, deferred=True)
    if found is None:
        return plan.funnel
    _step(plan, 3, "evaluating anchor pairs")
    if p.model != "sag":
        sag_table = None
    elif sag_table is None:
        key = (dataclasses.astuple(plan.rigging), p.min_length, p.max_length)
        if key not in _SAG_TABLES:
            emit("info", "Precomputing the sag estimator for all line lengths...")
        sag_table = _sag_table(*key)
    water = data.water
    sides = _BorderSides(plan.grid, data.partner) if data.partner is not None else None

    def with_water(part: sh.LineTable):
        part.columns["water_px"] = ls.covered_pixels(part.columns["a1"], part.columns["a2"], water)
        if sides is not None:
            sides(part)
        sink(part)

    _pair_search(plan, data, found, core, sag_table, sink=with_water)
    return plan.funnel


class _BorderSides:
    """The columns "partner" and "border" of a count's part across a border (count_tile with
    Data.partner): partner the value of Data.partner at the anchor outside the outline (a partner never
    pairs with a partner, so one anchor of a line is inside; 0 for a line inside), border 0 for a line
    inside, 1 when the anchor in the country is the first by (lon, lat) (the smaller lon, then lat: the
    line's cell, as countcube.TileCounter takes it), else 2. The anchors of the lines across go to WGS84
    as the counter takes them (grid.pixel_to_xy, countcube's transformer of the CRS: a point's values do
    not depend on the batch), so both pick the same first anchor."""

    def __init__(self, grid, partner: np.ndarray):
        import countcube
        self.grid, self.partner = grid, partner
        self.transformer = countcube._to_wgs84(grid.crs)

    def __call__(self, part: sh.LineTable):
        c = part.columns
        a1, a2 = np.asarray(c["a1"]), np.asarray(c["a2"])
        p1 = np.asarray(self.partner[a1[:, 0], a1[:, 1]])
        p2 = np.asarray(self.partner[a2[:, 0], a2[:, 1]])
        side = np.maximum(p1, p2)
        border = np.zeros(len(a1), dtype=np.int8)
        across = np.flatnonzero(side)
        if len(across):
            w = self.grid.width
            codes = np.concatenate([a1[across, 0].astype(np.int64) * w + a1[across, 1],
                                    a2[across, 0].astype(np.int64) * w + a2[across, 1]])
            unique, inverse = np.unique(codes, return_inverse=True)
            x, y = self.grid.pixel_to_xy(unique // w, unique % w)
            lon, lat = self.transformer.transform(x, y)
            inverse = inverse.reshape(-1)
            lon, lat = np.asarray(lon, dtype=np.float64)[inverse], np.asarray(lat, dtype=np.float64)[inverse]
            k = len(across)
            first = (lon[:k] < lon[k:]) | ((lon[:k] == lon[k:]) & (lat[:k] <= lat[k:]))
            border[across] = np.where(first == (p1[across] == 0), 1, 2)  # a1 in the country and first, or neither
        c["partner"], c["border"] = side, border


def line_coordinates(lines: sh.LineTable, grid, nmpt: Optional[str], res: float, water: Optional[np.ndarray],
                     filled: Optional[np.ndarray], core: Optional[tuple] = None) -> sh.LineTable:
    """Step 4 before the groups, in place (no second table of the lines): their coordinates
    (mapping.coordify), only the lines whose first anchor lies in core (a tile's bounds) when
    given, and their metres over water and over filled gaps. Returns the lines."""
    import linesearch as ls  # numba (see _lines)
    results = mp.coordify(lines, grid, nmpt)
    if core is not None:
        left, bottom, right, top = core
        x, y = mp.first_anchor(results).T
        inside = (left <= x) & (x < right) & (bottom <= y) & (y < top)
        del x, y
        results.reorder(inside)
        del inside
    a1, a2 = results.columns["a1"], results.columns["a2"]
    progress.compute.start("over water and filled gaps", 2, unit="mask")
    results.columns["water_m"] = ls.covered_metres(a1, a2, res, water)
    progress.compute.update(1)
    results.columns["filled_m"] = ls.covered_metres(a1, a2, res, filled)
    progress.compute.finish()
    return results


def _fixed_order(plan: Plan, lines: sh.LineTable) -> sh.LineTable:
    """With an end zone or A-frames, the lines (with coordinates, in place) in one fixed order: best
    clearance first, then longest, then by the first anchor's pixel (row, col) and the second's, as
    northing descending and easting ascending, which tiles share with one grid. The rule sets the
    clearance of many lines at the first step from an anchor, so parallel lines tie exactly on
    clearance and length, and lines tied so would keep the order they were found in, which tiles
    change: the groups (mapping.group_lines and the browser's groupLines read the lines in this
    order) and every file then differ. Without the options the order of before (the checksums)."""
    if not (plan.end_zone or plan.lift) or not len(lines):
        return lines
    c = lines.columns
    return lines.reorder(np.lexsort((c["a2_xy"][:, 0], -c["a2_xy"][:, 1], c["a1_xy"][:, 0], -c["a1_xy"][:, 1],
                                     -c["length"], -c["clearance"])))


def _count(plan: Plan, key: str, n: int):
    """Add to a count of the line search's funnel (Plan.funnel)."""
    plan.funnel[key] = plan.funnel.get(key, 0) + int(n)


def _check_lines(plan: Plan, count: int, pixels: int = 0, points: int = 0):
    """Refuse more lines than plan.limits allows, or than fit with grids of this many pixels (and
    profiles of this many points: a circle's) into the memory free when the search started
    (before their coordinates, profiles, groups and files)."""
    if plan.limits and plan.limits.lines_max and count > plan.limits.lines_max:
        advice = messages.line_advice(plan.params)
        raise SearchError(f"{count} lines, at most {plan.limits.lines_max} on this site; "
                          f"{messages.advice_cli(advice)}", "too_many_lines",
                          n=count, max=plan.limits.lines_max, advice=advice)
    if plan.memory is not None and memory_needed(pixels, count, points) > plan.memory:
        fits = lines_fitting(plan.memory, pixels, points / max(count, 1))  # with the mean profile of these lines
        advice = messages.line_advice(plan.params)
        raise SearchError(f"{count} lines, at most {fits} fit into the memory of this site; "
                          f"{messages.advice_cli(advice)}",
                          "too_many_lines_memory", n=count, max=fits, advice=advice)


def _early_check(plan: Plan, before: int, pixels: int) -> Optional[Callable[[int], None]]:
    """The check find_valid_lines makes after each part of the pairs it evaluates (F7, with
    Plan.early_stop): the valid lines so far and those of the tiles done already against lines_max
    (with limits), and against Plan.memory with grids of this many pixels but no profiles (for a
    user without limits too: a compute slot's budget is a safeguard; a lower bound of what
    _check_lines asks for these lines, so it refuses only what that would refuse). None with the
    switch off or nothing to check: _check_lines decides on the exact count. With the square rule
    (Plan.square) both count the kept lines, never the found ones: the reducer of _pair_search calls
    this check with its kept lines so far (they only grow: still a lower bound), and a tiled search
    counts the lines its tiles kept, which it holds until the join (a pair of squares with lines of
    two tiles counts twice until then)."""
    lines_max = plan.limits.lines_max if plan.limits else None
    if not plan.early_stop or (not lines_max and plan.memory is None):
        return None

    def check(count: int):
        total = before + count
        if lines_max and total > lines_max:
            advice = messages.line_advice(plan.params)
            raise SearchError(f"more than {lines_max} lines (the search stopped at {total}), at most "
                              f"{lines_max} on this site; "
                              f"{messages.advice_cli(advice)}", "too_many_lines_early",
                              n=total, max=lines_max, advice=advice)
        if plan.memory is not None and memory_needed(pixels, total) > plan.memory:
            fits = lines_fitting(plan.memory, pixels)
            advice = messages.line_advice(plan.params)
            raise SearchError(f"more than {fits} lines (the search stopped at {total}), at most {fits} fit into the "
                              f"memory of this site; "
                              f"{messages.advice_cli(advice)}", "too_many_lines_memory_early",
                              n=total, max=fits, advice=advice)
    return check


def _samples(plan: Plan) -> bool:
    """Whether a search estimates its lines from a sample before its pairs (sample_estimate,
    _estimate_check): where _early_check checks, so with Plan.early_stop and the line limit or
    Plan.memory (the web worker); never the command line or the regression set (no limits, no memory:
    their files and seconds stay as before)."""
    return _early_check(plan, 0, 0) is not None


def _no_event(kind: str, text: str):
    """on_event of a sample's plan: its steps say nothing (the search's own messages come after it)."""


def _open_directions(plan: Plan, data: Data, found: Anchors, sag_table) -> tuple:
    """linesearch.free_directions of found.anchors, (useful, rings, slot), with the arguments
    find_valid_lines derives from _pair_search's (its set-up repeated here: gain, cap, offset, the end
    zone's delta; tests/test_sample_estimate.py keeps them equal), under the Compute bar "free
    directions". The estimate's sample asks for them once and hands them to its pair search
    (_pair_search(directions=)), which then does not compute them again."""
    import linesearch as ls  # numba (see _lines)

    p = plan.params
    delta, _ = sh.end_zone_rule(sag_table, plan.end_zone, plan.lift)
    if sag_table is None:
        gain, cap, offset = -sh.SLOPE, np.inf, sh.LEASH_FALL
    else:
        gain, cap = p.max_anchor_diff / 100 * math.sqrt(2), p.max_anchor_diff_m
        offset = sag_table.rig.fall_zone + min(0.0, float(np.ascontiguousarray(sag_table.sag).min()))
    anchors = np.ascontiguousarray(found.anchors, dtype=np.int64)
    progress.compute.start("free directions", 1, unit="step")
    directions = ls.free_directions(np.asarray(data.elevation), anchors, plan.resolution, gain, cap, offset,
                                    p.min_length, p.max_length, plan.end_zone, plan.lift, delta)
    progress.compute.finish()
    return directions


def _open_anchors(plan: Plan, data: Data, found: Anchors, sag_table) -> np.ndarray:
    """The indices of found.anchors with an open direction, ascending: the useful anchors of
    linesearch.free_directions (_open_directions' first array), the only ones pairs start from."""
    return _open_directions(plan, data, found, sag_table)[0]


def _distinct_pairs(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """The distinct pairs (a[i], b[i]), sorted by a, then b."""
    order = np.lexsort((b, a))
    a, b = a[order], b[order]
    new = np.ones(len(a), dtype=bool)
    new[1:] = (a[1:] != a[:-1]) | (b[1:] != b[:-1])
    return a[new], b[new]


class _KeySet:
    """Distinct pairs of int64 gathered part by part (the keys of the square rule a sample sees): each
    part's made distinct at once, all of them whenever the rows held pass twice the distinct ones."""

    def __init__(self):
        self.parts: List[Tuple[np.ndarray, np.ndarray]] = []
        self.rows, self.limit = 0, 1 << 20

    def add(self, a: np.ndarray, b: np.ndarray):
        if len(a):
            self.parts.append(_distinct_pairs(a, b))
            self.rows += len(self.parts[-1][0])
            if self.rows > self.limit:
                self._compact()

    def _compact(self):
        if len(self.parts) > 1:
            self.parts = [_distinct_pairs(np.concatenate([a for a, _ in self.parts]),
                                          np.concatenate([b for _, b in self.parts]))]
            self.rows = len(self.parts[0][0])
        self.limit = max(self.limit, 2 * self.rows)

    def pairs(self) -> Tuple[np.ndarray, np.ndarray]:
        self._compact()
        return self.parts[0] if self.parts else (np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64))


class _EstimateStopped(Exception):
    """sample_estimate's stop: a part of its pairs came after the running estimate had passed the limit of
    its stop, so work was left and the refusal is certain; lower: the running estimate at the crossing (the
    tiles done already included), a lower bound of the whole pass's estimate. Never a SearchError: its
    callers (_estimate_tiles, _lines) clean up, then raise the stopped refusal (_refuse_stopped)."""

    def __init__(self, lower: float):
        super().__init__(lower)
        self.lower = lower


def _stop_limit(plan: Plan, pixels: int) -> Optional[float]:
    """The running estimate over which _estimate_check's refusal is certain, with the reason it would give:
    REFUSE_FACTOR times the line limit when the plan has one (that check comes first, so its refusal wins
    whenever it passes); without one, times the lines that fit into Plan.memory with grids of these pixels
    (the same pixels _estimate_check gets); None with neither (no stop). So with a line limit a request
    only the memory would refuse runs its whole pass, as before."""
    lines_max = plan.limits.lines_max if plan.limits else None
    if lines_max:
        return REFUSE_FACTOR * lines_max
    if plan.memory is not None:
        return REFUSE_FACTOR * lines_fitting(plan.memory, pixels)
    return None


def _refuse_stopped(plan: Plan, lower: float, pixels: int):
    """The refusal of an estimate that stopped before its end (sample_estimate's stop, _stop_limit's
    reason): too_many_lines_estimate_stopped, or without a line limit too_many_lines_memory_estimate_stopped,
    with n the lower bound as a whole number (rounded down), more its words rounded down to two digits
    (_lines_text_down), max and limit the limit and its words, and the advice (messages.line_advice). It
    writes no funnel count ("estimate" stays the whole pass's): jobs._write_refusal takes n."""
    n = int(math.floor(lower))
    lines_max = plan.limits.lines_max if plan.limits else None
    advice = messages.line_advice(plan.params)
    if lines_max:
        raise SearchError(f"more than {n} lines with these settings, at most {lines_max} on this site: the estimate "
                          f"stopped there; {messages.advice_cli(advice)}", "too_many_lines_estimate_stopped",
                          n=n, more=_lines_text_down(n), max=lines_max, limit=_lines_text(lines_max), advice=advice)
    fits = lines_fitting(plan.memory, pixels)
    raise SearchError(f"more than {n} lines with these settings, at most {fits} fit into the memory of this site: the "
                      f"estimate stopped there; {messages.advice_cli(advice)}",
                      "too_many_lines_memory_estimate_stopped",
                      n=n, more=_lines_text_down(n), max=fits, limit=_lines_text(fits), advice=advice)


def sample_estimate(plan: Plan, data: Data, found: Anchors, core: Optional[tuple], sag_table, tile: int,
                    fraction: Optional[float] = None, seed: Optional[int] = None, *,
                    directions: Optional[tuple] = None,
                    stop: Optional[Tuple[float, float]] = None) -> Tuple[float, float, int, int]:
    """The lines of a grid (a tile: its core's, bounds; None: the grid's) estimated from a sample before its
    pair search, from step 2's anchors (found) whose pairs the search would start: those with an open
    direction (_open_anchors) in the core. Returns (lines, variance, k, n): the estimate, its variance,
    k units sampled of n; fraction None: SAMPLE_FRACTION; seed None: the search's (below).

    The units are put in a random order by numpy.random.default_rng([seed, tile]) (seed: the first 8 hex
    digits of _search_hash, so the same request gets the same estimate; tile: its index, 0 for one grid)
    and the first k = max(1, round(fraction n)) are taken. Without the square rule (part P4's design) a
    unit is an anchor: the lines found from the sampled anchors (_pair_search with them as first and a
    counting sink: a line counts once, from its first anchor) times n / k estimate the lines found. With it
    (Plan.square; part M2's design 1b) a unit is a square of the rule's lattice (samelines.side) holding
    such an anchor, every one of them in a sampled square starts pairs, and the distinct keys
    (samelines.square_keys) of the lines whose first anchor lies in the key's first square, times n / k,
    estimate the lines kept, which the limits count (a key whose lines all start in its second square is
    never seen: at a fraction of 1 about 0.1 % under the kept lines where measured, more in tiles of a few
    hundred metres, whose edges cut many pairs of squares). The variance is
    Horvitz-Thompson's of a simple random sample, n² (1 - k / n) s² / k, s² of the lines (keys) per
    sampled unit. The search is not changed (its funnel and messages left alone, find_valid_lines' printed
    lines dropped), and the result is the same for any number of threads.

    The free directions of the anchors (_open_directions; directions: given by the caller) are asked
    for once and handed to the sample's pair search, which does not compute them again.

    stop: (before, limit), the estimate of the tiles done already and the running estimate over which
    the pass's refusal is certain (_stop_limit): the count only grows while the parts come in, so once
    before plus this sample's running estimate (with the square rule the distinct keys after a
    compaction, never the rows held) is over limit, the whole pass would be too. The crossing is noted
    when a part is counted and acted on when the next part arrives: _EstimateStopped, with the running
    estimate at the crossing (a lower bound), after the open bar of the pairs is closed. A sample whose
    last part crosses ends as without stop (its caller decides on the whole estimate). The parts reach
    the count in a fixed order, so the place of a stop and its number never depend on the threads."""
    grid, anchors = plan.grid, found.anchors
    fraction = SAMPLE_FRACTION if fraction is None else fraction
    if seed is None:
        seed = int(_search_hash(plan)[:8], 16)
    if directions is None:
        directions = _open_directions(plan, data, found, sag_table)
    useful = directions[0]
    if core is not None:
        left, bottom, right, top = core
        x, y = grid.pixel_to_xy(anchors[useful, 0], anchors[useful, 1])
        useful = useful[(left <= x) & (x < right) & (bottom <= y) & (y < top)]
    side = plan.square
    where = units = None
    if side:  # the squares of the useful anchors, as samelines.square_keys numbers them
        x, y = grid.pixel_to_xy(anchors[useful, 0], anchors[useful, 1])
        squares = (np.floor(x / side).astype(np.int64) << 32) + np.floor(y / side).astype(np.int64)
        units, where = np.unique(squares, return_inverse=True)
        where = where.reshape(-1)
    n = len(units) if side else len(useful)
    if not n:
        return 0.0, 0.0, 0, 0
    k = max(1, int(round(fraction * n)))
    chosen = np.zeros(n, dtype=bool)
    chosen[np.random.default_rng([seed, tile]).permutation(n)[:k]] = True
    start = useful[chosen[where]] if side else useful[chosen]
    first = np.zeros(len(anchors), dtype=bool)
    first[start] = True
    width, counted, keys = grid.width, [0], _KeySet()
    starts = np.sort(anchors[start, 0].astype(np.int64) * width + anchors[start, 1])  # the sampled anchors' pixels
    before, limit = stop if stop is not None else (0.0, None)
    crossed: List[float] = []  # the running estimate when it passed limit (stop)

    def count(part: sh.LineTable):
        if crossed:  # a part after the crossing: work was left and the refusal is certain
            raise _EstimateStopped(crossed[0])
        c = part.columns
        if not len(part):
            return
        if not side:  # the lines, and each one's first anchor (smaller column, then larger row) for s²
            a1, a2 = np.asarray(c["a1"]), np.asarray(c["a2"])
            one = (a1[:, 1] < a2[:, 1]) | ((a1[:, 1] == a2[:, 1]) & (a1[:, 0] > a2[:, 0]))
            at = np.where(one[:, None], a1, a2)
            at = np.minimum(np.searchsorted(starts, at[:, 0].astype(np.int64) * width + at[:, 1]), k - 1)
            per[:] += np.bincount(at, minlength=k)
            counted[0] += len(part)
            if limit is not None and before + counted[0] * (n / k) > limit:  # the count only grows
                crossed.append(before + counted[0] * (n / k))
            return
        x1, y1 = grid.pixel_to_xy(c["a1"][:, 0], c["a1"][:, 1])
        x2, y2 = grid.pixel_to_xy(c["a2"][:, 0], c["a2"][:, 1])
        one = (x1 < x2) | ((x1 == x2) & (y1 <= y2))  # the first anchor: smaller x, then y
        xa, ya = np.where(one, x1, x2), np.where(one, y1, y2)
        ka, kb = samelines.square_keys(xa, ya, np.where(one, x2, x1), np.where(one, y2, y1), side)
        own = (np.floor(xa / side).astype(np.int64) << 32) + np.floor(ya / side).astype(np.int64)
        mine = ka == own  # a key counts only from its first square
        keys.add(ka[mine], kb[mine])
        # the rows held count a key once per part (more than the tile's keys): they only call for a compaction,
        # and only the distinct keys after it (a lower bound of the tile's count) may stop the pass
        if limit is not None and before + keys.rows * (n / k) > limit:
            keys._compact()
            if before + keys.rows * (n / k) > limit:
                crossed.append(before + keys.rows * (n / k))

    per = np.zeros(k, dtype=np.int64)  # the lines (keys) of each sampled unit
    quiet = dataclasses.replace(plan, emit=_no_event, funnel={})
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # find_valid_lines' summary of the sample, not the search's
            _pair_search(quiet, data, found, core, sag_table, sink=count, first=first, directions=directions,
                         no_values=True)
    except _EstimateStopped:
        progress.compute.finish("stopped")  # the bar of the sample's pairs is still open
        raise
    if side:
        ka, _ = keys.pairs()
        counted[0] = len(ka)
        sampled = units[chosen]  # ascending; a key's first square is one of them
        per = np.bincount(np.minimum(np.searchsorted(sampled, ka), k - 1), minlength=k)
    variance = 0.0
    if k > 1:
        y = per.astype(np.float64)
        s2 = float(((y - y.mean()) ** 2).sum() / (k - 1))
        variance = n ** 2 * (1 - k / n) * s2 / k
    return counted[0] * (n / k), variance, k, n


def _lines_text(n: int, unit: bool = True) -> str:
    """A number of lines as the estimate's texts show it, to two significant digits: under a million a plain
    number with a space between the thousands ("42 000", "870"), from a million in millions ("3.2 million",
    "24 million"; the number alone with unit False). The page shows these strings as they are."""
    rounded = int(float(f"{max(0, int(n)):.2g}"))
    if rounded >= 1_000_000:
        return f"{float(f'{rounded / 1e6:.2g}'):g}" + (" million" if unit else "")
    return f"{rounded:,}".replace(",", " ")


def _lines_text_down(n: int) -> str:
    """A lower bound of lines in the form of _lines_text, but rounded DOWN to two significant digits, so the
    words are never above the number (1 967 743: "1.9 million", 1 999 999: "1.9 million", 42 999: "42 000",
    999: "990"); in whole numbers, never a float's rounding."""
    n = max(0, int(n))
    step = 10 ** max(0, len(str(n)) - 2)
    down = n // step * step
    if down >= 1_000_000:  # a multiple of 100 000 at least: its millions with one decimal at most
        whole, tenths = divmod(down // 100_000, 10)
        return f"{whole}.{tenths} million" if tenths else f"{whole} million"
    return f"{down:,}".replace(",", " ")


def _shown(n: int, lo: int, hi: int) -> Dict[str, object]:
    """The parameters of an estimate in its texts: the numbers (n, lo, hi) and their words (about, low, high:
    "About 3.2 million lines (2.6 to 3.9 million)", "About 42 000 lines (38 000 to 46 000)")."""
    both = int(float(f"{max(0, lo):.2g}")) >= 1_000_000  # both ends in millions: the word once, after the second
    return dict(n=n, lo=lo, hi=hi, about=_lines_text(n), low=_lines_text(lo, unit=not both), high=_lines_text(hi))


def _estimate_check(plan: Plan, estimate: float, se: float, pixels: int):
    """The decision on a search's estimate before its pairs (sample_estimate, summed over the tiles; se its
    standard error): over REFUSE_FACTOR times the line limit refused at once (too_many_lines_estimate),
    or times the lines that fit into Plan.memory with grids of this many pixels and no profiles, as
    _early_check counts them (too_many_lines_memory_estimate), with the refusal's advice
    (messages.line_advice); else a note of the estimate and its interval of two standard errors, and from
    ACCEPT_FACTOR times a limit a warning that the search is close to it. A prediction, not a lower bound
    as _early_check's: the full search's checks stay and decide at its end. The estimate goes to the
    funnel ("estimate" of jobs.FUNNEL_STEPS) beside the lines found."""
    n = int(round(estimate))
    lo, hi = max(0, int(round(estimate - 2 * se))), int(round(estimate + 2 * se))
    plan.funnel["estimate"] = n
    lines_max = plan.limits.lines_max if plan.limits else None
    fits = lines_fitting(plan.memory, pixels) if plan.memory is not None else None
    shown = _shown(n, lo, hi)
    if lines_max and estimate > REFUSE_FACTOR * lines_max:
        advice = messages.line_advice(plan.params)
        raise SearchError(f"about {n} lines ({lo} to {hi}) estimated from a sample before the search's pairs, at "
                          f"most {lines_max} on this site; {messages.advice_cli(advice)}", "too_many_lines_estimate",
                          **shown, max=lines_max, limit=_lines_text(lines_max), advice=advice)
    if fits is not None and estimate > REFUSE_FACTOR * fits:
        advice = messages.line_advice(plan.params)
        raise SearchError(f"about {n} lines ({lo} to {hi}) estimated from a sample before the search's pairs, at "
                          f"most {fits} fit into the memory of this site; {messages.advice_cli(advice)}",
                          "too_many_lines_memory_estimate", **shown, max=fits, limit=_lines_text(fits), advice=advice)
    plan.emit("info", messages.Note(f"About {n} lines ({lo} to {hi}) with these settings, estimated from a "
                                    f"sample before the search's pairs", "estimate_lines", **shown))
    close = [limit for limit in (lines_max, fits) if limit is not None and estimate >= ACCEPT_FACTOR * limit]
    if close and estimate > 0:  # an estimate of no line is close to nothing (a limit of 0: the grids fill the memory)
        limit = min(close)
        plan.emit("warning", messages.Note(f"That is close to the limit of {limit} lines: the search goes on and "
                                           f"stops if it passes it", "estimate_close", max=limit,
                                           limit=_lines_text(limit)))


def _estimate_tiles(plan: Plan, area: Data):
    """The estimate of a tiled search before the first tile's step 3: every tile's window of the area's
    grids (_tile_data, in work/sample<k>/), its anchors (step 2, not kept: the tile finds them again) and
    its sample (sample_estimate), summed; then the decision with the last tile's pixels (the grids held
    with all the lines at the search's last check of a tile).

    The pass stops as soon as its refusal is certain and work is left (_stop_limit; the sum only grows):
    inside a tile's sample (sample_estimate's stop) or, when a tile's whole estimate took the sum over the
    limit, before the next tile's window and anchors. The tile in work is cleaned up as a finished one
    (its grids closed, its sample<k> folder removed), then the stopped refusal is raised
    (_refuse_stopped). A pass that crosses only with its last part ends as before (_estimate_check).

    Its anchors leave prominence and drop out unless a limit needs them (_anchors(deferred=True), the
    switch of the country layer's count mode; the one place that decides): the sample counts lines
    and never reads the values (_pair_search(no_values=True)). The tile loop computes them as before."""
    p = plan.params
    table = _sag_table(dataclasses.astuple(plan.rigging), p.min_length, p.max_length) if p.model == "sag" else None
    quiet = dataclasses.replace(plan, emit=_no_event, funnel={})
    last = plan.tiles[-1][1]
    pixels = last.width * last.height
    limit = _stop_limit(plan, pixels)
    lines = variance = 0.0
    stopped = None
    for k, (core, tile) in enumerate(plan.tiles):
        if limit is not None and lines > limit:  # a tile is left and the sum is over: certain
            stopped = lines
            break
        work = os.path.join(plan.paths.work, f"sample{k}")
        os.makedirs(work, exist_ok=True)
        tile_plan = dataclasses.replace(quiet, grid=tile, paths=Paths(plan.paths.data, work), tiles=None,
                                        tile_label=f"Estimate, tile {k + 1}/{len(plan.tiles)} · ")
        data = _tile_data(area, plan.grid, tile, work, None)
        found = _anchors(tile_plan, data, quiet=True, deferred=True)  # values only when a limit needs them
        if found is not None:
            progress.set_step(f"{tile_plan.tile_label}Step 3/{STEPS}: estimating the lines")
            try:
                estimate, var, _, _ = sample_estimate(tile_plan, data, found, core, table, k,
                                                      stop=None if limit is None else (lines, limit))
                lines, variance = lines + estimate, variance + var
            except _EstimateStopped as over:  # noted here, raised after the clean-up (no frame keeps the grids)
                stopped = over.lower
        del data, found
        gc.collect()  # close the memory-mapped grids before deleting them (Windows)
        shutil.rmtree(work, ignore_errors=True)
        if stopped is not None:
            break
    if stopped is not None:
        _refuse_stopped(plan, stopped, pixels)
    _estimate_check(plan, lines, math.sqrt(variance), pixels)


def _run_name(plan: Plan) -> str:
    """The run's name: --name, an OSM area's name (an object picked by its type and id: its lookup's name, never the
    request's label), the area's text, or the place's name of the centre."""
    p = plan.params
    names = getattr(getattr(plan, "area", None), "names", None) or {}  # Polygon.names (a plan's stand-in may lack it)
    if p.name:
        return p.name
    if p.area and p.area.startswith("osm:"):
        return osm.area_name(p.area, names.get(p.area))
    if p.area:
        return _area_text(p, names)
    lat, lon = plan.area.center
    return rn.place_name(lat, lon, plan.paths.cache) or (ar.DRAWN if p.geometry is not None else f"{lat:.5f}, {lon:.5f}")


def _search_hash(plan: Plan) -> str:
    """What identifies the same tiled search, to resume it."""
    return _hash_of(_search_key(plan))


def _hash_of(key: Dict) -> str:
    return hashlib.sha1(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]


def _search_keys(plan: Plan) -> List[str]:
    """The hashes an unfinished tiled run of this search may hold: _search_hash, and for a sag search at 3 m
    also its hash of before migration 17 of jobs.sqlite. A web request that left the fall zone out was hashed
    with the default's int 3 until 2026-11-14; the migration wrote 3 into it, which validates as the float 3.0,
    so its hash moved. The second key is still made, and a run under it is recognised as this search's (a saved one
    gets its "done" mark), but it is not taken up: such a run was begun before a run kept what its tiles were cut
    from (_cut_of), so it starts anew (_open_run)."""
    key = _search_key(plan)
    hashes = [_hash_of(key)]
    p = key["params"]
    if p["model"] == "sag" and p["fall_zone"] == 3 and not isinstance(p["fall_zone"], int):
        key["params"] = {**p, "fall_zone": 3}
        hashes.append(_hash_of(key))
    return hashes


def _search_key(plan: Plan) -> Dict:
    """The parameters _search_hash hashes. Where a field keeps the hash of before (the comments below), a run under
    that hash is recognised as this search's; an unfinished one is taken up only when it also kept what its tiles
    were cut from (_cut_of, _open_run), which no run begun before that did: those start anew."""
    p = plan.params.model_dump(exclude={"name", "update", "no_html", "ortho", "ortho_detail", "threads",
                                        "opentopo_key", "tile_size", "group_distance", "group_by"})
    for name in ("min_elevation", "max_elevation"):  # unset: the hash of before (its run is this search's)
        if p[name] is None:
            del p[name]
    for name in ("end_zone", "anchor_lift", "same_line_square"):  # 0: the hash of before
        if p[name] == 0:
            del p[name]
    if not p["access"]:  # the access mark off: the hash of before
        del p["access"]
    # A picked OSM object by its type and id alone (osm.area_key): one key whatever its label; a name, a box, coast or a
    # file as it is (the hash of before: no request of before held an object)
    for name in ("area", "within"):
        p[name] = osm.area_key(p[name])
    # The formula never reads fall_zone (its lines, profiles and limits take the leash fall; only the rigging
    # saved for the map's estimator holds it): at the default, 6 m since 2026-11-14, its search keeps the hash of
    # before, made with 3 (an int when a web request left it out, a float from the command line), so it resumes
    if p["model"] != "sag" and p["fall_zone"] == 6:
        p["fall_zone"] = type(p["fall_zone"])(3)
    key = {"params": p, "source": plan.source.id, "resolution": plan.resolution}
    if plan.owner is not None:  # a user resumes only their own search (locally the hash of before)
        key["owner"] = plan.owner
    return key


# The versions of the results the code gives, each with the digest of the regression set's pinned results it was
# noted for; a tiled run keeps the newest version with its digest (_cut_of), so an unfinished run is taken up only by
# code of the same version and the same digest, which cuts the same lines. Every change of the pinned results adds a
# row (never a changed one; a row changed all the same gives another digest, so no run of before is taken up):
# tests/test_resume_cut.py fails until the row of the new digest is there.
RESULTS_DIGESTS = {1: "ef61ba6607b8c8af"}
RESULTS_VERSION = max(RESULTS_DIGESTS)
CUT_KEYS = ("grid", "cores", "outline", "obstacles", "results")  # what _cut_of records, progress.json's keys


def _cut_of(plan: Plan, tiles: list) -> Dict:
    """What the tiles of a tiled search are cut from, as a run's progress.json keeps it beside the search's hash
    (_progress): the grid (its bounds, width, height, resolution and CRS), the tiles' cores in their order, the
    checksum of the area's outline on the grid (area.outline_checksum of Grid.area_shape, the shape every tile's area
    mask is burned from: an edited area file, an OSM area whose data moved its outline), the obstacle rule
    (Plan.obstacles: None without a surface model) and the results: [RESULTS_VERSION, its digest in RESULTS_DIGESTS].
    _open_run takes a run up only when today's plan gives the same (a run that kept the results of another form, as
    the bare version, is unequal). The search's hash stays as it was (it seeds the estimate's sample)."""
    grid = plan.grid
    shape = getattr(grid, "area_shape", None)
    return {"grid": {"bounds": list(grid.bounds), "width": grid.width, "height": grid.height, "res": grid.res,
                     "crs": grid.crs},
            "cores": [list(core) for core, _ in tiles],
            "outline": None if shape is None else ar.outline_checksum(shape),
            "obstacles": plan.obstacles, "results": [RESULTS_VERSION, RESULTS_DIGESTS.get(RESULTS_VERSION)]}


def _kept_size_allowed(plan: Plan, core: float) -> bool:
    """Whether a tiled run's kept tile size, other than the plan's own, is one this search may compute, checked as
    the plan's own size is: with limits (Plan.limits), one _check_tiles does not refuse on today's grid (a smaller
    size gives more tiles); a larger size on a compute slot's budget (Plan.budget), at most what tile_core_size
    allows for that budget (the tile size given left out: the compute phase is given its download phase's). Never
    against the memory free now: it moves between sessions, and the tiles are meant to stay the same then. With
    neither (the command line) every size is allowed."""
    limits = getattr(plan, "limits", None)
    if limits:
        try:
            _check_tiles(plan.grid, plan.params, plan.resolution, core, limits)
        except SearchError:
            return False
    budget = getattr(plan, "budget", None)
    if budget is not None and core > plan.tile_core:
        max_px = limits.grid_mpx_max * 1e6 if limits and limits.grid_mpx_max else None
        sized = plan.params.model_copy(update={"tile_size": None})
        if core > tile_core_size(sized, plan.resolution, max_px, budget):
            return False
    return True


_held_runs: Dict[str, object] = {}  # the tiled runs this process holds: its lock file's path -> the FileLock


def _lock_key(runs_dir: str, run_id: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.join(runs_dir, cache.RUN_LOCKS, f"{run_id}.lock")))


def _hold_run(runs_dir: str, run_id: str) -> bool:
    """Take the hold of a tiled run for this process (cache.run_lock, without waiting): True when this process holds
    it now, also when it held it already (one hold per run, never nested: a search tried again in the process takes
    its own run up again), False when another process holds it. The lock object is kept in _held_runs: dropping
    its last reference would release it."""
    from filelock import Timeout
    key = _lock_key(runs_dir, run_id)
    if key in _held_runs:
        return True
    lock = cache.run_lock(runs_dir, run_id)
    try:
        lock.acquire(blocking=False)
    except Timeout:
        return False
    _held_runs[key] = lock
    return True


def _release_run(run: Dict, saved: bool):
    """End this process's hold of a tiled run (nothing for a run it does not hold: no file and no folder is made).
    `saved`: the run is saved (its run.json written), so its lock file is removed too; filelock removes it on
    release on Windows, keeps it on Linux. Removing it then is safe: a process that opened the old file before the
    removal and locks it after holds a file nobody else finds, and one that comes later makes a new file, but both
    read the run's state again under the hold (_open_run) and find run.json: neither takes the run up. A run that
    was not saved keeps its file on Linux, so a run that may be taken up again has one lock file at a time; such a
    file (a run whose save failed, or whose process was killed) stays until its next search saves the run. On
    Windows a saved run's lock file (an empty file) may stay too, when another process has it open at that instant."""
    lock = _held_runs.pop(_lock_key(os.path.dirname(run["path"]), run["id"]), None)
    if lock is None:
        return
    lock.release()
    if saved:
        with contextlib.suppress(OSError):
            os.remove(lock.lock_file)


def _read_state(path: str) -> Optional[Dict]:
    """A run's progress.json, None when it cannot be read or is no object."""
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def _open_run(plan: Plan) -> Dict:
    """The run folder of a tiled search: an unfinished one of the same search (whose tile
    size is then used again, so its finished tiles fit), or a new one. A run under a key of before (_search_keys)
    is recognised as this search's but kept nothing of what its tiles were cut from, so it is not taken up (a saved
    one gets its "done" mark); only a run under such a key that also holds today's values would be taken up, and its
    progress.json then rewritten under today's key. A progress.json that cannot be read (an empty one, left by a
    process killed while _progress wrote it before it wrote whole) is skipped: its run never resumes. A folder
    whose name starts with "." or "_" (runs/_locks, a run being removed) is no run.

    A run of the same search is taken up only when it was cut from what today's plan cuts its tiles from (_cut_of,
    kept in its progress.json): the same grid, the same cores of the tiles the plan gets when it is cut with the
    run's tile size, the same outline of the area, obstacle rule and results version with its digest; a kept tile
    size other than the plan's own only when this search's limits and budget allow it (_kept_size_allowed). A run
    that differs in any of them, or whose progress.json lacks them (a run begun before they were kept), is never
    held: its folder is not written, no lock file is made, no line names it, and the search looks on (a saved run of
    this search goes to the hold whatever it was cut from, for its "done" mark); with none left it opens a run of its
    own. Only the run taken up sets the plan's tile size and tiles.

    The run returned is held by this process (_hold_run: runs/_locks/<run id>.lock) until save_run saved it, its
    save failed, search_lines raised, or the process ends; a search_lines that returned without save_run being called
    leaves the hold with the process. The hold is taken before anything is written: a new run's before its
    progress.json says "running", a found run's before its folder is touched. A run another process holds is left
    alone: this search looks on, and starts a run of its own when none is left. Once the hold is taken the state is
    read again: a run saved meanwhile is not taken up, which is what makes removing a saved run's lock file safe
    (_release_run). A saved run (its run.json) is never taken up, whatever progress.json says: one still "running"
    (its "done" mark not written) gets the mark, its other fields as they were, when it can be written (a mark
    refused, as by another process that has the file open on Windows or by a full disk, stops nothing: run.json
    alone keeps the run from being taken up)."""
    keys = _search_keys(plan)
    key = keys[0]
    today = json.loads(json.dumps(_cut_of(plan, plan.tiles)))  # as progress.json holds it

    def this_search(state: Optional[Dict]) -> bool:
        """Whether a state is of an unfinished run of this search (its saved run too, when its mark is missing)."""
        return state is not None and state.get("status") == "running" and state.get("search") in keys \
            and state.get("access_skipped") == plan.access_skipped  # a mark left out: tiles without it

    def fitting(state: Optional[Dict]) -> Optional[list]:
        """The plan's tiles cut with the run's tile size when the run fits this search, None when it does not."""
        if not this_search(state):
            return None
        if any(k not in state for k in CUT_KEYS):  # a run begun before they were kept: it starts anew
            return None
        if any(state[k] != today[k] for k in CUT_KEYS if k != "cores"):
            return None
        core = state.get("tile_core")
        if core == plan.tile_core:
            return plan.tiles if state["cores"] == today["cores"] else None
        if isinstance(core, bool) or not isinstance(core, (int, float)) or not core > 0:
            return None
        if not _kept_size_allowed(plan, core):
            return None
        tiles = _tiles(plan.grid, plan.params, plan.resolution, plan.source.grid_origin, core)
        if not tiles or state["cores"] != json.loads(json.dumps([list(c) for c, _ in tiles])):
            return None
        return tiles
    for path in sorted(glob.glob(os.path.join(glob.escape(plan.paths.runs), "*", "progress.json")), reverse=True):
        folder = os.path.dirname(path)
        run_id = os.path.basename(folder)
        if run_id.startswith((".", "_")):
            continue
        state = _read_state(path)
        # a saved run of this search goes to the hold whatever it was cut from (for its "done" mark); an unsaved one
        # only when it fits: a run that does not is never held, written or named
        if not this_search(state) or (not os.path.exists(os.path.join(folder, "run.json"))
                                      and fitting(state) is None):
            continue
        if not _hold_run(plan.paths.runs, run_id):
            plan.emit("info", f"Run {run_id} is in use by another process: this search leaves it alone")
            continue
        try:
            state = _read_state(path)  # again, under the hold: its holder may have saved it since the first look
            if os.path.exists(os.path.join(folder, "run.json")):  # saved: never taken up
                if state is not None and state.get("status") == "running":
                    with contextlib.suppress(OSError):  # best effort: run.json alone keeps it from being taken up
                        _write_state(path, {**state, "status": "done"})
                _release_run({"id": run_id, "path": folder}, saved=True)
                continue
            tiles = fitting(state)
            if tiles is None:
                _release_run({"id": run_id, "path": folder}, saved=False)
                continue
            plan.tile_core, plan.tiles = state["tile_core"], tiles  # the run's tile size, so its finished tiles fit
            done = len(glob.glob(os.path.join(glob.escape(folder), "tiles", TILE_FILE.format("*"))))
            plan.emit("info", f"Resuming run {run_id}: {done} of {len(plan.tiles)} tiles done")
            run = {"id": run_id, "path": folder, "name": state["name"],
                   "created": datetime.fromisoformat(state["created"]), "search": key,
                   "tile_core": state["tile_core"], "access_skipped": plan.access_skipped,
                   "cut": {k: state[k] for k in CUT_KEYS}}
            if state["search"] != key:  # found under a key of before: today's from now on
                _progress(run, "running")
            return run
        except BaseException:
            _release_run({"id": run_id, "path": folder}, saved=False)
            raise
    created = datetime.now()
    name = _run_name(plan)
    run = rn.new_run(plan.paths.runs, name, created)
    if not _hold_run(plan.paths.runs, run["id"]):  # a new id (new_run's random part): no other process has it
        raise RuntimeError(f"The new run {run['id']} is held by another process")
    try:
        run.update(name=name, created=created, search=key, tile_core=plan.tile_core,
                   access_skipped=plan.access_skipped, cut=today)
        _progress(run, "running")
    except BaseException:
        _release_run(run, saved=False)
        raise
    return run


def _progress(run: Dict, status: str):
    """progress.json of a tiled run: its state while running (run.json is written at the end). Written whole
    (_write_state), so another search's _open_run never reads it half written. A search whose
    access mark was left out (Plan.access_skipped) says so ("access_skipped"): its tiles have no access columns, so
    only a search of the same choice resumes it (the same request on a larger budget starts a run of its own). What
    the run's tiles are cut from (run["cut"]: _cut_of's keys, set by _open_run) is written every time, the "done"
    mark's state too; a run dict without it (one made by hand) writes the fields of before."""
    state = {"status": status, "search": run["search"], "tile_core": run["tile_core"], "name": run["name"],
             "created": run["created"].isoformat()}
    if run.get("access_skipped"):
        state["access_skipped"] = run["access_skipped"]
    state.update(run.get("cut") or {})
    _write_state(os.path.join(run["path"], "progress.json"), state)


def _write_state(path: str, state: Dict):
    """A run's progress.json written whole: a .part beside it, then replaced (only the run's holder writes it); a
    write that fails removes its .part and raises."""
    try:
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(path + ".part", path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(path + ".part")
        raise


TILE_FILE = "{}.table.pkl.gz"  # a finished tile's lines; "<k>.pkl.gz" of before held a dict per line
TERRAIN_FILE = "{}.terrain.npz"  # its terrain's histogram (hypsometry.save), saved before the tile file


def _save_tile(path: str, lines: sh.LineTable):
    """A finished tile's lines: the pickle of its LineTable (its columns and profiles), gzipped.

    Level 1: level 9 took 23 times as long for 21% less (the floats hardly compress),
    11 minutes for a tile of 12.5 million lines (as dicts).
    """
    progress.compute.start("saving tile lines", len(lines), unit="line")
    with gzip.open(path + ".part", "wb", compresslevel=1) as f:
        pickle.dump(lines, f, pickle.HIGHEST_PROTOCOL)
    os.replace(path + ".part", path)
    progress.compute.update(len(lines))
    progress.compute.finish()


def _load_tile(path: str) -> sh.LineTable:
    """The lines of a tile saved by _save_tile."""
    with gzip.open(path, "rb") as f:
        return pickle.load(f)


def _tile_window(grid: gd.Grid, tile: gd.Grid) -> Tuple[slice, slice]:
    """The rows and columns of the search's grid under a tile's grid (tile_grid: on the same
    pixel edges, within it)."""
    r0, c0 = int(round((grid.top - tile.top) / grid.res)), int(round((tile.left - grid.left) / grid.res))
    if not (0 <= r0 and r0 + tile.height <= grid.height and 0 <= c0 and c0 + tile.width <= grid.width):
        raise ValueError(f"the tile {tile.bounds} lies outside the grid {grid.bounds}")
    return slice(r0, r0 + tile.height), slice(c0, c0 + tile.width)


def _tile_data(data: Data, grid: gd.Grid, tile: gd.Grid, work: str, terrain: Optional[hy.Histogram]) -> Data:
    """The grids of a tile of a tiled search: its window of the area's grids of step 1 (data, on
    grid) copied, strip by strip, into contiguous memory-mapped grids of its work folder
    (nmt.npy and the others, as a tile's own step 1 wrote them), so steps 2-4 read what they read
    before; the area mask's window in memory; terrain the histogram of the tile's core."""
    rows, cols = _tile_window(grid, tile)
    step = src.filling.strip_rows(tile.width)

    def window(array: np.ndarray, r0: int, r1: int) -> np.ndarray:
        """Rows [r0, r1) of the tile's window of an area grid, read through a mapping of its own:
        the pages read leave the process's working set with it (the area's mappings of `data`
        would keep them resident through steps 2-4 of every tile)."""
        source = np.load(array.filename, mmap_mode="r")
        try:
            return np.array(source[rows.start + r0:rows.start + r1, cols])
        finally:
            del source

    def copy(array: Optional[np.ndarray], name: str) -> Optional[np.ndarray]:
        if array is None:
            return None
        path = os.path.join(work, name)
        out = np.lib.format.open_memmap(path, mode="w+", dtype=array.dtype, shape=(tile.height, tile.width))
        for r0 in range(0, tile.height, step):
            r1 = min(tile.height, r0 + step)
            out[r0:r1] = window(array, r0, r1)
        out.flush()
        del out
        return np.load(path, mmap_mode="r")

    return Data(copy(data.elevation, "nmt.npy"), copy(data.surface, "surface.npy"), copy(data.water, "water.npy"),
                copy(data.filled, "filled.npy"), copy(data.slope, "slope.npy"), copy(data.joined, "joined.npy"),
                window(data.mask, 0, tile.height), terrain, covered=copy(data.covered, "covered.npy"),
                access=copy(data.access, "access.npy"))


ACCESS_FILE = "access.npy"  # the access grid in the work folder when it is made in blocks or for tiles


def _access_budget(plan: Plan) -> int:
    """The memory the access grid may take: the search's (Plan.memory: a compute slot's budget, or the memory free
    when a search with limits was planned), else the memory free now (the command line)."""
    return plan.memory if plan.memory is not None else available_memory()


def _access_block_px(plan: Plan) -> Optional[int]:
    """The side of the access grid's blocks in pixels, or None: the grid at once (access.access_grid) when
    ACCESS_WINDOW_BYTES per pixel of the whole grid fit the budget (_access_budget) and the walk's int32 indices
    hold it. Else the largest square block whose window (the block and access.margin_px around it) takes
    ACCESS_WINDOW_BYTES per pixel of what the budget leaves after ACCESS_AREA_BYTES per pixel of the whole grid and
    ACCESS_FIXED_BYTES (the grid-wide pass's own), at least ACCESS_BLOCK_MIN_M wide (_check_access leaves the mark
    out below it) and its window under 2^31 pixels: today's way, on one thread (access_way may take blocks side by
    side instead). The blocks follow the memory only, never the tiles, and never the answers."""
    import access
    pixels = plan.grid.width * plan.grid.height
    budget = _access_budget(plan)
    if pixels * ACCESS_WINDOW_BYTES <= budget and pixels < access.WALK_PX_MAX:
        return None
    margin = access.margin_px(plan.resolution)
    room = max(0, budget - pixels * ACCESS_AREA_BYTES - ACCESS_FIXED_BYTES)
    side = min(int(math.sqrt(room / ACCESS_WINDOW_BYTES)), int(math.sqrt(access.WALK_PX_MAX - 1)))
    return max(int(math.ceil(ACCESS_BLOCK_MIN_M / plan.resolution)), side - 2 * margin)


class AccessWay(NamedTuple):
    """How the access grid is made (access_way): way "once" (access.access_grid at once), "blocks" (access.block_grid,
    the blocks in files) or "memory" (access.access_grid's blocks from memory); the block side in pixels (None at
    once); the workers (the blocks side by side); the bytes the rule counts for it; its predicted seconds over
    today's way's (1.0 for today's way)."""
    way: str
    block_px: Optional[int]
    workers: int
    count: int
    predicted: float


def _access_workers(plan: Plan) -> int:
    """The threads the blocks may take: the line search's (line_threads; without a limit numba's threads less one, as
    linesearch.find_valid_lines takes them)."""
    import numba
    threads = line_threads(plan.params) or numba.config.NUMBA_NUM_THREADS - 1
    return max(1, min(threads, numba.config.NUMBA_NUM_THREADS))


def _access_contention(workers: int) -> float:
    """ACCESS_CONTENTION at `workers`: between its counts linearly, beyond the last on the last slope."""
    points = ACCESS_CONTENTION
    for (n0, c0), (n1, c1) in zip(points, points[1:]):
        if workers <= n1:
            return c0 + (c1 - c0) * (workers - n0) / (n1 - n0)
    (n0, c0), (n1, c1) = points[-2], points[-1]
    return c1 + (c1 - c0) * (workers - n1) / (n1 - n0)


def _access_windows(height: int, width: int, side: int, margin: int) -> List[int]:
    """The pixels of every block's window (the block and `margin` around it, inside the grid), in the order
    access._grid_blocks gives the blocks."""
    return [(min(height, min(height, r0 + side) + margin) - max(0, r0 - margin))
            * (min(width, min(width, c0 + side) + margin) - max(0, c0 - margin))
            for r0 in range(0, height, side) for c0 in range(0, width, side)]


def _access_makespan(windows: List[int], workers: int) -> float:
    """The largest load of `workers` taking the windows in their order, each the next to the one least loaded (the
    pool's threads take the next block when they are free)."""
    loads = [0.0] * max(1, workers)
    for window in windows:
        loads[loads.index(min(loads))] += window
    return max(loads)


def access_way(plan: Plan, workers: Optional[int] = None,
               whole_metres: Callable[[], bool] = lambda: True) -> AccessWay:
    """The way the access grid is made, the rule of the blocks side by side (docs/search-limits/spec.md 5.5 and 5.7).
    Today's way (_access_block_px: at once when it fits, else blocks of the largest side on one thread) unless a way
    side by side beats it: where the grid is made at once today, blocks from memory, and blocks in files only where
    no way from memory is taken (none passes the margin inside the budget; a pick from memory stays as it is); where
    it is made in blocks today, blocks in files (sides of the longer edge split in 2 to 8 parts, where the grid is
    made in blocks today no larger than today's side, at least ACCESS_BLOCK_MIN_M; 2 to `workers` workers, default
    _access_workers). A way is taken when the bytes it counts (ACCESS_MEMORY_AREA_BYTES or ACCESS_AREA_BYTES a pixel
    of the grid, ACCESS_FIXED_BYTES and ACCESS_WINDOW_BYTES a pixel of the largest windows, one a worker) are at most
    the search's budget (_access_budget) and its predicted seconds at most (1 - ACCESS_GAIN_MARGIN) times today's:
    the grid-wide part (ACCESS_PASS_WORK a pixel of the grid) and the blocks' windows dealt to the workers
    (_access_makespan, ACCESS_CONTENTION), against ACCESS_ONCE_WORK a pixel at once, or today's blocks on one worker.
    Blocks from memory are predicted on float heights first and, only where that would take them, again with
    whole_metres() (the grid's heights whole metres: their grid-wide part is longer; by default taken as so, the
    safe side). Every block is counted, also those outside the search area. Of the ways weighed the fastest
    predicted wins (a pick from memory stays also where blocks in files are predicted faster); a tie keeps the
    larger side and the fewer workers. Never the answers: every way gives the grid's."""
    import access
    height, width = plan.grid.height, plan.grid.width
    pixels = height * width
    budget = _access_budget(plan)
    today = _access_block_px(plan)
    margin = access.margin_px(plan.resolution)
    workers = _access_workers(plan) if workers is None else max(1, workers)

    def work(way: str, side: Optional[int], n: int, whole: Optional[bool] = None) -> float:
        if way == "once":
            return ACCESS_ONCE_WORK * pixels
        windows = _access_windows(height, width, side, margin)
        return ACCESS_PASS_WORK[way, whole] * pixels + _access_contention(n) * _access_makespan(windows, n)

    def count(way: str, side: Optional[int], n: int) -> int:
        if way == "once":
            return pixels * ACCESS_WINDOW_BYTES
        held = sorted(_access_windows(height, width, side, margin), reverse=True)[:n]
        area = ACCESS_MEMORY_AREA_BYTES if way == "memory" else ACCESS_AREA_BYTES
        return pixels * area + ACCESS_FIXED_BYTES + sum(held) * ACCESS_WINDOW_BYTES

    base = ("once", None, 1) if today is None else ("blocks", today, 1)
    best, base_work = AccessWay(*base, count(*base), 1.0), work(*base)
    if workers < 2 or (today is None and pixels >= access.WALK_PX_MAX):
        return best
    least = int(math.ceil(ACCESS_BLOCK_MIN_M / plan.resolution))
    splits = {-(-max(height, width) // parts) for parts in range(2, 9)}
    # at once today: blocks from memory, then in files only if none from memory was taken; in blocks today: in files
    for way in (("memory", "blocks") if today is None else ("blocks",)):
        if way == "blocks" and best.way == "memory":
            break  # a pick from memory keeps its place
        whole, asked = (False, False) if way == "memory" else (None, True)  # float heights until whole_metres() says
        sides = splits if today is None else {min(today, side) for side in splits | {today}}
        for side in sorted((side for side in sides if side >= least), reverse=True):
            blocks = (-(-height // side)) * (-(-width // side))
            if blocks < 2:
                continue
            for n in range(2, min(workers, blocks) + 1):
                predicted = work(way, side, n, whole) / base_work
                if predicted <= 1 - ACCESS_GAIN_MARGIN and predicted < best.predicted and not asked:
                    whole, asked = bool(whole_metres()), True  # asked once, where the answer decides
                    predicted = work(way, side, n, whole) / base_work
                if predicted > 1 - ACCESS_GAIN_MARGIN or predicted >= best.predicted:
                    continue
                bytes_counted = count(way, side, n)
                if bytes_counted <= budget:
                    best = AccessWay(way, side, n, bytes_counted, predicted)
    return best


def access_memory(plan: Plan) -> int:
    """The least memory the access grid of this search needs: the whole grid at once if that is less, else the
    grid in blocks: ACCESS_AREA_BYTES per pixel of the grid, ACCESS_FIXED_BYTES (the grid-wide pass's own) and a
    window of the smallest block (ACCESS_BLOCK_MIN_M)."""
    import access
    pixels = plan.grid.width * plan.grid.height
    block = int(math.ceil(ACCESS_BLOCK_MIN_M / plan.resolution)) + 2 * access.margin_px(plan.resolution)
    window = min(plan.grid.height, block) * min(plan.grid.width, block)
    return min(pixels * ACCESS_WINDOW_BYTES,
               pixels * ACCESS_AREA_BYTES + ACCESS_FIXED_BYTES + window * ACCESS_WINDOW_BYTES)


def _check_access(plan: Plan):
    """With --access, before anything is downloaded: a search whose access grid cannot fit its budget even in its
    smallest blocks (access_memory against _access_budget: Plan.memory, else the memory free) runs without the
    mark (the user's choice of 2026-11-16: no search is refused for a mark that filters nothing): Plan.access_skipped
    "memory" and the coded note access_skipped. Each phase decides with its own budget (the estimate, the download
    phase, the compute phase of a job); the compute phase's decision is what the run records. Nothing without the
    option."""
    if not plan.params.access:
        return
    need, have = access_memory(plan), _access_budget(plan)
    if need > have:
        plan.access_skipped = "memory"
        need_gib, have_gib = round(need / 2 ** 30, 1), round(have / 2 ** 30, 1)
        plan.emit("warning", messages.Note(
            f"The anchors' access will not be marked (--access): this search's area is too wide for it (about "
            f"{need_gib:g} GiB of memory needed, {have_gib:g} GiB here). The search itself is not affected.",
            "access_skipped", need=need_gib, have=have_gib))


def _access_grid(plan: Plan, data: Data, path: Optional[str] = None) -> np.ndarray:
    """The access mark of every pixel of the search grid (--access; the alpine variant on: the user's choice), from
    step 1's filled terrain, its water and its filled pixels (Data.filled_pixels: no data for the walk). Once per
    search on the whole grid, so a tiled search's tiles read one grid's answers (_tile_data takes each tile's
    window). The way is access_way's, and only its: at once (access.access_grid) when it fits, else in blocks
    (access.block_grid), or blocks side by side, from memory (access.access_grid's blocks) or in files: the same
    answers. In blocks only those whose core holds a pixel of the search area (Data.mask: every anchor comes from
    it, _anchors) are computed, the others hold access.NOT_COMPUTED, which access.at refuses; with partner anchors
    beyond the outline (Data.partner, the count mode across a border) every block. path: saved there and returned
    memory-mapped (a tiled search's work folder; blocks in files always write into the work folder), else in
    memory. Its place (in _lines, and in search_lines before the tiles: after the estimate's pass and before the
    pair search, with no samelines.Behind open) is what lets its workers run: no other thread can start a numba
    parallel region while the blocks run (docs/search-limits/spec.md 5.5)."""
    import access  # numba: only where a search computes (see _lines)
    # a step text of its own (after the estimate's: the job page's phase and jobs.StepClock book it to step 2, the
    # anchors'), set before the rule is asked, so its own passes over the grid are step 2's too
    progress.set_step(f"{plan.tile_label}Step 2/{STEPS}: access to anchors")
    progress.compute.start("access to anchors", 1, unit="step")
    way = access_way(plan, whole_metres=lambda: access._whole_metres_rows(data.elevation, data.water,
                                                                         data.filled_pixels()))
    block = way.block_px
    needed = data.mask if data.partner is None else None
    side_by_side = f" on {way.workers} threads" if way.workers > 1 else ""
    if way.way == "once":
        grid = access.access_grid(data.elevation, data.water, plan.resolution, data.filled_pixels(), alpine=True)
    elif way.way == "memory":
        grid = access.access_grid(data.elevation, data.water, plan.resolution, data.filled_pixels(), alpine=True,
                                  block_px=block, workers=way.workers, needed=needed,
                                  on_part=lambda name: progress.compute.update(0, part=name))
        plan.emit("info", f"Access to anchors in blocks of {block * plan.resolution:g} m from memory"
                          f"{side_by_side}")
    else:
        path = path or os.path.join(plan.paths.work, ACCESS_FILE)
        done = access.block_grid(data.elevation, data.water, plan.resolution, data.filled_pixels(), path,
                                 plan.paths.work, block, alpine=True,
                                 on_part=lambda name: progress.compute.update(0, part=name),
                                 needed=needed, workers=way.workers)
        left = f"; {done['left_out']} more blocks left out, outside the search area" if done["left_out"] else ""
        plan.emit("info", f"Access to anchors in {done['blocks']} blocks of {block * plan.resolution:g} m"
                          f"{side_by_side} (the memory: {done['window_px'] / 1e6:.1f} Mpx a window{left})")
    progress.compute.update(1)
    progress.compute.finish()
    if way.way != "blocks":
        if path is None:
            return grid
        np.save(path, grid)
        del grid
    return np.load(path, mmap_mode="r")


def _access_columns(plan: Plan, lines: sh.LineTable, data: Data):
    """access1, access2 of the lines (with their pixels "a1", "a2" of data's grid; in place): each anchor's
    answer of the access grid (access.at, uint8), the measure's own as in the study: an anchor on a filled pixel or
    a shore face taken from the surface model gets the answer of the data around it (its standing ground). An anchor
    never lies on a pixel without heights."""
    import access
    for name, pixels in (("access1", "a1"), ("access2", "a2")):
        a = lines.columns[pixels]
        assert np.isfinite(data.elevation[a[:, 0], a[:, 1]]).all(), "an anchor on a pixel without heights"
        lines.columns[name] = access.at(data.access, a).astype(np.uint8, copy=False)


def _remove_grids(work: str):
    """Remove the grids of step 1 from the work folder (its own files; the subfolders of the
    tiles, the profiles at tile edges and the saving stay as they are)."""
    for path in glob.glob(os.path.join(glob.escape(work), "*.npy")):
        src.filling.remove_grid(path)


class _SilentBar:
    """A progress bar that shows nothing (start, update and finish do nothing)."""

    def start(self, *args, **kwargs):
        pass

    def update(self, *args, **kwargs):
        pass

    def finish(self, *args, **kwargs):
        pass


@contextlib.contextmanager
def _silent_progress():
    """The bars and the step left as they are while a search runs inside a step of another: a
    profile at a tile edge (search_lines) runs profile_of_line, whose prepare_data would start
    its own bars under "Step 1" and move the step, breaking the bar "profiles at tile edges"
    and listing its seconds under step 1 (tools/perf_profile.py, jobs.StepClock)."""
    bars = progress.download, progress.compute
    progress.download = progress.compute = _SilentBar()
    progress.set_step = lambda text: None  # shadows the class's method on the instance
    try:
        yield
    finally:
        progress.download, progress.compute = bars
        del progress.set_step


def _keep_used(path: str, state: Dict):
    """The record of the data used after step 1 of a tiled search into its run folder's USED_FILE: {"data":
    src.used_data with its `identity` (once a tile of an earlier session exists, the entries of this session and of
    the sessions before: _sessions_data), "mixed": whether its sessions read different data, "area": the search area's
    `identity` as this session built it (None: none), "slope_file": the --slope-file's size and time (None: none)},
    written whole (a .part beside it, then replaced): a search stopped while writing it leaves the file of before."""
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(state, f, separators=(",", ":"))
    os.replace(path + ".part", path)


def _session_record(plan: Plan, mixed: bool) -> Dict:
    """This session's record for USED_FILE (_keep_used): src.used_data, the mark, the area's and the slope file's."""
    slope = plan.params.slope_file
    return {"data": src.used_data, "mixed": mixed, "area": getattr(plan.area, "identity", None),
            "slope_file": cache.file_identity(slope) if slope else None}


def _sessions_data(before: List, now: List) -> List:
    """The record's data entries of this session and of the sessions before (kept in USED_FILE): this session's
    first, then those before that are not among them (an entry the same in both, as an unchanged file, once).
    _merged_data unites them per layer in run.json, where an entry of one key without paths (a local file, the
    coastline's edition) keeps the first one's record, this session's as before, and a path read with two different
    checksums has none; the credits name every session's datasets."""
    seen = {json.dumps(e, sort_keys=True) for e in now}
    return list(now) + [e for e in before if json.dumps(e, sort_keys=True) not in seen]


def _read_used(path: str) -> Optional[Dict]:
    """The record kept by _keep_used as {"data", "mixed", and, when kept, "area", "slope_file"}, or None: no file (a
    run begun before it) or one that cannot be read. A list (a run begun before the record had its mark) is its
    entries, not mixed; an object of before without "area" and "slope_file" lacks them (never compared)."""
    try:
        with open(path, encoding="utf-8") as f:
            used = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(used, list):
        return {"data": used, "mixed": False}
    if isinstance(used, dict) and isinstance(used.get("data"), list):
        return {**used, "mixed": bool(used.get("mixed"))}
    return None


def _known_differ(a: Dict[str, set], b: Dict[str, set]) -> bool:
    """Whether two maps of name -> the checksums met for it differ: other names, or a name with known checksums on
    both sides that differ (an empty set: not known, never a difference)."""
    return a.keys() != b.keys() or any(a[k] and b[k] and a[k] != b[k] for k in a)


def _record_differs(before: Dict, now: Dict) -> bool:
    """Whether two sessions of a tiled search read different data (C6: run.json's identity "mixed"), by their records
    (_read_used's, _session_record's): a data entry in one record only (a layer, the coastline's source, a file), a
    key's files differ (every entry of a (layer, folder, file) key united: a fallback fills the terrain and then the
    surface), a file both name has known checksums that differ, the coastline's edition or tiles, a local file's
    size or time differ; the search area's OSM tiles or Nominatim answers differ; the slope file's size or time
    differ. A value not known (null, absent: a record of before, a file adopted by hand) never marks; nor does a
    record of before that names no file and holds no `identity` (nothing to compare)."""
    def view(record):  # key -> {"files": {path: checksums} or None, "tiles": ... or None, value name: set}
        out: Dict[tuple, Dict] = {}
        for e in record:
            if not isinstance(e, dict):
                continue
            v = out.setdefault((e.get("layer"), e.get("folder"), e.get("file")), {"files": None, "tiles": None})
            identity = e.get("identity") or {}
            for field, paths, sha256 in (("files", e.get("paths"), identity.get("sha256")),
                                         ("tiles", identity.get("paths") if "paths" not in e else None,
                                          identity.get("sha256"))):
                if paths is not None:
                    v[field] = v[field] or {}
                    for path, sha in zip(paths, sha256 or [None] * len(paths)):
                        v[field].setdefault(path, set()).update([sha] if sha else [])
            for name in ("edition", "size", "modified"):
                if identity.get(name) is not None:
                    v.setdefault(name, set()).add(identity[name])
        return out

    def data_differs(old, new):
        if not any("paths" in e or "identity" in e for e in old if isinstance(e, dict)):
            return False  # nothing known of the session before
        a, b = view(old), view(new)
        if a.keys() != b.keys():
            return True  # a layer, a coastline or a file in one record only (the world file, then Copernicus)
        for key in a:
            for field in ("files", "tiles"):
                if (a[key][field] is None) != (b[key][field] is None):
                    if field == "files":
                        return True
                elif a[key][field] is not None and _known_differ(a[key][field], b[key][field]):
                    return True
            if any(a[key].get(n) and b[key].get(n) and a[key][n] != b[key][n]
                   for n in ("edition", "size", "modified")):
                return True
        return False

    if data_differs(before.get("data") or [], now.get("data") or []):
        return True
    area_a, area_b = before.get("area"), now.get("area")
    if isinstance(area_a, dict) and isinstance(area_b, dict):
        def tiles(area):
            return {p: {s} if s else set() for p, s in zip(area.get("paths") or [],
                                                           area.get("sha256") or [None] * len(area.get("paths") or []))}

        def answers(area):
            return {(n.get("table"), n.get("query")): {n["sha256"]} if n.get("sha256") else set()
                    for n in area.get("nominatim") or [] if isinstance(n, dict)}
        if _known_differ(tiles(area_a), tiles(area_b)) or _known_differ(answers(area_a), answers(area_b)):
            return True
    slope_a, slope_b = before.get("slope_file"), now.get("slope_file")
    if isinstance(slope_a, dict) and isinstance(slope_b, dict):
        if any(slope_a.get(n) is not None and slope_b.get(n) is not None and slope_a[n] != slope_b[n]
               for n in ("size", "modified")):
            return True
    return False


def search_lines(plan: Plan) -> Tuple[Lines, Optional[Dict]]:
    """Steps 1-4 for one grid or, for a large area, tile by tile (resumable).

    A tiled search runs step 1 once, on the whole grid (prepare_data(strips=True): the gap
    offsets, the lake levels and the border gaps are the area's, in strips of rows); each tile
    then takes its window of the area's grids (_tile_data) for steps 2-4. The area's grids
    are made again when a search resumes (the work folder does not outlive a job) and removed
    once the last tile is done. What save_run needs of step 1 is kept in the run's folder (USED_FILE,
    SHORE_FILE, ORIGINS_FILE), so a search resumed with no tile left (stopped before its run was saved,
    or its save failed) skips step 1 and saves the run of one go.
    Returns the lines and, for a tiled search, its run (to be completed by save_run). The run is held by this
    process (_open_run): a search that raises (any exception, an interrupt too) ends the hold, so another process
    may take the run up at once; one that returns keeps it for save_run, which ends it, and keeps it until the
    process ends when save_run is never called.
    """
    if not plan.tiles:
        # with --access its grid in memory, or in the work folder where the rule takes blocks in files (find_lines)
        lines = find_lines(plan, prepare_data(plan))
        progress.set_step("")
        return lines, None
    run = _open_run(plan)
    try:
        folder = os.path.join(run["path"], "tiles")
        os.makedirs(folder, exist_ok=True)
        tables, count = [], 0
        terrain: Optional[hy.Histogram] = hy.Histogram.empty()  # of the tiles' cores; None once one is not known
        todo = [k for k in range(len(plan.tiles)) if not os.path.exists(os.path.join(folder, TILE_FILE.format(k)))]
        # Step 1 once, on the whole grid, while a tile is left. With none left the record of the data used comes from the
        # run's folder (USED_FILE, as the shore and the terrain's origins), read back before the profiles at tile edges,
        # which read the run's data from it; a run begun before that file (or with it cut short) runs step 1 once more
        # for its record, so its run never goes without one
        used_path = os.path.join(run["path"], USED_FILE)
        kept = _read_used(used_path)  # the record of the sessions before and their mark (C6), None in the first
        area = prepare_data(plan, strips=True, threads=strip_threads(plan.params)) if todo or kept is None else None
        if area is None:  # every line rests on the kept record: run.json names it whole (a state file of before: this
            # session's area and slope file, as before)
            src.used_data[:] = kept["data"]  # in place of what plan_search recorded
            run["mixed"] = kept["mixed"]  # no new mark: no step 1 read anything
            if "area" in kept:
                plan.area.identity = kept["area"]  # the area's inputs as the session that cut the lines read them
            if "slope_file" in kept:
                run["slope_file"] = kept["slope_file"]  # _run_identity takes it in place of the file's state now
        else:  # a mark once made stays; a session that read other data than the one before makes it, when lines of an
            # earlier session exist (a tile done): a session stopped before its first tile leaves no line of its data
            now = _session_record(plan, False)
            earlier = len(todo) < len(plan.tiles)
            now["mixed"] = run["mixed"] = kept is not None and (kept["mixed"]
                                                                or (earlier and _record_differs(kept, now)))
            if earlier and kept is not None and "area" in kept:  # lines of the sessions before: their data too (a
                # record of before, a list or an object without the area's record, is replaced as it was)
                now["data"] = _sessions_data(kept["data"], src.used_data)
                src.used_data[:] = now["data"]  # run.json's data and credits name every session's (_merged_data)
            _keep_used(used_path, now)
        shore_path = os.path.join(run["path"], SHORE_FILE)  # the area's uncertain shore, kept for a resumed search
        if area is not None and area.shore is not None:
            with open(shore_path, "w", encoding="utf-8") as f:
                json.dump(area.shore, f, separators=(",", ":"))
        origins_path = os.path.join(run["path"], ORIGINS_FILE)  # where the area's terrain came from, as the shore
        if area is not None and area.terrain_sources is not None:
            with open(origins_path, "w", encoding="utf-8") as f:
                json.dump(area.terrain_sources, f, separators=(",", ":"))
        if area is not None and todo and _samples(plan):  # the size before the pairs, from every tile
            _estimate_tiles(plan, area)
        if area is not None and todo and plan.access_on:  # the access grid once, after the estimate: one grid's per tile
            area.access = _access_grid(plan, area, os.path.join(plan.paths.work, ACCESS_FILE))
        for k, (core, tile) in enumerate(plan.tiles):
            path = os.path.join(folder, TILE_FILE.format(k))
            terrain_path = os.path.join(folder, TERRAIN_FILE.format(k))
            if not os.path.exists(path):
                plan.emit("info", f"\n--- Tile {k + 1} of {len(plan.tiles)} ({tile.width} x {tile.height} px) ---")
                work = os.path.join(plan.paths.work, f"tile{k}")
                os.makedirs(work, exist_ok=True)
                tile_plan = dataclasses.replace(plan, grid=tile, paths=Paths(plan.paths.data, work), tiles=None,
                                                tile_label=f"Tile {k + 1}/{len(plan.tiles)} · ")
                data = _tile_data(area, plan.grid, tile, work, area.tile_terrain[k] if area.tile_terrain else None)
                found, _ = _lines(tile_plan, data, core, before=count)
                histogram = data.terrain
                del data
                gc.collect()  # close the memory-mapped grids before deleting them (Windows)
                shutil.rmtree(work, ignore_errors=True)
                progress.set_step(f"{tile_plan.tile_label}Step 4/{STEPS}: saving the tile's lines")
                hy.save(terrain_path, histogram)  # before the tile file, which marks the tile done
                _save_tile(path, found)
                table = found.without_pixels()  # what loading the file gives, without the round trip
                del found
            else:
                progress.set_step(f"Step 4/{STEPS}: loading tile {k + 1}/{len(plan.tiles)}")
                table = _load_tile(path).without_pixels()  # tile files of before, tiles without anchors
                histogram = hy.load(terrain_path)  # None for a tile saved before the statistics
            terrain = terrain + histogram if terrain is not None and histogram is not None else None
            tables.append(table)
            count += len(tables[-1])
            _check_lines(plan, count)
        if area is not None:
            del area
            gc.collect()  # close the area's memory-mapped grids before deleting them (Windows)
            _remove_grids(plan.paths.work)
        if not count:
            raise SearchError("No lines found matching elevation requirements.", "no_lines")
        results = sh.LineTable.join(tables)  # column by column, each tile's column released once joined
        del tables
        if plan.square:  # a pair of squares may hold a line of each of two tiles: one of them, standing for both
            samelines.reduce_table(results, plan.square)
            if len(results) < count:
                plan.emit("info", f"Square rule: {len(results)} of the tiles' {count} lines kept (pairs of squares "
                                  f"with lines of two tiles)")
        _fixed_order(plan, results)  # with an end zone or A-frames: the order of one grid
        progress.set_step(f"Step 4/{STEPS}: groups of all tiles")
        groups = mp.group_lines(results, plan.group_distance, plan.params.group_by)
        # A line shown for a group is the best of its tile's group too, except near the edge of a
        # tile, where a group may join lines of two tiles: those get their profile now
        missing = [k for k in groups.rep.tolist() if k not in results.profiles]
        if missing:
            meta = {"params": _run_params(plan), "source": {"id": plan.source.id}, "center": {"crs": plan.crs},
                    "data": json.loads(json.dumps(src.used_data))}
            used = list(src.used_data)  # plan_search starts a new record of the data used
            progress.compute.start("profiles at tile edges", len(missing), unit="line")
            for k in missing:
                paths = Paths(plan.paths.data, os.path.join(plan.paths.work, "edge"))
                os.makedirs(paths.work, exist_ok=True)
                with _silent_progress():  # its own step 1 (prepare_data) must not move the step or the bar
                    results.profiles[k] = profile_of_line(meta, paths, tuple(results.columns["anchor1"][k].tolist()),
                                                          tuple(results.columns["anchor2"][k].tolist()))
                shutil.rmtree(paths.work, ignore_errors=True)
                progress.compute.update(1)
            progress.compute.finish()
            src.used_data[:] = used
        progress.set_step("")
        shore = origins = None
        if os.path.isfile(shore_path):
            with open(shore_path, encoding="utf-8") as f:
                shore = json.load(f)
        if os.path.isfile(origins_path):
            with open(origins_path, encoding="utf-8") as f:
                origins = json.load(f)
        return Lines(results, groups, hy.statistics(terrain, plan.resolution), shore, origins), run
    except BaseException:
        _release_run(run, saved=False)
        raise


def _seen_checksums(seen: Dict[str, set], entry: Dict):
    """Add an entry's checksums (its `identity`, parallel to its paths) to those seen per path, None (not known: a
    file adopted by hand, or changed while that read took it, sources.mosaic.read_window) too. An entry without
    them (made before the data record) lists its paths and says nothing of them."""
    identity = entry.get("identity")
    if not isinstance(identity, dict) or "sha256" not in identity:
        for path in entry["paths"]:
            seen.setdefault(path, set())
        return
    for path, sha in zip(entry["paths"], identity["sha256"]):
        seen.setdefault(path, set()).add(sha or None)


def _merged_data() -> List[Dict]:
    """src.used_data with the entries of several tiles merged per layer (also one layer prepared twice in a run: a
    fallback's terrain for the terrain and the surface). The checksums of the paths (`identity`) stay parallel to
    the united paths: a path keeps a checksum only when every entry with `identity` that lists it gives that same
    known one; two different ones (its file changed during the run) or a None in any (not known in that read) give
    None. An entry without `identity` (made before the data record) takes no part."""
    merged: Dict[tuple, Dict] = {}
    seen: Dict[tuple, Dict[str, set]] = {}  # the checksums met per path, per merged entry
    united = set()  # the keys merged from entries with `identity`: their checksums set at the end
    for entry in src.used_data:
        key = (entry.get("layer"), entry.get("folder"), entry.get("file"))
        if key not in merged:
            merged[key] = json.loads(json.dumps(entry))
            if "paths" in entry:
                _seen_checksums(seen.setdefault(key, {}), entry)
            continue
        m = merged[key]
        if "paths" in entry:  # files shared by tiles are listed once
            m["paths"] = sorted(set(m["paths"]) | set(entry["paths"]))
            m["files"] = len(m["paths"])
            _seen_checksums(seen.setdefault(key, {}), entry)
            if "identity" in m or "identity" in entry:  # its checksums once all are merged (a country's 1000s)
                m.setdefault("identity", {})
                united.add(key)
        for k, pick in (("oldest", min), ("newest", max)):
            values = [v for v in (m.get("fetched", {}).get(k), entry.get("fetched", {}).get(k)) if v]
            if values:
                m.setdefault("fetched", {})[k] = pick(values)
        if entry.get("survey_years") and m.get("survey_years"):
            m["survey_years"] = [min(m["survey_years"][0], entry["survey_years"][0]),
                                 max(m["survey_years"][1], entry["survey_years"][1])]
    for key in united:
        sums, m = seen[key], merged[key]
        m["identity"] = {**m["identity"], "sha256": [next(iter(sums[p])) if len(sums.get(p, ())) == 1 else None
                                                     for p in m["paths"]]}  # {None}: None
    return list(merged.values())


def _credits(plan: Plan, data: List[Dict]) -> List[Dict]:
    """Licences and notices of the data a run used (sources.Credit), each once: its layers,
    the OSM coastline, and OSM when the search area came from it (--area coast, cliffs,
    osm:<name> or --within osm:<name>). data: its entries' credits dated already (_dated_data)."""
    credits = [entry["credit"] for entry in data if entry.get("credit")]
    spec = getattr(plan.area, "spec", None) or {}
    if spec.get("area") in ("coast", "cliffs") or any(str(spec.get(k) or "").startswith("osm:")
                                                       for k in ("area", "within")):
        credits.append(src.OSM_CREDIT.as_dict())
    unique: Dict[str, Dict] = {}
    for credit in credits:
        unique.setdefault(json.dumps(credit, sort_keys=True), credit)
    return list(unique.values())


def _dated_data(data: List[Dict], year: int) -> List[Dict]:
    """The data a run used with sources.YEAR in their credits filled with the run's year."""
    return [{**entry, "credit": src.dated_credit(entry["credit"], year)} if entry.get("credit") else entry
            for entry in data]


def _run_params(plan: Plan) -> Dict:
    """The parameters run.json records (also what profile_of_line needs)."""
    p, circle = plan.params, isinstance(plan.area, ar.Circle)
    params = {"radius": p.radius if circle else None,
            "area": None if circle else {"area": ar.DRAWN if p.geometry is not None else p.area,
                                         "buffer": p.buffer, "within": p.within},
            "resolution": plan.resolution,
            "min_length": p.min_length, "max_length": p.max_length,
            "max_anchor_diff": p.max_anchor_diff,
            "max_anchor_diff_m": p.max_anchor_diff_m,
            "slope_threshold": p.slope_threshold, "slope_file": p.slope_file,
            "min_elevation": p.min_elevation, "max_elevation": p.max_elevation, "high_above": p.high_above,
            "min_height": p.min_height, "min_mean_height": p.min_mean_height, "min_high_share": p.min_high_share,
            "max_wall_angle": p.max_wall_angle, "min_prominence": p.min_prominence,
            "min_prominence_both": p.min_prominence_both, "prominence_span": p.prominence_span,
            "min_drop": p.min_drop, "drop_radius": p.drop_radius,
            "nmpt": plan.nmpt, "obstacles": plan.obstacles, "water": p.water, "coastline": p.coastline,
            "shore_buffer": p.shore_buffer, "fill_gaps": p.fill_gaps,
            "group_distance": plan.group_distance,
            "group_by": p.group_by, "model": p.model,
            "rigging": dataclasses.asdict(plan.rigging)}
    # The end zone and the A-frames only when set: run.json of before, and a run without them reads as 0
    if plan.end_zone:
        params["end_zone"] = p.end_zone
    if plan.lift:
        params["anchor_lift"] = p.anchor_lift
    # The square rule only when set, with the side its squares really had (samelines.side): run.json of before
    if plan.square:
        params["same_line_square"] = p.same_line_square
        params["same_line_side"] = plan.square
    # The access mark only when made (its lines have access1, access2): run.json of before; a mark asked but left out
    # (Plan.access_skipped) is run.json's "access_skipped" instead (save_run), the params as without the option
    if plan.access_on:
        params["access"] = True
    # An OSM object picked by its type and id (osm:<type>/<id>:<label>): its name from its lookup, by the field that
    # named it ({"area": "Malta"}), which the run's description shows (runs.params_summary); none without such an
    # object (run.json of before)
    looked_up = getattr(plan.area, "names", None) or {}
    names = {field: looked_up[spec] for field, spec in (("area", p.area), ("within", p.within)) if spec in looked_up}
    if params["area"] is not None and names:
        params["area"]["names"] = names
    return params


def save_run(plan: Plan, lines: Lines, run: Optional[Dict] = None) -> Result:
    """Step 5: save the run: its store (lines.arrow, profiles.arrow), map.html (not with --no-html),
    ATTRIBUTION.txt and run.json, in that order (run.json last). The orthophoto for offline use is a
    step of its own after it (orthophoto_lines, download_orthophoto): the map reads its tiles from the
    cache as they arrive and loads the rest online. Anything that fails between the run's folder and its
    run.json (the store, map.html, ATTRIBUTION.txt, run.json) fails the search (SearchError "run_not_saved")
    and keeps no run (_not_saved); the view's columns that cannot be computed leave a store without them,
    run.json's runs.VIEW_FAILED and a warning ("view_columns_failed"): a run of today all the same.

    run: the run folder of a tiled search (search_lines); otherwise a new one is made. A tiled run's hold
    (_open_run) ends here: once its progress.json says "done" (its lock file removed: _release_run), or after the
    cleanup of a save that failed. A run dict made by hand (no hold) is saved the same way.
    """
    p, emit = plan.params, plan.emit
    results, spot_groups = lines.results, lines.spot_groups
    _step(plan, 5, "saving the run and the map")
    terrain = lines.terrain
    if terrain is None:
        emit("info", "Terrain of the search area: not known")
    else:
        q = terrain["quantiles"]
        emit("info", f"Terrain of the search area: {q[0]:.0f}–{q[100]:.0f} m, mean {terrain['mean']:.0f} m, "
                     f"median {q[50]:.0f} m ({terrain['km2']:.2f} km² of land with data)")
    center_lat, center_lon = plan.area.center
    x, y = plan.center_xy
    if run is None:
        created = datetime.now()
        name = _run_name(plan)
        run = rn.new_run(plan.paths.runs, name, created)
    else:
        created, name = run["created"], run["name"]
    own = "search" not in run  # a folder of this run alone (a tiled run's is its search's, with its work state)
    # Everything from the run's folder to its run.json under one try: a run that cannot be saved whole is no run
    # (spec-store.md 1.2, the user's Q1a): its folder goes (a tiled run keeps its work state to resume), and the
    # search ends with the coded error run_not_saved (the exception's text on the command line only: paths)
    try:
        circle = isinstance(plan.area, ar.Circle)
        meta = {
            "id": run["id"],
            "name": name,
            "created": created.astimezone(timezone.utc).isoformat(timespec="seconds"),  # local time in its id
            "center": {"lat": center_lat, "lon": center_lon, "x": x, "y": y, "crs": plan.crs},
            "area": plan.area.describe(),
            "source": {"id": plan.source.id, "name": plan.source.name, "description": plan.source.description},
            "data": _dated_data(_merged_data(), created.year),  # folders, files and fetch times of the data used
            "params": _run_params(plan),
            "summary": {"lines": len(results), "spots": len(spot_groups),
                        "clear_spots": int((~results.columns["over_obstacles"][spot_groups.rep]).sum()),
                        # which lines have a profile in the map (runs before 2026-11: all of a circle's)
                        "profiles": "all" if circle and len(results.profiles) == len(results) else "representatives"},
            "terrain": lines.terrain,  # the land with data of the search area (hypsometry.statistics)
            "shore": lines.shore,  # the uncertain shore (sources.filling.shore_segments), None when not known
            # where the terrain of the area's land came from (sources.filling.terrain_origins), None when not known
            "terrain_sources": lines.terrain_sources,
        }
        if plan.access_skipped:  # the access mark asked and left out ("memory": the area too wide for it)
            meta["access_skipped"] = plan.access_skipped
        if plan.source_notes:  # the source choice's coded notes (Plan.source_notes); a run without them: no key
            meta["source_notes"] = plan.source_notes
        if samelines.COLUMN in results.columns:  # the square rule: the lines found, which the kept lines stand for
            meta["summary"]["found"] = int(results.columns[samelines.COLUMN].sum())
            emit("info", f"Square rule: {len(results)} lines kept of {meta['summary']['found']} found")
        meta["description"] = rn.params_summary(meta)
        meta["attribution"] = _credits(plan, meta["data"])  # also ATTRIBUTION.txt and the map
        if not circle:
            # Large areas: only the group representatives carry a profile in the map
            representatives = set(spot_groups.rep.tolist())
            results.profiles = {k: v for k, v in results.profiles.items() if k in representatives}

        ortho_cache = ortho_service = None
        if not p.no_html:
            source = plan.source
            # The folder the map reads the orthophoto tiles from (download_orthophoto fills it after
            # the run, earlier runs did too), falling back to the service for a tile not there
            ortho_cache = ortho.cache_folder(plan.paths.cache, source.ortho) if _orthophoto(plan) else None
            ortho_service = _dated_ortho(source, created.year)
        # The run's lines are kept once, in its store (linestore: lines.arrow, profiles.arrow; docs/line-volume/
        # spec-store.md 1.2: no data.js, lines.js, lines.csv or lines.geojson since store wave 4: CSV and GeoJSON are
        # made from the store by `findaline.py export` or a download), with the result view's columns
        # (mapping.view_columns: spots, sectors, the top-level flag, the order inside a spot) and their head keys. Then
        # map.html (not with --no-html), ATTRIBUTION.txt and run.json last, with its block "store": a folder without
        # run.json is a run being saved (runs.old_runs skips it, runs.list_runs does not list it).
        progress.compute.start("saving results", len(results), unit="line")
        head = mp.map_head(plan.area, os.path.join(run["path"], "map.html"), meta, plan.crs, plan.group_distance,
                           p.group_by, ortho_cache, ortho_service, p.model, plan.rigging, p.high_above)
        try:
            view, view_head = mp.view_columns(results, spot_groups, plan.center_xy)
        except Exception as error:  # noqa: BLE001 - the lines are saved without the view's columns
            # The run opens in today's result page; run.json says so (runs.VIEW_FAILED), so runs remove-old keeps it as
            # a run of today (the planner's Q1b). A coded note: the exception's text only on the command line (paths)
            view, view_head = None, {}
            meta[rn.VIEW_FAILED] = True
            emit("warning", messages.Note(f"The run is saved without the result view's columns (spots' sectors): "
                                          f"{type(error).__name__}: {error}", "view_columns_failed"))
        store = linestore.write(run["path"], results, {**head, **view_head}, view)
        del view
        meta["store"] = store
        meta[rn.IDENTITY] = _run_identity(plan, run)  # the record's top level: never in the head, the map, the list
        progress.compute.update(len(results))
        progress.compute.finish()
        map_path = None
        if not p.no_html:
            map_path = mp.save_map(run["path"], plan.paths.runs, meta)  # and the viewer installed
        rn.save_results(run["path"], results, spot_groups, meta, files=("ATTRIBUTION.txt", "run.json"))
    except Exception as error:
        try:
            _not_saved(run, own)
        finally:
            if not own:  # a tiled run: its hold ends after the cleanup (another process may take it up at once)
                _release_run(run, saved=False)
        if isinstance(error, SearchError):
            raise
        raise SearchError(f"The run could not be saved ({type(error).__name__}: {error})", "run_not_saved") from error
    if not own:  # a tiled run is done: not resumed again, and no more held (also when the mark cannot be written:
        # its run.json keeps it from being taken up)
        try:
            _progress(run, "done")
        finally:
            _release_run(run, saved=True)
    emit("info", f"Run \"{name}\" saved to {os.path.abspath(run['path'])}")
    if plan.index_runs:
        rn.write_index(plan.paths.runs)
    progress.set_step("")
    return Result(results, spot_groups, meta, run, map_path)


RECORD_VERSION = 1  # of a run's record of the data it read (run.json's `identity`)


def _run_identity(plan: Plan, run: Dict) -> Dict:
    """run.json's top-level `identity` (the record of what a run read beside its data entries and its area, which
    runs.without_identity drops from everything that leaves the run): the record's version, the versions of GDAL,
    of the PROJ GDAL reads with and of rasterio as they run now (taken when the run is saved, never kept between
    sessions), the --slope-file's size and modification time (cache.file_identity; left out when it cannot be read:
    never a failed save; a resume with no tile left: the kept record's), and "mixed" when the sessions of a resumed tiled search read different data
    (search_lines)."""
    import rasterio
    identity = {"v": RECORD_VERSION, "gdal": rasterio.__gdal_version__, "proj": rasterio.__proj_version__,
                "rasterio": rasterio.__version__}
    slope = run["slope_file"] if "slope_file" in run else \
        plan.params.slope_file and cache.file_identity(plan.params.slope_file)  # kept: a resume with no tile left
    if slope:
        identity["slope_file"] = slope
    if run.get("mixed"):
        identity["mixed"] = True
    return identity


def _not_saved(run: Dict, own: bool):
    """A run save_run could not save: the folder it made removed; a tiled run's folder (its search's, own False)
    keeps its work state (tiles, progress.json still "running": resumed by the same search, skipped by remove-old)
    and loses what the save wrote (the store, map.html, ATTRIBUTION.txt, their temporary files)."""
    if own:
        shutil.rmtree(run["path"], ignore_errors=True)
        return
    for name in os.listdir(run["path"]):
        if name.startswith(linestore.FILES + ("map.html", "ATTRIBUTION.txt", "run.json.")):
            with contextlib.suppress(OSError):
                os.remove(os.path.join(run["path"], name))


def _dated_ortho(source: src.Source, year: int) -> Optional[src.OrthoService]:
    """The orthophoto service of a run's map (None without one): its attribution may name the year
    of the run too (sources.YEAR)."""
    return source.ortho and dataclasses.replace(source.ortho, attribution=src.dated(source.ortho.attribution, year))


def _orthophoto(plan: Plan) -> bool:
    """Whether the run gets the orthophoto for offline use: a service, --ortho other than never, a map."""
    p = plan.params
    return bool(plan.source.ortho) and p.ortho != "never" and not p.no_html


def orthophoto_lines(plan: Plan, lines: Lines) -> List[Dict]:
    """The lines the orthophoto is cached around in detail (download_orthophoto): one per group
    (its variants lie within the strip), the best groups first, as many as --ortho-detail, the
    service's fair use (OrthoService.detail) or ORTHO_DETAIL for an area allow (a circle: every
    group). Their anchors only ("anchor1", "anchor2" as (lat, lon)): small enough to keep after
    the lines are released (the web worker downloads the orthophoto after "done")."""
    p, source = plan.params, plan.source
    detail = p.ortho_detail if p.ortho_detail is not None else (source.ortho.detail if source.ortho else None)
    if detail is None and not isinstance(plan.area, ar.Circle):
        detail = ORTHO_DETAIL
    columns = lines.results.columns
    reps = lines.spot_groups.rep[:detail]
    return [{"anchor1": tuple(a1), "anchor2": tuple(a2)}
            for a1, a2 in zip(columns["anchor1"][reps].tolist(), columns["anchor2"][reps].tolist())]


def download_orthophoto(plan: Plan, spots: List[Dict], confirm: Optional[Confirm] = None) -> int:
    """The orthophoto for offline use of the map, after the run is saved: the tiles of the search
    area at the overview zooms and of a strip around each line of `spots` (orthophoto_lines) at
    the detail zooms, those not cached yet (with --update: or due for a check), downloaded into
    the source's cache folder, which the map reads tile by tile (the rest it loads online).
    Nothing without an orthophoto service, with --ortho never or --no-html; with --ortho auto a
    download of more than CONFIRM_MINUTES asks confirm("ortho", ...), and no means none. Returns
    the tiles downloaded."""
    p, source, emit = plan.params, plan.source, plan.emit
    if not _orthophoto(plan):
        return 0
    confirm = confirm or (lambda kind, text: True)
    folder = ortho.cache_folder(plan.paths.cache, source.ortho)
    max_zoom = ortho.DETAIL_ZOOMS[-1] if source.ortho.url else source.ortho.base_max_zoom
    tiles = ortho.missing_tiles(ortho.tiles_to_cache(spots, plan.area, max_zoom), folder, plan.paths.cache,
                               p.update, source.ortho.ttl_days)
    minutes = len(tiles) * ORTHO_SECONDS_PER_TILE / 60
    emit("info", f"Orthophoto for offline use: {len(tiles)} tiles to download "
                 f"(~{len(tiles) * ortho.APPROX_TILE_KB / 1000:.0f} MB, ~{minutes:.0f} min)")
    if p.ortho == "auto" and minutes > CONFIRM_MINUTES and not confirm(
            "ortho", "Download now? Otherwise the map loads the orthophoto online. [y/N] "):
        return 0
    saved, received = ortho.download(source.ortho, tiles, folder, plan.paths.cache)
    if tiles:
        emit("info", f"Orthophoto for offline use: {saved} of {len(tiles)} tiles saved ({received / 1e6:.0f} MB)")
    return saved


_SAG_TABLES: Dict[tuple, "sg.EnvelopeTable"] = {}  # by (rigging, min_length, max_length); at most SAG_TABLES_MAX
SAG_TABLES_MAX = 16


def _sag_table(rigging: Tuple[float, ...], min_length: float, max_length: float) -> "sg.EnvelopeTable":
    """The envelope table of a rigging and the lengths of its lines, built once per process: the
    tiles of a sag area (2-3 s each before 2026-11-02), and profile_of_line's next profiles of the
    same run (at most SAG_TABLES_MAX tables, the oldest dropped)."""
    key = (tuple(rigging), min_length, max_length)
    table = _SAG_TABLES.get(key)
    if table is None:
        if len(_SAG_TABLES) >= SAG_TABLES_MAX:
            del _SAG_TABLES[next(iter(_SAG_TABLES))]
        table = _SAG_TABLES[key] = sg.EnvelopeTable(sg.Rigging(*rigging), min_length, max_length)
    return table


def profile_of_line(meta: Dict, paths: Paths, anchor1: Tuple[float, float], anchor2: Tuple[float, float]) -> Dict:
    """The profile of a line of a saved run (meta: its run.json), computed again from the cache.

    Maps of areas keep a profile only for the line shown for each group; this gives any
    other line its profile, and any two points measured on the map (at most MAX_MEASURED_PX
    pixels apart) theirs. A small grid around the line is built with the run's source,
    resolution and filling, on the same pixel grid as the search, so terrain and surface
    are the same; offsets of filled gaps may differ a little (they come from a smaller
    surrounding). anchor1, anchor2: (lat, lon) of the anchors as the run saved them.
    """
    p = meta["params"]
    values = _run_values(meta)
    to_xy = ar._to(meta["center"]["crs"])
    (x1, y1), (x2, y2) = to_xy(anchor1[1], anchor1[0]), to_xy(anchor2[1], anchor2[0])
    length = math.hypot(x2 - x1, y2 - y1)
    if length > MAX_MEASURED_PX * p["resolution"]:
        raise SearchError(f"the points are {length / 1000:.1f} km apart; at the {p['resolution']:g} m resolution "
                          f"of this run profiles reach {MAX_MEASURED_PX * p['resolution'] / 1000:g} km",
                          "profile_too_far", km=round(length / 1000, 1), max=MAX_MEASURED_PX * p["resolution"] / 1000)
    if length < 2 * p["resolution"]:
        raise SearchError("the points are too close", "profile_too_close")
    lat, lon = (anchor1[0] + anchor2[0]) / 2, (anchor1[1] + anchor2[1]) / 2
    values.update(lat=lat, lon=lon, radius=length / 2 + 10 * p["resolution"] + 20)
    plan = plan_search(SearchParams(**values), paths, lambda kind, text: None, with_margin=False)
    if plan.crs != meta["center"]["crs"]:
        raise SearchError(f"the run used {meta['center']['crs']}, a search here would use {plan.crs}", "profile_crs")
    plan.obstacles = p.get("obstacles")  # the run's rule; runs before it compared the surface model as it is
    data = prepare_data(plan, statistics=False, shore="none")
    grid, res = plan.grid, plan.resolution
    pixel = lambda x, y: (int(round((grid.top - y) / res - 0.5)), int(round((x - grid.left) / res - 0.5)))
    sag_table = None
    if p["model"] == "sag":
        # The same table as the search, so the same limits; a line measured on the map
        # may be shorter or longer than the search allowed: a table that reaches it
        spans = (min(p["min_length"], 0.99 * length), max(p["max_length"], 1.01 * length))
        if p["min_length"] <= length <= p["max_length"]:
            spans = (p["min_length"], p["max_length"])
        sag_table = _sag_table(dataclasses.astuple(plan.rigging), *spans)
    profile = sh.line_profile(pixel(x1, y1), pixel(x2, y2), data.elevation, res, data.surface,
                              sag_table=sag_table, water=data.water, filled=data.filled_pixels(),
                              end_zone=plan.end_zone, lift=plan.lift)  # the run's (0 and 0 before them)
    del data
    gc.collect()  # close the memory-mapped grids before the work folder is deleted (Windows)
    return profile


def _run_values(meta: Dict) -> Dict:
    """The parameters of a search on the run's source, resolution, filling and water settings
    (meta: its run.json), without the area: profile_of_line and patch_of_line."""
    p = meta["params"]
    values = {k: p[k] for k in ("resolution", "min_length", "max_length", "max_anchor_diff", "max_anchor_diff_m",
                                "slope_threshold", "water", "coastline", "shore_buffer", "fill_gaps", "model")}
    values.update(p["rigging"], nmpt=p["nmpt"] or "off", source=meta["source"]["id"], ortho="never", no_html=True)
    # the run's end zone and A-frames (Plan.end_zone, Plan.lift); a run saved without them: 0 and 0
    values.update(end_zone=p.get("end_zone", 0), anchor_lift=p.get("anchor_lift", 0))
    if values["source"] == "files":
        files = {d.get("layer"): d.get("file") for d in meta.get("data", [])}
        values.update(elevation_file=files.get("Terrain file"), surface_file=files.get("Surface file"))
    return values


def patch_of_line(meta: Dict, paths: Paths, anchor1: Tuple[float, float], anchor2: Tuple[float, float],
                  step: int = 1, side_m: Optional[float] = None) -> Tuple[Dict, bytes]:
    """The terrain of the 3D view around a line of a saved run (docs/3d-view-contract.md, "/api/patch"):
    (meta, the deflated heights). The run's source, resolution, filling and water settings (meta: its
    run.json), the surface model only for the shore faces the terrain lacks (no obstacle surface: the
    terrain is drawn), on a square of PATCH_BLOCK·n + 1 samples centred on the
    line's middle, its edges on the run's pixel edges, so the heights are those the search used.
    side_m: the metres it must span (default: PATCH_SIDE_MIN, or the line's length + PATCH_SIDE_MARGIN);
    step 2: every second sample of rows and columns. anchor1, anchor2: (lat, lon) as the run saved them.
    """
    from pyproj import Transformer
    if step not in (1, 2):
        raise ValueError("step: 1 or 2")
    p = meta["params"]
    values = _run_values(meta)  # the run's surface model too: the shore faces come from it (prepare_data)
    crs, res = meta["center"]["crs"], float(p["resolution"])
    to_xy = ar._to(crs)
    (x1, y1), (x2, y2) = to_xy(anchor1[1], anchor1[0]), to_xy(anchor2[1], anchor2[0])
    length = math.hypot(x2 - x1, y2 - y1)
    if side_m is None:
        side_m = max(PATCH_SIDE_MIN, length + PATCH_SIDE_MARGIN)
    size = PATCH_BLOCK * max(1, math.ceil(side_m / res / PATCH_BLOCK)) + 1
    if size > MAX_MEASURED_PX:
        raise SearchError(f"the 3D view of this line needs {side_m / 1000:.1f} km on a side; at the {res:g} m "
                          f"resolution of this run it shows at most {MAX_MEASURED_PX * res / 1000:g} km",
                          "patch_too_large", km=round(side_m / 1000, 1), max=MAX_MEASURED_PX * res / 1000)
    source, _ = src.choose_source(values["source"], anchor1[0], anchor1[1], paths.cache,
                                  values.get("elevation_file"), values.get("surface_file"))
    # The pixel holding the line's middle and half the samples on each side, on the run's pixel edges
    ox, oy = source.grid_origin
    half = size // 2
    left = ox + (math.floor(((x1 + x2) / 2 - ox) / res) - half) * res
    bottom = oy + (math.floor(((y1 + y2) / 2 - oy) / res) - half) * res
    right, top = left + size * res, bottom + size * res
    # The polygon a quarter of a pixel inside these edges: make_grid snaps it out onto them
    to_lonlat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    inset = res / 4
    corners = [(left + inset, bottom + inset), (right - inset, bottom + inset), (right - inset, top - inset),
               (left + inset, top - inset)]
    ring = [list(to_lonlat(x, y)) for x, y in corners]
    values["geometry"] = {"type": "Polygon", "coordinates": [ring + [ring[0]]]}
    plan = plan_search(SearchParams(**values), paths, lambda kind, text: None, with_margin=False)
    if plan.crs != crs:
        raise SearchError(f"the run used {crs}, a search here would use {plan.crs}", "patch_crs")
    grid = plan.grid
    if (grid.width, grid.height) != (size, size) or abs(grid.left - left) > res / 100 or abs(grid.top - top) > res / 100:
        raise RuntimeError(f"the patch's grid ({grid.width} x {grid.height} at {grid.left}, {grid.top}) is not "
                           f"the square asked for ({size} x {size} at {left}, {top})")
    plan.obstacles = None  # the 3D view draws the terrain: no obstacle surface, the surface model fills the shore faces only
    data = prepare_data(plan, statistics=False, shore="kinds")  # the heights and the uncertain shore, no hypsometry
    anchors = []
    for x, y in ((x1, y1), (x2, y2)):
        row, col = int(round((grid.top - y) / res - 0.5)), int(round((x - grid.left) / res - 0.5))
        inside = 0 <= row < size and 0 <= col < size
        h = float(data.elevation[row, col]) if inside else math.nan
        anchors.append({"x": grid.left + (col + 0.5) * res, "y": grid.top - (row + 0.5) * res,
                        "h": round(h, 2) if math.isfinite(h) else None})
    heights = np.array(data.elevation[::step, ::step])  # a copy: the grids go with the work folder
    kinds = np.array(data.shore_kinds[::step, ::step]) if data.shore_kinds is not None else None
    del data
    gc.collect()  # close the memory-mapped grids before the work folder is deleted (Windows)
    body, base_dm = encode_heights(heights)
    shore = encode_shore(kinds) if kinds is not None else b""
    # The sampled grid's outer edges: sample (i, j) has its centre at left + (j + 0.5)·res·step
    sampled = res * step
    s_left, s_top = grid.left + res / 2 - sampled / 2, grid.top - res / 2 + sampled / 2
    # lon, lat as an affine function of the grid metres, fitted over a 5 x 5 lattice of the patch
    cx, cy = (grid.left + right) / 2, (bottom + grid.top) / 2
    xs, ys = (a.ravel() for a in np.meshgrid(np.linspace(left, right, 5), np.linspace(bottom, top, 5)))
    lon, lat = to_lonlat(xs, ys)
    design = np.column_stack([np.ones(xs.size), xs - cx, ys - cy])
    (a0, a1, a2), (b0, b1, b2) = (np.linalg.lstsq(design, np.asarray(v), rcond=None)[0] for v in (lon, lat))
    affine = [a0 - a1 * cx - a2 * cy, a1, a2, b0 - b1 * cx - b2 * cy, b1, b2]
    created = datetime.fromisoformat(meta["created"]).astimezone() if meta.get("created") else datetime.now()
    ortho_cache = ortho.cache_folder(paths.cache, source.ortho) if source.ortho else None
    patch = {
        "width": int(heights.shape[1]), "height": int(heights.shape[0]), "step": step, "res": sampled, "crs": plan.crs,
        "left": s_left, "top": s_top, "base_dm": base_dm, "anchors": anchors, "affine": [float(v) for v in affine],
        "rigging": dataclasses.asdict(plan.rigging), "model": p["model"],
        # the formula model's constants as the run's head names them (mapping.map_head), for the page's profile chart
        "slope": sh.SLOPE, "leash_fall": sh.LEASH_FALL,
        **_end_keys(plan.end_zone, plan.lift),
        # the run has a surface model: the page may ask the block of trees and buildings (part "canopy")
        "surface": bool(plan.nmpt),
        # the run's grouping distance: the page groups the lines from a clicked point into spots as the result does
        "group_distance": p.get("group_distance") or plan.group_distance,
        # as the run's store's head (mapping.map_head), its cache seen from the run's map.html
        "ortho": mp.ortho_entry(_dated_ortho(source, created.year), ortho_cache,
                                os.path.join(paths.runs, meta["id"], "map.html")),
        "attribution": meta.get("attribution", []),
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    if shore:
        # The uncertain shore's kinds after the heights (docs/3d-view-contract.md, "Body"): the page splits them off
        patch["shore_bytes"] = len(shore)
        patch["shore_sha256"] = hashlib.sha256(shore).hexdigest()
    return patch, body + shore


def _end_keys(end_zone: float, lift: float) -> Dict[str, float]:
    """The end zone and the A-frames as the run's head and the patch meta name them (mapping.map_head, _ends):
    "end_zone" and "lift", each only when not 0 (runs without them: the keys of before)."""
    return {**({"end_zone": end_zone} if end_zone else {}), **({"lift": lift} if lift else {})}


def encode_shore(kinds: np.ndarray) -> bytes:
    """The uncertain shore of the 3D view's patch (sources.filling.shore_rows on the patch's samples:
    0 none, 1 the face from the surface model, 2 the sea fill standing in for a cliff's foot), one
    byte a sample row-major from the top, deflated (zlib, as the heights); the page draws hatching
    there (viewer/src/view3d/shore.ts)."""
    import zlib
    return zlib.compress(np.ascontiguousarray(kinds, dtype=np.uint8).tobytes(), 6)


def encode_heights(heights: np.ndarray) -> Tuple[bytes, int]:
    """The body of the 3D view's heights (docs/3d-view-contract.md, "Body"; the reference is
    tests/data/make_patch_fixture.py encode): decimetres above base_dm as int16 (PATCH_NO_DATA
    without data), row by row from the top as horizontal deltas (int16 wrapping), little-endian,
    deflated in the zlib format. Returns (body, base_dm). SearchError patch_no_data without a
    finite height, patch_relief for a relief above 3276.7 m."""
    finite_min = np.nanmin(heights) if np.isfinite(heights).any() else math.nan
    if not math.isfinite(finite_min):
        raise SearchError("no elevation data around this line", "patch_no_data")
    base_dm = int(math.floor(float(finite_min) * 10))
    compressor = zlib.compressobj(6)
    parts = []
    for start in range(0, heights.shape[0], PATCH_ROWS):
        block = heights[start:start + PATCH_ROWS].astype(np.float64)
        finite = np.isfinite(block)
        values = np.full(block.shape, PATCH_NO_DATA, dtype=np.int64)
        values[finite] = np.rint(block[finite] * 10).astype(np.int64) - base_dm
        if finite.any() and values[finite].max() > 32767:
            raise SearchError("the relief around this line exceeds 3276.7 m", "patch_relief")
        values = values.astype(np.int16)
        deltas = values.copy()
        deltas[:, 1:] = values[:, 1:] - values[:, :-1]  # int16 arithmetic wraps, the decoder wraps back
        parts.append(compressor.compress(deltas.astype("<i2").tobytes()))
    parts.append(compressor.flush())
    return b"".join(parts), base_dm


def _patch_plan(meta: Dict, paths: Paths, anchor1: Tuple[float, float], anchor2: Tuple[float, float],
                side_m: Optional[float] = None):
    """The plan of the 3D view's patch of a line at step 1 (patch_of_line's square: PATCH_BLOCK·n + 1 samples
    centred on the line's middle, its edges on the run's pixel edges, the run's source, resolution, filling and
    water settings), for the other requests that name a patch (reach_of_anchor, canopy_of_line): (plan, source,
    the run's lon/lat -> x/y). Its obstacles are the plan's own (the caller sets the run's rule). SearchError
    patch_too_large, patch_crs."""
    from pyproj import Transformer
    values = _run_values(meta)
    crs, res = meta["center"]["crs"], float(meta["params"]["resolution"])
    to_xy = ar._to(crs)
    (x1, y1), (x2, y2) = to_xy(anchor1[1], anchor1[0]), to_xy(anchor2[1], anchor2[0])
    length = math.hypot(x2 - x1, y2 - y1)
    if side_m is None:
        side_m = max(PATCH_SIDE_MIN, length + PATCH_SIDE_MARGIN)
    size = PATCH_BLOCK * max(1, math.ceil(side_m / res / PATCH_BLOCK)) + 1
    if size > MAX_MEASURED_PX:
        raise SearchError(f"the 3D view of this line needs {side_m / 1000:.1f} km on a side; at the {res:g} m "
                          f"resolution of this run it shows at most {MAX_MEASURED_PX * res / 1000:g} km",
                          "patch_too_large", km=round(side_m / 1000, 1), max=MAX_MEASURED_PX * res / 1000)
    source, _ = src.choose_source(values["source"], anchor1[0], anchor1[1], paths.cache,
                                  values.get("elevation_file"), values.get("surface_file"))
    ox, oy = source.grid_origin
    half = size // 2
    left = ox + (math.floor(((x1 + x2) / 2 - ox) / res) - half) * res
    bottom = oy + (math.floor(((y1 + y2) / 2 - oy) / res) - half) * res
    right, top = left + size * res, bottom + size * res
    to_lonlat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    inset = res / 4  # the polygon a quarter of a pixel inside these edges: make_grid snaps it out onto them
    corners = [(left + inset, bottom + inset), (right - inset, bottom + inset), (right - inset, top - inset),
               (left + inset, top - inset)]
    ring = [list(to_lonlat(x, y)) for x, y in corners]
    values["geometry"] = {"type": "Polygon", "coordinates": [ring + [ring[0]]]}
    plan = plan_search(SearchParams(**values), paths, lambda kind, text: None, with_margin=False)
    if plan.crs != crs:
        raise SearchError(f"the run used {crs}, a search here would use {plan.crs}", "patch_crs")
    grid = plan.grid
    if (grid.width, grid.height) != (size, size) or abs(grid.left - left) > res / 100 or abs(grid.top - top) > res / 100:
        raise RuntimeError(f"the patch's grid ({grid.width} x {grid.height} at {grid.left}, {grid.top}) is not "
                           f"the square asked for ({size} x {size} at {left}, {top})")
    return plan, source, to_xy


def _reach_candidates(z: np.ndarray, res: float, fixed: Tuple[int, int], lattice: int, min_length: float,
                      max_length: float, max_dh_ratio: float, max_dh: float):
    """The samples of the lattice (every `lattice`-th row and column from the first) a line from the fixed
    pixel may reach, REACH_ROWS lattice rows at a time, as (rows, columns) in the grid, row-major: the length
    and height tests of linesearch._pairs (min_length <= length <= max_length with length = hypot(dr, dc) · res;
    the float32 heights differ by at most min(max_dh_ratio · length, max_dh); a sample without data never
    passes)."""
    height, width = z.shape
    fixed_z = z[fixed[0], fixed[1]]
    reach = int(max_length / res) + 2
    end = min(height, fixed[0] + reach + 1)
    first = max(0, fixed[0] - reach)
    first -= first % lattice
    columns = np.arange(0, width, lattice)
    for r0 in range(first, end, lattice * REACH_ROWS):
        r1 = min(end, r0 + lattice * REACH_ROWS)
        rows = np.arange(r0, r1, lattice)
        length = np.hypot(rows[:, None] - fixed[0], columns[None, :] - fixed[1]) * res
        near = (length <= max_length) & (length >= min_length)
        with np.errstate(invalid="ignore"):  # NaN compares False
            difference = np.abs(np.asarray(z[r0:r1:lattice, ::lattice]) - fixed_z)
            near &= difference <= np.minimum(max_dh_ratio * length, max_dh)
        i, j = np.nonzero(near)
        yield rows[i], columns[j]


def _reach_lattice(z: np.ndarray, res: float, fixed: Tuple[int, int], limits: Dict) -> int:
    """1 while at most REACH_FULL_TARGETS samples of the grid are targets of the fixed pixel, else 2."""
    total = 0
    for rows, _ in _reach_candidates(z, res, fixed, 1, **limits):
        total += len(rows)
        if total > REACH_FULL_TARGETS:
            return 2
    return 1


def reach_of_anchor(meta: Dict, paths: Paths, anchor1: Tuple[float, float], anchor2: Tuple[float, float],
                    fixed: Tuple[float, float], which: int, side_m: Optional[float] = None) -> Tuple[Dict, bytes]:
    """Where the other anchor of a line of a saved run may stand, with one end fixed (the 3D view's "only valid
    lines", docs/3d-view-contract.md, "/api/reach"): (meta, the deflated values). The patch of the line
    (anchor1, anchor2: (lat, lon) as the run saved them) at step 1 with the run's obstacle rule (as
    profile_of_line), the fixed point (lat, lon) in its pixel, and each sample of a lattice within the run's
    limits of length and height difference evaluated as linesearch.evaluate_lines decides a line (helpers.
    evaluate_line, the run's sag model and surface mode, none of the search's anchor rules), in the order the
    page asks the profile: which = 1 the fixed point first, 2 the target first. One uint8 a sample of the
    lattice, row-major from the top: 0 not valid; else the low 7 bits min(127, ceil(clearance /
    REACH_QUANTUM)) (at least 1) and REACH_TREES when the line passes over trees or buildings. The meta's
    `res` is the run's resolution; value (i, j) is the patch's sample (i · lattice, j · lattice). Imports numba
    (the quick lane loads it at its first reach). SearchError reach_anchor for a point outside the patch or
    over no data."""
    if which not in (1, 2):
        raise ValueError("as: 1 or 2")
    p = meta["params"]
    plan, _, to_xy = _patch_plan(meta, paths, anchor1, anchor2, side_m)
    plan.obstacles = p.get("obstacles")  # the run's rule, as profile_of_line
    data = prepare_data(plan, statistics=False, shore="none")
    grid, res = plan.grid, plan.resolution
    limits = {"min_length": float(p["min_length"]), "max_length": float(p["max_length"]),
              "max_dh_ratio": float(p["max_anchor_diff"]) / 100, "max_dh": float(p["max_anchor_diff_m"])}
    try:
        z = np.asarray(data.elevation)
        s = np.asarray(data.surface) if data.surface is not None else None
        x, y = to_xy(fixed[1], fixed[0])
        row, col = int(round((grid.top - y) / res - 0.5)), int(round((x - grid.left) / res - 0.5))
        if not (0 <= row < z.shape[0] and 0 <= col < z.shape[1]) or not math.isfinite(float(z[row, col])):
            raise SearchError("the point is outside the terrain of the 3D view or has no elevation data",
                              "reach_anchor")
        sag_table = None
        if p["model"] == "sag":
            sag_table = _sag_table(dataclasses.astuple(plan.rigging), p["min_length"], p["max_length"])
        mask, lattice = _reach_mask(z, s, res, (row, col), which, limits, sag_table, plan.nmpt,
                                    plan.end_zone, plan.lift)  # the run's end zone and A-frames
        height_here = float(z[row, col])
    finally:
        z = s = data = None
        gc.collect()  # close the memory-mapped grids before the work folder is deleted (Windows)
    body = zlib.compress(np.ascontiguousarray(mask).tobytes(), 6)
    reach = {
        "width": int(mask.shape[1]), "height": int(mask.shape[0]), "lattice": lattice, "res": res,
        "left": grid.left, "top": grid.top,
        "anchor": {"x": grid.left + (col + 0.5) * res, "y": grid.top - (row + 0.5) * res, "h": round(height_here, 2)},
        "as": which, "min_length": limits["min_length"], "max_length": limits["max_length"],
        "valid": int(np.count_nonzero(mask)), "trees": int(np.count_nonzero(mask & REACH_TREES)),
        "quantum": REACH_QUANTUM, "sha256": hashlib.sha256(body).hexdigest(),
    }
    return reach, body


def _reach_mask(z: np.ndarray, s: Optional[np.ndarray], res: float, fixed: Tuple[int, int], which: int,
                limits: Dict, sag_table, nmpt_mode: Optional[str], end_zone: float = 0.0,
                lift: float = 0.0) -> Tuple[np.ndarray, int]:
    """(the lattice of reach_of_anchor's values, the lattice step) for a fixed pixel of the grids z (terrain)
    and s (the obstacle surface or None); end_zone, lift: the run's end zone and A-frames
    (helpers.end_zone_rule), as profile_of_line applies them."""
    import numba

    import linesearch as ls
    lattice = _reach_lattice(z, res, fixed, limits)
    columns = -(-z.shape[1] // lattice)
    mask = np.zeros((-(-z.shape[0] // lattice), columns), dtype=np.uint8)
    flat = mask.reshape(-1)  # a view
    threads = numba.get_num_threads()
    numba.set_num_threads(max(1, min(REACH_THREADS, numba.config.NUMBA_NUM_THREADS)))  # the quick lane's one process
    try:
        for block_rows, block_cols in _reach_candidates(z, res, fixed, lattice, **limits):
            for lo in range(0, len(block_rows), REACH_PART):
                rows, cols = block_rows[lo:lo + REACH_PART], block_cols[lo:lo + REACH_PART]
                n = len(rows)
                anchors = np.empty((n + 1, 2), dtype=np.int64)
                anchors[0] = fixed
                anchors[1:, 0], anchors[1:, 1] = rows, cols
                target, fixed_index = np.arange(1, n + 1), np.zeros(n, dtype=np.int64)
                found = np.column_stack([fixed_index, target] if which == 1 else [target, fixed_index])
                lines = ls.evaluate_lines(found, anchors, z, res, s, sag_table, nmpt_mode, down=np.zeros((n + 1, 2)),
                                          end_zone=end_zone, lift=lift)
                other = lines.columns["a2" if which == 1 else "a1"]  # the target's pixel
                with np.errstate(invalid="ignore"):
                    over = lines.columns["clearance_nmpt"] <= 0  # NaN: no surface there
                steps = np.clip(np.ceil(lines.columns["clearance"] / REACH_QUANTUM), 1, REACH_STEPS_MAX).astype(np.uint8)
                flat[(other[:, 0] // lattice) * columns + other[:, 1] // lattice] = steps | np.where(
                    over, REACH_TREES, 0).astype(np.uint8)
    finally:
        numba.set_num_threads(threads)
    return mask, lattice


def canopy_of_line(meta: Dict, paths: Paths, anchor1: Tuple[float, float], anchor2: Tuple[float, float],
                   step: int = 1, side_m: Optional[float] = None) -> Tuple[Dict, bytes]:
    """The trees and buildings of the 3D view around a line of a saved run (docs/3d-view-contract.md, "The
    block of trees and buildings"): (meta, the deflated values) on the grid of patch_of_line for that step.
    One uint8 a sample, row-major from the top: the run's obstacle surface (obstacles.obstacle_surface of its
    rule; the surface model as it is without one) less the terrain in steps of CANOPY_QUANTUM metres, 0 below
    CANOPY_MIN_HEIGHT, over no data and on bare pixels, at most 255. SearchError patch_no_surface for a run
    without a surface model."""
    if step not in (1, 2):
        raise ValueError("step: 1 or 2")
    plan, _, _ = _patch_plan(meta, paths, anchor1, anchor2, side_m)
    if not plan.nmpt:
        raise SearchError("this result has no surface model, so there are no trees or buildings to show",
                          "patch_no_surface")
    plan.obstacles = meta["params"].get("obstacles")  # the run's rule (None: the surface model as it is)
    data = prepare_data(plan, statistics=False, shore="none")
    try:
        if data.surface is None:
            raise SearchError("this result has no surface model, so there are no trees or buildings to show",
                              "patch_no_surface")
        terrain, surface = data.elevation[::step, ::step], data.surface[::step, ::step]
        values = np.zeros(terrain.shape, dtype=np.uint8)
        for r0 in range(0, values.shape[0], PATCH_ROWS):
            height = np.asarray(surface[r0:r0 + PATCH_ROWS], dtype=np.float64) \
                - np.asarray(terrain[r0:r0 + PATCH_ROWS], dtype=np.float64)
            with np.errstate(invalid="ignore"):  # NaN: no data, 0
                tall = height >= CANOPY_MIN_HEIGHT
            values[r0:r0 + PATCH_ROWS] = np.where(tall, np.minimum(np.rint(height / CANOPY_QUANTUM), 255), 0)
        terrain = surface = None
    finally:
        data = None
        gc.collect()  # close the memory-mapped grids before the work folder is deleted (Windows)
    grid, res = plan.grid, plan.resolution
    body = zlib.compress(np.ascontiguousarray(values).tobytes(), 6)
    sampled = res * step
    return {
        "part": "canopy", "width": int(values.shape[1]), "height": int(values.shape[0]), "step": step, "res": sampled,
        "left": grid.left + res / 2 - sampled / 2, "top": grid.top - res / 2 + sampled / 2,
        "quantum": CANOPY_QUANTUM, "min_height": CANOPY_MIN_HEIGHT, "rule": plan.obstacles,
        "cells": int(np.count_nonzero(values)), "sha256": hashlib.sha256(body).hexdigest(),
    }, body


def run_search(params: SearchParams, paths: Paths, on_event: Optional[OnEvent] = None,
               confirm: Optional[Confirm] = None) -> Result:
    """The whole search; confirm("expensive", reasons) is asked before downloading."""
    plan = plan_search(params, paths, on_event)
    estimate = estimate_search(plan)
    if estimate.reasons and confirm and not confirm("expensive", "\n".join(estimate.reasons)):
        raise SearchError("Stopped.")
    lines, run = search_lines(plan)
    result = save_run(plan, lines, run)
    download_orthophoto(plan, orthophoto_lines(plan, lines), confirm)
    return result
