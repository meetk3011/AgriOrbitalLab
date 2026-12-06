
import argparse
import time
import geopandas as gpd
import pandas as pd
import numpy as np
import rasterio

from pathlib import Path
from getpass import getpass
from sqlalchemy import create_engine, text, URL
from rasterio.features import geometry_window, geometry_mask
from rasterio.windows import Window
from rasterio.errors import WindowError

from aci_classes import classify_landcover

ACI_VERSIONS = {
    2024: "v2",
    2025: "v1"
}

# --------------------------------------------------
# 1. Configuration
# --------------------------------------------------

parser = argparse.ArgumentParser()

parser.add_argument(
    "--year",
    type=int,
    default=2025
)

parser.add_argument(
    "--all",
    action="store_true",
    help="Process all watersheds instead of pilot sites"
)

args = parser.parse_args()

year = args.year
tile_size = 1024

project_root = Path(__file__).resolve().parents[1]

agriculture_dir = (
    project_root / "data" / "raw" / "agriculture"
)

raster_path = (
    agriculture_dir / "aci" / str(year)
    / f"aci_{year}_on_{ACI_VERSIONS[year]}.tif"
)

csv_path = (
    agriculture_dir /
    "aci_crop_classifications_iac_classifications_des_cultures.csv"
)

output_dir = (
    project_root / "data" / "outputs" / "agriculture"
)

output_dir.mkdir(parents=True, exist_ok=True)

mode = "full" if args.all else "pilot"

start_time = time.perf_counter()


# --------------------------------------------------
# 2. Classification lookup
# --------------------------------------------------

classes = pd.read_csv(
    csv_path,
    encoding="cp1252",
    dtype={"RGB HEX": str}
)

classes["landcover_group"] = (
    classes["Code"].apply(classify_landcover)
)

if (classes["landcover_group"] == "Unassigned").any():
    raise ValueError("Unassigned classification codes found")

class_lookup = classes.set_index("Code")["Label"].to_dict()

known_codes = set(class_lookup)

excluded_codes = {0, 10}


# --------------------------------------------------
# 3. Database connection
# --------------------------------------------------

connection_url = URL.create(
    drivername="postgresql+psycopg2",
    username="watershed_app",
    password=getpass("Enter application database password: "),
    host="localhost",
    port=5432,
    database="watershed_intelligence"
)

engine = create_engine(
    connection_url,
    pool_pre_ping=True
)


# --------------------------------------------------
# 4. Retrieve watershed identifiers
# --------------------------------------------------

index_query = text("""
    SELECT
        w.watershed_id,
        w.watershed_name,
        w.watershed_level,
        a.calculated_area_km2,
        ST_YMax(Box3D(w.geometry)) AS north_lat

    FROM boundaries.watersheds AS w

    JOIN analytics.watershed_area AS a
        ON w.watershed_id = a.watershed_id

    ORDER BY w.watershed_id;
""")

with engine.connect() as connection:

    inventory = pd.read_sql(
        index_query,
        connection
    )


# --------------------------------------------------
# 5. Select pilot watersheds
# --------------------------------------------------

if not args.all:

    pilot_ids = ["quaternary_595"]

    for level in ["tertiary", "quaternary"]:

        subset = inventory[
            inventory["watershed_level"] == level
        ]

        pilot_ids.append(
            subset.loc[
                subset["calculated_area_km2"].idxmin(),
                "watershed_id"
            ]
        )

        pilot_ids.append(
            subset.loc[
                subset["calculated_area_km2"].idxmax(),
                "watershed_id"
            ]
        )

    pilot_ids.append(
        inventory.loc[
            inventory["north_lat"].idxmax(),
            "watershed_id"
        ]
    )

    inventory = inventory[
        inventory["watershed_id"].isin(pilot_ids)
    ]

print("\nProcessing mode:", mode)
print("Inventory year:", year)
print("Watersheds selected:", len(inventory))


# --------------------------------------------------
# 6. Retrieve an individual watershed
# --------------------------------------------------

def get_geometry(connection, watershed_id):
    """
    Description:

    Parameters
    ----------
    :param connection: INSERT DESCRIPTION
    :type connection: type
    :param watershed_id: INSERT DESCRIPTION
    :type watershed_id: type

    .
    """

    query = text("""
        SELECT
            watershed_id,
            encode(
                ST_AsBinary(geometry),
                'hex'
            ) AS geometry

        FROM boundaries.watersheds

        WHERE watershed_id = :watershed_id;
    """)

    return gpd.read_postgis(
        query,
        connection,
        geom_col="geometry",
        crs="EPSG:4326",
        params={"watershed_id": watershed_id}
    )


