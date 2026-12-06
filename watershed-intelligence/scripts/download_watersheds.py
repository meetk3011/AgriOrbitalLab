
import requests
import json
from pathlib import Path

# Define the remote GIS service
base_url = (
    "https://ws.lioservices.lrc.gov.on.ca/"
    "arcgis1071a/rest/services/"
    "LIO_OPEN_DATA/LIO_Open04/MapServer"
)

layers = {
    "tertiary": 2,
    "quaternary": 1
}

# Define the local output directory
project_root = Path(__file__).resolve().parents[1]

output_dir = project_root / "data" / "raw" / "watersheds"
output_dir.mkdir(parents=True, exist_ok=True)

batch_size = 10


def query_api(url, params):
    """
    Description:

    Parameters
    ----------
    :param url: INSERT DESCRIPTION
    :type url: type
    :param params: INSERT DESCRIPTION
    :type params: type

    .
    """

    response = requests.get(
        url, params=params, timeout=120
    )

    response.raise_for_status()
    data = response.json()

    if "error" in data:
        raise RuntimeError(data["error"])

    return data


for name, layer_id in layers.items():

    url = f"{base_url}/{layer_id}/query"

    print(f"\nDownloading {name} watersheds")

    # Retrieve all object IDs
    id_data = query_api(url, {
        "where": "1=1",
        "returnIdsOnly": "true",
        "f": "json"
    })

    object_ids = sorted(id_data["objectIds"])

    print(f"Total records: {len(object_ids)}")

    features = []

    # Retrieve geometries in batches
    for start in range(0, len(object_ids), batch_size):

        batch = object_ids[start:start + batch_size]

        params = {
            "objectIds": ",".join(map(str, batch)),
            "outFields": "OBJECTID,OGF_ID,WATERSHED_NAME,WATERSHED_CODE,AREA_HECTARE",
            "returnGeometry": "true",
            "outSR": 4326,
            "f": "geojson"
        }

        data = query_api(url, params)

        batch_features = data["features"]

        returned_ids = {
            feature["properties"]["OBJECTID"]
            for feature in batch_features
        }

        if (
            returned_ids != set(batch)
            or len(batch_features) != len(batch)
        ):
            raise RuntimeError(
                f"Incomplete batch for {name}"
            )

        features.extend(batch_features)

        print(
            f"Retrieved {len(features)} / "
            f"{len(object_ids)} features"
        )

    # Construct a complete GeoJSON dataset
    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    output_file = output_dir / f"{name}.geojson"

    # Save the spatial dataset
    with open(output_file, "w", encoding="utf-8") as file:
        json.dump(geojson, file)

    print(f"Saved: {output_file.name}")
    print(f"Total features: {len(features)}")

print("\nDownload complete.")