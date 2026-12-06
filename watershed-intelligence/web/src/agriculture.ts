import * as L from 'leaflet';
import type { FeatureCollection } from 'geojson';
import './agriculture.css';
import { reconstructRaster } from './raster_engine';

export type WorkspaceMode = 'explorer' | 'agriculture' | 'agricultural-change';
type Row = Record<string, any>;
type Product = { watershed: Row; annual: Row[]; classes: Row[]; changes: Row[] };
const BASE = import.meta.env.BASE_URL;
const bins = [
    { label: '≤ −5 pp', color: '#a43f35' },
    { label: '−5 < change < −1 pp', color: '#e09a82' },
    { label: '−1 to +1 pp (inclusive)', color: '#f2eddb' },
    { label: '+1 < change < +5 pp', color: '#9cc39b' },
    { label: '≥ +5 pp', color: '#236640' },
    { label: 'Insufficient comparable coverage', color: '#a6adb4' }
];
const esc = (v: unknown) => String(v ?? 'Unavailable').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const fmt = (v: unknown, digits = 2) => num(v) ? v.toLocaleString('en-CA', { minimumFractionDigits: digits, maximumFractionDigits: digits }) : 'Unavailable';
const unit = (v: unknown, u: string, signed = false) => num(v) ? `${signed && v > 0 ? '+' : ''}${fmt(v)} ${u}` : 'Unavailable';
function bin(r?: Row) {
    const v = r?.agricultural_change_pp;
    if (r?.comparison_quality !== 'near_complete_both_years' || !num(v)) return 5;
    return v <= -5 ? 0 : v < -1 ? 1 : v <= 1 ? 2 : v < 5 ? 3 : 4;
}
async function get<T>(path: string): Promise<T> {
    const res = await fetch(`${BASE}data/agriculture/${path}`);
    if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
    return res.json() as Promise<T>;
}
function csvCell(v: unknown) {
    if (v == null) return '';
    let s = String(v);
    // Protect spreadsheet applications from formula-like text values.
    if (typeof v === 'string' && /^[\s]*[=+\-@]/.test(s)) s = "'" + s;
    return '"' + s.replace(/"/g, '""') + '"';
}
function downloadCsv(rows: Row[], filename: string) {
    if (!rows.length) return;
    const keys = Array.from(new Set(rows.flatMap(r => Object.keys(r))));
    const csv = [keys.map(csvCell).join(','), ...rows.map(r => keys.map(k => csvCell(r[k])).join(','))].join('\r\n');
    const url = URL.createObjectURL(new Blob(['\uFEFF', csv], {type:'text/csv;charset=utf-8'}));
    const a = document.createElement('a'); a.href = url; a.download = filename;
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const metric = (label: string, value: string) => `<div class="ag-metric"><small>${esc(label)}</small><strong>${esc(value)}</strong></div>`;
function bars(rows: {name: string; value: number; color?: string; label: string}[]) {
    if (!rows.length) return '<p>No mapped classes available.</p>';
    const max = Math.max(...rows.map(r => Math.abs(r.value)), 1e-9);
    return `<div class="ag-bars">${rows.map(r => `<div class="ag-bar"><div><span>${esc(r.name)}</span><b>${esc(r.label)}</b></div><div class="ag-track"><i style="width:${Math.abs(r.value)/max*100}%;background:${r.color && /^#[0-9a-f]{6}$/i.test(r.color) ? r.color : r.value < 0 ? '#a43f35' : '#397b57'}"></i></div></div>`).join('')}</div>`;
}
const landColors: Record<string,string> = {
    Agriculture:'#d4ad52', Forest:'#286b43', Water:'#4e91bc',
    'Urban/developed':'#85848b', Wetland:'#71a8a1', Peatland:'#96754f',
    Grassland:'#a3b86e', Shrubland:'#78956d', 'Burnt area':'#b7664c',
    'Barren land':'#c7bba4', Unassigned:'#a6adb4'
};
function compositionDonut(rows: {name:string; value:number; label:string}[]) {
    const valid = rows.filter(r=>num(r.value) && r.value>0);
    const total = valid.reduce((n,r)=>n+r.value,0);
    if(!total) return '<p>No valid mapped landscape composition available.</p>';
    let offset=0;
    const slices=valid.map(r=>{
        const start=offset; offset+=r.value/total*100;
        return `<circle cx="100" cy="100" r="76" pathLength="100" fill="none" stroke="${landColors[r.name]??'#a6adb4'}" stroke-width="30" stroke-dasharray="${r.value/total*100} ${100-r.value/total*100}" stroke-dashoffset="${-start}" transform="rotate(-90 100 100)"><title>${esc(r.name)}: ${esc(r.label)} (${esc(unit(r.value,'ha'))})</title></circle>`;
    }).join('');
    return `<div class="ag-donut"><svg viewBox="0 0 200 200" role="img" aria-label="Landscape composition by valid mapped area">${slices}<text x="100" y="96" text-anchor="middle" class="ag-donut-value">${esc(fmt(total,0))}</text><text x="100" y="114" text-anchor="middle" class="ag-donut-label">mapped ha</text></svg><div class="ag-donut-legend">${valid.map(r=>`<div class="ag-legend"><i style="background:${landColors[r.name]??'#a6adb4'}"></i><span>${esc(r.name)}</span><b>${esc(r.label)}</b></div>`).join('')}</div></div><p>Share of valid mapped area.</p>`;
}

function annualPanel(p: Product, year: number) {
    const a = p.annual.find(r => r.year === year);
    if (!a) return '<p>No annual record available.</p>';
    const has = num(a.valid_pixels) && a.valid_pixels > 0;
    const classes = p.classes.filter(r => r.year === year);
    const groups = new Map<string, number>();
    for (const r of classes) if (num(r.area_ha)) groups.set(r.landcover_group, (groups.get(r.landcover_group) ?? 0) + r.area_ha);
    const land = [...groups].sort((a,b) => b[1]-a[1]).map(([name,area]) => ({name, value: area, label: unit(num(a.valid_area_ha) && a.valid_area_ha > 0 ? area/a.valid_area_ha*100 : null,'%')}));
    const crops = classes.filter(r => r.landcover_group === 'Agriculture' && num(r.area_ha)).sort((a,b)=>b.area_ha-a.area_ha).slice(0,8).map(r=>({name:r.class_name,value:r.area_ha,color:'#'+String(r.rgb_hex).replace(/^#/,''),label:unit(num(a.agricultural_area_ha) && a.agricultural_area_ha>0 ? r.area_ha/a.agricultural_area_ha*100:null,'%')}));
    const history = p.annual.map(r=>`<tr><td>${esc(r.year)}</td><td>${esc(unit(r.agricultural_percent,'%'))}</td><td>${esc(unit(r.coverage_percent,'%'))}</td></tr>`).join('');
    const topCodes = new Map<number, {name:string; total:number}>();
    for (const r of p.classes.filter(r=>r.landcover_group==='Agriculture' && num(r.area_ha))) { const prev=topCodes.get(r.class_code); topCodes.set(r.class_code,{name:r.class_name,total:(prev?.total??0)+r.area_ha}); }
    const years = p.annual.map(r=>r.year);
    const cropHistory = [...topCodes].sort((a,b)=>b[1].total-a[1].total).slice(0,5).map(([code,c])=>`<tr><td>${esc(c.name)}</td>${years.map(y=>{const s=p.annual.find(r=>r.year===y); const r=p.classes.find(r=>r.year===y&&r.class_code===code); return `<td>${esc(unit(s && num(s.agricultural_area_ha)&&s.agricultural_area_ha>0 ? (r?.area_ha??0)/s.agricultural_area_ha*100:null,'%'))}</td>`;}).join('')}</tr>`).join('');
    return `<h3>Agricultural landscape · ${year}</h3><div class="ag-metrics">${metric('Agriculture',unit(a.agricultural_percent,'%'))}${metric('Forest',unit(a.forest_percent,'%'))}${metric('Mapped agriculture',unit(a.agricultural_area_ha,'ha'))}${metric('Raster coverage',unit(a.coverage_percent,'%'))}</div>
    ${!has ? '<div class="quality-warning">No valid raster observations for this year.</div>' : num(a.coverage_percent)&&a.coverage_percent<99 ? '<div class="quality-warning">Partial coverage: percentages describe valid mapped area, not the entire watershed.</div>' : ''}
    <h4>Landscape composition</h4>${compositionDonut(land)}<h4>Dominant agricultural classes</h4><p>Share of mapped agricultural area.</p>${bars(crops)}
    <h4>Annual agricultural history</h4><table class="ag-table"><thead><tr><th>Year</th><th>Agriculture</th><th>Coverage</th></tr></thead><tbody>${history}</tbody></table>
    <h4>Historical crop composition</h4><p>Top five classes by combined mapped area; share of mapped agriculture.</p>${cropHistory?`<table class="ag-table"><thead><tr><th>Class</th>${years.map(y=>`<th>${esc(y)}</th>`).join('')}</tr></thead><tbody>${cropHistory}</tbody></table>`:'<p>No mapped agriculture available.</p>'}`;
}
function changePanel(p: Product) {
    const a = p.annual.find(r=>r.year===2024), b = p.annual.find(r=>r.year===2025), c = p.changes.find(r=>r.year===2025);
    const eligible = c?.comparison_quality === 'near_complete_both_years' && num(c.agricultural_change_pp);
    const groups = new Map<number,{name:string; old:number; next:number}>();
    if (eligible) for (const r of p.classes.filter(r=>r.landcover_group==='Agriculture' && (r.year===2024||r.year===2025))) {
        const e=groups.get(r.class_code)??{name:r.class_name,old:0,next:0}; if(r.year===2024)e.old+=r.area_ha; else e.next+=r.area_ha; groups.set(r.class_code,e);
    }
    const diffs = [...groups.values()].map(r=>({name:r.name,value:r.next-r.old,label:unit(r.next-r.old,'ha',true)})).sort((a,b)=>Math.abs(b.value)-Math.abs(a.value)).slice(0,8);
    return `<h3>Agricultural change · 2024–2025</h3><div class="ag-metrics">${metric('Agriculture 2024',unit(a?.agricultural_percent,'%'))}${metric('Agriculture 2025',unit(b?.agricultural_percent,'%'))}${metric('Composition change',unit(eligible?c?.agricultural_change_pp:null,'pp',true))}${metric('Mapped area change',unit(eligible?c?.agricultural_change_ha:null,'ha',true))}${metric('Coverage 2024',unit(a?.coverage_percent,'%'))}${metric('Coverage 2025',unit(b?.coverage_percent,'%'))}</div>
    ${eligible?`<h4>Largest mapped crop-area differences</h4>${bars(diffs)}`:'<div class="quality-warning">Change indicators withheld: both years must have at least 99% coverage and valid observations.</div>'}
    <p>Differences in annual classifications are not confirmed land-use conversions. Comparisons use annual valid mapped areas, not a pixel-matched common footprint.</p>`;
}
export function setupAgriculture(map: L.Map, quaternary: FeatureCollection, onSelect: (id:string)=>void, onMode: (mode:WorkspaceMode)=>void, initialId = '') {
    let mode: WorkspaceMode = 'explorer', id = initialId, year = 2025, serial = 0;
    let changeLayer: L.GeoJSON | undefined;
    let rasterLayer: L.ImageOverlay | undefined;
    let rasterRequest=0;
    let showRaster=true;
    map.createPane('agRasterPane');
    map.getPane('agRasterPane')!.style.zIndex='405';
    map.getPane('agRasterPane')!.style.pointerEvents='none';
    let rasterAbort: AbortController | undefined;
    let rasterUrls: string[] = [];
    function removeRaster() {
        rasterAbort?.abort();
        if(rasterLayer){map.removeLayer(rasterLayer);rasterLayer=undefined;}
        rasterUrls.forEach(url=>URL.revokeObjectURL(url)); rasterUrls=[];
    }
    async function refreshRaster() {
        const request=++rasterRequest;
        removeRaster();
        const statusNodes=['ag-raster-status','ag-raster-panel-status'].map(key=>document.getElementById(key)).filter((e):e is HTMLElement=>e!==null);
        const links=['ag-raster-download','ag-raster-panel-download'].map(key=>document.getElementById(key) as HTMLAnchorElement|null).filter((e):e is HTMLAnchorElement=>e!==null);
        const setStatus=(message:string)=>{if(request===rasterRequest)statusNodes.forEach(e=>e.textContent=message);};
        const legend=document.getElementById('ag-raster-legend');
        links.forEach(link=>{link.hidden=true;link.removeAttribute('href');});
        legend?.replaceChildren();
        if(mode!=='agriculture')return;
        if(!id){setStatus('Select a watershed to view its raster.');return;}
        const requestedId=id, requestedYear=year;
        const controller=new AbortController();rasterAbort=controller;
        setStatus('Preparing native-grid crop inventory…');
        try {
            const product=cache.get(requestedId)??await get<Product>(`watersheds/${encodeURIComponent(requestedId)}.json`);
            if(request!==rasterRequest)return;
            cache.set(requestedId,product);
            const annual=product.annual.find(r=>r.year===requestedYear);
            if(!annual?.valid_pixels){setStatus('No valid crop inventory observations for this watershed and year.');return;}
            if(legend)for(const row of product.classes.filter(r=>r.year===requestedYear)){
                const item=document.createElement('div');item.className='ag-legend';
                const swatch=document.createElement('i');const color='#'+String(row.rgb_hex).replace(/^#/,'');
                if(/^#[0-9a-f]{6}$/i.test(color))swatch.style.backgroundColor=color;
                const name=document.createElement('span');name.textContent=`${row.class_code} · ${row.class_name}`;
                item.append(swatch,name);legend.append(item);
            }
            const result=await reconstructRaster(requestedId,requestedYear,product.classes,annual.valid_pixels,showRaster,controller.signal,setStatus);
            if(request!==rasterRequest)return;
            const tifUrl=URL.createObjectURL(result.blob);rasterUrls.push(tifUrl);
            links.forEach(link=>{link.href=tifUrl;link.download=`${requestedId}_${requestedYear}.tif`;link.textContent=`↓ Download ${requestedYear} GeoTIFF`;link.hidden=false;});
            setStatus(`${result.validPixels.toLocaleString()} validated pixels · 30 m · EPSG:10820 · ${(result.blob.size/1048576).toFixed(2)} MiB uncompressed. Map preview is resampled.`);
            if(result.preview&&result.bounds){const previewUrl=URL.createObjectURL(result.preview);rasterUrls.push(previewUrl);rasterLayer=L.imageOverlay(previewUrl,result.bounds,{pane:'agRasterPane',interactive:false,opacity:.85});rasterLayer.on('error',()=>setStatus('Native GeoTIFF is ready; map preview could not be displayed.'));rasterLayer.addTo(map);}
        } catch(err){if(request===rasterRequest&&!controller.signal.aborted){console.error(err);setStatus(`Raster unavailable: ${err instanceof Error?err.message:String(err)}`);}}
    }
    let changeData: Promise<Row[]> | undefined;
    const cache = new Map<string, Product>();
    const sidebar = document.querySelector('.sidebar')!;
    const controls = document.createElement('section'); controls.id = 'agriculture-controls'; controls.hidden = true;
    sidebar.insertBefore(controls, document.getElementById('reset-map'));
    const panel = document.createElement('section'); panel.id='agriculture-analysis'; panel.hidden=true;
    const rasterPanel = document.createElement('section');
    rasterPanel.id = 'ag-raster-panel'; rasterPanel.hidden = true;
    rasterPanel.innerHTML = '<h4>Native-resolution raster</h4><p id="ag-raster-panel-status" role="status"></p><a id="ag-raster-panel-download" class="control-button ag-raster-link" hidden>Download GeoTIFF</a>';
    document.querySelector('.analytics-panel')!.append(panel, rasterPanel);
    const buttons = [...document.querySelectorAll<HTMLButtonElement>('.workspace-navigation .workspace-tab')];
    const modes: WorkspaceMode[] = ['explorer','agriculture','agricultural-change'];
    map.createPane('agChangePane'); map.getPane('agChangePane')!.style.zIndex='430';
    const toggle = (name:string, disabled:boolean) => { const e=document.getElementById(name) as HTMLInputElement|null; if(e)e.disabled=disabled; };
    async function render() {
        const request = ++serial;
        panel.hidden = mode==='explorer';
        panel.replaceChildren();
        if (mode==='explorer') return;
        if (!id) { panel.textContent='Select a watershed to explore agricultural data.'; return; }
        const requestedId=id;
        panel.textContent='Loading agricultural statistics…';
        try {
            let product=cache.get(requestedId);
            if(!product) { product=await get<Product>(`watersheds/${encodeURIComponent(requestedId)}.json`); cache.set(requestedId,product); }
            if(request!==serial)return;
            panel.innerHTML=(mode==='agriculture'?annualPanel(product,year):changePanel(product))+'<h4>Download watershed data</h4><div class="ag-downloads"></div><p>Source: AAFC Annual Crop Inventory. Native-resolution GeoTIFFs are reconstructed from the annual raster grid and validated watershed masks. Map previews are resampled for display. Large exports are subject to a browser memory limit.</p>';
            const downloads=panel.querySelector('.ag-downloads')!;
            for(const [label,rows,suffix] of [['Annual summaries',product.annual,'summary'],['Class statistics',product.classes,'classes'],['Change indicators',product.changes,'change']] as [string,Row[],string][]) {
                const b=document.createElement('button'); b.className='control-button'; b.textContent=`↓ ${label} · CSV`; b.disabled=!rows.length; b.addEventListener('click',()=>downloadCsv(rows,`${requestedId}_${suffix}.csv`)); downloads.append(b);
            }
        } catch(err) { if(request===serial){console.error(err);panel.textContent='Unable to load agricultural data. Check the published watershed JSON file.';} }
    }
    async function showChange() {
        controls.innerHTML='<div class="control-heading">AGRICULTURAL CHANGE</div><p>Loading 2024–2025 comparisons…</p>';
        try {
            changeData ??= get<Row[]>('change_overview.json').catch(e=>{changeData=undefined;throw e;});
            const rows=await changeData;
            if(mode!=='agricultural-change')return;
            const byId=new Map(rows.map(r=>[r.watershed_id,r]));
            const counts=Array(6).fill(0) as number[];
            for(const f of quaternary.features) counts[bin(byId.get(f.properties?.watershed_id))]++;
            if(!changeLayer) changeLayer=L.geoJSON(quaternary,{pane:'agChangePane',style:f=>({color:'#fff',weight:.6,fillOpacity:.8,fillColor:bins[bin(byId.get(f?.properties?.watershed_id))].color}),onEachFeature:(f,l)=>{const p=f.properties!;l.on('click',()=>onSelect(p.watershed_id));const tip=document.createElement('span'); const r=byId.get(p.watershed_id); tip.textContent=`${p.watershed_name}: ${bin(r)===5?'insufficient coverage':unit(r?.agricultural_change_pp,'pp',true)}`;l.bindTooltip(tip);}});
            changeLayer.addTo(map);
            controls.innerHTML=`<div class="control-heading">AGRICULTURAL CHANGE</div><h3>2024–2025</h3><p>Change in mapped agricultural share (percentage points).</p>${bins.map((b,i)=>`<div class="ag-legend"><i style="background:${b.color}"></i><span>${esc(b.label)}</span><b>${counts[i].toLocaleString()}</b></div>`).join('')}<p><strong>${(quaternary.features.length-counts[5]).toLocaleString()} of ${quaternary.features.length.toLocaleString()} watersheds</strong> meet the coverage criterion.</p><p>Classes are cartographic thresholds, not statistical significance.</p>`;
        } catch(err){if(mode==='agricultural-change'){console.error(err);controls.textContent='Unable to load change overview.';}}
    }
    function switchMode(next: WorkspaceMode) {
        mode=next;
        rasterPanel.hidden = mode !== 'agriculture';
        ++rasterRequest; removeRaster();
        buttons.forEach((b,i)=>{b.classList.toggle('active',modes[i]===mode);b.setAttribute('aria-pressed',String(modes[i]===mode));});
        if(changeLayer)map.removeLayer(changeLayer);
        toggle('tertiary-toggle',mode==='agricultural-change');toggle('quaternary-toggle',mode==='agricultural-change');
        onMode(mode);
        controls.hidden=mode==='explorer'; controls.replaceChildren();
        if(mode==='agriculture') {
            controls.innerHTML='<div class="control-heading">CROP INVENTORY</div><label for="ag-year">Inventory year</label><select id="ag-year"><option value="2024">2024</option><option value="2025">2025</option></select><label class="checkbox-label"><input type="checkbox" id="ag-raster-toggle" checked> Show crop inventory</label><p id="ag-raster-status"></p><a id="ag-raster-download" class="control-button ag-raster-link" hidden>↓ Download native GeoTIFF</a><details><summary>Crop classification legend</summary><div id="ag-raster-legend"></div></details>';
            const select=controls.querySelector<HTMLSelectElement>('#ag-year')!;select.value=String(year);select.addEventListener('change',()=>{year=Number(select.value);void render();void refreshRaster();});
            const rasterToggle=controls.querySelector<HTMLInputElement>('#ag-raster-toggle')!;rasterToggle.checked=showRaster;rasterToggle.addEventListener('change',()=>{showRaster=rasterToggle.checked;void refreshRaster();});
            void refreshRaster();
        } else if(mode==='agricultural-change') void showChange();
        void render();
    }
    buttons.forEach((b,i)=>{if(!modes[i])return;b.disabled=false;b.addEventListener('click',()=>switchMode(modes[i]));});
    switchMode('explorer');
    return {select(next:string){id=next;void render();void refreshRaster();}};
}
