"""USGS 3DEP (the USA): the 1 m DEM, the lidar surveys' own DEMs (OPR), Alaska's IfSAR and the 1/3 arc-second DEM."""

from typing import List

from grid import nad83_utm_crs

from ..credit import Credit
from ..source import Coverage, ReadmeRow, OrthoService, Source
from ..layers.blocks import DegreeBlocks
from ..layers.stack import Stack
from ..layers.tnm import IfsarBlocks, OprBlocks, Usgs1mBlocks

# All 3DEP products are public domain; USGS asks for a credit, in its own sentence for its data and map
# services (copyrights-and-credits page)
USGS_TERMS = ("public domain (USGS)",
              "https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits")
USGS_ATTRIBUTION = ("USGS 3D Elevation Program (3DEP). Map services and data available from U.S. Geological Survey, "
                    "National Geospatial Program.")
USGS_1M_CREDIT = Credit("3DEP 1 m DEM (USGS)", USGS_ATTRIBUTION, *USGS_TERMS)
USGS_IFSAR_CREDIT = Credit("3DEP Alaska IfSAR 5 m DTM (USGS)", USGS_ATTRIBUTION, *USGS_TERMS)
USGS_13_CREDIT = Credit("3DEP 1/3 arc-second DEM (USGS)", USGS_ATTRIBUTION, *USGS_TERMS)
USGS_OPR_CREDIT = Credit("USGS 3DEP source DEMs (OPR)", USGS_ATTRIBUTION, *USGS_TERMS)
# USGS 3DEP (the USA): blocks read from the files on S3 by HTTP range requests; the 1 m
# DEM per project (newest first), the lidar surveys' own DEMs (OPR) in its holes, Alaska's IfSAR DTM, and the 1/3″
# DEM for the gaps
USGS_3DEP = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation"
USGS_1M = Usgs1mBlocks("3DEP 1 m DEM (terrain)", "Digital Elevation Model (DEM) 1 meter", "dem1m",
                       "usa/3dep-1m", native_res=1.0, block_m=1000, bytes_per_tile=2e6)
USGS_1M.credit = USGS_1M_CREDIT
USGS_IFSAR = IfsarBlocks("3DEP Alaska IfSAR 5 m DTM (terrain)", "Alaska IFSAR 5 meter DEM", "ifsar5m",
                         "usa/ifsar-5m", native_res=5.0, block_m=5000, bytes_per_tile=2e6)
USGS_IFSAR.credit = USGS_IFSAR_CREDIT
# Each lidar survey's own DEM as delivered (OPR): read where it is 1 m or finer, brought onto 1 m blocks in the NAD83
# UTM zone by each file's own pixel (tnm.OprBlocks); its surveys' height units measured against USGS_13
USGS_OPR = OprBlocks("3DEP source DEMs, OPR (terrain)",
                     "Original Product Resolution (OPR) Digital Elevation Model (DEM)", "opr", "usa/3dep-opr",
                     native_res=1.0, block_m=1000, bytes_per_tile=2e6)
USGS_OPR.credit = USGS_OPR_CREDIT
OPR_NAME = "USGS 3DEP (lidar source DEMs, OPR)"  # usa_opr's name, and what usa's and alaska's terrain lines call OPR's share
# usa's and alaska's terrain: the 1 m DEM, then OPR only where the 1 m DEM leaves a block empty or partly empty
# (layers/stack.py: the user's D1 "second member of usa's terrain"; alaska since wave B-3, its D7). One object for
# both, as the 1 m layer is: a country prefetch with both as neighbours keeps it once (download_layers)
USA_TERRAIN = Stack(USGS_1M, USGS_OPR, names=(None, OPR_NAME))
USGS_13 =DegreeBlocks("3DEP 1/3 arc-second DEM (terrain)", "usa/3dep-13/live",
                       lambda name: f"{USGS_3DEP}/13/TIFF/current/{name}/USGS_13_{name}.tif",
                       "EPSG:4269", px_per_degree=10800, native_res=10.0, credit=USGS_13_CREDIT)
# NAIP in the map's own tiling; the cached tiles end at zoom 16 (enlarged above it)
USGS_ORTHO = OrthoService("USGS Imagery (USDA NAIP)", None, "", "usa/ortho/live",
                          "USGS The National Map: Orthoimagery (USDA NAIP)",
                          base_url="https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer"
                                   "/tile/{z}/{y}/{x}", base_max_zoom=16)
