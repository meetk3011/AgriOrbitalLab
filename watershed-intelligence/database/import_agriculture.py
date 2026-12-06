
import sys
import pandas as pd
import numpy as np

from pathlib import Path
from getpass import getpass
from sqlalchemy import create_engine, text, URL


# --------------------------------------------------
# 1. Project configuration
# --------------------------------------------------

project_root = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(project_root / "scripts"))

from aci_classes import classify_landcover

year = 2025

raw_dir = (
    project_root / "data" / "raw" / "agriculture"
)

output_dir = (
    project_root / "data" / "outputs" / "agriculture"
)

classes_path = (
    raw_dir /
    "aci_crop_classifications_iac_classifications_des_cultures.csv"
)

summary_path = (
    output_dir / f"aci_{year}_full_summary.csv"
)

details_path = (
    output_dir / f"aci_{year}_full_classes.csv"
)


# --------------------------------------------------
# 2. Load source datasets
# --------------------------------------------------

classes = pd.read_csv(
    classes_path,
    encoding="cp1252",
    dtype={"RGB HEX": str}
)

summary = pd.read_csv(summary_path)

details = pd.read_csv(details_path)

print("\n--- Source dataset inventory ---")

print("Classification records:", len(classes))
print("Watershed summaries:", len(summary))
print("Class statistics:", len(details))

if (len(classes), len(summary), len(details)) != (
    75, 2226, 16705
):
    raise ValueError("Unexpected source record counts")


# --------------------------------------------------
# 3. Prepare classification reference table
# --------------------------------------------------

classes = classes.rename(columns={

    "Code": "class_code",
    "Label": "class_name",
    "Étiquette": "class_name_fr",

    "Red": "red",
    "Green": "green",
    "Blue": "blue",
    "RGB HEX": "rgb_hex"

})

classes["landcover_group"] = (
    classes["class_code"].apply(classify_landcover)
)

classes["rgb_hex"] = (
    classes["rgb_hex"]
    .str.strip()
    .str.upper()
    .str.zfill(6)
)

if classes["class_code"].duplicated().any():
    raise ValueError("Duplicate classification codes")

if (classes["landcover_group"] == "Unassigned").any():
    raise ValueError("Unassigned classification codes")

classes = classes[[
    "class_code",
    "class_name",
    "class_name_fr",
    "landcover_group",
    "red",
    "green",
    "blue",
    "rgb_hex"
]]


# --------------------------------------------------
# 4. Identify dominant agricultural class codes
# --------------------------------------------------

agriculture = details[
    details["landcover_group"] == "Agriculture"
].copy()

dominant = (
    agriculture.sort_values(
        ["pixel_count", "class_code"],
        ascending=[False, True]
    )
    .drop_duplicates(
        subset=["watershed_id", "year"]
    )
)

dominant = dominant[[
    "watershed_id",
    "year",
    "class_code",
    "class_name"
]].rename(columns={

    "class_code": "dominant_class_code",
    "class_name": "calculated_dominant_name"

})

summary = summary.merge(

    dominant,

    on=["watershed_id", "year"],

    how="left",

    validate="one_to_one"

)

dominant_matches = (
    summary["dominant_agricultural_class"].fillna("")
    == summary["calculated_dominant_name"].fillna("")
)

if not dominant_matches.all():
    raise ValueError("Dominant class validation failed")

summary["dominant_class_code"] = (
    summary["dominant_class_code"].astype("Int64")
)


# --------------------------------------------------
# 5. Prepare annual summary table
# --------------------------------------------------

summary = summary[[

    "watershed_id",
    "year",
    "watershed_area_ha",
    "valid_area_ha",
    "valid_pixels",
    "coverage_percent",
    "coverage_quality",
    "agricultural_area_ha",
    "agricultural_percent",
    "forest_area_ha",
    "dominant_class_code",
    "excluded_pixels",
    "unknown_pixels",
    "masked_pixels",
    "processing_status"

]]


# --------------------------------------------------
# 6. Prepare class statistics table
# --------------------------------------------------

details = details[[

    "watershed_id",
    "year",
    "class_code",
    "pixel_count",
    "area_ha",
    "composition_percent"

]]


# --------------------------------------------------
# 7. Validate prepared datasets
# --------------------------------------------------

if summary.duplicated(
    ["watershed_id", "year"]
).any():

    raise ValueError("Duplicate annual summaries")


if details.duplicated(
    ["watershed_id", "year", "class_code"]
).any():

    raise ValueError("Duplicate class statistics")


if not summary["year"].eq(year).all():
    raise ValueError("Incorrect summary year")

if not details["year"].eq(year).all():
    raise ValueError("Incorrect class statistics year")


if not details["class_code"].isin(
    classes["class_code"]
).all():

    raise ValueError("Unknown classification references")


# Handle negligible floating-point overshoot

for frame, column in [

    (summary, "agricultural_percent"),

    (details, "composition_percent")

]:

    values = frame[column].dropna()

    if (
        (values < 0)
        | (values > 100.00000001)
    ).any():

        raise ValueError(
            f"Invalid percentage: {column}"
        )

    frame[column] = frame[column].clip(upper=100)


print("\n--- Pre-import validation ---")

print("Classification validation: Passed")
print("Dominant class validation: Passed")
print("Duplicate record validation: Passed")
print("Percentage validation: Passed")


# --------------------------------------------------
# 8. Database connection
# --------------------------------------------------

connection_url = URL.create(

    drivername="postgresql+psycopg2",

    username="postgres",

    password=getpass(
        "\nEnter administrator database password: "
    ),

    host="localhost",

    port=5432,

    database="watershed_intelligence"

)

engine = create_engine(connection_url)


# --------------------------------------------------
# 9. Import all three tables in one transaction
# --------------------------------------------------

datasets = [

    ("crop_classes", classes),

    ("annual_summary", summary),

    ("annual_class_statistics", details)

]

try:

    with engine.begin() as connection:

        # Prevent accidental duplicate ingestion

        for table_name, frame in datasets:

            existing_count = connection.execute(
                text(
                    f"SELECT COUNT(*) "
                    f"FROM agriculture.{table_name}"
                )
            ).scalar_one()

            if existing_count != 0:

                raise ValueError(
                    f"Table {table_name} is not empty. "
                    "Import cancelled."
                )

        # Import in foreign key dependency order

        for table_name, frame in datasets:

            print(f"\nImporting {table_name}...")

            frame.to_sql(

                name=table_name,

                con=connection,

                schema="agriculture",

                if_exists="append",

                index=False,

                chunksize=500,

                method="multi"

            )

            imported_count = connection.execute(
                text(
                    f"SELECT COUNT(*) "
                    f"FROM agriculture.{table_name}"
                )
            ).scalar_one()

            if imported_count != len(frame):

                raise ValueError(
                    f"Record count mismatch: {table_name}"
                )

            print(
                f"Validated records: {imported_count:,}"
            )

        print("\nAll database record counts validated.")

    print("\nTransaction committed successfully.")
    print("Agricultural database ingestion complete.")

finally:

    engine.dispose()
