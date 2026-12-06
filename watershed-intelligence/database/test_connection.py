
from sqlalchemy import create_engine, text, URL
from getpass import getpass

connection_url = URL.create(
    drivername="postgresql+psycopg2",
    username="postgres",
    password=getpass("Enter PostgreSQL password: "),
    host="localhost",
    port=5432,
    database="watershed_intelligence"
)

engine = create_engine(connection_url)

with engine.connect() as connection:

    print("\nDatabase connection successful!")

    print("Database:", connection.execute(
        text("SELECT current_database();")
    ).scalar())

    print("PostgreSQL:", connection.execute(
        text("SELECT version();")
    ).scalar())

    print("PostGIS:", connection.execute(
        text("SELECT PostGIS_Version();")
    ).scalar())

engine.dispose()
