
import pandas as pd
import plotly.graph_objects as go

from dash import html, dcc
from sqlalchemy import text

from db import engine


# --------------------------------------------------
# 1. Retrieve historical crop composition
# --------------------------------------------------

def get_crop_history(watershed_id):

    query = text("""
        WITH annual AS (

            SELECT
                watershed_id,
                year,
                valid_pixels,
                coverage_percent,
                agricultural_area_ha

            FROM agriculture.annual_summary

            WHERE watershed_id = :watershed_id

        ),

        top_crops AS (

            SELECT
                s.class_code,
                c.class_name,
                c.rgb_hex,
                SUM(s.area_ha) AS combined_area

            FROM agriculture.annual_class_statistics AS s

            JOIN agriculture.crop_classes AS c
                ON s.class_code = c.class_code

            WHERE s.watershed_id = :watershed_id
                AND c.landcover_group = 'Agriculture'

            GROUP BY
                s.class_code,
                c.class_name,
                c.rgb_hex

            ORDER BY
                combined_area DESC,
                s.class_code

            LIMIT 5

        )

        SELECT
            a.year,
            a.coverage_percent,
            a.agricultural_area_ha,

            c.class_code,
            c.class_name,
            c.rgb_hex,

            CASE

                WHEN a.valid_pixels > 0
                    AND a.agricultural_area_ha > 0

                THEN COALESCE(s.area_ha, 0)

                ELSE NULL

            END AS crop_area_ha,

            CASE

                WHEN a.valid_pixels > 0
                    AND a.agricultural_area_ha > 0

                THEN 100.0 * COALESCE(s.area_ha, 0)
                    / a.agricultural_area_ha

                ELSE NULL

            END AS crop_percent

        FROM annual AS a

        CROSS JOIN top_crops AS c

        LEFT JOIN agriculture.annual_class_statistics AS s

            ON s.watershed_id = a.watershed_id
            AND s.year = a.year
            AND s.class_code = c.class_code

        ORDER BY
            a.year,
            c.combined_area DESC,
            c.class_code;
    """)

    with engine.connect() as connection:

        return pd.read_sql(
            query,
            connection,
            params={
                "watershed_id": watershed_id
            }
        )


# --------------------------------------------------
# 2. Generate historical composition chart
# --------------------------------------------------

def crop_history_chart(history):

    fig = go.Figure()

    for class_code, crop in history.groupby(
        "class_code",
        sort=False
    ):

        crop = crop.sort_values("year")

        class_name = crop["class_name"].iloc[0]

        colour = (
            "#" +
            str(crop["rgb_hex"].iloc[0]).lstrip("#")
        )

        fig.add_trace(

            go.Bar(

                x=crop["year"].astype(str).tolist(),

                y=[
                    None if pd.isna(value)
                    else float(value)

                    for value in crop["crop_percent"]
                ],

                name=class_name,

                marker_color=colour,

                customdata=crop[
                    [
                        "crop_area_ha",
                        "coverage_percent"
                    ]
                ].to_numpy(),

                hovertemplate=(
                    "%{x}<br>"
                    + class_name +
                    "<br>Crop proportion: %{y:.2f}%"
                    "<br>Crop area: %{customdata[0]:,.2f} ha"
                    "<br>Raster coverage: %{customdata[1]:.2f}%"
                    "<extra></extra>"
                )
            )
        )

    fig.update_layout(

        template="plotly_white",

        barmode="group",

        height=330,

        margin={
            "l": 45,
            "r": 10,
            "t": 20,
            "b": 20
        },

        xaxis_title=None,

        yaxis_title="Agricultural area (%)",

        legend={
            "orientation": "h",
            "x": 0,
            "y": -0.2
        },

        font={
            "size": 11
        },

        paper_bgcolor="rgba(0,0,0,0)",

        plot_bgcolor="rgba(0,0,0,0)"
    )

    fig.update_xaxes(
        type="category",
        categoryorder="category ascending"
    )

    fig.update_yaxes(
        range=[0, 100],
        ticksuffix="%"
    )

    return fig


# --------------------------------------------------
# 3. Build historical analytics panel
# --------------------------------------------------

def build_history_panel(watershed_id):

    if not watershed_id:
        return html.Div()

    history = get_crop_history(watershed_id)

    if history.empty:

        return html.Div([

            html.H4("Historical crop composition"),

            html.P(
                "No mapped agricultural classes "
                "are available for historical comparison."
            )

        ])

    coverage = history[
        ["year", "coverage_percent"]
    ].drop_duplicates().sort_values("year")

    coverage_labels = [

        html.Div(

            f"{int(row.year)} raster coverage: "
            f"{row.coverage_percent:.2f}%",

            style={
                "fontSize": "12px",

                "color": (
                    "#397b57"
                    if row.coverage_percent >= 99
                    else "#b58232"
                )
            }
        )

        for row in coverage.itertuples()
    ]

    warnings = []

    if (
        coverage["coverage_percent"].isna().any()
        or (coverage["coverage_percent"] < 99).any()
    ):

        warnings.append(

            html.Small(

                "Caution: incomplete raster coverage "
                "may affect interannual comparisons.",

                style={
                    "color": "#b58232",
                    "display": "block",
                    "marginTop": "8px"
                }
            )
        )

    return html.Div([

        html.Hr(),

        html.H4(
            "Historical crop composition"
        ),

        html.Small(
            "Five leading agricultural classes "
            "across available inventory years."
        ),

        dcc.Graph(

            figure=crop_history_chart(history),

            config={
                "displayModeBar": False,
                "responsive": True
            }
        ),

        html.Div(coverage_labels),

        *warnings,

        html.Small(

            "Percentages represent shares of mapped "
            "agricultural area. Annual classifications "
            "do not establish field-level crop transitions.",

            style={
                "display": "block",
                "marginTop": "10px",
                "color": "#718078"
            }
        )

    ], style={
        "marginTop": "15px"
    })
