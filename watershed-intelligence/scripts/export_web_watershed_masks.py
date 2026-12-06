
import argparse
import gzip
import json

from pathlib import Path
from getpass import getpass

import numpy as np
import rasterio

from rasterio.features import geometry_mask, geometry_window
from rasterio.windows import Window

from shapely import wkb
from shapely.geometry import mapping
from shapely.ops import transform

from pyproj import Transformer

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


PROJECT_DIR = Path(__file__).resolve().parents[1]

PUBLIC_DIR = PROJECT_DIR / "web" / "public" / "data"

ACI_DIR = (
    PROJECT_DIR / "data" / "raw" / "agriculture" / "aci"
)

RASTER_2024 = ACI_DIR / "2024" / "aci_2024_on_v2.tif"
RASTER_2025 = ACI_DIR / "2025" / "aci_2025_on_v1.tif"

BLOCK_SIZE = 1024

parser = argparse.ArgumentParser()

parser.add_argument(
    "--all",
    action="store_true",
    help="Export all watersheds with valid ACI observations"
)

args = parser.parse_args()

OUTPUT_DIR = (
    PROJECT_DIR
    / "data"
    / "outputs"
    / ("web_masks" if args.all else "web_masks_pilot")
)

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------
# Load published agricultural statistics
# --------------------------------------------------

agriculture_dir = PUBLIC_DIR / "agriculture"

lookup = json.loads(
    (agriculture_dir / "crop_classes.json")
    .read_text(encoding="utf-8")
)

valid_codes = np.zeros(256, dtype=bool)

for row in lookup:

    code = int(row["class_code"])

    if code not in (0, 10):
        valid_codes[code] = True


# --------------------------------------------------
# Identify watersheds requiring masks
# --------------------------------------------------

products = {}

for path in sorted(
    (agriculture_dir / "watersheds").glob("*.json")
):

    product = json.loads(
        path.read_text(encoding="utf-8")
    )

    watershed_id = product["watershed"]["watershed_id"]

    if any(
        row["valid_pixels"] > 0
        for row in product["annual"]
    ):

        products[watershed_id] = product

if not args.all:

    products = {
        key: products[key]
        for key in ("quaternary_595", "tertiary_22")
    }

print(f"Watersheds selected: {len(products):,}")


# --------------------------------------------------
# Encode a Boolean mask as pixel runs
# --------------------------------------------------

def encode_runs(mask, row_offset, col_offset):

    padded = np.pad(
        mask,
        ((0, 0), (1, 1)),
        constant_values=False
    )

    rows, edges = np.nonzero(
        padded[:, 1:] != padded[:, :-1]
    )

    if len(edges) % 2 != 0:
        raise ValueError("Invalid mask transitions")

    starts = edges[::2]
    ends = edges[1::2]

    runs = np.column_stack((
        rows[::2] + row_offset,
        starts + col_offset,
        ends - starts
    )).astype("<u4")

    if int(runs[:, 2].sum()) != int(mask.sum()):
        raise ValueError("Mask encoding mismatch")

    return runs


# --------------------------------------------------
# Count classifications inside a mask
# --------------------------------------------------

def class_counts(src, window, inside):

    values = src.read(
        1,
        window=window,
        masked=True
    ).filled(0)

    selected = values[
        inside & valid_codes[values]
    ]

    return np.bincount(
        selected,
        minlength=256
    ).astype(np.int64)


# --------------------------------------------------
# Connect to PostGIS
# --------------------------------------------------

engine = create_engine(
    URL.create(
        drivername="postgresql+psycopg2",
        username="watershed_app",
        password=getpass(
            "Enter application database password: "
        ),
        host="localhost",
        port=5432,
        database="watershed_intelligence"
    )
)

geometry_query = text("""
    SELECT encode(
        ST_AsBinary(geometry),
        'hex'
    )
    FROM boundaries.watersheds
    WHERE watershed_id = :watershed_id
""")


# --------------------------------------------------
# Generate and validate watershed masks
# --------------------------------------------------

manifest = {
    "schema_version": "1.0",
    "reference_year": 2025,
    "encoding": "gzip-uint32-le",
    "run_fields": ["row", "column", "length"],
    "watersheds": {}
}

total_bytes = 0

