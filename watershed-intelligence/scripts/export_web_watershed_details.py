
import json

from pathlib import Path
from getpass import getpass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


# --------------------------------------------------
# 1. Publication configuration
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[1]

BASE_DIR = (
    PROJECT_DIR
    / "web"
    / "public"
    / "data"
    / "watersheds"
)

OUTPUT_DIR = BASE_DIR / "details"

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True
)


# --------------------------------------------------
# 2. Load existing watershed search index
# --------------------------------------------------

with (BASE_DIR / "search_index.json").open(
    encoding="utf-8"
) as file:

    search_index = json.load(file)

expected_ids = {
    row["watershed_id"]
    for row in search_index
}

if len(expected_ids) != 2226:
    raise ValueError(
        "Unexpected watershed search index count"
    )


# --------------------------------------------------
# 3. Database connection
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


# --------------------------------------------------
# 4. Retrieve geometry, attributes and hierarchy
# --------------------------------------------------

query = text("""
    WITH child_counts AS (

        SELECT
            tertiary_id,
            COUNT(*) AS child_count

        FROM boundaries.watershed_hierarchy

        WHERE tertiary_id IS NOT NULL

        GROUP BY tertiary_id
    )

    SELECT row_to_json(records)::text

    FROM (

        SELECT
            w.watershed_id,
            w.ogf_id,
            w.watershed_name,
            w.watershed_code,
            w.watershed_level,

            a.source_area_km2,
            a.calculated_area_km2,
            a.difference_percent,
            a.area_quality_flag,

            h.tertiary_id AS parent_id,
            p.watershed_name AS parent_name,
            h.overlap_percent,
            h.relationship_status,

            COALESCE(
                cc.child_count, 0
            ) AS child_count,

            ST_AsGeoJSON(
                w.geometry_web, 9, 0
            )::json AS geometry

        FROM boundaries.watersheds w

        LEFT JOIN analytics.watershed_area a
            ON w.watershed_id = a.watershed_id

        LEFT JOIN boundaries.watershed_hierarchy h
            ON w.watershed_id = h.quaternary_id

        LEFT JOIN boundaries.watersheds p
            ON h.tertiary_id = p.watershed_id

        LEFT JOIN child_counts cc
            ON w.watershed_id = cc.tertiary_id

        ORDER BY w.watershed_id

    ) AS records
""")


with engine.connect() as connection:

    records = [
        json.loads(row)
        for row in connection.execute(query).scalars()
    ]

engine.dispose()

print(
    f"Retrieved {len(records):,} "
    "detailed watershed records"
)


# --------------------------------------------------
# 5. Validate identifiers and geometries
# --------------------------------------------------

actual_ids = {
    row["watershed_id"]
    for row in records
}

if len(actual_ids) != len(records):
    raise ValueError(
        "Duplicate watershed identifiers"
    )

if actual_ids != expected_ids:
    raise ValueError(
        "Detailed records do not match search index"
    )

for row in records:

    watershed_id = row["watershed_id"]
    geometry = row["geometry"]

    if not geometry:

        raise ValueError(
            f"Missing geometry: {watershed_id}"
        )

    if geometry["type"] not in (
        "Polygon",
        "MultiPolygon"
    ):

        raise ValueError(
            f"Invalid geometry type: {watershed_id}"
        )

    if not geometry["coordinates"]:

        raise ValueError(
            f"Empty geometry: {watershed_id}"
        )

    if row["calculated_area_km2"] is None:

        raise ValueError(
            f"Missing calculated area: {watershed_id}"
        )

    if row["calculated_area_km2"] <= 0:

        raise ValueError(
            f"Invalid area: {watershed_id}"
        )


print("Watershed identifier validation: PASSED")
print("Geometry structure validation: PASSED")
print("Area validation: PASSED")


# --------------------------------------------------
# 6. Publish individual GeoJSON features
# --------------------------------------------------

total_bytes = 0

largest_size = 0
largest_file = None

for index, row in enumerate(
    records,
    start=1
):

    watershed_id = row["watershed_id"]

    properties = {
        key: value
        for key, value in row.items()
        if key != "geometry"
    }

    feature = {
        "type": "Feature",
        "properties": properties,
        "geometry": row["geometry"]
    }

    output_path = (
        OUTPUT_DIR
        / f"{watershed_id}.geojson"
    )

    with output_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            feature,
            file,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":")
        )

    size = output_path.stat().st_size

    total_bytes += size

    if size > largest_size:

        largest_size = size
        largest_file = output_path.name

    if index % 250 == 0:

        print(
            f"Published {index:,} / "
            f"{len(records):,} watersheds"
        )


# --------------------------------------------------
# 7. Publication report
# --------------------------------------------------

print("\nPublication completed successfully")

print(f"Detailed watershed files: {len(records):,}")

print(
    f"Total size: "
    f"{total_bytes / 1048576:.3f} MiB"
)

print(
    f"Average file size: "
    f"{total_bytes / len(records) / 1024:.2f} KiB"
)

print(
    f"Largest file: {largest_file} "
    f"({largest_size / 1024:.2f} KiB)"
)

print(f"Output directory: {OUTPUT_DIR}")