USA_NOTE = ("USGS 3DEP data, public domain. There is no surface model (trees, buildings) for the USA yet: "
            "lines over trees or buildings are not recognised. The orthophoto ends at zoom 16.")
# No orthophoto in Alaska until USGS answers whether its imagery there may be cached: USGSImageryOnly shows
# SPOT 10 m in Alaska, of which its description says (2026-11-01) "the 10-meter Alaska orthoimagery data will
# not be available for direct download from the National Map due to license restrictions"
ALASKA_NOTE = USA_NOTE.replace(" The orthophoto ends at zoom 16.", " No orthophoto in Alaska.")
# Alaska for --source auto (the Aleutians west of 180° are left to the usa source)
ALASKA_BOX = (51.0, 71.5, -180.0, -129.9)


SOURCES: List[Source] = [
    Source(
        id="alaska", name="USGS 3DEP (lidar, Alaska)",
        description="USGS 3DEP (Alaska): the lidar surveys' own DEMs (OPR) of 1 m or finer, newest survey first (and "
                    "USGS's 1 m DEM once it publishes one there); gaps from the 5 m IfSAR DTM, then the 1/3 arc-second "
                    "DEM; NAD83 / NAVD88",
        # usa's stack: no 1 m DEM in Alaska (2026-12), so OPR gives its lidar; the day USGS publishes a 1 m DEM there
        # it wins (the stack's first member). auto takes alaska_ifsar where neither reaches into the search's circle or area
        nmt=USA_TERRAIN, countries=("us",), bbox=ALASKA_BOX, local_crs=nad83_utm_crs, ortho=None,
        fallback="alaska_ifsar", more_fallbacks=("usgs10m",), instead_without_data="alaska_ifsar",
        # auto stops when USGS's index cannot say whether lidar is near (the user's "Stop with a message", wave B-3:
        # error.lidar_not_known, the user's sentence); a survey that cannot be measured today: alaska kept where lidar
        # blocks lie cached in the search's circle or area (the note lidar_survey_not_read_cached), else alaska_ifsar
        # with the survey named (the warning and the note lidar_survey_not_read)
        stop_when_not_known="lidar_not_known",
        # lidar counts only where a file's box reaches into the search's own circle or area (the user, 2026-12-02)
        data_in_extent=True,
        # OPR's credit too, as usa's: a run records each only where its files wrote (Stack.used_entries)
        credits=(USGS_1M_CREDIT, USGS_OPR_CREDIT), note=ALASKA_NOTE, neighbours=("canada", "british_columbia"),
        listing=ReadmeRow("Alaska, where it has lidar", "USGS 3DEP lidar DEMs, 1 m or finer",
                        "–", "– (USGS's Alaska imagery: licence restrictions)"),
        # No sample: the probe tries a stack's first member at it, the 1 m DEM has nothing in Alaska, and usa's row
        # (the same layer object) would repeat that failure "as alaska"; tools/check_source.py alaska takes a point
        offline=(("us", ALASKA_BOX),), sample=None,
        # Its IfSAR at 5 m (2012-2019) covers the State, 1 m only where there is lidar: the level of 5 m
        coverage=Coverage(provider="USGS", added="2026-10-30", areas=("us-ak",), rest=(5.0,), level=2,
                          survey="2012–2019", min_length=30)),
    Source(
        id="alaska_ifsar", name="USGS 3DEP (Alaska IfSAR 5 m)",
        description="USGS 3DEP (Alaska): IfSAR DTM 5 m (radar, 2012-2019), gaps from the 1/3 arc-second DEM",
        # bbox: where it may fill a neighbour's gaps (filling.neighbour_window); it has no countries of its own
        nmt=USGS_IFSAR, bbox=ALASKA_BOX, local_crs=nad83_utm_crs, ortho=None, fallback="usgs10m",
        credits=(USGS_IFSAR_CREDIT,), neighbours=("canada", "british_columbia"),
        note=ALASKA_NOTE + " Alaska's IfSAR is a radar model at 5 m: lines shorter than about 30 m are not reliable.",
        listing=ReadmeRow("Alaska", "USGS 3DEP IfSAR DTM, 5 m (radar, 2012–2019)", "–",
                        "– (USGS's Alaska imagery: licence restrictions)"),
        sample=(58.3093, -134.3890)),
    Source(
        id="usa", name="USGS 3DEP (1 m DEM)",
        description="USGS 3DEP (USA with Hawaii, Puerto Rico, US Virgin Islands): 1 m lidar DEM, newest survey "
                    "first, in its holes the lidar surveys' own DEMs (OPR) of 1 m or finer; NAD83 / UTM, NAVD88; gaps "
                    "from the 1/3 arc-second DEM",
        # 10 km files of 10-450 MB per project: blocks of 1 km read by HTTP range requests
        nmt=USA_TERRAIN, countries=("us", "pr", "vi"), local_crs=nad83_utm_crs, ortho=USGS_ORTHO,
        # OPR's credit too: its blocks fill the 1 m DEM's holes (spec-b2.md A7; a run records it only where OPR wrote)
        fallback="usgs10m", credits=(USGS_1M_CREDIT, USGS_OPR_CREDIT), note=USA_NOTE,
        # ontario after canada: a border gap of a US grid gets NRCan's mosaic first, as before ontario (the same
        # lidar there); ontario fills only what canada left
        neighbours=("canada", "british_columbia", "mexico", "ontario"),
        # Neither the 1 m DEM nor OPR within 2 km (asked in that order: Stack.has_data_near): named as the 1/3″ DEM it
        # would be filled from
        instead_without_data="usgs10m",
        listing=ReadmeRow("USA with Hawaii, Puerto Rico, US Virgin Islands",
                        "USGS 3DEP 1 m DEM (lidar), newest project first; in its holes the lidar surveys' own DEMs "
                        "(OPR) of 1 m or finer", "–",
                        "USGS Imagery (NAIP, up to zoom 16)"),
        # Hawaii: TNM lists 1 m DEM files over every main island (checked 2026-11-08: Hawaiʻi Island NOAA 2017,
        # Maui and Oʻahu NOAA 2020, Kauaʻi FEMA 2019; 360 files in the box)
        offline=(("us", (24.4, 49.4, -125.0, -66.9)), ("us", (18.8, 22.3, -160.3, -154.7)),
                 ("pr", (17.8, 18.6, -67.4, -65.2))),
        sample=(38.5610, -109.5680),
        coverage=Coverage(provider="USGS", added="2026-10-30", survey="projects")),
    Source(
        id="usa_opr", name=OPR_NAME,
        description="USGS 3DEP (USA): each lidar survey's own DEM (OPR) of 1 m or finer, newest survey first, "
                    "brought onto 1 m in NAD83 / UTM; gaps from the 1/3 arc-second DEM",
        # Single searches only: no countries (auto never picks it), no coverage (no download row, no place on the
        # coverage map), hidden on the public site (web.ADMIN_SOURCES; the user's D6)
        nmt=USGS_OPR, local_crs=nad83_utm_crs, ortho=USGS_ORTHO, fallback="usgs10m", credits=(USGS_OPR_CREDIT,),
        note=USA_NOTE + " Each survey's own DEM (OPR): its heights' unit measured per survey; a survey whose unit "
                        "could not be told is left out and named.",
        listing=ReadmeRow("USA, single searches (not on the public site)",
                          "USGS 3DEP lidar surveys' own DEMs (OPR) of 1 m or finer, newest survey first", "–",
                          "USGS Imagery (NAIP, up to zoom 16)"),
        sample=(44.767488, -124.070346)),  # the Oregon cove (docs/usa-data.md): OPR only, no 1 m DEM
    Source(
        id="usgs10m", name="USGS 3DEP (1/3 arc-second DEM)",
        description="USGS 3DEP seamless 1/3 arc-second DEM (about 10 m): the USA, Hawaii and the territories",
        nmt=USGS_13, local_crs=nad83_utm_crs, ortho=USGS_ORTHO, credits=(USGS_13_CREDIT,),
        note="The 1/3 arc-second DEM has pixels of about 10 m: lines shorter than about 60 m are not reliable.",
        listing=ReadmeRow("USA and its territories", "USGS 3DEP seamless 1/3 arc-second DEM (about 10 m)", "–",
                        "USGS Imagery"),
        sample=(38.5610, -109.5680)),
]
