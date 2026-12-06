
import geopandas as gpd
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]

raw_dir = project_root / "data" / "raw" / "watersheds"

output_dir = project_root / "data" / "processed" / "watersheds"

output_dir.mkdir(parents=True, exist_ok=True)

# Simplification tolerance in metres
datasets = {
    "tertiary": 250,
    "quaternary": 100
}

for name, tolerance in datasets.items():

    print(f"\nProcessing {name} watersheds")

    input_file = raw_dir / f"{name}.geojson"

    gdf = gpd.read_file(input_file)

    # Inspect duplicate watershed codes
    duplicates = gdf[
        gdf["WATERSHED_CODE"].duplicated(keep=False)
    ]

    print("\nFeatures sharing watershed codes:")

    print(
        duplicates[
            ["OGF_ID", "WATERSHED_NAME", "WATERSHED_CODE"]
        ].sort_values("WATERSHED_CODE").to_string(index=False)
    )

    # Project geometries into a metric CRS
    web_gdf = gdf.to_crs("EPSG:3347")

    # Simplify boundaries
    web_gdf["geometry"] = web_gdf.geometry.simplify(
        tolerance=tolerance,
        preserve_topology=True
    )

    # Convert back to WGS 84 for web mapping
    web_gdf = web_gdf.to_crs("EPSG:4326")

    # Validate simplified geometries
    if (
        len(web_gdf) != len(gdf)
        or not web_gdf.is_valid.all()
        or web_gdf.is_empty.any()
        or web_gdf.geometry.isna().any()
    ):
        raise ValueError("Geometry quality check failed")

    # Export web mapping dataset
    output_file = output_dir / f"{name}_web.geojson"

    web_gdf.to_file(
        output_file,
        driver="GeoJSON",
        index=False
    )

    # Compare file sizes
    original_size = input_file.stat().st_size / 1024**2
    web_size = output_file.stat().st_size / 1024**2

    reduction = (1 - web_size / original_size) * 100

    print("\n--- Processing results ---")
    print("Features:", len(web_gdf))
    print("CRS:", web_gdf.crs)
    print("Invalid geometries:", (~web_gdf.is_valid).sum())
    print(f"Original size: {original_size:.2f} MiB")
    print(f"Optimized size: {web_size:.2f} MiB")
    print(f"File size reduction: {reduction:.2f}%")
    print(f"Saved: {output_file.name}")

print("\nProcessing complete.")
