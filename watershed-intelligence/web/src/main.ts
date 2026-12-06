
import * as L from "leaflet";
import type { Feature, FeatureCollection } from "geojson";

import "leaflet/dist/leaflet.css";
import "./style.css";
import {
    setupAgriculture,
    type WorkspaceMode
} from "./agriculture";
const BASE = import.meta.env.BASE_URL;

interface Watershed {
    watershed_id: string;
    watershed_name: string;
    watershed_code: string;
    watershed_level: "tertiary" | "quaternary";
    ogf_id: number;
}

const app = document.querySelector<HTMLDivElement>("#app")!;

app.innerHTML = `

    <header class="app-header">

        <div class="brand">

            <span class="brand-emblem">
                <img
                    class="brand-logo"
                    src="${BASE}branding/agriorbital-logo.png"
                    alt="AgriOrbital emblem"
                >
            </span>

            <div>
                <div class="brand-name">
                    AgriOrbital Lab
                </div>

                <div class="brand-subtitle">
                    Watershed Intelligence
                </div>
            </div>

        </div>

        <nav class="workspace-navigation">

            <button class="workspace-tab active">
                Explorer
            </button>

            <button class="workspace-tab" disabled>
                Agricultural Landscape
            </button>

            <button class="workspace-tab" disabled>
                Agricultural Change
            </button>

        </nav>

        <button
            id="sidebar-toggle"
            class="control-button"
        >
            Hide sidebar
        </button>

    </header>


    <main class="workspace" id="workspace">

        <aside class="sidebar">

            <span class="eyebrow">SPATIAL EXPLORATION</span>

            <h2>Watershed Explorer</h2>

            <p>
                Explore Ontario's tertiary and
                quaternary watershed boundaries.
            </p>

            <label for="watershed-filter">
                FIND A WATERSHED
            </label>

            <input
                id="watershed-filter"
                placeholder="Search name or code..."
                autocomplete="off"
            >

            <select
                id="watershed-search"
                aria-label="Select a watershed"
            >
                <option value="">Select watershed</option>
            </select>

            <label for="basemap-selector">
                BASEMAP
            </label>

            <select id="basemap-selector">
                <option value="street">Street Map</option>
                <option value="imagery">Aerial Imagery</option>
                <option value="hybrid">Hybrid Imagery</option>
                <option value="topographic">
                    Ontario Topographic
                </option>
            </select>

            <div class="control-heading">
                WATERSHED LAYERS
            </div>

            <label class="checkbox-label">
                <input id="tertiary-toggle"
                       type="checkbox" checked>
                Tertiary watersheds (219)
            </label>

            <label class="checkbox-label">
                <input id="quaternary-toggle"
                       type="checkbox">
                Quaternary watersheds (2,007)
            </label>

            <button id="reset-map" class="control-button">
                Reset map extent
            </button>

            <div id="data-status">
                Loading watershed data...
            </div>

            <div class="source-note">
                <strong>Data source</strong>
                <p>
                    Government of Ontario<br>
                    Ontario Watershed Boundaries<br>
                    Open Government Licence – Ontario
                </p>
            </div>

        </aside>

        <section id="map"></section>

        <aside class="analytics-panel">

            <span class="eyebrow">
                WATERSHED INFORMATION
            </span>

            <div id="watershed-information">
                <h2>No watershed selected</h2>
                <p>
                    Click a watershed on the map or
                    search for one using the sidebar.
                </p>
            </div>

        </aside>

    </main>
`;

/* Unified header and branding */

const unifiedHeader =
    document.querySelector<HTMLElement>(".app-header")!;

const headerNavigation =
    document.querySelector<HTMLElement>(".workspace-navigation")!;

const headerToggle =
    document.getElementById("sidebar-toggle")!;

// Move navigation inside the main header

unifiedHeader.insertBefore(
    headerNavigation,
    headerToggle
);

// Remove the full logo

const headerBrand =
    unifiedHeader.querySelector<HTMLElement>(".brand")!;