# --------------------------------------------------
# 7. Divide a large raster window into smaller tiles
# --------------------------------------------------

def split_window(window, size):
    """
    Description:

    Parameters
    ----------
    :param window: INSERT DESCRIPTION
    :type window: type
    :param size: INSERT DESCRIPTION
    :type size: type

    .
    """

    row_start = int(window.row_off)
    col_start = int(window.col_off)

    row_end = row_start + int(window.height)
    col_end = col_start + int(window.width)

    for row in range(row_start, row_end, size):

        for col in range(col_start, col_end, size):

            yield Window(
                col_off=col,
                row_off=row,
                width=min(size, col_end - col),
                height=min(size, row_end - row)
            )


# --------------------------------------------------
# 8. Count raster pixels within one watershed
# --------------------------------------------------

def count_pixels(src, geometry):
    """
    Description:

    Parameters
    ----------
    :param src: INSERT DESCRIPTION
    :type src: type
    :param geometry: INSERT DESCRIPTION
    :type geometry: type

    .
    """

    counts = np.zeros(256, dtype=np.int64)

    inside_count = 0
    masked_count = 0

    geometries = [geometry.__geo_interface__]

    try:

        watershed_window = geometry_window(
            src,
            geometries
        )

    except WindowError:

        return counts, 0, 0, "outside_raster_extent"

    for window in split_window(
        watershed_window,
        tile_size
    ):

        out_shape = (
            int(window.height),
            int(window.width)
        )

        inside = geometry_mask(
            geometries,
            out_shape=out_shape,
            transform=src.window_transform(window),
            invert=True,
            all_touched=False
        )

        if not inside.any():
            continue

        raster = src.read(
            1,
            window=window,
            masked=True
        )

        raster_mask = np.ma.getmaskarray(raster)

        usable = inside & ~raster_mask

        inside_count += int(inside.sum())

        masked_count += int(
            (inside & raster_mask).sum()
        )

        pixels = raster.data[usable]

        counts += np.bincount(
            pixels,
            minlength=256
        )

    return (
        counts,
        inside_count,
        masked_count,
        "processed"
    )


# --------------------------------------------------
# 9. Process watershed inventory
# --------------------------------------------------

summary_records = []
class_records = []

