
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window


# --------------------------------------------------
# 1. Publication configuration
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[1]

ACI_DIR = (
    PROJECT_DIR
    / "data"
    / "raw"
    / "agriculture"
    / "aci"
)

OUTPUT_DIR = (
    PROJECT_DIR
    / "data"
    / "outputs"
    / "web_raster_grid"
)

PUBLIC_DIR = PROJECT_DIR / "web" / "public"

PARTITION_SIZE = 2048

RASTERS = {
    2024: ACI_DIR / "2024" / "aci_2024_on_v2.tif",
    2025: ACI_DIR / "2025" / "aci_2025_on_v1.tif"
}


# --------------------------------------------------
# 2. Load valid crop classification codes
# --------------------------------------------------

lookup_path = (
    PUBLIC_DIR
    / "data"
    / "agriculture"
    / "crop_classes.json"
)

with lookup_path.open(encoding="utf-8") as file:
    crop_classes = json.load(file)

valid_codes = {
    int(row["class_code"])
    for row in crop_classes
} - {0, 10}

valid_lookup = np.zeros(256, dtype=bool)

for code in valid_codes:
    valid_lookup[code] = True


# --------------------------------------------------
# 3. Export independent native-grid partitions
# --------------------------------------------------

def export_year(year, raster_path):

    year_dir = OUTPUT_DIR / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)

    partitions = []

    total_pixels = 0
    total_bytes = 0
    skipped = 0

    with rasterio.open(raster_path) as src:

        if src.count != 1:
            raise ValueError("Expected single-band raster")

        if src.dtypes[0] != "uint8":
            raise ValueError("Expected uint8 raster")

        if src.res != (30.0, 30.0):
            raise ValueError("Unexpected raster resolution")

        if (
            src.transform.b != 0
            or src.transform.d != 0
            or src.transform.a != 30
            or src.transform.e != -30
        ):
            raise ValueError("Unexpected raster grid")

        manifest = {
            "year": year,
            "source": raster_path.name,
            "width": src.width,
            "height": src.height,
            "crs_wkt": src.crs.to_wkt(),
            "transform": list(src.transform)[:6],
            "resolution": [30, 30],
            "partition_size": PARTITION_SIZE,
            "nodata": 0,
            "partitions": partitions
        }

        for row in range(0, src.height, PARTITION_SIZE):

            for col in range(0, src.width, PARTITION_SIZE):

                width = min(
                    PARTITION_SIZE,
                    src.width - col
                )

                height = min(
                    PARTITION_SIZE,
                    src.height - row
                )

                window = Window(
                    col, row, width, height
                )

                values = src.read(
                    1,
                    window=window,
                    masked=True
                )

                data = values.filled(0)

                # Apply the same classification exclusions
                # used in our watershed statistics.

                data[~valid_lookup[data]] = 0

                valid_pixels = int(
                    np.count_nonzero(data)
                )

                if valid_pixels == 0:
                    skipped += 1
                    continue

                tile_row = row // PARTITION_SIZE
                tile_col = col // PARTITION_SIZE

                filename = (
                    f"r{tile_row:03d}_"
                    f"c{tile_col:03d}.tif"
                )

                output_path = year_dir / filename

                transform = src.window_transform(window)

                profile = {
                    "driver": "GTiff",
                    "width": width,
                    "height": height,
                    "count": 1,
                    "dtype": "uint8",
                    "crs": src.crs,
                    "transform": transform,
                    "nodata": 0,
                    "compress": "lzw",
                    "tiled": True,
                    "blockxsize": 256,
                    "blockysize": 256
                }

                with rasterio.open(
                    output_path,
                    "w",
                    **profile
                ) as dst:

                    dst.write(data, 1)

                    dst.update_tags(
                        source=raster_path.name,
                        inventory_year=year
                    )

                # Verify the written GeoTIFF.

                with rasterio.open(output_path) as check:

                    if check.transform != transform:
                        raise ValueError("Grid mismatch")

                    if check.crs != src.crs:
                        raise ValueError("CRS mismatch")

                    if not np.array_equal(
                        check.read(1),
                        data
                    ):
                        raise ValueError("Pixel mismatch")

                size = output_path.stat().st_size

                partitions.append({
                    "filename": filename,
                    "tile_row": tile_row,
                    "tile_col": tile_col,
                    "row_offset": row,
                    "col_offset": col,
                    "width": width,
                    "height": height,
                    "bounds": list(
                        rasterio.windows.bounds(
                            window,
                            src.transform
                        )
                    ),
                    "valid_pixels": valid_pixels,
                    "bytes": size
                })

                total_pixels += valid_pixels
                total_bytes += size

                if len(partitions) % 25 == 0:
                    print(
                        f"{year}: "
                        f"{len(partitions)} partitions exported",
                        flush=True
                    )

    manifest["total_valid_pixels"] = total_pixels
    manifest["total_partition_bytes"] = total_bytes

    with (year_dir / "manifest.json").open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            manifest,
            file,
            separators=(",", ":"),
            allow_nan=False
        )

    print(f"\n{year} publication report")
    print(f"Published partitions: {len(partitions):,}")
    print(f"Empty partitions skipped: {skipped:,}")
    print(f"Valid pixels: {total_pixels:,}")
    print(f"Storage: {total_bytes / 1048576:.2f} MiB")
    print("Grid and pixel validation: PASSED")

    return total_bytes


# --------------------------------------------------
# 4. Run publication and assess storage
# --------------------------------------------------

if __name__ == "__main__":

    if OUTPUT_DIR.exists() and any(OUTPUT_DIR.iterdir()):
        raise SystemExit(
            "Output directory is not empty. "
            "Inspect the previous export before rerunning."
        )

    for path in RASTERS.values():
        if not path.is_file():
            raise FileNotFoundError(path)

    total_raster_bytes = 0

    for year, path in RASTERS.items():

        total_raster_bytes += export_year(
            year,
            path
        )

    existing_bytes = sum(
        path.stat().st_size
        for path in PUBLIC_DIR.rglob("*")
        if path.is_file()
    )

    combined_bytes = (
        total_raster_bytes + existing_bytes
    )

    print("\nCombined storage assessment")

    print(
        f"Existing public data: "
        f"{existing_bytes / 1048576:.2f} MiB"
    )

    print(
        f"New raster partitions: "
        f"{total_raster_bytes / 1048576:.2f} MiB"
    )

    print(
        f"Combined storage: "
        f"{combined_bytes / 1048576:.2f} MiB"
    )

    print(f"\nOutput directory: {OUTPUT_DIR}")
