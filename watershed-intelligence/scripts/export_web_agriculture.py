
import json

from pathlib import Path
from getpass import getpass
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


# --------------------------------------------------
# 1. Publication configuration
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[1]

OUTPUT_DIR = (
    PROJECT_DIR
    / "web"
    / "public"
    / "data"
    / "agriculture"
)

WATERSHED_DIR = OUTPUT_DIR / "watersheds"

EXPECTED_YEARS = [2024, 2025]
EXPECTED_WATERSHEDS = 2226
EXPECTED_CLASSES = 75


# --------------------------------------------------
# 2. Database connection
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


# PostgreSQL handles conversion to valid JSON.

def read_records(connection, sql):
    """
    Description:

    Parameters
    ----------
    :param connection: INSERT DESCRIPTION
    :type connection: type
    :param sql: INSERT DESCRIPTION
    :type sql: type

    .
    """

    query = text(f"""
        SELECT row_to_json(records)::text
        FROM (
            {sql}
        ) AS records
    """)

    return [
        json.loads(record)
        for record in connection.execute(query).scalars()
    ]


# --------------------------------------------------
# 3. Retrieve agricultural datasets
# --------------------------------------------------

with engine.connect() as connection:

    watersheds = read_records(connection, """
        SELECT
            watershed_id,
            watershed_name,
            watershed_code,
            watershed_level
        FROM boundaries.watersheds
        ORDER BY watershed_id
    """)

    annual = read_records(connection, """
        SELECT *
        FROM analytics.agricultural_history
        ORDER BY watershed_id, year
    """)

    classes = read_records(connection, """
        SELECT
            s.watershed_id,
            s.year,
            s.class_code,
            c.class_name,
            c.landcover_group,
            c.rgb_hex,
            s.pixel_count,
            s.area_ha,
            s.composition_percent
        FROM agriculture.annual_class_statistics s
        JOIN agriculture.crop_classes c
            ON s.class_code = c.class_code
        ORDER BY
            s.watershed_id,
            s.year,
            s.class_code
    """)

    changes = read_records(connection, """
        SELECT *
        FROM analytics.agricultural_change
        ORDER BY watershed_id, year
    """)

    crop_lookup = read_records(connection, """
        SELECT *
        FROM agriculture.crop_classes
        ORDER BY class_code
    """)

engine.dispose()

print("\nDatabase extraction completed")

print(f"Watersheds: {len(watersheds):,}")
print(f"Annual records: {len(annual):,}")
print(f"Class records: {len(classes):,}")
print(f"Change records: {len(changes):,}")
print(f"Crop lookup: {len(crop_lookup):,}")


# --------------------------------------------------
# 4. Validate dataset integrity
# --------------------------------------------------

watershed_ids = {
    row["watershed_id"]
    for row in watersheds
}

if len(watersheds) != EXPECTED_WATERSHEDS:
    raise ValueError("Unexpected watershed count")

if len(watershed_ids) != len(watersheds):
    raise ValueError("Duplicate watershed identifiers")

if len(crop_lookup) != EXPECTED_CLASSES:
    raise ValueError("Unexpected crop lookup count")

expected_keys = {
    (watershed_id, year)
    for watershed_id in watershed_ids
    for year in EXPECTED_YEARS
}

annual_keys = {
    (row["watershed_id"], row["year"])
    for row in annual
}

if len(annual_keys) != len(annual):
    raise ValueError("Duplicate annual records")

if annual_keys != expected_keys:
    raise ValueError("Missing or unexpected annual records")

change_keys = {
    (row["watershed_id"], row["year"])
    for row in changes
}

if len(change_keys) != len(changes):
    raise ValueError("Duplicate change records")

if change_keys != expected_keys:
    raise ValueError("Missing or unexpected change records")

class_codes = {
    row["class_code"]
    for row in crop_lookup
}

class_keys = set()

for row in classes:

    annual_key = (
        row["watershed_id"],
        row["year"]
    )

    class_key = (
        row["watershed_id"],
        row["year"],
        row["class_code"]
    )

    if annual_key not in annual_keys:
        raise ValueError(
            f"Orphan class record: {class_key}"
        )

    if row["class_code"] not in class_codes:
        raise ValueError(
            f"Unknown crop code: {class_key}"
        )

    if class_key in class_keys:
        raise ValueError(
            f"Duplicate class record: {class_key}"
        )

    class_keys.add(class_key)

