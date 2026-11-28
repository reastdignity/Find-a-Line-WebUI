"""FileBlocks: blocks of big fixed files in a metric CRS (a grid of COGs, or one national COG), read by HTTP range
requests."""

from typing import Callable, Optional, Tuple, Union

from rasterio.warp import Resampling

from ..credit import Credit
from ..composed import ComposedLayer
from ..indexes.tilings import FileBlockTiling, FileList
from ..readers.windows import PIXEL_SLACK, Windows
from ..vertical import Geoid


class FileBlocks(ComposedLayer):
    """Blocks of block_m read from big cloud-optimized GeoTIFFs at fixed addresses in a metric
    CRS, on the files' own pixels (res, origin): a fixed grid of files (Austria's 50 km tiles,
    files(i, j) giving the files of block (i, j)) or one national file (its address as files).
    Only the blocks over the grid are read, each cached in
    <folder>/<i // 50>_<j // 50>/<i>_<j>.tif; a block without files, outside extent or outside
    the data (404, or no values) is missing. A FileBlockTiling read by Windows.

    With geoid (files of heights above the ellipsoid: ArcticDEM), the blocks are cached as heights
    above that geoid; the folder must name it (-<tag>, e.g. -egm08), and its grid is made ready
    (downloaded once into the cache) before the first block is read. serial: Windows(serial=True).
    force_crs: files that name only a local CRS (LOCAL_CS: Caribbean Netherlands' AHN) are read as crs
    (Windows(force_crs=True)); a file with a real CRS other than crs is still not used, unless warp (a Resampling):
    then such a file is warped onto the blocks' pixels in crs (Windows(warp=): Cyprus' tiles in EPSG:4258 on blocks
    of Cyprus LTM, so res and origin are the blocks', not the files'). ranged: the files read through our own range
    requests, never GDAL's /vsicurl/ (Windows(ranged=True): Estonia's PHP download address). pixel_slack: how far
    (in the files' pixels) the files' pixels may lie off the blocks' and still be copied as they are
    (Windows(pixel_slack=); the default windows.PIXEL_SLACK, more only for files measured off: Tokushima's).
    """

    def __init__(self, description: str, folder: str, crs: str, res: float, block_m: float,
                 files: Union[str, Callable[[int, int], FileList]], origin: Tuple[float, float] = (0.0, 0.0),
                 extent: Optional[Tuple[float, float, float, float]] = None, year: int = 0,
                 bytes_per_tile: float = 3e6, credit: Optional[Credit] = None, geoid: Optional[Geoid] = None,
                 serial: bool = False, force_crs: bool = False, warp: Optional[Resampling] = None,
                 ranged: bool = False, pixel_slack: float = PIXEL_SLACK):
        if geoid is not None and f"-{geoid.tag}" not in folder:
            raise ValueError(f"{folder}: the folder of heights moved to {geoid.name} must name it (-{geoid.tag})")
        self.description, self.folder, self.crs, self.native_res = description, folder, crs, res
        self.block_m, self._bytes, self.credit, self.geoid = block_m, bytes_per_tile, credit, geoid
        self.index = FileBlockTiling(crs, folder, res, block_m, files, origin, extent, year)
        self.reader = Windows(description, geoid, serial, force_crs, warp, ranged, pixel_slack=pixel_slack)

    def _download_and_record(self, tile, cache_dir: str, update: Optional[str] = None,
                             if_due: bool = False, role: str = "other") -> int:
        # The geoid's grid before the tile's lock is taken (its own lock, never inside another)
        if self.geoid is not None:
            self.geoid.ensure(cache_dir)
        return super()._download_and_record(tile, cache_dir, update, if_due, role)

    def _download_group(self, tiles, cache_dir: str, update: Optional[str] = None, role: str = "other") -> int:
        if self.geoid is not None:
            self.geoid.ensure(cache_dir)
        return super()._download_group(tiles, cache_dir, update, role)
