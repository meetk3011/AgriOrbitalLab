
import rasterio
import pandas as pd
from pathlib import Path

# Project directories
project_root = Path(__file__).resolve().parents[1]

agriculture_dir = (
    project_root / "data" / "raw" / "agriculture"
)

aci_dir = agriculture_dir / "aci" / "2025"

datasets = {
    "Crop Classification": aci_dir / "aci_2025_on_v1.tif",

    "Classification Confidence":
        aci_dir / "aci_2025_on_confidence_v1.tif"
}

raster_grids = {}

# Inspect raster datasets
for name, file_path in datasets.items():

    print("\n" + "=" * 60)
    print(name.upper())
    print("=" * 60)

    with rasterio.open(file_path) as src:

        print("Filename:", file_path.name)
        print("Driver:", src.driver)
        print("CRS:", src.crs)
        print("Width:", src.width)
        print("Height:", src.height)
        print("Number of bands:", src.count)
        print("Resolution:", src.res)
        print("Data types:", src.dtypes)
        print("NoData values:", src.nodatavals)
        print("Bounds:", src.bounds)
        print("Transform:", src.transform)
        print("Block shapes:", src.block_shapes)
        print("Compression:", src.compression)
        print("Tiled:", src.is_tiled)
        print("Overview levels:", src.overviews(1))

        print(
            "File size (MiB):",
            round(file_path.stat().st_size / 1024**2, 2)
        )

        print(
            "Total pixels:",
            f"{src.width * src.height:,}"
        )

        print("\nRaster metadata:")
        print(src.tags())

        print("\nBand metadata:")
        print(src.tags(1))

        raster_grids[name] = (
            src.crs,
            src.transform,
            src.width,
            src.height
        )

# Check whether the two rasters share the same grid
print("\n--- Raster alignment ---")

aligned = (
    raster_grids["Crop Classification"]
    == raster_grids["Classification Confidence"]
)

print("Identical raster grids:", aligned)

# Inspect classification lookup table
csv_path = (
    agriculture_dir /
    "aci_crop_classifications_iac_classifications_des_cultures.csv"
)

classes = pd.read_csv(csv_path, encoding="cp1252")

print("\n" + "=" * 60)
print("CROP CLASSIFICATION LOOKUP TABLE")
print("=" * 60)

print("Number of records:", len(classes))

print("\nColumn names:")
print(classes.columns.tolist())

print("\nFirst 15 records:")
print(classes.head(15).to_string(index=False))
