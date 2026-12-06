from pathlib import Path
import socket
import os

HOST = "127.0.0.1"
PORT = 8053


def check_port_available():
    # Fail before asking for credentials if another server owns this port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind((HOST, PORT))
        except OSError as exc:
            raise SystemExit(
                f"Port {PORT} is busy or unavailable. Stop the old server before restarting."
            ) from exc


if __name__ == "__main__":
    check_port_available()


from db import engine, get_search_data, get_overview, get_watershed, to_feature

from shapely.geometry import shape

from dash import (Dash, html, dcc, Input, Output, State, no_update)
from sqlalchemy import text
from agriculture_panel import build_agriculture_panel
from agriculture_history import build_history_panel
from agriculture_change import (
    build_change_layers,
    build_change_legend
)
import dash_leaflet as dl
from raster_tiles import (
    register_aci_tiles, MIN_ZOOM, MAX_ZOOM, TILE_PREFIX, STATUS_MESSAGE, ACI_RASTERS
)

from agriculture_products import (
    register_export_routes,
    build_download_panel,
    build_change_panel
)
# --------------------------------------------------
# 1. Load watershed search index from PostgreSQL
# --------------------------------------------------

search_options = []
watershed_lookup = {}

for row in get_search_data():

    watershed_id = row["watershed_id"]
    name = row["watershed_name"]
    level = row["watershed_level"]
    code = row["watershed_code"]

    search_options.append({
        "label": f"{name} ({level.title()} | {code})",
        "value": watershed_id
    })

    watershed_lookup[
        (level, row["ogf_id"])
    ] = watershed_id


search_options.sort(
    key=lambda item: item["label"].lower()
)

empty_geojson = {
    "type": "FeatureCollection",
    "features": []
}

ontario_bounds = [
    [41.6765, -95.8241],
    [56.9267, -73.8527]
]

print(f"Loaded {len(search_options)} watershed identifiers")

# --------------------------------------------------
# 2. Initialize application
# --------------------------------------------------

# Resolve assets relative to this file, not the terminal's working directory.
APP_DIR = Path(__file__).resolve().parent
ASSETS_DIR = APP_DIR / "assets"
STYLE_FILE = ASSETS_DIR / "style.css"

if not STYLE_FILE.is_file():
    raise FileNotFoundError(
        f"Missing stylesheet: {STYLE_FILE}. "
        "Place the supplied style.css in app/assets."
    )

app = Dash(
    __name__,
    assets_folder=str(ASSETS_DIR),
    assets_ignore=r"^workspace\.css$"
)

app.title = "Watershed Intelligence | AgriOrbital Lab"
aci_legend = register_aci_tiles(app.server, engine)
register_export_routes(app.server)

# --------------------------------------------------
# 3. Application layout
# --------------------------------------------------


