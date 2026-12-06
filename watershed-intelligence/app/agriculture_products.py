"""Selected-watershed agricultural change panel and native-grid exports."""
from io import BytesIO
import re

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import rasterio
from rasterio.features import geometry_window
from rasterio.errors import WindowError
from rasterio.io import MemoryFile
from rasterio.mask import mask
from rasterio.warp import transform_geom
from shapely import wkb
from shapely.geometry import shape
from sqlalchemy import text
from dash import html, dcc
from flask import abort, send_file

from db import engine
from raster_tiles import ACI_RASTERS, load_palette

# Local development guard: avoid huge in-memory requests.
MAX_EXPORT_PIXELS = 50_000_000


def get_annual(watershed_id):
    query = text('''
        SELECT * FROM analytics.agricultural_history
        WHERE watershed_id = :id ORDER BY year
    ''')
    with engine.connect() as con:
        frame = pd.read_sql(query, con, params={'id': watershed_id})
    frame['source_raster'] = frame['year'].map(
        {year: path.name for year, path in ACI_RASTERS.items()}
    )
    return frame


def get_classes(watershed_id):
    query = text('''
        SELECT w.watershed_id, w.watershed_name, w.watershed_level,
               s.year, c.class_code, c.class_name, c.landcover_group,
               c.rgb_hex, s.pixel_count, s.area_ha, s.composition_percent,
               a.valid_area_ha, a.coverage_percent, a.agricultural_area_ha,
               CASE WHEN c.landcover_group = 'Agriculture'
                    THEN 100.0 * s.area_ha / NULLIF(a.agricultural_area_ha, 0)
               END AS crop_percent_of_agriculture
        FROM agriculture.annual_class_statistics s
        JOIN agriculture.crop_classes c USING (class_code)
        JOIN agriculture.annual_summary a USING (watershed_id, year)
        JOIN boundaries.watersheds w ON w.watershed_id = s.watershed_id
        WHERE s.watershed_id = :id
        ORDER BY s.year, s.class_code
    ''')
    with engine.connect() as con:
        frame = pd.read_sql(query, con, params={'id': watershed_id})
    frame['source_raster'] = frame['year'].map(
        {year: path.name for year, path in ACI_RASTERS.items()}
    )
    return frame


def get_changes(watershed_id):
    query = text('''
        SELECT * FROM analytics.agricultural_change
        WHERE watershed_id = :id AND previous_year IS NOT NULL
        ORDER BY year
    ''')
    with engine.connect() as con:
        return pd.read_sql(query, con, params={'id': watershed_id})


def get_geometry(watershed_id):
    query = text('''
        SELECT encode(ST_AsBinary(geometry), 'hex')
        FROM boundaries.watersheds WHERE watershed_id = :id
    ''')
    with engine.connect() as con:
        value = con.execute(query, {'id': watershed_id}).scalar_one_or_none()
    return None if value is None else wkb.loads(value, hex=True)


