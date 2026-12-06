import { fromArrayBuffer } from 'geotiff';
import proj4 from 'proj4';
import { nativeTiff } from './native_tiff';

const BASE = import.meta.env.BASE_URL;
const ACI = '+proj=aea +lat_0=40 +lon_0=-96 +lat_1=44.75 +lat_2=55.75 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs';
const MAX_PIXELS = 50_000_000;
type Row = Record<string, any>;
type Part = {filename:string; tile_row:number;tile_col:number;row_offset:number;col_offset:number;width:number;height:number};
type Grid = {width:number;height:number;transform:number[];partition_size:number;partitions:Part[];crs_wkt:string};
type Masks = {reference_grid:{width:number;height:number;transform:number[];crs_wkt:string};year_offsets:Record<string,{row:number;column:number}>;watersheds:Record<string,{filename:string;run_count:number;window:{row:number;column:number;width:number;height:number};valid_pixels:Record<string,number>}>};
export type RasterResult = { blob:Blob; preview?:Blob; bounds?:[[number,number],[number,number]]; validPixels:number; width:number;height:number; partitions:number };
const pause=()=>new Promise<void>(resolve=>setTimeout(resolve,0));
function check(signal:AbortSignal){if(signal.aborted)throw new DOMException('Cancelled','AbortError');}
async function response(path:string, signal:AbortSignal){
    const r=await fetch(`${BASE}data/${path}`,{signal});
    if(!r.ok||r.headers.get('content-type')?.includes('text/html'))throw new Error(`${path}: HTTP ${r.status} or unexpected HTML`);
    return r;
}
async function json<T>(path:string,signal:AbortSignal):Promise<T>{return (await response(path,signal)).json();}
function previewBounds(x:number,y:number,w:number,h:number,forward:ReturnType<typeof proj4>){
    let minx=Infinity,miny=Infinity,maxx=-Infinity,maxy=-Infinity;
    for(let i=0;i<=64;i++){
        const t=i/64;
        for(const xy of [[x+w*30*t,y],[x+w*30*t,y-h*30],[x,y-h*30*t],[x+w*30,y-h*30*t]]){
            const p=forward.forward(xy); minx=Math.min(minx,p[0]);maxx=Math.max(maxx,p[0]);miny=Math.min(miny,p[1]);maxy=Math.max(maxy,p[1]);
        }
    }
    return [minx,miny,maxx,maxy];
}
async function makePreview(data:Uint8Array,w:number,h:number,x:number,y:number,palette:Uint8Array,signal:AbortSignal){
    const projection=proj4(ACI,'EPSG:3857');
    const [left,bottom,right,top]=previewBounds(x,y,w,h,projection);
    const scale=Math.min(1,1000/Math.max((right-left)/30,(top-bottom)/30));
    const width=Math.max(1,Math.ceil((right-left)/30*scale)), height=Math.max(1,Math.ceil((top-bottom)/30*scale));
    const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
    const ctx=canvas.getContext('2d')!;const image=ctx.createImageData(width,height);
    for(let r=0;r<height;r++){
        if(r%32===0){check(signal);await pause();}
        const py=top-(r+.5)*(top-bottom)/height;
        for(let c=0;c<width;c++){
            const [sx,sy]=projection.inverse([left+(c+.5)*(right-left)/width,py]);
            const sr=Math.floor((y-sy)/30),sc=Math.floor((sx-x)/30);
            if(sr<0||sr>=h||sc<0||sc>=w)continue;
            const code=data[sr*w+sc];if(!code)continue;
            const k=(r*width+c)*4;image.data[k]=palette[code*3];image.data[k+1]=palette[code*3+1];image.data[k+2]=palette[code*3+2];image.data[k+3]=255;
        }
    }
    ctx.putImageData(image,0,0);
    const blob=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('Preview encoding failed')),'image/png'));
    const sw=proj4('EPSG:3857','EPSG:4326',[left,bottom]);const ne=proj4('EPSG:3857','EPSG:4326',[right,top]);
    return {preview:blob,bounds:[[sw[1],sw[0]],[ne[1],ne[0]]] as [[number,number],[number,number]]};
}
export async function reconstructRaster(id:string,year:number,classes:Row[],expectedPixels:number,showPreview:boolean,signal:AbortSignal,progress:(message:string)=>void):Promise<RasterResult>{
    if(!Number.isInteger(expectedPixels)||expectedPixels<=0)throw new Error('No valid crop inventory observations in this year');
    if(!/^((quaternary)|(tertiary))_\d+$/.test(id)||![2024,2025].includes(year))throw new Error('Invalid watershed or year');
    const [m,g,lookup]=await Promise.all([json<Masks>('raster_masks/manifest.json',signal),json<Grid>(`raster_grid/${year}/manifest.json`,signal),json<Row[]>('agriculture/crop_classes.json',signal)]);
    const entry=m.watersheds[id], shift=m.year_offsets[String(year)];
    if(!entry||!shift||entry.valid_pixels[String(year)]!==expectedPixels)throw new Error('Mask index does not match annual statistics');
    const [a,b,x0,d,e,y0]=m.reference_grid.transform;
    const [ga,gb,gx,gd,ge,gy]=g.transform;
    if(a!==30||e!==-30||b!==0||d!==0||ga!==a||gb!==b||gd!==d||ge!==e||gx!==x0+30*shift.column||gy!==y0-30*shift.row||g.crs_wkt!==m.reference_grid.crs_wkt)throw new Error('Annual grid alignment or CRS mismatch');
    const r0=Math.max(entry.window.row,shift.row), c0=Math.max(entry.window.column,shift.column);
    const r1=Math.min(entry.window.row+entry.window.height,shift.row+g.height), c1=Math.min(entry.window.column+entry.window.width,shift.column+g.width);
    const h=r1-r0,w=c1-c0;
    if(h<=0||w<=0)throw new Error('Watershed lies outside annual raster extent');
    if(w*h>MAX_PIXELS)throw new Error(`Native export exceeds the browser safety limit (${(w*h/1e6).toFixed(1)} million pixels; limit 50 million). Large-area windowed export is not yet available.`);
    const palette=new Uint8Array(768), valid=new Uint8Array(256);
    for(const row of lookup){const code=Number(row.class_code);const hex=String(row.rgb_hex).replace(/^#/,'');if(!Number.isInteger(code)||code<0||code>255||! /^[0-9a-f]{6}$/i.test(hex))throw new Error('Invalid crop palette');palette.set([parseInt(hex.slice(0,2),16),parseInt(hex.slice(2,4),16),parseInt(hex.slice(4,6),16)],code*3);if(code!==0&&code!==10)valid[code]=1;}
    progress('Loading watershed mask…');
    let raw=await (await response(`raster_masks/${entry.filename}`,signal)).arrayBuffer();
    const magic=new Uint8Array(raw,0,Math.min(raw.byteLength,2));
    if(magic[0]===31&&magic[1]===139){raw=await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();}
    if(raw.byteLength!==entry.run_count*12)throw new Error('Mask byte length mismatch');
    const runs=new DataView(raw); const partSize=g.partition_size;
    const available=new Map(g.partitions.map(p=>[`${p.tile_row}/${p.tile_col}`,p]));
    // One segment contains [local row in annual grid, start column, end column].
    const segments=new Map<string,number[]>();
    for(let i=0;i<entry.run_count;i++){
        if(i%50000===0){check(signal);await pause();}
        const rr=runs.getUint32(i*12,true), cc=runs.getUint32(i*12+4,true), len=runs.getUint32(i*12+8,true);
        if(!len||rr<entry.window.row||rr>=entry.window.row+entry.window.height||cc<entry.window.column||cc+len>entry.window.column+entry.window.width)throw new Error('Invalid mask run');
        if(rr<r0||rr>=r1)continue;
        const ar=rr-shift.row;
        let start=Math.max(cc,c0)-shift.column;const end=Math.min(cc+len,c1)-shift.column;
        while(start<end){const tc=Math.floor(start/partSize),tr=Math.floor(ar/partSize);const stop=Math.min(end,(tc+1)*partSize);const key=`${tr}/${tc}`;
            if(available.has(key)){let list=segments.get(key);if(!list){list=[];segments.set(key,list);}list.push(ar,start,stop);}
            start=stop;
        }
    }
    const output=new Uint8Array(w*h); let count=0;
    for(const [key,list] of segments){
        check(signal); const p=available.get(key)!;
        progress(`Reading raster partition ${++count} of ${segments.size}…`);
        const bytes=await (await response(`raster_grid/${year}/${p.filename}`,signal)).arrayBuffer();
        const tif=await fromArrayBuffer(bytes);const image=await tif.getImage();
        const origin=image.getOrigin(),res=image.getResolution();
        if(image.getWidth()!==p.width||image.getHeight()!==p.height||origin[0]!==gx+p.col_offset*30||origin[1]!==gy-p.row_offset*30||res[0]!==30||res[1]!==-30)throw new Error(`Partition grid mismatch: ${p.filename}`);
        const pixels=await image.readRasters({samples:[0],interleave:true});
        if(!(pixels instanceof Uint8Array))throw new Error('Unexpected partition data type');
        for(let j=0;j<list.length;j+=3){const ar=list[j],start=list[j+1],end=list[j+2];const from=(ar-p.row_offset)*p.width+start-p.col_offset;const to=(ar+shift.row-r0)*w+start+shift.column-c0;output.set(pixels.subarray(from,from+end-start),to);}
        await pause();
    }
    progress('Validating all classification counts…');
    const expected=new Float64Array(256),observed=new Float64Array(256);
    for(const row of classes)if(row.year===year)expected[row.class_code]=row.pixel_count;
    let total=0;
    for(let i=0;i<output.length;i++){const code=output[i];if(code){if(!valid[code])throw new Error(`Unexpected class ${code}`);observed[code]++;total++;}if(i%2_000_000===0){check(signal);await pause();}}
    if(total!==expectedPixels||observed.some((n,i)=>n!==expected[i]))throw new Error('Reconstructed class counts differ from PostgreSQL publication. Export withheld.');
    const x=x0+c0*30,y=y0-r0*30;
    const blob=nativeTiff(output,w,h,x,y,palette);
    progress('Validated native grid; preparing map preview…');
    const preview=showPreview?await makePreview(output,w,h,x,y,palette,signal):{};
    check(signal);
    return {blob,...preview,validPixels:total,width:w,height:h,partitions:segments.size};
}
