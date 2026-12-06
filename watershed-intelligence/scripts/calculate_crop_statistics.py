
import geopandas as gpd
import pandas as pd
import numpy as np
import rasterio
from aci_classes import classify_landcover
from rasterio.features import geometry_window, geometry_mask
from sqlalchemy import create_engine, text, URL
from pathlib import Path
from getpass import getpass


# --------------------------------------------------
# 1. Configuration
# --------------------------------------------------

project_root = Path(__file__).resolve().parents[1]

agriculture_dir = (
    project_root / "data" / "raw" / "agriculture"
)

raster_path = (
    agriculture_dir / "aci" / "2025" / "aci_2025_on_v1.tif"
)

csv_path = (
    agriculture_dir /
    "aci_crop_classifications_iac_classifications_des_cultures.csv"
)

watershed_id = "quaternary_595"
year = 2025


# --------------------------------------------------
# 2. Database connection
# --------------------------------------------------

connection_url = URL.create(
    drivername="postgresql+psycopg2",
    username="watershed_app",
    password=getpass("Enter application database password: "),
    host="localhost",
    port=5432,
    database="watershed_intelligence"
)

engine = create_engine(connection_url)


# --------------------------------------------------
# 3. Retrieve full-resolution watershed geometry
# --------------------------------------------------

query = text("""
    SELECT
        watershed_id,
        watershed_name,
        encode(ST_AsBinary(geometry), 'hex') AS geometry

    FROM boundaries.watersheds

    WHERE watershed_id = :watershed_id;
""")

with engine.connect() as connection:

    watershed = gpd.read_postgis(
        query,
        connection,
        geom_col="geometry",
        crs="EPSG:4326",
        params={"watershed_id": watershed_id}
    )

engine.dispose()

if len(watershed) != 1:
    raise ValueError("Expected exactly one watershed")

print("Watershed:", watershed.iloc[0]["watershed_name"])
print("Inventory year:", year)


# --------------------------------------------------
# 4. Load classification lookup table
# --------------------------------------------------

classes = pd.read_csv(
    csv_path,
    encoding="cp1252",
    dtype={"RGB HEX": str}
)

known_codes = set(classes["Code"])

class_lookup = classes.set_index("Code")["Label"].to_dict()


# --------------------------------------------------
# 5. Extract raster pixels within the watershed
# --------------------------------------------------

with rasterio.open(raster_path) as src:

    projected = watershed.to_crs(src.crs)

    watershed_area_ha = (
        projected.geometry.area.iloc[0] / 10000
    )

    geometries = [
        projected.geometry.iloc[0].__geo_interface__
    ]

    window = geometry_window(src, geometries)

    raster = src.read(
        1,
        window=window,
        masked=True
    )

    inside = geometry_mask(
        geometries,
        out_shape=raster.shape,
        transform=src.window_transform(window),
        invert=True,
        all_touched=False
    )

    usable = inside & ~np.ma.getmaskarray(raster)

    pixels = raster.data[usable]

    pixel_area_ha = (
        abs(src.transform.a * src.transform.e -
            src.transform.b * src.transform.d) / 10000
    )

    print("Raster CRS:", src.crs)
    print("Window dimensions:", raster.shape)
    print("Pixel area (ha):", pixel_area_ha)


# --------------------------------------------------
# 6. Count and inspect classification codes
# --------------------------------------------------

codes, counts = np.unique(
    pixels,
    return_counts=True
)

print("\n--- Observed pixel codes ---")

for code, count in zip(codes, counts):

    print(
        int(code),
        class_lookup.get(int(code), "Unknown / background"),
        int(count)
    )


# --------------------------------------------------
# 7. Calculate categorical statistics
# --------------------------------------------------

# Provisional exclusion rules:
# Code 0: background
# Code 10: cloud
# Codes absent from the lookup table: unknown

records = []

for code, count in zip(codes, counts):

    code = int(code)

    if code in (0, 10) or code not in known_codes:
        continue

    records.append({
        "Code": code,
        "pixel_count": int(count),
        "area_ha": int(count) * pixel_area_ha
    })

if not records:
    raise ValueError("No usable classified pixels found")

results = pd.DataFrame(records)

results = results.merge(
    classes[["Code", "Label", "RGB HEX"]],
    on="Code",
    how="left",
    validate="one_to_one"
)