def make_geotiff(path, geometry, palette, watershed_id, year):
    # geometry is the original EPSG:4326 polygon from PostGIS.
    with rasterio.open(path) as src:
        if src.crs is None or src.count != 1 or src.dtypes[0] != 'uint8':
            raise ValueError('Unexpected source raster metadata')
        projected = shape(transform_geom(
            'EPSG:4326', src.crs, geometry.__geo_interface__
        ))
        if projected.is_empty or not projected.is_valid:
            raise ValueError('Invalid projected watershed geometry')
        shapes = [projected.__geo_interface__]
        try:
            window = geometry_window(src, shapes)
        except WindowError as exc:
            raise ValueError('Watershed does not intersect the raster') from exc
        if window.width * window.height > MAX_EXPORT_PIXELS:
            raise ValueError('Export exceeds the local 50-million-pixel limit. Select a smaller watershed.')

        # No reprojection of raster values: crop and mask on native grid.
        data, out_transform = mask(
            src, shapes, crop=True, all_touched=False,
            nodata=0, filled=True, indexes=1
        )
        # Match the analytical exclusion rules: unknown, background and cloud.
        data[palette[data, 3] == 0] = 0
        if not np.any(data):
            raise ValueError('No valid classified pixels in this watershed and year')
        profile = dict(
            driver='GTiff', width=data.shape[1], height=data.shape[0],
            count=1, dtype='uint8', crs=src.crs, transform=out_transform,
            nodata=0, compress='lzw', tiled=True, blockxsize=256, blockysize=256
        )
        with MemoryFile() as mem:
            with mem.open(**profile) as dst:
                dst.write(data, 1)
                dst.write_colormap(1, {i: tuple(int(v) for v in rgba)
                                       for i, rgba in enumerate(palette)})
                dst.set_band_description(1, 'AAFC ACI classification code')
                dst.update_tags(
                    source='Agriculture and Agri-Food Canada Annual Crop Inventory',
                    source_raster=path.name, watershed_id=watershed_id,
                    inventory_year=str(year),
                    processing='Native-grid pixel-center clipping; excluded codes masked to 0'
                )
            return mem.read()


def register_export_routes(server):
    palette, _ = load_palette()

    def checked_annual(watershed_id):
        if not re.fullmatch(r'(tertiary|quaternary)_[0-9]+', watershed_id):
            abort(404)
        annual = get_annual(watershed_id)
        if annual.empty:
            abort(404)
        return annual

    @server.route('/exports/agriculture/<watershed_id>/<kind>.csv')
    def export_csv(watershed_id, kind):
        annual = checked_annual(watershed_id)
        if kind == 'summary':
            frame = annual
        elif kind == 'classes':
            frame = get_classes(watershed_id)
        elif kind == 'change':
            frame = get_changes(watershed_id)
        else:
            abort(404)
        return send_file(
            BytesIO(frame.to_csv(index=False).encode('utf-8-sig')),
            mimetype='text/csv', as_attachment=True,
            download_name=f'{watershed_id}_{kind}.csv', max_age=0
        )

    @server.route('/exports/agriculture/<watershed_id>/<int:year>.tif')
    def export_tiff(watershed_id, year):
        if year not in ACI_RASTERS:
            abort(404)
        annual = checked_annual(watershed_id)
        selected = annual[annual['year'] == year]
        if selected.empty or not (selected['valid_pixels'].iloc[0] > 0):
            abort(422, description='No mapped coverage for this watershed and year.')
        geometry = get_geometry(watershed_id)
        if geometry is None:
            abort(404)
        try:
            result = make_geotiff(ACI_RASTERS[year], geometry, palette, watershed_id, year)
        except ValueError as exc:
            abort(422, description=str(exc))
        return send_file(
            BytesIO(result), mimetype='image/tiff', as_attachment=True,
            download_name=f'{watershed_id}_ACI_{year}.tif', max_age=0
        )


def build_download_panel(watershed_id):
    if not watershed_id:
        return html.Div()
    annual = get_annual(watershed_id)
    base = f'/exports/agriculture/{watershed_id}'
    style = {'display': 'block', 'margin': '8px 0', 'color': '#26704b'}
    links = [
        html.A('Annual watershed statistics (CSV)', href=f'{base}/summary.csv', style=style),
        html.A('Class statistics, all mapped classes (CSV)', href=f'{base}/classes.csv', style=style),
        html.A('Annual change indicators (CSV)', href=f'{base}/change.csv', style=style)
    ]
    for row in annual.itertuples():
        if row.year not in ACI_RASTERS:
            continue
        if row.valid_pixels > 0:
            links.append(html.A(f'ACI {row.year} — clipped 30 m GeoTIFF',
                                href=f'{base}/{row.year}.tif', target='_blank', style=style))
        else:
            links.append(html.P(f'ACI {row.year}: no valid mapped coverage',
                                style={'fontSize': '12px', 'color': '#718078'}))
    return html.Div([
        html.Hr(), html.H4('Download watershed data'), *links,
        html.Small('CSV: all imported years; class rows represent detected classes only. '
                   'Blank values mean unavailable. Change CSV includes comparison quality flags; '
                   'filter before comparing. GeoTIFF: native class codes; 0 = NoData. '
                   'Local export limit: 50 million bounding-box pixels. Source: AAFC ACI.')
    ])


