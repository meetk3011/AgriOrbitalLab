
import requests

base_url = (
    "https://ws.lioservices.lrc.gov.on.ca/"
    "arcgis1071a/rest/services/"
    "LIO_OPEN_DATA/LIO_Open04/MapServer"
)

layer_id = 2

url = f"{base_url}/{layer_id}"

params = {
    "f": "json"
}

response = requests.get(url, params=params, timeout=60)
response.raise_for_status()

metadata = response.json()

if "error" in metadata:
    raise RuntimeError(metadata["error"])

print("Layer name:", metadata["name"])
print("Geometry:", metadata["geometryType"])
print("Record limit:", metadata["maxRecordCount"])
print("Supported formats:", metadata["supportedQueryFormats"])

print("\nAvailable attribute fields:")

for field in metadata["fields"]:
    print(field["name"], "-", field["type"])
