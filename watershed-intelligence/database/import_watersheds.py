
import geopandas as gpd
from pathlib import Path
from getpass import getpass
from sqlalchemy import create_engine, text, URL


# --------------------------------------------------
# 1. Database connection
# --------------------------------------------------

connection_url = URL.create(
    drivername="postgresql+psycopg2",
    username="postgres",
    password=getpass("Enter PostgreSQL password: "),
    host="localhost",
    port=5432,
    database="watershed_intelligence"
)

engine = create_engine(connection_url)


# --------------------------------------------------
# 2. Dataset locations
# --------------------------------------------------

project_root = Path(__file__).resolve().parents[1]

raw_dir = project_root / "data" / "raw" / "watersheds"

processed_dir = (
    project_root / "data" / "processed" / "watersheds"
)

datasets = {
    "tertiary": 219,
    "quaternary": 2007
}

batch_size = 20


# --------------------------------------------------
# 3. SQL insertion statement
# --------------------------------------------------

insert_sql = text("""
    INSERT INTO boundaries.watersheds (
        watershed_id,
        ogf_id,
        watershed_name,
        watershed_code,
        watershed_level,
        area_hectare,
        geometry,
        geometry_web,
        geometry_overview
    )
    VALUES (
        :watershed_id,
        :ogf_id,
        :watershed_name,
        :watershed_code,
        :watershed_level,
        :area_hectare,
        ST_Multi(ST_GeomFromWKB(:geometry, 4326)),
        ST_Multi(ST_GeomFromWKB(:geometry_web, 4326)),
        ST_Multi(ST_GeomFromWKB(:geometry_overview, 4326))
    )
""")


# --------------------------------------------------
# 4. Load and validate datasets
# --------------------------------------------------

def load_dataset(file_path, expected_count):
    """
    Description:

    Parameters
    ----------
    :param file_path: INSERT DESCRIPTION
    :type file_path: type
    :param expected_count: INSERT DESCRIPTION
    :type expected_count: type

    .
    """

    gdf = gpd.read_file(file_path)

    if len(gdf) != expected_count:
        raise ValueError(f"Unexpected count: {file_path.name}")

    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        raise ValueError(f"Unexpected CRS: {file_path.name}")

    if (
        gdf.geometry.isna().any()
        or gdf.is_empty.any()
        or not gdf.is_valid.all()
    ):
        raise ValueError(f"Invalid geometry: {file_path.name}")

    if not gdf.geom_type.isin(
        ["Polygon", "MultiPolygon"]
    ).all():
        raise ValueError(f"Unexpected geometry type: {file_path.name}")

    if (
        gdf["OGF_ID"].isna().any()
        or (gdf["OGF_ID"] % 1 != 0).any()
    ):
        raise ValueError(f"Invalid identifiers: {file_path.name}")

    gdf["OGF_ID"] = gdf["OGF_ID"].astype("int64")

    return gdf.set_index("OGF_ID", verify_integrity=True)


# --------------------------------------------------
# 5. Import watershed records
# --------------------------------------------------

with engine.begin() as connection:

    existing_count = connection.execute(
        text("SELECT COUNT(*) FROM boundaries.watersheds")
    ).scalar()

    if existing_count != 0:
        raise RuntimeError(
            "The watershed table already contains records."
        )

    for level, expected_count in datasets.items():

        print(f"\nProcessing {level} watersheds")

        raw = load_dataset(
            raw_dir / f"{level}.geojson",
            expected_count
        )

        web = load_dataset(
            processed_dir / f"{level}_web.geojson",
            expected_count
        )

        overview = load_dataset(
            processed_dir / f"{level}_overview.geojson",
            expected_count
        )

        # Confirm that all three datasets contain
        # exactly the same geographic identifiers

        if not (
            set(raw.index)
            == set(web.index)
            == set(overview.index)
        ):
            raise ValueError(
                f"Identifier mismatch in {level} datasets"
            )

        batch = []
        imported_count = 0

        for ogf_id, row in raw.iterrows():

            record = {
                "watershed_id": f"{level}_{int(ogf_id)}",
                "ogf_id": int(ogf_id),
                "watershed_name": row["WATERSHED_NAME"],
                "watershed_code": row["WATERSHED_CODE"],
                "watershed_level": level,
                "area_hectare": float(row["AREA_HECTARE"]),

                "geometry": row.geometry.wkb,

                "geometry_web":
                    web.loc[ogf_id, "geometry"].wkb,

                "geometry_overview":
                    overview.loc[ogf_id, "geometry"].wkb
            }

            batch.append(record)

            if len(batch) >= batch_size:

                connection.execute(insert_sql, batch)

                imported_count += len(batch)

                print(
                    f"Inserted {imported_count} / "
                    f"{expected_count} records"
                )

                batch.clear()

        # Insert remaining records

        if batch:

            connection.execute(insert_sql, batch)

            imported_count += len(batch)

        print(
            f"Completed {level}: "
            f"{imported_count} records"
        )

        del raw, web, overview

    total_count = connection.execute(
        text("SELECT COUNT(*) FROM boundaries.watersheds")
    ).scalar()

    if total_count != sum(datasets.values()):
        raise RuntimeError("Final record count mismatch")

engine.dispose()

print("\nDatabase ingestion complete.")
print("Total watershed records:", total_count)
