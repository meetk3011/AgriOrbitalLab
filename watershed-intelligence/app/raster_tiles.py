"""Serve annual watershed-clipped AAFC Annual Crop Inventory tiles."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re

import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from rasterio.features import geometry_mask
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling
from shapely import wkb
from shapely.geometry import box
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW = PROJECT_ROOT / 'data' / 'raw' / 'agriculture'
ACI_RASTERS = {
    2024: RAW / 'aci' / '2024' / 'aci_2024_on_v2.tif',
    2025: RAW / 'aci' / '2025' / 'aci_2025_on_v1.tif',
}
CLASSES = RAW / 'aci_crop_classifications_iac_classifications_des_cultures.csv'
TILE_SIZE = 256
WORLD_HALF = 20037508.342789244
MIN_ZOOM = 5
MAX_ZOOM = 14
TILE_PREFIX = '/tiles/aci-clipped/v3'
STATUS_MESSAGE = 'ACI watershed clipping v3 active (2024, 2025)'


def valid_tile(z, x, y):
    return MIN_ZOOM <= z <= MAX_ZOOM and 0 <= x < 2**z and 0 <= y < 2**z


def xyz_bounds(z, x, y):
    span = 2 * WORLD_HALF / (2 ** z)
    west = -WORLD_HALF + x * span
    north = WORLD_HALF - y * span
    return west, north - span, west + span, north


def load_palette(path=CLASSES):
    table = pd.read_csv(path, encoding='cp1252')
    palette = np.zeros((256, 4), dtype=np.uint8)
    legend = []
    for row in table.to_dict('records'):
        code = int(row['Code'])
        if code in (0, 10):
            continue
        rgb = [int(row[k]) for k in ('Red', 'Green', 'Blue')]
        if not 0 <= code <= 255 or not all(0 <= c <= 255 for c in rgb):
            raise ValueError(f'Invalid ACI palette entry: {code}')
        palette[code] = [*rgb, 255]
        legend.append((code, str(row['Label']), '#%02X%02X%02X' % tuple(rgb)))
    return palette, legend


def png_bytes(rgba):
    buffer = BytesIO()
    Image.fromarray(rgba).save(buffer, format='PNG')
    return buffer.getvalue()


@lru_cache(maxsize=1)
def transparent_tile():
    return png_bytes(np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8))


def render_tile(path, palette, z, x, y, geometry):
    # Geometry is mandatory and must be in EPSG:3857.
    if geometry is None:
        raise ValueError('Watershed geometry is required')
    if not valid_tile(z, x, y):
        raise ValueError('Invalid tile coordinates')

    bounds = xyz_bounds(z, x, y)
    transform = from_bounds(*bounds, TILE_SIZE, TILE_SIZE)

    # Skip source raster I/O for exterior tiles.
    if geometry.is_empty or not geometry.intersects(box(*bounds)):
        return transparent_tile()

    inside = geometry_mask(
        [geometry.__geo_interface__],
        out_shape=(TILE_SIZE, TILE_SIZE),
        transform=transform,
        invert=True,
        all_touched=False,
    )
    if not inside.any():
        return transparent_tile()

    codes = np.zeros((TILE_SIZE, TILE_SIZE), dtype=np.uint8)
    with rasterio.open(path) as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=codes,
            src_nodata=0,
            dst_transform=transform,
            dst_crs='EPSG:3857',
            dst_nodata=0,
            resampling=Resampling.nearest,
            init_dest_nodata=True,
            num_threads=1,
            warp_mem_limit=32,
        )
    rgba = palette[codes].copy()
    rgba[~inside] = 0
    return png_bytes(rgba)


def register_aci_tiles(server, engine):
    from flask import Response, abort

    for year, path in ACI_RASTERS.items():
        if not path.is_file():
            raise FileNotFoundError(f'Missing ACI raster for {year}: {path}')
        with rasterio.open(path) as src:
            if src.crs is None or src.crs.to_epsg() != 10820 or src.count != 1 or src.dtypes[0] != 'uint8' or src.res != (30.0, 30.0):
                raise ValueError(f'Unexpected ACI raster metadata for {year}: {path}')
    palette, legend = load_palette()

    @lru_cache(maxsize=16)
    def watershed_geometry(watershed_id):
        query = text('''
            SELECT encode(ST_AsBinary(ST_Transform(geometry, 3857)), 'hex')
            FROM boundaries.watersheds
            WHERE watershed_id = :watershed_id
        ''')
        with engine.connect() as connection:
            value = connection.execute(query, {'watershed_id': watershed_id}).scalar_one_or_none()
        if value is None:
            return None
        geometry = wkb.loads(value, hex=True)
        if geometry.is_empty or not geometry.is_valid:
            raise ValueError(f'Invalid projected watershed geometry: {watershed_id}')
        print(f'ACI mask loaded: {watershed_id}', flush=True)
        return geometry

    @lru_cache(maxsize=256)
    def cached_watershed_tile(year, watershed_id, z, x, y):
        geometry = watershed_geometry(watershed_id)
        if geometry is None:
            return None
        return render_tile(ACI_RASTERS[year], palette, z, x, y, geometry)

    @server.route(TILE_PREFIX + '/<int:year>/<watershed_id>/<int:z>/<int:x>/<int:y>.png')
    def aci_watershed_tile(year, watershed_id, z, x, y):
        if year not in ACI_RASTERS:
            abort(404)
        if not valid_tile(z, x, y):
            abort(404)
        if not re.fullmatch(r'(tertiary|quaternary)_[0-9]+', watershed_id):
            abort(404)
        image = cached_watershed_tile(year, watershed_id, z, x, y)
        if image is None:
            abort(404)
        return Response(image, mimetype='image/png', headers={
            'Cache-Control': 'no-store',
            'X-ACI-Mode': 'watershed-clipped-v3',
            'X-Watershed-ID': watershed_id,
            'X-ACI-Year': str(year),
        })

    # Explicitly reject earlier routes so they cannot render the province.
    @server.route('/tiles/aci/2025/<int:z>/<int:x>/<int:y>.png')
    @server.route('/tiles/aci/2025/watershed/<watershed_id>/<int:z>/<int:x>/<int:y>.png')
    @server.route('/tiles/aci-clipped/v2/2025/<watershed_id>/<int:z>/<int:x>/<int:y>.png')
    def retired_aci_tile(z, x, y, watershed_id=None):
        return Response('Old ACI endpoint disabled.', status=410, mimetype='text/plain',
                        headers={'Cache-Control': 'no-store'})

    @server.route('/aci-status')
    def aci_status():
        return Response(STATUS_MESSAGE, mimetype='text/plain', headers={'Cache-Control': 'no-store'})

    return legend
