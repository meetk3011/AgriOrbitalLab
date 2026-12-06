
from dash import html, dcc
import plotly.graph_objects as go

from db import get_agriculture_data


# --------------------------------------------------
# 1. Analytical group colours
# --------------------------------------------------

GROUP_COLOURS = {
    "Agriculture": "#DBAD49",
    "Forest": "#346B46",
    "Water": "#3333FF",
    "Urban/developed": "#CC6699",
    "Wetland": "#993399",
    "Peatland": "#501B50",
    "Grassland": "#CCCC00",
    "Shrubland": "#B5BD45",
    "Burnt area": "#666666",
    "Barren land": "#996666"
}


# --------------------------------------------------
# 2. Reusable indicator card
# --------------------------------------------------

def indicator(label, value, description=""):
    """
    Description:

    Parameters
    ----------
    :param label: INSERT DESCRIPTION
    :type label: type
    :param value: INSERT DESCRIPTION
    :type value: type
    :param description: INSERT DESCRIPTION
    :type description: type

    .
    """

    return html.Div(

        [
            html.Div(
                label,
                className="agri-indicator-label"
            ),

            html.Div(
                value,
                className="agri-indicator-value"
            ),

            html.Div(
                description,
                className="agri-indicator-description"
            )
        ],

        className="agri-indicator"
    )


# --------------------------------------------------
# 3. Landscape composition chart
# --------------------------------------------------

def landscape_chart(details, valid_area):
    """
    Description:

    Parameters
    ----------
    :param details: INSERT DESCRIPTION
    :type details: type
    :param valid_area: INSERT DESCRIPTION
    :type valid_area: type

    .
    """

    groups = {}

    for row in details:

        group = row["landcover_group"]

        groups[group] = (
            groups.get(group, 0)
            + row["area_ha"]
        )

    ranked = sorted(
        groups.items(),
        key=lambda item: item[1],
        reverse=True
    )

    labels = [item[0] for item in ranked]

    areas = [item[1] for item in ranked]

    percentages = [
        area / valid_area * 100
        for area in areas
    ]

    colours = [
        GROUP_COLOURS.get(label, "#999999")
        for label in labels
    ]

    fig = go.Figure(

        go.Pie(

            labels=labels,

            values=areas,

            hole=0.58,

            marker={
                "colors": colours,
                "line": {
                    "color": "#FFFFFF",
                    "width": 1
                }
            },

            customdata=percentages,

            textinfo="none",

            hovertemplate=(
                "%{label}<br>"
                "%{value:,.2f} ha<br>"
                "%{customdata:.2f}%"
                "<extra></extra>"
            ),

            sort=False
        )
    )

    fig.update_layout(

        height=310,

        margin={
            "l": 5,
            "r": 5,
            "t": 10,
            "b": 10
        },

        paper_bgcolor="rgba(0,0,0,0)",

        plot_bgcolor="rgba(0,0,0,0)",

        legend={
            "orientation": "h",
            "x": 0,
            "y": -0.1,
            "font": {"size": 10}
        },

        annotations=[
            {
                "text": "Land cover",
                "x": 0.5,
                "y": 0.5,
                "showarrow": False,
                "font": {"size": 13}
            }
        ]
    )

    return dcc.Graph(

        figure=fig,

        config={
            "displayModeBar": False,
            "responsive": True
        },

        style={"width": "100%"}
    )


# --------------------------------------------------
# 4. Agricultural composition chart
# --------------------------------------------------

def agricultural_chart(details, agricultural_area):
    """
    Description:

    Parameters
    ----------
    :param details: INSERT DESCRIPTION
    :type details: type
    :param agricultural_area: INSERT DESCRIPTION
    :type agricultural_area: type

    .
    """

    crops = [

        row for row in details

        if row["landcover_group"] == "Agriculture"

    ]

    if not crops or agricultural_area <= 0:

        return html.P(
            "No agricultural classes detected "
            "within the classified area."
        )

    crops = sorted(
        crops,
        key=lambda row: row["area_ha"],
        reverse=True
    )

    # Display the eight largest agricultural classes

    crops = crops[:8]

    labels = [
        row["class_name"]
        for row in crops
    ]

    areas = [
        row["area_ha"]
        for row in crops
    ]

    percentages = [
        area / agricultural_area * 100
        for area in areas
    ]

    colours = [
        "#" + row["rgb_hex"]
        for row in crops
    ]

    fig = go.Figure(

        go.Bar(

            x=percentages,

            y=labels,

            orientation="h",

            marker={"color": colours},

            customdata=areas,

            hovertemplate=(
                "%{y}<br>"
                "%{x:.2f}% of agricultural area<br>"
                "%{customdata:,.2f} ha"
                "<extra></extra>"
            )
        )
    )

    fig.update_layout(

        height=max(240, len(crops) * 32 + 70),

        margin={
            "l": 5,
            "r": 15,
            "t": 10,
            "b": 40
        },

        paper_bgcolor="rgba(0,0,0,0)",

        plot_bgcolor="rgba(0,0,0,0)",

        xaxis={
            "title": "% of agricultural area",
            "ticksuffix": "%",
            "rangemode": "tozero",
            "gridcolor": "#E4E9E5",
            "fixedrange": True
        },

        yaxis={
            "autorange": "reversed",
            "automargin": True,
            "fixedrange": True
        },

        font={
            "size": 11,
            "color": "#34483B"
        }
    )

    return dcc.Graph(

        figure=fig,

        config={
            "displayModeBar": False,
            "responsive": True
        },

        style={"width": "100%"}
    )