app.layout = html.Div([

    # ------------------------------------------
    # Application header
    # ------------------------------------------

    html.Header([

        html.Div([
            html.Div(
                "AgriOrbital Lab",
                className="brand-name"
            ),

            html.Div(
                "Watershed Intelligence",
                className="brand-subtitle"
            )
        ]),


        dcc.RadioItems(
            id="workspace-selector",

            options=[
                {
                    "label": "Explorer",
                    "value": "explorer"
                },
                {
                    "label": "Agricultural Landscape",
                    "value": "agriculture"
                },
                {
                    "label": "Agricultural Change",
                    "value": "agricultural-change"
                }
            ],
            value="explorer",

            className="workspace-navigation",

            inline=True
        ),


            html.Button(
                "Hide sidebar",
                id="sidebar-toggle",
                n_clicks=0,
                className="sidebar-toggle"
            )

    ], className="app-header"),


    # ------------------------------------------
    # Main application workspace
    # ------------------------------------------

    html.Div([

        # Sidebar
        html.Aside([

            html.H2(
                "Watershed Explorer",
                className="section-title"
            ),

            html.Div(
                "Explore Ontario's tertiary and "
                "quaternary watersheds.",
                className="section-description"
            ),

            html.Div(

                dcc.Dropdown(
                    id="watershed-search",
                    options=search_options,
                    placeholder="Search watershed name...",
                    searchable=True,
                    clearable=True
                ),

                className="search-container"
            ),

            html.Div(
                "BASEMAP",
                className="module-heading"
            ),

            dcc.Dropdown(
                id="basemap-selector",
                options=[
                    {
                        "label": "Street Map",
                        "value": "street"
                    },
                    {
                        "label": "Aerial Imagery",
                        "value": "imagery"
                    },
                    {
                        "label": "Hybrid Imagery",
                        "value": "hybrid"
                    },
                    {
                        "label": "Ontario Topographic",
                        "value": "topographic"
                    }
                ],
                value="street",
                clearable=False,
                searchable=False
            ),  
            
            html.Div(
                "WATERSHED LAYERS",
                className="module-heading"
            ),

            dcc.Checklist(
                id="watershed-layer-selector",

                options=[
                    {
                        "label": " Tertiary watersheds (219)",
                        "value": "tertiary"
                    },
                    {
                        "label": " Quaternary watersheds (2,007)",
                        "value": "quaternary"
                    }
                ],

                value=["tertiary"],

                labelStyle={
                    "display": "block",
                    "marginBottom": "10px",
                    "fontSize": "13px",
                    "cursor": "pointer"
                }
            ),

            html.Div([
                html.Div("CROP INVENTORY", className="module-heading"),
                html.Label("Inventory year"),

                dcc.Dropdown(
                    id="aci-year-selector",
                    options=[{"label": str(year), "value": year}
                             for year in sorted(ACI_RASTERS)],
                    value=max(ACI_RASTERS),
                    clearable=False,
                    searchable=False
                ),

                html.Br(),
                dcc.Checklist(
                    id="aci-layer-selector",
                    options=[{"label": " Show crop inventory within watershed", "value": "aci"}],
                    value=["aci"],
                    labelStyle={"fontSize": "13px", "cursor": "pointer"}
                ),
                html.Small(
                    "Source: AAFC Annual Crop Inventory. "
                    "Select a year and watershed."
                ),
                html.Details([
                    html.Summary("Crop classification legend"),
                    html.Small("All supported source classes; not all occur locally."),
                    html.Div([
                        html.Div([
                            html.Span(style={"display": "inline-block", "width": "12px",
                                             "height": "12px", "backgroundColor": colour,
                                             "border": "1px solid #aaa", "marginRight": "7px"}),
                            html.Span(f"{code} · {label}")
                        ], style={"fontSize": "12px", "margin": "4px 0"})
                        for code, label, colour in aci_legend
                    ], style={"maxHeight": "240px", "overflowY": "auto"})
                ], style={"marginTop": "10px"})
            ], id="aci-controls", style={"display": "none"}),
            
            html.Div(
                id="agricultural-change-controls",
                children=[],
                style={"display": "none"}
            ),

            html.Br(),

            html.Div(
                id="watershed-information",
                children="Select a watershed to explore.",
                className="information-panel"
            ),
          
            html.Div([
                html.Strong("Data source"),
                html.Br(),
                "Government of Ontario",
                html.Br(),
                "Ontario Watershed Boundaries",
                html.Br(),
                "Open Government Licence – Ontario"
            ], className="data-source")

        ], className="sidebar"),


        # Interactive map
        html.Main([

            html.Div([
                dl.Map(
                    children=[

                        dl.LayerGroup(
                            id="basemap-group",
                            children=[
                                dl.TileLayer(
                                    url="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                                    attribution=(
                                        '&copy; <a href="https://www.openstreetmap.org/copyright">'
                                        'OpenStreetMap</a> contributors'
                                    ),
                                    maxZoom=19
                                )
                            ]
                        ),

                        dl.LayerGroup(id="aci-overlay-group", children=[]),
                        
                        dl.LayerGroup(
                            id="agricultural-change-group",
                            children=[]
                        ),

                        # Zoom controls
                        dl.ZoomControl(
                            position="bottomright"
                        ),


                        # Quaternary watershed overview
                        dl.GeoJSON(
                            id="quaternary-overview",
                            data=empty_geojson,

                            options={
                                "interactive": False,
                                "style": {
                                    "interactive": False,
                                    "color": "#397fab",
                                    "weight": 1,
                                    "opacity": 0.8,
                                    "fillColor": "#397fab",
                                    "fillOpacity": 0.05
                                }
                            }
                        ),

                        # Tertiary watershed overview
                        dl.GeoJSON(
                            id="tertiary-overview",
                            data=empty_geojson,

                            options={
                                "interactive": False,
                                "style": {
                                    "interactive": False,
                                    "color": "#b58232",
                                    "weight": 2,
                                    "opacity": 0.9,
                                    "fillColor": "#b58232",
                                    "fillOpacity": 0.03
                                }
                            }
                        ),

                        dl.GeoJSON(
                            id="selected-watershed",
                            data=empty_geojson,
                            options={
                                "interactive": False,
                                "style": {
                                    "interactive": False,
                                    "color": "#26704b",
                                    "weight": 3,
                                    "fillColor": "#66a77d",
                                    "fillOpacity": 0
                                }
                            }
                        ),

                        # Map scale
                        dl.ScaleControl(
                            position="bottomleft"
                        )

                    ],

                    id="watershed-map",
                    bounds=ontario_bounds,
                    zoomControl=False,
                    trackViewport=False,

                    style={
                        "width": "100%",
                        "height": "100%",
                        "position": "relative",
                        "zIndex": 0
                    }
                )
            ], className="map-canvas"),

            html.Div(
                id="agriculture-information",
                children="Select a watershed to explore its agricultural landscape.",
                className="analytics-panel"
            )

        ], id="analysis-workspace", className="map-panel analysis-workspace")

    ], id="workspace", className="workspace")

], className="app-shell")

    