with (
    rasterio.open(RASTER_2024) as old,
    rasterio.open(RASTER_2025) as ref,
    engine.connect() as connection
):

    if old.crs != ref.crs:
        raise ValueError("Raster CRS mismatch")

    if old.res != ref.res or ref.res != (30.0, 30.0):
        raise ValueError("Raster resolution mismatch")

    for src in (old, ref):

        if (
            src.transform.a != 30
            or src.transform.e != -30
            or src.transform.b != 0
            or src.transform.d != 0
        ):
            raise ValueError("Unexpected raster grid")

    # Locate the 2024 raster origin in the 2025 grid.

    col_shift, row_shift = (
        ~ref.transform
        * (old.transform.c, old.transform.f)
    )

    if (
        abs(col_shift - round(col_shift)) > 1e-6
        or abs(row_shift - round(row_shift)) > 1e-6
    ):
        raise ValueError("Raster grids are not aligned")

    col_shift = int(round(col_shift))
    row_shift = int(round(row_shift))

    if (
        col_shift < 0
        or row_shift < 0
        or col_shift + old.width > ref.width
        or row_shift + old.height > ref.height
    ):
        raise ValueError(
            "2024 extent is not contained in 2025"
        )

    print(
        f"2024 grid offset: "
        f"row={row_shift}, column={col_shift}"
    )

    manifest["reference_grid"] = {
        "width": ref.width,
        "height": ref.height,
        "transform": list(ref.transform)[:6],
        "crs_wkt": ref.crs.to_wkt()
    }

    manifest["year_offsets"] = {
        "2024": {
            "row": row_shift,
            "column": col_shift
        },
        "2025": {
            "row": 0,
            "column": 0
        }
    }

    project = Transformer.from_crs(
        "EPSG:4326",
        ref.crs,
        always_xy=True
    )

    for index, (watershed_id, product) in enumerate(
        products.items(),
        start=1
    ):

        geometry_hex = connection.execute(
            geometry_query,
            {"watershed_id": watershed_id}
        ).scalar_one()

        geometry = transform(
            project.transform,
            wkb.loads(bytes.fromhex(geometry_hex))
        )

        if geometry.is_empty or not geometry.is_valid:
            raise ValueError(
                f"Invalid geometry: {watershed_id}"
            )

        shape = mapping(geometry)

        extent = geometry_window(ref, [shape])

        r0 = int(extent.row_off)
        c0 = int(extent.col_off)

        r1 = r0 + int(extent.height)
        c1 = c0 + int(extent.width)

        filename = f"{watershed_id}.bin.gz"

        output_path = OUTPUT_DIR / filename

        inside_pixels = 0
        run_count = 0

        observed = {
            2024: np.zeros(256, dtype=np.int64),
            2025: np.zeros(256, dtype=np.int64)
        }

        with gzip.open(output_path, "wb") as file:

            for row in range(r0, r1, BLOCK_SIZE):

                for col in range(c0, c1, BLOCK_SIZE):

                    height = min(
                        BLOCK_SIZE, r1 - row
                    )

                    width = min(
                        BLOCK_SIZE, c1 - col
                    )

                    window = Window(
                        col, row, width, height
                    )

                    inside = geometry_mask(
                        [shape],
                        out_shape=(height, width),
                        transform=ref.window_transform(
                            window
                        ),
                        invert=True,
                        all_touched=False
                    )

                    if not inside.any():
                        continue

                    runs = encode_runs(
                        inside, row, col
                    )

                    file.write(runs.tobytes())

                    run_count += len(runs)
                    inside_pixels += int(inside.sum())

                    observed[2025] += class_counts(
                        ref, window, inside
                    )

                    # Intersect the block with the
                    # 2024 raster's aligned extent.

                    rr0 = max(row, row_shift)
                    cc0 = max(col, col_shift)

                    rr1 = min(
                        row + height,
                        row_shift + old.height
                    )

                    cc1 = min(
                        col + width,
                        col_shift + old.width
                    )

                    if rr0 >= rr1 or cc0 >= cc1:
                        continue

                    old_window = Window(
                        cc0 - col_shift,
                        rr0 - row_shift,
                        cc1 - cc0,
                        rr1 - rr0
                    )

                    old_inside = inside[
                        rr0 - row:rr1 - row,
                        cc0 - col:cc1 - col
                    ]

                    observed[2024] += class_counts(
                        old,
                        old_window,
                        old_inside
                    )

        # Compare against published crop statistics.

        expected = {
            2024: np.zeros(256, dtype=np.int64),
            2025: np.zeros(256, dtype=np.int64)
        }

        for record in product["classes"]:

            expected[record["year"]][
                record["class_code"]
            ] = record["pixel_count"]

        for year in (2024, 2025):

            if not np.array_equal(
                expected[year],
                observed[year]
            ):
                raise ValueError(
                    f"Classification mismatch: "
                    f"{watershed_id}, {year}"
                )

            annual = next(
                record
                for record in product["annual"]
                if record["year"] == year
            )

            if (
                int(observed[year].sum())
                != annual["valid_pixels"]
            ):
                raise ValueError(
                    f"Annual pixel count mismatch: "
                    f"{watershed_id}, {year}"
                )

        size = output_path.stat().st_size

        total_bytes += size

        manifest["watersheds"][watershed_id] = {
            "filename": filename,
            "window": {
                "row": r0,
                "column": c0,
                "height": r1 - r0,
                "width": c1 - c0
            },
            "inside_pixels": inside_pixels,
            "run_count": run_count,
            "bytes": size,
            "valid_pixels": {
                str(year): int(observed[year].sum())
                for year in (2024, 2025)
            }
        }

        if not args.all or index % 25 == 0:

            print(
                f"{index:,}/{len(products):,} "
                f"{watershed_id}: "
                f"{run_count:,} runs; "
                f"{size / 1024:.2f} KiB; "
                "validation PASSED",
                flush=True
            )

engine.dispose()


# --------------------------------------------------
# Write manifest
# --------------------------------------------------

manifest["total_mask_bytes"] = total_bytes

with (OUTPUT_DIR / "manifest.json").open(
    "w",
    encoding="utf-8"
) as file:

    json.dump(
        manifest,
        file,
        separators=(",", ":"),
        allow_nan=False
    )

print("\nMask publication completed")
print(f"Watersheds: {len(products):,}")
print(f"Mask storage: {total_bytes / 1048576:.3f} MiB")
print(f"Output directory: {OUTPUT_DIR}")