headerBrand.querySelector(".brand-emblem")?.remove();
headerBrand.querySelector(".brand-logo")?.remove();

// Display only the circular emblem

const brandMark = document.createElement("span");

brandMark.className = "brand-mark";

brandMark.style.backgroundImage =
    `url("${BASE}branding/agriorbital-logo.png")`;

brandMark.setAttribute("role", "img");
brandMark.setAttribute("aria-label", "AgriOrbital emblem");

headerBrand.prepend(brandMark);


function element<T extends HTMLElement>(id: string): T {
    return document.getElementById(id) as T;
}

// ---------------------------------------------
// Map initialization
// ---------------------------------------------

const ontarioBounds: L.LatLngBoundsExpression = [
    [41.6765, -95.8241],
    [56.9267, -73.8527]
];

const map = L.map("map", {
    zoomControl: false,
    preferCanvas: true
});

map.fitBounds(ontarioBounds);

L.control.zoom({
    position: "bottomright"
}).addTo(map);

L.control.scale({
    position: "bottomleft",
    imperial: false
}).addTo(map);

// ---------------------------------------------
// Basemap configuration
// ---------------------------------------------

const imageryUrl =
    "https://ws.lioservices.lrc.gov.on.ca/arcgis2/rest/services/" +
    "LIO_Imagery/Ontario_Imagery_Web_Map_Service/MapServer/tile/{z}/{y}/{x}";

const basemaps: Record<string, L.Layer> = {

    street: L.tileLayer(
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            attribution:
                '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
            maxZoom: 19
        }
    ),

    imagery: L.tileLayer(imageryUrl, {
        attribution: "Government of Ontario",
        maxZoom: 19
    }),

    hybrid: L.layerGroup([

        L.tileLayer(imageryUrl, {
            attribution: "Government of Ontario",
            maxZoom: 19
        }),

        L.tileLayer(
            "https://maps-cartes.services.geo.ca/server2_serveur2/rest/services/" +
            "BaseMaps/CBMT_TXT_3857/MapServer/tile/{z}/{y}/{x}",
            {
                attribution: "Natural Resources Canada",
                maxNativeZoom: 15,
                maxZoom: 19,
                zIndex: 100
            }
        )
    ]),

    topographic: L.tileLayer(
        "https://ws.lioservices.lrc.gov.on.ca/arcgis1/rest/services/" +
        "LIO_Cartographic/LIO_Topographic/MapServer/tile/{z}/{y}/{x}",
        {
            attribution: "Government of Ontario",
            maxZoom: 19
        }
    )
};

let currentBasemap = basemaps.street;

currentBasemap.addTo(map);

element<HTMLSelectElement>("basemap-selector")
    .addEventListener("change", event => {

        const value = (event.target as HTMLSelectElement).value;

        map.removeLayer(currentBasemap);

        currentBasemap = basemaps[value];

        currentBasemap.addTo(map);
    });

// ---------------------------------------------
// Separate map panes
// ---------------------------------------------

map.createPane("tertiaryPane");
map.getPane("tertiaryPane")!.style.zIndex = "410";

map.createPane("quaternaryPane");
map.getPane("quaternaryPane")!.style.zIndex = "420";

map.createPane("selectionPane");
map.getPane("selectionPane")!.style.zIndex = "450";
map.getPane("selectionPane")!.style.pointerEvents = "none";

// ---------------------------------------------
// Application state
// ---------------------------------------------

let searchIndex: Watershed[] = [];

let selectedId = "";
let selectionRequest = 0;
let workspaceMode: WorkspaceMode = "explorer";

let agriculture:
    ReturnType<typeof setupAgriculture> | undefined;

let tertiaryLayer: L.GeoJSON;
let quaternaryLayer: L.GeoJSON;

const detailCache = new Map<string, Feature>();

const selectedLayer = L.geoJSON(undefined, {

    pane: "selectionPane",
    interactive: false,

    style: {
        color: "#063d26",
        weight: 3,
        fillOpacity: 0
    }

}).addTo(map);