# --------------------------------------------------
# 4. Interactive callback
# --------------------------------------------------



@app.callback(
    Output("selected-watershed", "data"),
    Output("watershed-map", "viewport"),
    Output("watershed-information", "children"),
    Input("watershed-search", "value")
)
def select_watershed(watershed_id):

    if not watershed_id:

        return (
            empty_geojson,
            {
                "bounds": ontario_bounds,
                "transition": "fitBounds",
                "options": {"padding": [20, 20]}
            },
            "Select a watershed to explore its attributes."
        )

    # Retrieve selected watershed from PostGIS
    row = get_watershed(watershed_id)

    if row is None:
        return no_update, no_update, "Watershed not found."

    feature = to_feature(row)

    geometry = shape(feature["geometry"])

    minx, miny, maxx, maxy = geometry.bounds

    viewport = {
        "bounds": [
            [miny, minx],
            [maxy, maxx]
        ],
        "transition": "flyToBounds",
        "options": {
            "padding": [30, 30],
            "duration": 1.2
        }
    }

    selected_data = {
        "type": "FeatureCollection",
        "features": [feature]
    }

    information = [

        html.H3(row["watershed_name"]),

        html.P(
            f"Watershed level: "
            f"{row['watershed_level'].title()}"
        ),

        html.P(
            f"Watershed code: {row['watershed_code']}"
        ),

        html.P(
            f"Geographic feature ID: {row['ogf_id']}"
        ),

        html.Hr(),

        html.Small("Geometry-derived area"),

        html.H2(
            f"{row['calculated_area_km2']:,.2f} km²"
        )
    ]

    # Display area discrepancy where applicable
    if row["area_quality_flag"] != "consistent":

        information.append(
            html.P(
                f"Source-reported area: "
                f"{row['source_area_km2']:,.2f} km²",
                style={"color": "#718078"}
            )
        )

        information.append(
            html.Small(
                "Source and calculated areas differ. "
                "Geometry-derived area is displayed.",
                style={"color": "#b58232"}
            )
        )

    information.append(html.Hr())

    # Watershed hierarchy
    if row["watershed_level"] == "quaternary":

        information.extend([
            html.Small("Parent tertiary watershed"),
            html.P(row["parent_name"] or "Unassigned")
        ])

    else:

        information.extend([
            html.Small("Constituent quaternary watersheds"),
            html.H3(str(row["child_count"]))
        ])

    return (
        selected_data,
        viewport,
        html.Div(information)
    )


# --------------------------------------------------
# 5. Run application
# --------------------------------------------------


app.clientside_callback(
    """
    function(n_clicks) {

        const collapsed = (n_clicks || 0) % 2 === 1;

        // Notify Leaflet after the layout changes.
        window.setTimeout(function() {
            window.dispatchEvent(new Event("resize"));
        }, 150);

        return [
            collapsed
                ? "workspace sidebar-collapsed"
                : "workspace",

            collapsed
                ? "Show sidebar"
                : "Hide sidebar"
        ];
    }
    """,

    Output("workspace", "className"),
    Output("sidebar-toggle", "children"),
    Input("sidebar-toggle", "n_clicks")
)