print("\nDataset integrity validation: PASSED")


# --------------------------------------------------
# 5. Group records by watershed
# --------------------------------------------------

annual_by_id = defaultdict(list)
classes_by_id = defaultdict(list)
changes_by_id = defaultdict(list)

for row in annual:
    annual_by_id[row["watershed_id"]].append(row)

for row in classes:
    classes_by_id[row["watershed_id"]].append(row)

for row in changes:
    changes_by_id[row["watershed_id"]].append(row)


# --------------------------------------------------
# 6. JSON publication utility
# --------------------------------------------------

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True
)

WATERSHED_DIR.mkdir(
    parents=True,
    exist_ok=True
)


def write_json(path, data):
    """
    Description:

    Parameters
    ----------
    :param path: INSERT DESCRIPTION
    :type path: type
    :param data: INSERT DESCRIPTION
    :type data: type

    .
    """

    with path.open("w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":")
        )

    return path.stat().st_size


# --------------------------------------------------
# 7. Export individual watershed products
# --------------------------------------------------

total_watershed_bytes = 0

for index, watershed in enumerate(
    watersheds,
    start=1
):

    watershed_id = watershed["watershed_id"]

    product = {
        "watershed": watershed,
        "annual": annual_by_id[watershed_id],
        "classes": classes_by_id[watershed_id],
        "changes": changes_by_id[watershed_id]
    }

    output_path = (
        WATERSHED_DIR
        / f"{watershed_id}.json"
    )

    total_watershed_bytes += write_json(
        output_path,
        product
    )

    if index % 250 == 0:

        print(
            f"Published {index:,} / "
            f"{len(watersheds):,} watersheds"
        )


# --------------------------------------------------
# 8. Export province-wide change dataset
# --------------------------------------------------

change_overview = []

for row in changes:

    if row["year"] != max(EXPECTED_YEARS):
        continue

    if row["watershed_level"] != "quaternary":
        continue

    change_overview.append({
        "watershed_id": row["watershed_id"],
        "year": row["year"],
        "agricultural_change_ha":
            row["agricultural_change_ha"],
        "agricultural_change_pp":
            row["agricultural_change_pp"],
        "agricultural_relative_change_pct":
            row["agricultural_relative_change_pct"],
        "comparison_quality":
            row["comparison_quality"]
    })

if len(change_overview) != 2007:
    raise ValueError(
        "Unexpected choropleth record count"
    )

write_json(
    OUTPUT_DIR / "change_overview.json",
    change_overview
)


# --------------------------------------------------
# 9. Export crop classification lookup
# --------------------------------------------------

write_json(
    OUTPUT_DIR / "crop_classes.json",
    crop_lookup
)


# --------------------------------------------------
# 10. Export publication metadata
# --------------------------------------------------

metadata = {
    "schema_version": "1.0",
    "published_at": datetime.now(
        timezone.utc
    ).isoformat(),
    "source": (
        "Agriculture and Agri-Food Canada "
        "Annual Crop Inventory"
    ),
    "years": EXPECTED_YEARS,
    "watershed_count": len(watersheds),
    "annual_record_count": len(annual),
    "class_record_count": len(classes),
    "crop_class_count": len(crop_lookup),
    "native_resolution_m": 30,
    "source_crs": "EPSG:10820",
    "comparison_coverage_threshold_percent": 99,
    "agricultural_percent_denominator":
        "Valid mapped area",
    "change_interpretation": (
        "Differences between annual mapped "
        "classifications, not confirmed "
        "land-use conversions."
    )
}

write_json(
    OUTPUT_DIR / "metadata.json",
    metadata
)


# --------------------------------------------------
# 11. Publication report
# --------------------------------------------------

eligible = sum(
    row["comparison_quality"]
    == "near_complete_both_years"
    for row in change_overview
)

print("\nPublication completed successfully")

print(
    f"Individual watershed files: "
    f"{len(watersheds):,}"
)

print(
    f"Total watershed file size: "
    f"{total_watershed_bytes / 1048576:.3f} MiB"
)

print(
    f"Change overview records: "
    f"{len(change_overview):,}"
)

print(
    f"Eligible quaternary comparisons: "
    f"{eligible:,}"
)

print(f"Output directory: {OUTPUT_DIR}")