// ---------------------------------------------
// Static data requests
// ---------------------------------------------

async function fetchJSON<T>(path: string): Promise<T> {

    const response = await fetch(`${BASE}data/${path}`);

    if (!response.ok) {
        throw new Error(
            `Unable to load ${path}: ${response.status}`
        );
    }

    return await response.json() as T;
}

// ---------------------------------------------
// Watershed search
// ---------------------------------------------

function populateSearch(query = "") {

    const dropdown =
        element<HTMLSelectElement>("watershed-search");

    const search = query.toLowerCase().trim();

    dropdown.replaceChildren(
        new Option("Select watershed", "")
    );

    for (const row of searchIndex) {

        const label =
            `${row.watershed_name} ` +
            `(${row.watershed_level} | ${row.watershed_code})`;

        if (
            label.toLowerCase().includes(search) ||
            row.watershed_id === selectedId
        ) {
            dropdown.add(
                new Option(label, row.watershed_id)
            );
        }
    }

    dropdown.value = selectedId;
}

element<HTMLInputElement>("watershed-filter")
    .addEventListener("input", event => {

        populateSearch(
            (event.target as HTMLInputElement).value
        );

    });

element<HTMLSelectElement>("watershed-search")
    .addEventListener("change", event => {

        const id =
            (event.target as HTMLSelectElement).value;

        void selectWatershed(id);
    });

// ---------------------------------------------
// Watershed information panel
// ---------------------------------------------

function addInformation(
    container: HTMLElement,
    label: string,
    value: string
) {

    const section = document.createElement("div");

    section.className = "information-row";

    const heading = document.createElement("small");
    heading.textContent = label;

    const content = document.createElement("div");
    content.textContent = value;

    section.append(heading, content);
    container.append(section);
}

function renderInformation(feature: Feature) {

    const p = feature.properties!;

    const panel = element("watershed-information");

    panel.replaceChildren();

    const title = document.createElement("h2");

    title.textContent = p.watershed_name;

    panel.append(title);

    addInformation(panel, "Watershed level",
        p.watershed_level);

    addInformation(panel, "Watershed code",
        p.watershed_code);

    addInformation(panel, "Geographic feature ID",
        String(p.ogf_id));

    const area = document.createElement("div");

    area.className = "area-card";

    const areaLabel = document.createElement("small");

    areaLabel.textContent = "Geometry-derived area";

    const areaValue = document.createElement("h2");

    areaValue.textContent =
        `${Number(p.calculated_area_km2)
            .toLocaleString("en-CA", {
                maximumFractionDigits: 2,
                minimumFractionDigits: 2
            })} km²`;

    area.append(areaLabel, areaValue);

    panel.append(area);

    if (p.area_quality_flag !== "consistent") {

        const warning = document.createElement("div");

        warning.className = "quality-warning";

        const sourceArea =
            p.source_area_km2 == null
                ? "Unavailable"
                : `${Number(p.source_area_km2)
                    .toFixed(2)} km²`;

        warning.textContent =
            `Source-reported area: ${sourceArea}. ` +
            `Geometry-derived area is used for analysis.`;

        panel.append(warning);
    }

    if (p.watershed_level === "quaternary") {

        addInformation(
            panel,
            "Parent tertiary watershed",
            p.parent_name || "Unassigned"
        );

    } else {

        addInformation(
            panel,
            "Constituent quaternary watersheds",
            String(p.child_count)
        );
    }
}

// ---------------------------------------------
// Select and highlight a watershed
// ---------------------------------------------