@app.callback(
    Output("basemap-group", "children"),
    Input("basemap-selector", "value")
)
def change_basemap(selected_basemap):

    imagery_url = (
        "https://ws.lioservices.lrc.gov.on.ca/"
        "arcgis2/rest/services/LIO_Imagery/"
        "Ontario_Imagery_Web_Map_Service/"
        "MapServer/tile/{z}/{y}/{x}"
    )

    labels_url = (
        "https://maps-cartes.services.geo.ca/"
        "server2_serveur2/rest/services/BaseMaps/"
        "CBMT_TXT_3857/MapServer/tile/{z}/{y}/{x}"
    )
    
    topographic_url = (
        "https://ws.lioservices.lrc.gov.on.ca/"
        "arcgis1/rest/services/LIO_Cartographic/"
        "LIO_Topographic/MapServer/tile/{z}/{y}/{x}"
    )

    # Aerial imagery
    if selected_basemap == "imagery":

        return [
            dl.TileLayer(
                id="ontario-imagery",
                url=imagery_url,
                attribution="Government of Ontario",
                maxZoom=19,
                zIndex=1
            )
        ]

    # Hybrid imagery
    elif selected_basemap == "hybrid":

        return [
        dl.TileLayer(
            id="hybrid-imagery",
            url=imagery_url,
            attribution="Government of Ontario",
            maxZoom=19,
            zIndex=1
        ),

        dl.TileLayer(
            id="hybrid-labels",
            url=labels_url,
            attribution="Natural Resources Canada",
            maxZoom=19,
            maxNativeZoom=15,
            opacity=1,
            zIndex=100
        )
        ]

    # Topographic basemap
    elif selected_basemap == "topographic":

        return [
            dl.TileLayer(
                id="ontario-topographic",
                url=topographic_url,
                attribution="Government of Ontario",
                maxZoom=19,
                zIndex=1
            )
        ]

    # Default street map
    return [
        dl.TileLayer(
            id="osm-street",
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            attribution=(
                '&copy; <a href="https://www.openstreetmap.org/copyright">'
                'OpenStreetMap</a> contributors'
            ),
            maxZoom=19,
            zIndex=1
        )
    ]




@app.callback(
    Output("tertiary-overview", "data"),
    Output("quaternary-overview", "data"),

    Input("watershed-layer-selector", "value"),
    Input("workspace-selector", "value")
)
def update_watershed_layers(selected_layers, workspace):

    if workspace == "agricultural-change":

        return empty_geojson, empty_geojson

    selected_layers = selected_layers or []

    tertiary_data = (
        get_overview("tertiary")
        if "tertiary" in selected_layers
        else empty_geojson
    )

    quaternary_data = (
        get_overview("quaternary")
        if "quaternary" in selected_layers
        else empty_geojson
    )

    return tertiary_data, quaternary_data

# --------------------------------------------------
# Map-click watershed identification
# --------------------------------------------------


@app.callback(
    Output("watershed-search", "value"),
    Input("watershed-map", "n_clicks"),
    State("watershed-map", "clickData"),
    State("workspace-selector", "value"),
    State("watershed-layer-selector", "value"),
    prevent_initial_call=True
)
def identify_watershed(n_clicks, click_data, workspace, selected_layers):
    if not n_clicks or not click_data:
        return no_update

    latlng = click_data.get("latlng")
    if isinstance(latlng, dict):
        lat, lon = latlng.get("lat"), latlng.get("lng")
    elif isinstance(latlng, (list, tuple)) and len(latlng) == 2:
        lat, lon = latlng
    else:
        return no_update

    if lat is None or lon is None:
        return no_update

    if workspace == "agricultural-change":
        levels = ["quaternary"]
    else:
        levels = selected_layers or []

    if not levels:
        return no_update

    query = text("""
        SELECT watershed_id
        FROM boundaries.watersheds
        WHERE watershed_level = ANY(:levels)
          AND ST_Covers(
              geometry_overview,
              ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)
          )
        ORDER BY
            CASE WHEN watershed_level = 'tertiary' THEN 0 ELSE 1 END,
            watershed_id
        LIMIT 1;
    """)

    with engine.connect() as connection:
        watershed_id = connection.execute(
            query,
            {"lon": float(lon), "lat": float(lat), "levels": levels}
        ).scalar_one_or_none()

    print("Map click:", lat, lon, "Selected:", watershed_id, flush=True)
    return watershed_id or no_update


# --------------------------------------------------
# Agricultural landscape callback
# --------------------------------------------------


@app.callback(
    Output("agriculture-information", "children"),
    Input("watershed-search", "value"),
    Input("aci-year-selector", "value"),
    Input("workspace-selector", "value")
)
def update_agriculture_information(watershed_id, year, workspace):

    if workspace == "agricultural-change":

        return html.Div([
            build_change_panel(watershed_id),
            build_download_panel(watershed_id)
        ])

    if workspace == "agriculture":

        return html.Div([
            build_agriculture_panel(
                watershed_id,
                year=year
            ),
            build_history_panel(watershed_id),
            build_download_panel(watershed_id)
        ])

    return html.Div()

