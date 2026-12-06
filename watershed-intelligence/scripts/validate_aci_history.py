
from pathlib import Path

import pandas as pd
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "outputs"
    / "agriculture"
)

YEARS = [2024, 2025]

annual_summaries = []
validation_results = []

for year in YEARS:

    summary = pd.read_csv(
        OUTPUT_DIR / f"aci_{year}_full_summary.csv"
    )

    classes = pd.read_csv(
        OUTPUT_DIR / f"aci_{year}_full_classes.csv"
    )

    valid = summary[summary["valid_pixels"] > 0]

    print("\n" + "=" * 60)
    print(f"VALIDATION: {year}")
    print("=" * 60)

    # Validate record identifiers

    duplicate_summary = summary.duplicated(
        ["watershed_id", "year"]
    ).sum()

    duplicate_classes = classes.duplicated(
        ["watershed_id", "year", "class_code"]
    ).sum()

    orphan_classes = (
        ~classes["watershed_id"].isin(
            summary["watershed_id"]
        )
    ).sum()

    # Validate pixel counts

    class_pixels = classes.groupby(
        "watershed_id"
    )["pixel_count"].sum()

    reported_pixels = summary.set_index(
        "watershed_id"
    )["valid_pixels"]

    calculated_pixels = class_pixels.reindex(
        reported_pixels.index,
        fill_value=0
    )

    pixel_mismatches = (
        calculated_pixels != reported_pixels
    ).sum()

    # Validate composition percentages

    composition = classes.groupby(
        "watershed_id"
    )["composition_percent"].sum()

    composition = composition.reindex(
        valid["watershed_id"]
    )

    composition_errors = (
        ~np.isclose(
            composition,
            100,
            rtol=0,
            atol=0.01
        )
    ).sum()

    # Validate annual identifiers

    wrong_summary_year = (
        summary["year"] != year
    ).sum()

    wrong_class_year = (
        classes["year"] != year
    ).sum()

    # Summarize validation results

    result = {
        "year": year,
        "watersheds": len(summary),
        "class_records": len(classes),
        "valid_coverage": len(valid),
        "no_valid_coverage": (
            len(summary) - len(valid)
        ),
        "duplicate_summary": duplicate_summary,
        "duplicate_classes": duplicate_classes,
        "orphan_classes": orphan_classes,
        "pixel_mismatches": pixel_mismatches,
        "composition_errors": composition_errors,
        "unknown_pixels": summary[
            "unknown_pixels"
        ].sum(),
        "wrong_year_records": (
            wrong_summary_year + wrong_class_year
        )
    }

    validation_results.append(result)

    for key, value in result.items():
        print(f"{key}: {value}")

    print("\nProcessing status:")

    print(
        summary["processing_status"].value_counts()
    )

    print("\nCoverage quality:")

    print(
        summary["coverage_quality"].value_counts()
    )

    annual_summaries.append(summary)


# Compare annual watershed coverage

a = annual_summaries[0]
b = annual_summaries[1]

comparison = a.merge(
    b,
    on="watershed_id",
    suffixes=("_2024", "_2025"),
    validate="one_to_one",
    how="outer",
    indicator=True
)

both_valid = (
    (comparison["valid_pixels_2024"] > 0)
    & (comparison["valid_pixels_2025"] > 0)
)

both_near_complete = (
    (comparison["coverage_percent_2024"] >= 99)
    & (comparison["coverage_percent_2025"] >= 99)
)

gained_coverage = (
    (comparison["valid_pixels_2024"] == 0)
    & (comparison["valid_pixels_2025"] > 0)
)

lost_coverage = (
    (comparison["valid_pixels_2024"] > 0)
    & (comparison["valid_pixels_2025"] == 0)
)

print("\n" + "=" * 60)
print("INTERANNUAL COVERAGE COMPARISON")
print("=" * 60)

print(
    "Matching watershed identifiers:",
    (comparison["_merge"] == "both").sum()
)

print(
    "Unmatched watershed identifiers:",
    (comparison["_merge"] != "both").sum()
)

print(
    "Valid coverage in both years:",
    both_valid.sum()
)

print(
    "Near-complete coverage in both years:",
    both_near_complete.sum()
)

print(
    "Watersheds gaining valid coverage:",
    gained_coverage.sum()
)

print(
    "Watersheds losing valid coverage:",
    lost_coverage.sum()
)


# Export validation report

report = pd.DataFrame(validation_results)

report.to_csv(
    OUTPUT_DIR / "aci_history_validation.csv",
    index=False
)

print("\nVALIDATION SUMMARY")

print(report.T)

print("\nValidation report saved.")
