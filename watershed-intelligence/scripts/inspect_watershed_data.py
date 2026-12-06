
import geopandas as gpd
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]

data_dir = project_root / "data" / "raw" / "watersheds"

datasets = {
    "tertiary": 219,
    "quaternary": 2007
}

for name, expected_count in datasets.items():

    file_path = data_dir / f"{name}.geojson"

    gdf = gpd.read_file(file_path)

    print(f"\n{'=' * 50}")
    print(f"{name.upper()} WATERSHEDS")
    print("=" * 50)

    print("\n--- Dataset information ---")

    print("Feature count:", len(gdf))
    print("Expected count:", expected_count)
    print("Complete:", len(gdf) == expected_count)
    print("CRS:", gdf.crs)

    print(
        "File size (MB):",
        round(file_path.stat().st_size / 1024**2, 2)
    )

    print("\n--- Geometry types ---")
    print(gdf.geom_type.value_counts())

    print("\n--- Geometry quality ---")

    print("Invalid geometries:", (~gdf.is_valid).sum())
    print("Missing geometries:", gdf.geometry.isna().sum())
    print("Empty geometries:", gdf.is_empty.sum())

    print("\n--- Attribute quality ---")

    print(gdf.drop(columns="geometry").isna().sum())

    print(
        "Duplicate OGF IDs:",
        gdf["OGF_ID"].duplicated().sum()
    )

    print(
        "Duplicate watershed codes:",
        gdf["WATERSHED_CODE"].duplicated().sum()
    )

    print("\n--- Geographic extent ---")

    print(gdf.total_bounds)

    print("\n--- Watershed attributes ---")

    print(
        gdf[
            ["WATERSHED_NAME",
             "WATERSHED_CODE",
             "AREA_HECTARE"]
        ].head(10).to_string(index=False)
    )
