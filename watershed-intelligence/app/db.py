
import json
from getpass import getpass
from sqlalchemy import create_engine, text, URL


# Database connection
connection_url = URL.create(
    drivername="postgresql+psycopg2",
    username="watershed_app",
    password=getpass("Enter application database password: "),
    host="localhost",
    port=5432,
    database="watershed_intelligence"
)

engine = create_engine(
    connection_url,
    pool_pre_ping=True
)


# Retrieve searchable watershed attributes
def get_search_data():
    """
    Description:

    .
    """

    query = text("""
        SELECT
            watershed_id,
            ogf_id,
            watershed_name,
            watershed_code,
            watershed_level
        FROM boundaries.watersheds
        ORDER BY watershed_name;
    """)

    with engine.connect() as connection:
        return connection.execute(query).mappings().all()


# Convert a database record into a GeoJSON feature
def to_feature(row):
    """
    Description:

    Parameters
    ----------
    :param row: INSERT DESCRIPTION
    :type row: type

    .
    """

    return {
        "type": "Feature",
        "geometry": json.loads(row["geometry_json"]),
        "properties": {
            "watershed_id": row["watershed_id"],
            "OGF_ID": row["ogf_id"],
            "WATERSHED_NAME": row["watershed_name"],
            "WATERSHED_CODE": row["watershed_code"]
        }
    }


# Retrieve province-wide display geometries
def get_overview(level):
    """
    Description:

    Parameters
    ----------
    :param level: INSERT DESCRIPTION
    :type level: type

    .
    """

    query = text("""
        SELECT
            watershed_id,
            ogf_id,
            watershed_name,
            watershed_code,
            ST_AsGeoJSON(geometry_overview) AS geometry_json
        FROM boundaries.watersheds
        WHERE watershed_level = :level;
    """)

    with engine.connect() as connection:

        rows = connection.execute(
            query, {"level": level}
        ).mappings().all()

    return {
        "type": "FeatureCollection",
        "features": [to_feature(row) for row in rows]
    }


# Retrieve an individual watershed and its statistics
def get_watershed(watershed_id):
    """
    Description:

    Parameters
    ----------
    :param watershed_id: INSERT DESCRIPTION
    :type watershed_id: type

    .
    """

    query = text("""
        SELECT
            w.watershed_id,
            w.ogf_id,
            w.watershed_name,
            w.watershed_code,
            w.watershed_level,

            a.source_area_km2,
            a.calculated_area_km2,
            a.difference_percent,
            a.area_quality_flag,

            parent.watershed_name AS parent_name,

            (
                SELECT COUNT(*)
                FROM boundaries.watershed_hierarchy AS h
                WHERE h.tertiary_id = w.watershed_id
            ) AS child_count,

            ST_AsGeoJSON(w.geometry_web) AS geometry_json

        FROM boundaries.watersheds AS w

        JOIN analytics.watershed_area AS a
            ON w.watershed_id = a.watershed_id

        LEFT JOIN boundaries.watershed_hierarchy AS h
            ON w.watershed_id = h.quaternary_id

        LEFT JOIN boundaries.watersheds AS parent
            ON h.tertiary_id = parent.watershed_id

        WHERE w.watershed_id = :watershed_id;
    """)

    with engine.connect() as connection:

        return connection.execute(
            query,
            {"watershed_id": watershed_id}
        ).mappings().one_or_none()


# --------------------------------------------------
# Agricultural landscape statistics
# --------------------------------------------------

def get_agriculture_data(watershed_id, year=2025):
    """
    Description:

    Parameters
    ----------
    :param watershed_id: INSERT DESCRIPTION
    :type watershed_id: type
    :param year: INSERT DESCRIPTION
    :type year: type

    .
    """

    summary_query = text("""
        SELECT
            s.*,
            c.class_name AS dominant_class_name

        FROM agriculture.annual_summary AS s

        LEFT JOIN agriculture.crop_classes AS c
            ON s.dominant_class_code = c.class_code

        WHERE s.watershed_id = :watershed_id
        AND s.year = :year;
    """)

    details_query = text("""
        SELECT
            d.class_code,
            c.class_name,
            c.landcover_group,
            c.rgb_hex,
            d.pixel_count,
            d.area_ha,
            d.composition_percent

        FROM agriculture.annual_class_statistics AS d

        JOIN agriculture.crop_classes AS c
            ON d.class_code = c.class_code

        WHERE d.watershed_id = :watershed_id
        AND d.year = :year

        ORDER BY d.area_ha DESC;
    """)

    parameters = {
        "watershed_id": watershed_id,
        "year": year
    }

    with engine.connect() as connection:

        summary = connection.execute(
            summary_query,
            parameters
        ).mappings().one_or_none()

        details = connection.execute(
            details_query,
            parameters
        ).mappings().all()

    return summary, details