with rasterio.open(raster_path) as src:

    if src.dtypes[0] != "uint8":
        raise ValueError("Expected uint8 classification raster")

    if src.crs.to_epsg() != 10820:
        raise ValueError("Unexpected raster CRS")

    pixel_area_ha = abs(
        src.transform.a * src.transform.e
        - src.transform.b * src.transform.d
    ) / 10000

    with engine.connect() as connection:

        for i, row in enumerate(
            inventory.itertuples(index=False),
            start=1
        ):

            watershed_id = row.watershed_id

            watershed = get_geometry(
                connection,
                watershed_id
            )

            if len(watershed) != 1:
                raise ValueError(
                    f"Invalid geometry query: {watershed_id}"
                )

            projected = watershed.to_crs(src.crs)

            geometry = projected.geometry.iloc[0]

            watershed_area_ha = geometry.area / 10000

            (
                counts,
                inside_count,
                masked_count,
                status
            ) = count_pixels(src, geometry)

            observed_codes = np.flatnonzero(counts)

            valid_codes = [
                int(code)
                for code in observed_codes
                if code in known_codes
                and code not in excluded_codes
            ]

            valid_pixels = sum(
                int(counts[c]) for c in valid_codes
            )

            valid_area_ha = (
                valid_pixels * pixel_area_ha
            )

            excluded_pixels = sum(
                int(counts[c]) for c in excluded_codes
            )

            unknown_pixels = sum(
                int(counts[c])
                for c in observed_codes
                if c not in known_codes
                and c not in excluded_codes
            )

            agriculture_codes = [
                c for c in valid_codes
                if classify_landcover(c) == "Agriculture"
            ]

            forest_codes = [
                c for c in valid_codes
                if classify_landcover(c) == "Forest"
            ]

            agricultural_area_ha = sum(
                int(counts[c]) * pixel_area_ha
                for c in agriculture_codes
            )

            forest_area_ha = sum(
                int(counts[c]) * pixel_area_ha
                for c in forest_codes
            )

            coverage_percent = (
                valid_area_ha / watershed_area_ha * 100
            )
            
            # Assign raster coverage quality

            if valid_pixels == 0:
                coverage_quality = "unavailable"

            elif coverage_percent >= 99:
                coverage_quality = "near_complete"

            elif coverage_percent >= 75:
                coverage_quality = "high_partial"

            elif coverage_percent >= 25:
                coverage_quality = "moderate_partial"

            else:
                coverage_quality = "low_partial"
            
            if valid_pixels == 0:

                if status == "processed":
                    status = "no_valid_pixels"

                agricultural_area_ha = None
                forest_area_ha = None

            elif unknown_pixels > 0:

                status = "review_unknown_codes"

            dominant_code = (
                max(
                    agriculture_codes,
                    key=lambda c: counts[c]
                )
                if agriculture_codes
                else None
            )

            dominant_label = (
                class_lookup[dominant_code]
                if dominant_code is not None
                else None
            )

            agricultural_percent = (
                agricultural_area_ha / valid_area_ha * 100
                if valid_area_ha > 0
                else None
            )

            # Validate pixel accounting

            assert inside_count == (
                valid_pixels
                + excluded_pixels
                + unknown_pixels
                + masked_count
            ), f"Pixel accounting failed: {watershed_id}"

            # Save one watershed-level summary

            summary_records.append({

                "watershed_id": watershed_id,
                "watershed_name": row.watershed_name,
                "watershed_level": row.watershed_level,
                "year": year,

                "watershed_area_ha": watershed_area_ha,
                "valid_area_ha": valid_area_ha,
                "valid_pixels": valid_pixels,
                "coverage_percent": coverage_percent,
                "coverage_quality": coverage_quality,

                "agricultural_area_ha": agricultural_area_ha,
                "agricultural_percent": agricultural_percent,
                "forest_area_ha": forest_area_ha,

                "dominant_agricultural_class": dominant_label,

                "excluded_pixels": excluded_pixels,
                "unknown_pixels": unknown_pixels,
                "masked_pixels": masked_count,

                "processing_status": status
            })

            # Save individual class statistics

            for code in valid_codes:

                pixel_count = int(counts[code])

                area_ha = (
                    pixel_count * pixel_area_ha
                )

                class_records.append({

                    "watershed_id": watershed_id,
                    "year": year,
                    "class_code": code,
                    "class_name": class_lookup[code],
                    "landcover_group": classify_landcover(code),

                    "pixel_count": pixel_count,
                    "area_ha": area_ha,

                    "composition_percent":
                        area_ha / valid_area_ha * 100
                })

            print(
                f"[{i}/{len(inventory)}] "
                f"{watershed_id} | "
                f"{row.watershed_name} | "
                f"Coverage: {coverage_percent:.2f}% | "
                f"{status}"
            )


# --------------------------------------------------
# 10. Save analytical outputs
# --------------------------------------------------

engine.dispose()

summary = pd.DataFrame(summary_records)

details = pd.DataFrame(class_records)

summary_path = (
    output_dir / f"aci_{year}_{mode}_summary.csv"
)

details_path = (
    output_dir / f"aci_{year}_{mode}_classes.csv"
)

summary.to_csv(summary_path, index=False)

details.to_csv(details_path, index=False)


# --------------------------------------------------
# 11. Validate batch results
# --------------------------------------------------

print("\n--- Processing summary ---")

print("Watersheds processed:", len(summary))
print("Class statistics records:", len(details))

print("\n--- Processing statuses ---")

print(
    summary["processing_status"]
    .value_counts()
    .to_string()
)

print("\n--- Raisin River reference validation ---")

raisin = summary[
    summary["watershed_id"] == "quaternary_595"
]

print(
    raisin[
        [
            "valid_pixels",
            "valid_area_ha",
            "agricultural_area_ha",
            "forest_area_ha",
            "coverage_percent"
        ]
    ].to_string(index=False)
)

elapsed = time.perf_counter() - start_time

print(f"\nElapsed time: {elapsed:.2f} seconds")

print("\nSaved:", summary_path)
print("Saved:", details_path)
