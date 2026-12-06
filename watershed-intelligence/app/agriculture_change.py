"""Watershed-level agricultural change choropleth and legend."""
import json
from functools import lru_cache

import dash_leaflet as dl
from dash import html
from sqlalchemy import text
from db import engine

CHANGE_CLASSES = {
    'large_decrease': {'label': 'Change ≤ -5 pp', 'colour': '#a43f35'},
    'small_decrease': {'label': '-5 < Change < -1 pp', 'colour': '#e09a82'},
    'little_change': {'label': '-1 to +1 pp (inclusive)', 'colour': '#f2eddb'},
    'small_increase': {'label': '+1 < Change < +5 pp', 'colour': '#9cc39b'},
    'large_increase': {'label': 'Change ≥ +5 pp', 'colour': '#236640'},
    'insufficient_data': {'label': 'Insufficient comparable coverage', 'colour': '#a6adb4'},
}


@lru_cache(maxsize=4)
def get_change_data(year=2025):
    query = text("""
        SELECT
            w.watershed_id,
            w.watershed_name,
            w.watershed_code,
            c.agricultural_change_pp,
            c.agricultural_change_ha,
            c.comparison_quality,
            CASE
                WHEN c.comparison_quality IS DISTINCT FROM
                    'near_complete_both_years'
                    OR c.agricultural_change_pp IS NULL
                    THEN 'insufficient_data'
                WHEN c.agricultural_change_pp <= -5 THEN 'large_decrease'
                WHEN c.agricultural_change_pp < -1 THEN 'small_decrease'
                WHEN c.agricultural_change_pp <= 1 THEN 'little_change'
                WHEN c.agricultural_change_pp < 5 THEN 'small_increase'
                ELSE 'large_increase'
            END AS change_class,
            ST_AsGeoJSON(w.geometry_overview) AS geometry
        FROM boundaries.watersheds AS w
        LEFT JOIN analytics.agricultural_change AS c
            ON w.watershed_id = c.watershed_id
            AND c.year = :year
        WHERE w.watershed_level = 'quaternary'
        ORDER BY w.watershed_id;
    """)
    with engine.connect() as connection:
        rows = connection.execute(query, {'year': year}).mappings().all()

    groups = {key: [] for key in CHANGE_CLASSES}
    for row in rows:
        feature = {
            'type': 'Feature',
            'geometry': json.loads(row['geometry']),
            'properties': {
                'watershed_id': row['watershed_id'],
                'watershed_name': row['watershed_name'],
                'watershed_code': row['watershed_code'],
                'change_pp': (None if row['agricultural_change_pp'] is None
                              else float(row['agricultural_change_pp'])),
                'change_ha': (None if row['agricultural_change_ha'] is None
                              else float(row['agricultural_change_ha'])),
                'change_class': row['change_class'],
                'comparison_quality': row['comparison_quality'],
            },
        }
        groups[row['change_class']].append(feature)
    return groups


def build_change_layers(year=2025):
    groups = get_change_data(year)
    return [
        dl.GeoJSON(
            id=f'agricultural-change-{key}',
            data={'type': 'FeatureCollection', 'features': groups[key]},
            options={
                'interactive': False,
                'style': {
                    'interactive': False,
                    'color': '#ffffff', 'weight': 0.5,
                    'fillColor': definition['colour'], 'fillOpacity': 0.8,
                },
            },
        )
        for key, definition in CHANGE_CLASSES.items()
        if groups[key]
    ]


def build_change_legend(year=2025):
    groups = get_change_data(year)
    total = sum(len(features) for features in groups.values())
    eligible = total - len(groups['insufficient_data'])
    legend_items = [
        html.Div([
            html.Span(style={
                'display': 'inline-block', 'width': '14px',
                'height': '14px', 'backgroundColor': definition['colour'],
                'marginRight': '8px', 'border': '1px solid #aaa',
                'flexShrink': 0,
            }),
            html.Span(definition['label'], style={'flex': '1'}),
            html.Strong(str(len(groups[key]))),
        ], style={
            'display': 'flex', 'alignItems': 'center',
            'fontSize': '12px', 'marginBottom': '10px',
        })
        for key, definition in CHANGE_CLASSES.items()
    ]
    return html.Div([
        html.Div('AGRICULTURAL CHANGE', className='module-heading'),
        html.H4(f'{year - 1} to {year}'),
        html.P('Change in mapped agricultural composition (percentage points).',
               style={'fontSize': '13px'}),
        *legend_items,
        html.Hr(),
        html.Strong(f'{eligible:,} of {total:,} watersheds'),
        html.P('Comparable observations with at least 99% raster coverage in both years.',
               style={'fontSize': '12px'}),
        html.Small(
            'Source: AAFC Annual Crop Inventory. Mapped changes may reflect '
            'classification or coverage differences rather than actual land conversion.',
            style={'color': '#718078', 'display': 'block'},
        ),
    ])
