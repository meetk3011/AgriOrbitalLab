
import geopandas as gpd
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]

raw_dir = project_root / "data" / "raw" / "watersheds"

output_dir = (
    project_root / "data" / "processed" / "watersheds"
)

# Simplification tolerance in metres
datasets = {
    "tertiary": 1500,
    "quaternary": 750
}

for level, tolerance in datasets.items():

    print(f"\nProcessing {level} overview layer")

    input_file = raw_dir / f"{level}.geojson"

    gdf = gpd.read_file(input_file)

    # Retain essential attributes
    gdf = gdf[
        [
            "OGF_ID",
            "WATERSHED_NAME",
            "WATERSHED_CODE",
            "geometry"
        ]
    ].copy()

    # Create the same identifier used by our application
    gdf["watershed_id"] = (
        level + "_" + gdf["OGF_ID"].astype(str)
    )

    # Reproject to a metric coordinate system
    overview = gdf.to_crs("EPSG:3347")

    # Simplify for provincial-scale visualization
    overview["geometry"] = overview.geometry.simplify(
        tolerance=tolerance,
        preserve_topology=True
    )

    # Return to web-compatible coordinates
    overview = overview.to_crs("EPSG:4326")

    # Quality checks
    if (
        len(overview) != len(gdf)
        or not overview.is_valid.all()
        or overview.is_empty.any()
        or overview.geometry.isna().any()
    ):
        raise ValueError("Overview geometry validation failed")

    output_file = output_dir / f"{level}_overview.geojson"

    overview.to_file(
        output_file,
        driver="GeoJSON",
        index=False
    )

    size_mb = output_file.stat().st_size / 1024**2

    print("Features:", len(overview))
    print("Simplification tolerance:", tolerance, "metres")
    print("Invalid geometries:", (~overview.is_valid).sum())
    print("File size:", round(size_mb, 2), "MiB")
    print("Saved:", output_file.name)

print("\nOverview layers prepared successfully.")
