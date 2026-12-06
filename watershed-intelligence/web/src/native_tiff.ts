// Minimal little-endian, single-band, uncompressed classic GeoTIFF.
// Native EPSG:10820 grid, pixel-is-area, NoData=0, official palette.
export function nativeTiff(data: Uint8Array, width: number, height: number,
    x: number, y: number, palette: Uint8Array): Blob {
    if (data.length !== width * height || !width || !height || palette.length !== 768)
        throw new Error('Invalid raster dimensions or palette');
    type Tag = { id: number; type: number; count: number; bytes: Uint8Array; offset?: number };
    const tags: Tag[] = [];
    function tag(id: number, type: number, values: number[]) {
        const size = type === 3 ? 2 : type === 4 ? 4 : type === 12 ? 8 : 1;
        const bytes = new Uint8Array(values.length * size); const v = new DataView(bytes.buffer);
        values.forEach((n, i) => { if (type === 3) v.setUint16(i*size,n,true); else if (type === 4) v.setUint32(i*size,n,true); else if (type === 12) v.setFloat64(i*size,n,true); else bytes[i]=n; });
        tags.push({id,type,count:values.length,bytes});
    }
    tag(256,4,[width]); tag(257,4,[height]); tag(258,3,[8]);
    tag(259,3,[1]); tag(262,3,[3]); tag(273,4,[0]); tag(277,3,[1]);
    tag(278,4,[height]); tag(279,4,[data.length]); tag(284,3,[1]); tag(339,3,[1]);
    const colors: number[] = [];
    for (let channel=0; channel<3; channel++) for(let i=0;i<256;i++) colors.push(palette[i*3+channel]*257);
    tag(320,3,colors);
    tag(33550,12,[30,30,0]); tag(33922,12,[0,0,0,x,y,0]);
    tag(34735,3,[1,1,0,5,1024,0,1,1,1025,0,1,1,2048,0,1,4326,3072,0,1,10820,3076,0,1,9001]);
    tag(42113,2,[48,0]);
    tags.sort((a,b)=>a.id-b.id);
    let end = 8+2+tags.length*12+4;
    for(const t of tags) if(t.bytes.length>4){end=(end+7)&~7;t.offset=end;end+=t.bytes.length;}
    end=(end+7)&~7;
    new DataView(tags.find(t=>t.id===273)!.bytes.buffer).setUint32(0,end,true);
    const header = new Uint8Array(end); const v = new DataView(header.buffer);
    header[0]=73;header[1]=73;v.setUint16(2,42,true);v.setUint32(4,8,true);v.setUint16(8,tags.length,true);
    tags.forEach((t,i)=>{const p=10+i*12;v.setUint16(p,t.id,true);v.setUint16(p+2,t.type,true);v.setUint32(p+4,t.count,true);if(t.offset!==undefined){v.setUint32(p+8,t.offset,true);header.set(t.bytes,t.offset);}else header.set(t.bytes,p+8);});
    // ArrayBuffer-backed copies make Blob typing compatible with recent TypeScript.
    return new Blob([header.buffer, new Uint8Array(data).buffer],{type:'image/tiff'});
}
