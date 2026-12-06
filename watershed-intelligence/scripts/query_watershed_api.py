
import requests

base_url = (
    "https://ws.lioservices.lrc.gov.on.ca/"
    "arcgis1071a/rest/services/"
    "LIO_OPEN_DATA/LIO_Open04/MapServer"
)

layers = {
    "Quaternary": 1,
    "Tertiary": 2
}

for name, layer_id in layers.items():

    url = f"{base_url}/{layer_id}/query"

    params = {
        "where": "1=1",
        "returnCountOnly": "true",
        "f": "json"
    }

    response = requests.get(
        url, params=params, timeout=60
    )

    response.raise_for_status()
    data = response.json()

    if "error" in data:
        raise RuntimeError(data["error"])

    print(f"{name} watersheds: {data['count']}")