def crop_differences(classes, start=2024, end=2025):
    # Call only after confirming valid, near-complete coverage in both years.
    crops = classes[(classes['landcover_group'] == 'Agriculture') &
                    classes['year'].isin([start, end])]
    if crops.empty:
        return pd.DataFrame(columns=['class_name', 'change_ha'])
    pivot = crops.pivot(index=['class_code', 'class_name'], columns='year', values='area_ha')
    pivot = pivot.reindex(columns=[start, end]).fillna(0)
    result = (pivot[end] - pivot[start]).rename('change_ha').reset_index()
    return result.loc[result['change_ha'].abs().sort_values(ascending=False).index]


def build_change_panel(watershed_id):
    if not watershed_id:
        return html.Div([html.H3('Agricultural Change | 2024–2025'),
                         html.P('Select a watershed to inspect its changes.')])
    annual = get_annual(watershed_id)
    if annual.empty:
        return html.P('Watershed statistics unavailable.')
    selected = annual.set_index('year').reindex([2024, 2025])
    good = (selected['coverage_percent'].ge(99) & selected['valid_pixels'].gt(0) &
            selected['agricultural_percent'].notna()).all()
    def fmt(value, suffix):
        return 'Unavailable' if pd.isna(value) else f'{value:,.2f}{suffix}'
    items = [html.H3(str(annual['watershed_name'].iloc[0])),
             html.H4('Agricultural Change | 2024–2025')]
    for year, row in selected.iterrows():
        items.append(html.P(f'{year}: agriculture {fmt(row.agricultural_percent, "%")}; '
                            f'valid coverage {fmt(row.coverage_percent, "%")}'))
    if not good:
        items.append(html.P('Change indicators withheld: both years must have at least 99% valid coverage.',
                            style={'color': '#b58232'}))
        return html.Div(items)
    delta_pp = selected.loc[2025, 'agricultural_percent'] - selected.loc[2024, 'agricultural_percent']
    delta_ha = selected.loc[2025, 'agricultural_area_ha'] - selected.loc[2024, 'agricultural_area_ha']
    items.extend([
        html.Small('Mapped agricultural composition change'), html.H2(f'{delta_pp:+.2f} pp'),
        html.Small('Mapped agricultural area change'), html.H2(f'{delta_ha:+,.2f} ha')
    ])
    fig = go.Figure(go.Bar(x=['2024', '2025'], y=selected['agricultural_percent'].tolist(),
                           marker_color='#397b57'))
    fig.update_layout(template='plotly_white', height=240, margin=dict(l=45,r=10,t=10,b=35),
                      yaxis=dict(title='Agriculture (%)', range=[0,100]), xaxis_type='category')
    items.append(dcc.Graph(figure=fig, config={'displayModeBar': False}))
    changes = crop_differences(get_classes(watershed_id)).head(8).iloc[::-1]
    items.append(html.H4('Largest mapped crop-area differences'))
    if changes.empty:
        items.append(html.P('No mapped agricultural classes in either year.'))
    else:
        fig = go.Figure(go.Bar(x=changes['change_ha'].tolist(), y=changes['class_name'].tolist(),
                               orientation='h', marker_color=['#397b57' if v >= 0 else '#a43f35'
                                                             for v in changes['change_ha']]))
        fig.update_layout(template='plotly_white', height=320, margin=dict(l=10,r=10,t=10,b=45),
                          xaxis_title='Change (ha)', yaxis=dict(automargin=True))
        items.append(dcc.Graph(figure=fig, config={'displayModeBar': False}))
    items.append(html.Small('Preliminary annual differences, not verified crop transitions. '
                            'Even near-complete coverage may differ between years.'))
    return html.Div(items)
