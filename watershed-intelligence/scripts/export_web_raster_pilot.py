"""Publish native ACI GeoTIFF and a Web Mercator preview for selected watersheds."""
import argparse
import json
from getpass import getpass
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import geometry_window
from rasterio.mask import mask
from rasterio.transform import array_bounds, from_bounds
from rasterio.warp import transform_geom, transform_bounds, reproject, Resampling
from rasterio.errors import WindowError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from shapely import wkb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'web' / 'public' / 'data' / 'rasters'
SOURCES = {2024: ROOT / 'data/raw/agriculture/aci/2024/aci_2024_on_v2.tif',
           2025: ROOT / 'data/raw/agriculture/aci/2025/aci_2025_on_v1.tif'}
MAX_PIXELS = 50_000_000
MAX_PREVIEW = 1800
MAX_FILE_BYTES = 90 * 1024**2


def publish(src_path, geometry, palette, target, watershed_id, year):
    with rasterio.open(src_path) as src:
        if src.crs is None or src.crs.to_epsg() != 10820 or src.count != 1 or src.dtypes[0] != 'uint8' or src.res != (30, 30):
            raise ValueError('Unexpected ACI source grid')
        projected = transform_geom('EPSG:4326', src.crs, geometry.__geo_interface__)
        try:
            window = geometry_window(src, [projected])
        except WindowError:
            return None
        if window.width * window.height > MAX_PIXELS:
            raise ValueError(f'{watershed_id} {year}: exceeds pilot pixel limit')
        data, tr = mask(src, [projected], crop=True, all_touched=False, nodata=0, filled=True, indexes=1)
        data[palette[data, 3] == 0] = 0
        valid = int(np.count_nonzero(data))
        if not valid:
            return None
        tif = target / f'{year}.tif'
        tmp = target / f'{year}.tmp.tif'
        try:
            with rasterio.open(tmp, 'w', driver='GTiff', width=data.shape[1], height=data.shape[0], count=1,
                               dtype='uint8', crs=src.crs, transform=tr, nodata=0, compress='lzw',
                               tiled=True, blockxsize=256, blockysize=256) as dst:
                dst.write(data, 1)
                dst.write_colormap(1, {i: tuple(map(int, rgba)) for i, rgba in enumerate(palette)})
                dst.set_band_description(1, 'AAFC ACI classification code')
                dst.update_tags(source='Agriculture and Agri-Food Canada Annual Crop Inventory', source_raster=src_path.name,
                                watershed_id=watershed_id, inventory_year=str(year), processing='Native grid; pixel-centre mask; excluded codes set to 0')
            if tmp.stat().st_size >= MAX_FILE_BYTES:
                raise ValueError('GeoTIFF exceeds pilot publication size limit')
            with rasterio.open(tmp) as check:
                if check.transform != tr or check.crs != src.crs or check.nodata != 0 or not np.array_equal(check.read(1), data):
                    raise ValueError('GeoTIFF round-trip validation failed')
            tmp.replace(tif)
        finally:
            tmp.unlink(missing_ok=True)
        # The display PNG is warped to the map projection. The download is not.
        left, bottom, right, top = transform_bounds(src.crs, 'EPSG:3857', *array_bounds(*data.shape, tr), densify_pts=41)
        scale = max((right-left)/MAX_PREVIEW, (top-bottom)/MAX_PREVIEW, 30)
        width, height = max(1, int(np.ceil((right-left)/scale))), max(1, int(np.ceil((top-bottom)/scale)))
        preview = np.zeros((height, width), dtype=np.uint8)
        reproject(data, preview, src_transform=tr, src_crs=src.crs, src_nodata=0,
                  dst_transform=from_bounds(left,bottom,right,top,width,height), dst_crs='EPSG:3857', dst_nodata=0,
                  resampling=Resampling.nearest)
        Image.fromarray(palette[preview], 'RGBA').save(target / f'{year}.png', optimize=True)
        west,south,east,north = transform_bounds('EPSG:3857','EPSG:4326',left,bottom,right,top)
        return {'bounds': [[south,west],[north,east]], 'tif': f'{watershed_id}/{year}.tif', 'preview': f'{watershed_id}/{year}.png',
                'valid_pixels': valid, 'resolution_m': 30, 'crs': 'EPSG:10820', 'bytes': tif.stat().st_size}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--watershed-id', nargs='+', default=['quaternary_595'])
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    engine = create_engine(URL.create('postgresql+psycopg2', username='watershed_app', password=getpass('Enter application database password: '), host='localhost', port=5432, database='watershed_intelligence'))
    try:
        with engine.connect() as con:
            palette = np.zeros((256,4), dtype=np.uint8)
            for code, red, green, blue in con.execute(text('SELECT class_code, red, green, blue FROM agriculture.crop_classes')):
                if code not in (0,10): palette[code] = (red,green,blue,255)
            for wid in args.watershed_id:
                import re
                if not re.fullmatch(r'(tertiary|quaternary)_[0-9]+', wid): raise ValueError('Invalid watershed ID')
                raw = con.execute(text("SELECT encode(ST_AsBinary(geometry),'hex') FROM boundaries.watersheds WHERE watershed_id=:id"), {'id':wid}).scalar_one()
                geometry = wkb.loads(raw,hex=True)
                target = OUT / wid
                target.mkdir(exist_ok=True)
                for year, src in SOURCES.items():
                    expected = con.execute(text('SELECT valid_pixels FROM agriculture.annual_summary WHERE watershed_id=:id AND year=:year'), {'id':wid,'year':year}).scalar_one()
                    entry = publish(src, geometry, palette, target, wid, year)
                    actual = entry['valid_pixels'] if entry else 0
                    if actual != expected: raise ValueError(f'{wid} {year}: pixel count mismatch {actual} != {expected}')
                    if entry:
                        manifest.setdefault(wid,{})[str(year)] = entry
                        print(f'{wid} {year}: {actual:,} valid pixels; {entry["bytes"]/1048576:.2f} MiB; validation PASSED')
                    else:
                        manifest.setdefault(wid,{}).pop(str(year),None)
                        print(f'{wid} {year}: no valid pixels')
                    temp = manifest_path.with_suffix('.tmp')
                    temp.write_text(json.dumps(manifest,indent=2,allow_nan=False),encoding='utf-8')
                    temp.replace(manifest_path)
    finally:
        engine.dispose()
    print('Raster publication completed:', OUT)


if __name__ == '__main__':
    main()
