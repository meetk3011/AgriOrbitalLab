
import pandas as pd
import numpy as np
from pathlib import Path


# --------------------------------------------------
# 1. Load generated datasets
# --------------------------------------------------

project_root = Path(__file__).resolve().parents[1]

output_dir = (
    project_root / "data" / "outputs" / "agriculture"
)

summary = pd.read_csv(
    output_dir / "aci_2025_full_summary.csv"
)

details = pd.read_csv(
    output_dir / "aci_2025_full_classes.csv"
)

print("\n--- Dataset inventory ---")
print("Watershed summaries:", len(summary))
print("Class statistics:", len(details))


# --------------------------------------------------
# 2. Validate record counts and uniqueness
# --------------------------------------------------

print("\n--- Watershed counts ---")

print(
    summary["watershed_level"]
    .value_counts()
    .to_string()
)

print(
    "\nExpected watershed count:",
    len(summary) == 2226
)

summary_duplicates = summary.duplicated(
    subset=["watershed_id", "year"]
).sum()

class_duplicates = details.duplicated(
    subset=["watershed_id", "year", "class_code"]
).sum()

print("Duplicate summary records:", summary_duplicates)
print("Duplicate class records:", class_duplicates)


# --------------------------------------------------
# 3. Evaluate processing status
# --------------------------------------------------

print("\n--- Processing status ---")

print(
    summary["processing_status"]
    .value_counts()
    .to_string()
)


# --------------------------------------------------
# 4. Evaluate spatial coverage
# --------------------------------------------------

print("\n--- Coverage quality by watershed level ---")

coverage_table = pd.crosstab(
    summary["coverage_quality"],
    summary["watershed_level"],
    margins=True
)

print(coverage_table.to_string())

print("\n--- Coverage statistics (%) ---")

print(
    summary.groupby("watershed_level")
    ["coverage_percent"]
    .describe()
    .round(3)
    .to_string()
)

print(
    "\nWatersheds with coverage above 101%:",
    (summary["coverage_percent"] > 101).sum()
)


# --------------------------------------------------
# 5. Evaluate unknown classification codes
# --------------------------------------------------

print("\n--- Unknown classification assessment ---")

print(
    "Watersheds containing unknown pixels:",
    (summary["unknown_pixels"] > 0).sum()
)

print(
    "Total unknown pixel occurrences:",
    summary["unknown_pixels"].sum()
)


# --------------------------------------------------
# 6. Validate class statistics against summaries
# --------------------------------------------------

aggregated = (
    details.groupby(
        ["watershed_id", "year"],
        as_index=False
    )
    .agg(
        class_area_ha=("area_ha", "sum"),
        class_pixels=("pixel_count", "sum"),
        composition_total=("composition_percent", "sum")
    )
)

validation = summary.merge(
    aggregated,
    on=["watershed_id", "year"],
    how="left",
    validate="one_to_one"
)

valid = validation[
    validation["valid_pixels"] > 0
].copy()

area_matches = np.isclose(
    valid["valid_area_ha"],
    valid["class_area_ha"],
    rtol=0,
    atol=0.001
)

pixel_matches = (
    valid["valid_pixels"] == valid["class_pixels"]
)

composition_matches = np.isclose(
    valid["composition_total"],
    100,
    rtol=0,
    atol=0.0001
)

print("\n--- Statistical consistency ---")

print("Area mismatches:", (~area_matches).sum())
print("Pixel count mismatches:", (~pixel_matches).sum())
print("Composition mismatches:", (~composition_matches).sum())

missing_keys = details.merge(
    summary[["watershed_id", "year"]],
    on=["watershed_id", "year"],
    how="left",
    indicator=True
)

print(
    "Class records without a watershed summary:",
    (missing_keys["_merge"] == "left_only").sum()
)


# --------------------------------------------------
# 7. Agricultural data availability
# --------------------------------------------------

summary["agriculture_availability"] = np.select(
    [
        summary["valid_pixels"] == 0,
        summary["agricultural_area_ha"] > 0,
        summary["agricultural_area_ha"] == 0
    ],
    [
        "Unavailable",
        "Agriculture detected",
        "No agriculture detected"
    ],
    default="Review required"
)

print("\n--- Agricultural availability ---")

print(
    pd.crosstab(
        summary["agriculture_availability"],
        summary["watershed_level"],
        margins=True
    ).to_string()
)


# --------------------------------------------------
# 8. Identify highly agricultural watersheds
# --------------------------------------------------

# Only use near-complete coverage for ranking

eligible = summary[
    (summary["coverage_quality"] == "near_complete")
    & (summary["processing_status"] == "processed")
    & (summary["agricultural_area_ha"] > 0)
]

columns = [
    "watershed_name",
    "agricultural_area_ha",
    "agricultural_percent",
    "coverage_percent",
    "dominant_agricultural_class"
]

for level in ["tertiary", "quaternary"]:

    subset = eligible[
        eligible["watershed_level"] == level
    ]

    ranked = subset.sort_values(
        "agricultural_percent",
        ascending=False
    )

    print(
        f"\n--- Top 10 agricultural "
        f"{level} watersheds ---"
    )

    print(
        ranked[columns]
        .head(10)
        .round(2)
        .to_string(index=False)
    )


# --------------------------------------------------
# 9. Reference watershed validation
# --------------------------------------------------

print("\n--- Raisin River reference ---")

reference = summary[
    summary["watershed_id"] == "quaternary_595"
]

print(
    reference[
        [
            "watershed_name",
            "valid_pixels",
            "valid_area_ha",
            "agricultural_area_ha",
            "forest_area_ha",
            "coverage_percent",
            "coverage_quality"
        ]
    ].to_string(index=False)
)