# --------------------------------------------------
# 5. Build agricultural information panel
# --------------------------------------------------

def build_agriculture_panel(watershed_id, year=2025):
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

    if not watershed_id:

        return html.P(
            "Select a watershed to explore "
            "its agricultural landscape."
        )

    summary, details = get_agriculture_data(
        watershed_id,
        year
    )

    if summary is None:

        return html.P(
            f"No agricultural dataset available for {year}."
        )

    coverage = summary["coverage_percent"]

    quality = summary["coverage_quality"]

    coverage_labels = {
        "near_complete": "Near-complete coverage",
        "high_partial": "High partial coverage",
        "moderate_partial": "Moderate partial coverage",
        "low_partial": "Low partial coverage",
        "unavailable": "No valid raster coverage"
    }

    quality_label = coverage_labels.get(
        quality,
        quality
    )

    # Handle watersheds without valid observations

    if summary["valid_pixels"] == 0:

        return html.Div([

            html.H3(f"Agricultural Landscape | {year}"),

            indicator(
                "Valid raster coverage",
                "0.00%",
                quality_label
            ),

            html.P(
                "Agricultural information is unavailable "
                "for this watershed. This does not indicate "
                "an absence of agriculture.",
                className="agri-warning"
            )
        ])


    # Calculate analytical indicators

    valid_area = summary["valid_area_ha"]

    agricultural_area = summary[
        "agricultural_area_ha"
    ]

    agricultural_percent = summary[
        "agricultural_percent"
    ]

    forest_area = summary["forest_area_ha"]

    forest_percent = (
        forest_area / valid_area * 100
    )

    dominant_class = (
        summary["dominant_class_name"]
        or "None detected"
    )

    dominant_area = next(
        (
            row["area_ha"]
            for row in details
            if row["class_code"]
            == summary["dominant_class_code"]
        ),
        0
    )

    content = [

        html.H3(
            f"Agricultural Landscape | {year}"
        ),

        html.Div(

            [

                indicator(
                    "Agricultural coverage",
                    f"{agricultural_percent:.2f}%",
                    f"{agricultural_area:,.2f} ha"
                ),

                indicator(
                    "Forest coverage",
                    f"{forest_percent:.2f}%",
                    f"{forest_area:,.2f} ha"
                ),

                indicator(
                    "Dominant agricultural class",
                    dominant_class,
                    f"{dominant_area:,.2f} ha"
                ),

                indicator(
                    "Valid raster coverage",
                    f"{coverage:.2f}%",
                    quality_label
                )

            ],

            className="agri-indicator-grid"
        )
    ]


    # Communicate data coverage limitations

    if quality != "near_complete":

        content.append(

            html.P(
                "Partial raster coverage. Statistics "
                "represent only the classified portion "
                "of this watershed.",
                className="agri-warning"
            )
        )

    if coverage > 100:

        content.append(

            html.Small(
                "Minor coverage above 100% can result "
                "from raster boundary discretization."
            )
        )

    if summary["processing_status"] == "review_unknown_codes":

        content.append(

            html.P(
                "Unknown raster classes were detected. "
                "These results require review.",
                className="agri-warning"
            )
        )


    # Add landscape composition charts

    content.extend([

        html.H4("Landscape composition"),

        landscape_chart(
            details,
            valid_area
        ),

        html.H4("Leading agricultural classes"),

        agricultural_chart(
            details,
            agricultural_area
        ),

        html.P(
            "Agricultural and forest percentages are "
            "calculated relative to valid classified area.",
            className="agri-source"
        ),

        html.P(
            f"Source: AAFC Annual Crop Inventory {year}. "
            "Satellite-derived land-cover estimates.",
            className="agri-source"
        )
    ])

    return html.Div(
        content,
        className="agri-panel"
    )
