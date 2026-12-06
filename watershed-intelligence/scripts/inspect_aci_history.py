
from pathlib import Path

import rasterio
import numpy as np


# --------------------------------------------------
# 1. Configure data directory
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]

ACI_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "agriculture"
    / "aci"
)

YEARS = [2024, 2025]


# --------------------------------------------------
# 2. Locate annual classification rasters
# --------------------------------------------------

def find_classification_raster(year):
    """
    Description:

    Parameters
    ----------
    :param year: INSERT DESCRIPTION
    :type year: type

    .
    """

    files = [
        path
        for path in (ACI_DIR / str(year)).rglob("*.tif")
        if "confidence" not in path.name.lower()
        and path.name.lower().startswith(
            f"aci_{year}_on_"
        )
    ]

    if len(files) != 1:

        raise ValueError(
            f"Expected one classification raster "
            f"for {year}, found: {files}"
        )

    return files[0]


# --------------------------------------------------
# 3. Inspect raster metadata
# --------------------------------------------------

metadata = {}

for year in YEARS:

    path = find_classification_raster(year)

    with rasterio.open(path) as src:

        metadata[year] = {
            "path": path,
            "crs": src.crs,
            "resolution": src.res,
            "transform": src.transform,
            "bounds": src.bounds,
            "width": src.width,
            "height": src.height,
            "dtype": src.dtypes[0],
            "nodata": src.nodata,
            "bands": src.count
        }

        print("\n" + "=" * 60)
        print(f"ANNUAL CROP INVENTORY: {year}")
        print("=" * 60)

        print("Filename:", path.name)
        print("CRS:", src.crs)
        print("Resolution:", src.res)
        print("Width:", src.width)
        print("Height:", src.height)
        print("Total pixels:", f"{src.width * src.height:,}")
        print("Data type:", src.dtypes[0])
        print("NoData:", src.nodata)
        print("Number of bands:", src.count)
        print("Bounds:", src.bounds)
        print("Transform:", src.transform)
        print("Block shapes:", src.block_shapes)
        print("Overviews:", src.overviews(1))

        print(
            "File size (MiB):",
            round(path.stat().st_size / 1024**2, 2)
        )


# --------------------------------------------------
# 4. Compare annual raster specifications
# --------------------------------------------------

a = metadata[2024]
b = metadata[2025]

same_crs = a["crs"] is not None and a["crs"] == b["crs"]

same_resolution = np.allclose(
    a["resolution"],
    b["resolution"]
)

same_orientation = np.allclose(
    [
        a["transform"].a,
        a["transform"].b,
        a["transform"].d,
        a["transform"].e
    ],
    [
        b["transform"].a,
        b["transform"].b,
        b["transform"].d,
        b["transform"].e
    ]
)

same_dimensions = (
    a["width"] == b["width"]
    and a["height"] == b["height"]
)

same_bounds = np.allclose(
    tuple(a["bounds"]),
    tuple(b["bounds"]),
    rtol=0,
    atol=0.000001
)

print("\n" + "=" * 60)
print("2024 AND 2025 COMPARISON")
print("=" * 60)

print("Same CRS:", same_crs)
print("Same resolution:", same_resolution)
print("Same grid orientation:", same_orientation)
print("Same dimensions:", same_dimensions)
print("Same bounds:", same_bounds)
print("Same data type:", a["dtype"] == b["dtype"])
print("Same NoData definition:", a["nodata"] == b["nodata"])
print("Same band count:", a["bands"] == b["bands"])


# --------------------------------------------------
# 5. Test pixel grid alignment
# --------------------------------------------------

aligned = False

if same_crs and same_resolution and same_orientation:

    col_offset, row_offset = (
        ~a["transform"]
    ) * (
        b["transform"].c,
        b["transform"].f
    )

    aligned = (
        np.isclose(
            col_offset,
            round(col_offset),
            rtol=0,
            atol=0.000001
        )
        and np.isclose(
            row_offset,
            round(row_offset),
            rtol=0,
            atol=0.000001
        )
    )

    print("Column offset:", col_offset)
    print("Row offset:", row_offset)

print("Pixel grids aligned:", aligned)


# --------------------------------------------------
# 6. Preliminary compatibility assessment
# --------------------------------------------------

print("\n" + "=" * 60)
print("ASSESSMENT")
print("=" * 60)

if aligned and same_dimensions and same_bounds:

    print("Identical spatial grids.")

elif aligned:

    print(
        "Aligned pixel grids, but different "
        "spatial extents."
    )

else:

    print(
        "Grid alignment required before "
        "pixel-by-pixel comparison."
    )

print(
    "Classification consistency and valid-data "
    "coverage still require separate validation."
)