# --------------------------------------------------
# Analytical workspace navigation
# --------------------------------------------------

app.clientside_callback(

    """
    function(workspace) {

        window.setTimeout(function() {
            window.dispatchEvent(new Event("resize"));
        }, 200);

        if (
            workspace === "agriculture" ||
            workspace === "agricultural-change"
        ) {
            return "map-panel analysis-workspace agriculture-active";
        }

        return "map-panel analysis-workspace";
    }
    """,

    Output("analysis-workspace", "className"),

    Input("workspace-selector", "value")
)


# --------------------------------------------------
# Crop inventory overlay: show only in Agriculture workspace
# --------------------------------------------------


@app.callback(
    Output("aci-overlay-group", "children"),
    Output("aci-controls", "style"),
    Input("workspace-selector", "value"),
    Input("aci-layer-selector", "value"),
    Input("watershed-search", "value"),
    Input("aci-year-selector", "value")
)
def update_aci_overlay(workspace, selected_layers, watershed_id, year):

    if workspace != "agriculture":
        return [], {"display": "none"}

    if year not in ACI_RASTERS or not watershed_id or "aci" not in (
        selected_layers or []
    ):
        return [], {"display": "block"}

    tile_url = (
        f"{TILE_PREFIX}/{year}/"
        f"{watershed_id}/{{z}}/{{x}}/{{y}}.png"
    )

    print("ACI tile URL:", tile_url, flush=True)

    return [

        dl.TileLayer(
            id=f"aci-{year}-{watershed_id}",
            url=tile_url,
            attribution=(
                "Agriculture and Agri-Food Canada "
                f"— Annual Crop Inventory {year}"
            ),
            opacity=0.78,
            minZoom=MIN_ZOOM,
            maxNativeZoom=MAX_ZOOM,
            maxZoom=19,
            zIndex=10
        )

    ], {"display": "block"}


# --------------------------------------------------
# Agricultural change workspace
# --------------------------------------------------

@app.callback(
    Output("agricultural-change-group", "children"),
    Output("agricultural-change-controls", "children"),
    Output("agricultural-change-controls", "style"),
    Input("workspace-selector", "value")
)
def update_agricultural_change(workspace):

    if workspace != "agricultural-change":

        return [], [], {"display": "none"}

    return (
        build_change_layers(year=2025),
        build_change_legend(year=2025),
        {"display": "block"}
    )

# --------------------------------------------------
# Run application
# --------------------------------------------------

if __name__ == "__main__":

    print("Running application from:", APP_DIR / "app.py")
    print("Stylesheet:", STYLE_FILE)
    print("Workspace navigation registered:",
          "analysis-workspace.className" in app.callback_map)
    print("Agricultural callback registered:",
          "agriculture-information.children" in app.callback_map)

    # Check routing and exterior alpha using the actual local database before serving.
    from io import BytesIO
    from PIL import Image

    with app.server.test_client() as client:
        status = client.get("/aci-status")
        if status.status_code != 200 or status.get_data(as_text=True) != STATUS_MESSAGE:
            raise RuntimeError("ACI status route failed; server not started.")
        for year in sorted(ACI_RASTERS):
            tile = client.get(f"{TILE_PREFIX}/{year}/quaternary_595/12/1135/1497.png")
            if tile.status_code != 200 or tile.mimetype != "image/png":
                raise RuntimeError(f"ACI {year} tile route failed: {tile.status_code}, {tile.mimetype}")
            if tile.headers.get("X-ACI-Year") != str(year):
                raise RuntimeError(f"ACI {year} year header mismatch.")
            alpha = Image.open(BytesIO(tile.data)).convert("RGBA").getchannel("A").getextrema()
            if alpha != (0, 0):
                raise RuntimeError(f"ACI {year} exterior tile is not transparent: {alpha}")
            print(f"ACI {year}: exterior clipping check PASSED (alpha 0, 0)", flush=True)
        old = client.get("/tiles/aci/2025/12/1196/1471.png")
        if old.status_code != 410:
            raise RuntimeError("Old ACI endpoint was not disabled.")
    print(STATUS_MESSAGE, flush=True)
    print("Startup clipping check: PASSED (exterior tile alpha 0, 0)", flush=True)

    app.run(
        host=HOST,
        port=PORT,
        debug=False,
        use_reloader=False,
        dev_tools_ui=False
    )
