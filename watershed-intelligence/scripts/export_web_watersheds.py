
import json

from pathlib import Path
from getpass import getpass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


# --------------------------------------------------
# 1. Publication directory
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[1]

OUTPUT_DIR = (
    PROJECT_DIR
    / "web"
    / "public"
    / "data"
    / "watersheds"
)

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------
# 2. Database connection
# --------------------------------------------------

engine = create_engine(
    URL.create(
        drivername="postgresql+psycopg2",
        username="watershed_app",
        password=getpass("Enter application database password: "),
        host="localhost",
        port=5432,
        database="watershed_intelligence"
    )
)


# --------------------------------------------------
# 3. Retrieve watershed records
# --------------------------------------------------

query = text("""
    SELECT
        watershed_id,
        ogf_id,
        watershed_name,
        watershed_code,
        watershed_level,
        ST_AsGeoJSON(geometry_overview) AS geometry
    FROM boundaries.watersheds
    ORDER BY watershed_level, watershed_id
""")


with engine.connect() as connection:
    records = connection.execute(query).mappings().all()

engine.dispose()

print(f"Retrieved {len(records):,} watershed records")


# --------------------------------------------------
# 4. Prepare public datasets
# --------------------------------------------------

search_index = []

features = {
    "tertiary": [],
    "quaternary": []
}

seen_ids = set()

for row in records:

    watershed_id = row["watershed_id"]
    level = row["watershed_level"]

    if watershed_id in seen_ids:
        raise ValueError(
            f"Duplicate watershed ID: {watershed_id}"
        )

    seen_ids.add(watershed_id)

    if level not in features:
        raise ValueError(f"Unexpected watershed level: {level}")

    geometry = json.loads(row["geometry"])

    if geometry["type"] not in ("Polygon", "MultiPolygon"):
        raise ValueError(
            f"Unexpected geometry: {watershed_id}"
        )

    if not geometry["coordinates"]:
        raise ValueError(
            f"Empty geometry: {watershed_id}"
        )

    properties = {
        "watershed_id": watershed_id,
        "ogf_id": row["ogf_id"],
        "watershed_name": row["watershed_name"],
        "watershed_code": row["watershed_code"],
        "watershed_level": level
    }

    search_index.append(properties)

    features[level].append({
        "type": "Feature",
        "properties": properties,
        "geometry": geometry
    })


# --------------------------------------------------
# 5. Validate expected dataset counts
# --------------------------------------------------

expected_counts = {
    "tertiary": 219,
    "quaternary": 2007
}

for level, expected in expected_counts.items():

    actual = len(features[level])

    if actual != expected:
        raise ValueError(
            f"{level}: expected {expected}, found {actual}"
        )

    print(f"{level.title()} validation: PASSED ({actual:,})")


# --------------------------------------------------
# 6. Export JSON datasets
# --------------------------------------------------

def write_json(filename, data):

    output_path = OUTPUT_DIR / filename

    with output_path.open("w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":")
        )

    size_mib = output_path.stat().st_size / 1048576

    print(f"{filename}: {size_mib:.3f} MiB")


search_index.sort(
    key=lambda item: (
        item["watershed_name"] or ""
    ).lower()
)

write_json("search_index.json", search_index)

for level, level_features in features.items():

    collection = {
        "type": "FeatureCollection",
        "features": level_features
    }

    write_json(
        f"{level}_overview.geojson",
        collection
    )


print("\nPublication completed successfully.")
print(f"Output directory: {OUTPUT_DIR}")