async function selectWatershed(id: string) {

    const request = ++selectionRequest;

    selectedId = id;
    agriculture?.select(id);

    element<HTMLInputElement>("watershed-filter").value = "";

    populateSearch();

    selectedLayer.clearLayers();

    const panel = element("watershed-information");

    if (!id) {

        panel.textContent = "No watershed selected.";

        return;
    }

    panel.textContent = "Loading watershed information...";

    try {

        let feature = detailCache.get(id);

        if (!feature) {

            feature = await fetchJSON<Feature>(
                `watersheds/details/${id}.geojson`
            );

            detailCache.set(id, feature);
        }

        if (request !== selectionRequest) {
            return;
        }

        selectedLayer.addData(feature);

        map.flyToBounds(
            selectedLayer.getBounds(),
            {
                padding: [35, 35],
                maxZoom: 14,
                duration: 0.8
            }
        );

        renderInformation(feature);

    } catch (error) {

        if (request !== selectionRequest) return;

        console.error(error);

        panel.textContent =
            "Unable to load watershed information.";
    }
}

// ---------------------------------------------
// Interactive watershed boundary layers
// ---------------------------------------------

function attachFeatureClick(
    feature: Feature,
    layer: L.Layer
) {

    const properties = feature.properties!;

    layer.on("click", () => {

        void selectWatershed(
            properties.watershed_id
        );

    });

    const tooltip = document.createElement("span");

    tooltip.textContent =
        properties.watershed_name || "Unnamed watershed";

    layer.bindTooltip(tooltip);
}

// ---------------------------------------------
// Boundary visibility controls
// ---------------------------------------------

function updateLayers() {

    if (!tertiaryLayer || !quaternaryLayer) return;
    if (workspaceMode === "agricultural-change") {

    map.removeLayer(tertiaryLayer);
    map.removeLayer(quaternaryLayer);

    return;
}

    const tertiary =
        element<HTMLInputElement>("tertiary-toggle").checked;

    const quaternary =
        element<HTMLInputElement>("quaternary-toggle").checked;

    if (tertiary) {
        tertiaryLayer.addTo(map);
    } else {
        map.removeLayer(tertiaryLayer);
    }

    if (quaternary) {
        quaternaryLayer.addTo(map);
    } else {
        map.removeLayer(quaternaryLayer);
    }
}

element("tertiary-toggle")
    .addEventListener("change", updateLayers);

element("quaternary-toggle")
    .addEventListener("change", updateLayers);

// ---------------------------------------------
// Interface controls
// ---------------------------------------------

element("reset-map").addEventListener("click", () => {

    void selectWatershed("");

    map.fitBounds(ontarioBounds);

});

element("sidebar-toggle").addEventListener("click", () => {

    const collapsed = element("workspace")
        .classList.toggle("sidebar-collapsed");

    element("sidebar-toggle").textContent =
        collapsed ? "Show sidebar" : "Hide sidebar";

    requestAnimationFrame(() => map.invalidateSize());
});

// ---------------------------------------------
// Initialize published watershed datasets
// ---------------------------------------------

async function initialize() {

    const [index, tertiary, quaternary] =
        await Promise.all([

            fetchJSON<Watershed[]>(
                "watersheds/search_index.json"
            ),

            fetchJSON<FeatureCollection>(
                "watersheds/tertiary_overview.geojson"
            ),

            fetchJSON<FeatureCollection>(
                "watersheds/quaternary_overview.geojson"
            )

        ]);

    searchIndex = index;

    tertiaryLayer = L.geoJSON(tertiary, {

        pane: "tertiaryPane",

        style: {
            color: "#397b57",
            weight: 1.5,
            fillColor: "#91c4aa",
            fillOpacity: 0.12
        },

        onEachFeature: attachFeatureClick
    });

    quaternaryLayer = L.geoJSON(quaternary, {

        pane: "quaternaryPane",

        style: {
            color: "#397fab",
            weight: 1,
            fillColor: "#397fab",
            fillOpacity: 0.08
        },

        onEachFeature: attachFeatureClick
    });

    populateSearch();

    updateLayers();

    agriculture = setupAgriculture(
    map,
    quaternary,

    id => {
        void selectWatershed(id);
    },

    mode => {
        workspaceMode = mode;
        updateLayers();
    },

    selectedId
);

    element("data-status").textContent =
        `${searchIndex.length.toLocaleString()} watersheds available`;

}

initialize().catch(error => {

    console.error(error);

    element("data-status").textContent =
        "Unable to initialize watershed datasets.";

});