valid_area_ha = results["area_ha"].sum()

results["composition_percent"] = (
    results["area_ha"] / valid_area_ha * 100
)

results = results.sort_values(
    "area_ha",
    ascending=False
)

coverage_percent = (
    valid_area_ha / watershed_area_ha * 100
)


# --------------------------------------------------
# 8. Display results
# --------------------------------------------------

print("\n--- Watershed coverage ---")

print(
    f"Watershed polygon area: "
    f"{watershed_area_ha:,.2f} ha"
)

print(
    f"Valid classified area: "
    f"{valid_area_ha:,.2f} ha"
)

print(
    f"Valid raster coverage: "
    f"{coverage_percent:.2f}%"
)

print("\n--- Land-cover composition ---")

print(
    results[
        [
            "Code",
            "Label",
            "pixel_count",
            "area_ha",
            "composition_percent"
        ]
    ].round(2).to_string(index=False)
)

print(
    "\nComposition total:",
    round(results["composition_percent"].sum(), 4)
)


# --------------------------------------------------
# 9. Validate land-cover grouping rules
# --------------------------------------------------

classes["landcover_group"] = (
    classes["Code"].apply(classify_landcover)
)

unassigned = classes[
    classes["landcover_group"] == "Unassigned"
]

if not unassigned.empty:
    print("\n--- Classification codes requiring review ---")

    print(
        unassigned[["Code", "Label"]]
        .to_string(index=False)
    )

    raise ValueError(
        "Unassigned classification codes found"
    )


# --------------------------------------------------
# 10. Aggregate land-cover composition
# --------------------------------------------------

results["landcover_group"] = (
    results["Code"].apply(classify_landcover)
)

grouped = (
    results.groupby("landcover_group", as_index=False)
    .agg(
        pixel_count=("pixel_count", "sum"),
        area_ha=("area_ha", "sum")
    )
)

grouped["composition_percent"] = (
    grouped["area_ha"] / valid_area_ha * 100
)

grouped = grouped.sort_values(
    "area_ha",
    ascending=False
)

print("\n--- Grouped landscape composition ---")

print(
    grouped.round(2).to_string(index=False)
)


# --------------------------------------------------
# 11. Calculate agricultural indicators
# --------------------------------------------------

agriculture = results[
    results["landcover_group"] == "Agriculture"
].copy()

agricultural_area_ha = agriculture["area_ha"].sum()

agricultural_percent = (
    agricultural_area_ha / valid_area_ha * 100
)

agricultural_watershed_percent = (
    agricultural_area_ha / watershed_area_ha * 100
)

print("\n--- Agricultural indicators ---")

print(
    f"Total agricultural area: "
    f"{agricultural_area_ha:,.2f} ha"
)

print(
    f"Agriculture as % of classified area: "
    f"{agricultural_percent:.2f}%"
)

print(
    f"Agriculture as % of watershed polygon: "
    f"{agricultural_watershed_percent:.2f}%"
)


# --------------------------------------------------
# 12. Agricultural composition
# --------------------------------------------------

if agricultural_area_ha > 0:

    agriculture["agricultural_percent"] = (
        agriculture["area_ha"]
        / agricultural_area_ha * 100
    )

    agriculture = agriculture.sort_values(
        "area_ha",
        ascending=False
    )

    dominant_class = agriculture.iloc[0]

    print(
        "Dominant agricultural class:",
        dominant_class["Label"]
    )

    print(
        f"Dominant class area: "
        f"{dominant_class['area_ha']:,.2f} ha"
    )

    print("\n--- Agricultural class composition ---")

    print(
        agriculture[
            [
                "Code",
                "Label",
                "area_ha",
                "agricultural_percent"
            ]
        ].round(2).to_string(index=False)
    )

else:

    print("No agricultural pixels detected")


# --------------------------------------------------
# 13. Validate area calculations
# --------------------------------------------------

grouped_area_ha = grouped["area_ha"].sum()

print("\n--- Aggregation validation ---")

print(
    "Grouped area matches classified area:",
    np.isclose(grouped_area_ha, valid_area_ha)
)

print(
    "Grouped composition total:",
    round(grouped["composition_percent"].sum(), 6)
)

print(
    f"Unrounded raster coverage: "
    f"{coverage_percent:.6f}%"
)
