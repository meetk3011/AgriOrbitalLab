
from pathlib import Path
from getpass import getpass
import argparse

import pandas as pd
import numpy as np

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


# --------------------------------------------------
# 1. Configuration
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "outputs"
    / "agriculture"
)

parser = argparse.ArgumentParser()

parser.add_argument(
    "--year",
    type=int,
    required=True
)

args = parser.parse_args()

year = args.year


# --------------------------------------------------
# 2. Read annual processing outputs
# --------------------------------------------------

summary = pd.read_csv(
    OUTPUT_DIR / f"aci_{year}_full_summary.csv"
)

classes = pd.read_csv(
    OUTPUT_DIR / f"aci_{year}_full_classes.csv"
)

print(f"\nImporting ACI year: {year}")

print("Summary records:", len(summary))
print("Class records:", len(classes))


# --------------------------------------------------
# 3. Validate input records
# --------------------------------------------------

if len(summary) != 2226:
    raise ValueError("Unexpected watershed count")

if not summary["year"].eq(year).all():
    raise ValueError("Incorrect year in summary")

if not classes["year"].eq(year).all():
    raise ValueError("Incorrect year in classes")

if summary.duplicated(
    ["watershed_id", "year"]
).any():
    raise ValueError("Duplicate summary records")

if classes.duplicated(
    ["watershed_id", "year", "class_code"]
).any():
    raise ValueError("Duplicate class records")

if summary["unknown_pixels"].sum() != 0:
    raise ValueError("Unknown classification pixels")

if not classes["watershed_id"].isin(
    summary["watershed_id"]
).all():
    raise ValueError("Orphan class records")

print("Input validation passed")


# --------------------------------------------------
# 4. Connect to PostgreSQL
# --------------------------------------------------

password = getpass(
    "Enter PostgreSQL postgres password: "
)

url = URL.create(
    drivername="postgresql+psycopg2",
    username="postgres",
    password=password,
    host="localhost",
    port=5432,
    database="watershed_intelligence"
)

engine = create_engine(url)


# --------------------------------------------------
# 5. Validate existing database records
# --------------------------------------------------

with engine.begin() as connection:

    existing_summary = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM agriculture.annual_summary
            WHERE year = :year
        """),
        {"year": year}
    ).scalar_one()

    existing_classes = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM agriculture.annual_class_statistics
            WHERE year = :year
        """),
        {"year": year}
    ).scalar_one()

    if existing_summary or existing_classes:

        raise ValueError(
            f"Records for {year} already exist. "
            "Import cancelled."
        )

    lookup = pd.read_sql(
        """
        SELECT
            class_code,
            class_name,
            landcover_group
        FROM agriculture.crop_classes
        """,
        connection
    )

    watersheds = pd.read_sql(
        """
        SELECT watershed_id
        FROM boundaries.watersheds
        """,
        connection
    )

    if set(summary["watershed_id"]) != set(
        watersheds["watershed_id"]
    ):
        raise ValueError(
            "Watershed identifiers do not match database"
        )

    if not classes["class_code"].isin(
        lookup["class_code"]
    ).all():
        raise ValueError(
            "Classification codes missing from database"
        )

    # Compare class definitions with stored lookup

    checked = classes.merge(
        lookup,
        on="class_code",
        suffixes=("_csv", "_db"),
        validate="many_to_one"
    )

    if not checked["class_name_csv"].eq(
        checked["class_name_db"]
    ).all():
        raise ValueError("Class names do not match")

    if not checked["landcover_group_csv"].eq(
        checked["landcover_group_db"]
    ).all():
        raise ValueError("Landcover groups do not match")

    print("Database compatibility checks passed")


    # ----------------------------------------------
    # 6. Identify dominant agricultural class
    # ----------------------------------------------

    agricultural = classes[
        classes["landcover_group"] == "Agriculture"
    ].copy()

    agricultural = agricultural.sort_values(
        ["watershed_id", "pixel_count", "class_code"],
        ascending=[True, False, True]
    )

    dominant = agricultural.drop_duplicates(
        "watershed_id"
    )

    dominant_codes = dominant.set_index(
        "watershed_id"
    )["class_code"]

    summary["dominant_class_code"] = (
        summary["watershed_id"]
        .map(dominant_codes)
        .astype("Int64")
    )


    # ----------------------------------------------
    # 7. Match database table structures
    # ----------------------------------------------

    summary_columns = [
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
    ]

    class_columns = [
        "watershed_id",
        "year",
        "class_code",
        "pixel_count",
        "area_ha",
        "composition_percent"
    ]

    summary_db = summary[summary_columns].copy()

    classes_db = classes[class_columns].copy()

    # Allow only tiny floating-point overshoots

    for frame, column in [
        (summary_db, "agricultural_percent"),
        (classes_db, "composition_percent")
    ]:

        values = frame[column].dropna()

        if (
            (values < 0).any()
            or (values > 100.000001).any()
        ):
            raise ValueError(
                f"Invalid percentage in {column}"
            )

        frame[column] = frame[column].clip(
            upper=100
        )


    # ----------------------------------------------
    # 8. Append annual watershed summaries
    # ----------------------------------------------

    print("Appending annual summaries...")

    summary_db.to_sql(
        name="annual_summary",
        schema="agriculture",
        con=connection,
        if_exists="append",
        index=False,
        chunksize=500,
        method="multi"
    )


    # ----------------------------------------------
    # 9. Append annual classification statistics
    # ----------------------------------------------

    print("Appending annual class statistics...")

    classes_db.to_sql(
        name="annual_class_statistics",
        schema="agriculture",
        con=connection,
        if_exists="append",
        index=False,
        chunksize=500,
        method="multi"
    )


    # ----------------------------------------------
    # 10. Validate inserted records
    # ----------------------------------------------

    summary_count = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM agriculture.annual_summary
            WHERE year = :year
        """),
        {"year": year}
    ).scalar_one()

    class_count = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM agriculture.annual_class_statistics
            WHERE year = :year
        """),
        {"year": year}
    ).scalar_one()

    if summary_count != len(summary_db):
        raise ValueError("Summary import count mismatch")

    if class_count != len(classes_db):
        raise ValueError("Class import count mismatch")

    print("Inserted summary records:", summary_count)
    print("Inserted class records:", class_count)

# Commit occurs only after successful validation

engine.dispose()

print(f"\nACI {year} import completed successfully.")
