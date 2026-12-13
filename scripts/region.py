"""Rebuild Vladivostok canopy windows with GDAL, curl and numpy."""
from osgeo import gdal
import subprocess, tempfile, pathlib, concurrent.futures
gdal.UseExceptions()
def fetch(key,start,end):
    return subprocess.check_output(['curl','-fsSL','--retry','3','--max-time','90','--max-filesize',str(end-start),'-r',f'{start}-{end-1}',f'https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{key}.tif'])
for key,base,y0,y1 in [('130333033',187*64,12008,12032),('130333211',188*64,12032,12040)]:
    with tempfile.NamedTemporaryFile() as f:
        f.write(fetch(key,0,2097152)); f.flush()
        ds=gdal.Open(f.name)
        band=ds.GetRasterBand(1)
        def offset(i):
            return int(band.GetMetadataItem(f'BLOCK_OFFSET_0_{i}','TIFF')) if i<65536 else offset(65535)+int(band.GetMetadataItem('BLOCK_SIZE_0_65535','TIFF'))
        a,b=offset(max(0,(y0-base)*1024-8)),offset(min(65536,(y1-base)*1024+8))
        print(key,b-a,flush=True)
        def part(i):
            j=min(i+4000000,b)
            d=fetch(key,i,j)
            assert len(d)==j-i
            return i,d
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            for i,d in pool.map(part,range(a,b,4000000)):
                f.seek(i); f.write(d)
        f.flush()
        ds=gdal.Open(f.name)
        for y in range(y0,y1):
            row=(y-base)*1024
            buf=ds.ReadAsArray((28380-443*64)*1024-8,max(0,row-8),20*1024+16,1024+min(row,8)+min(64512-row,8))
            path=pathlib.Path('/tmp')/f'heights-{y}'
            path.write_bytes(buf.tobytes())
            print(y,buf.max(),flush=True)
