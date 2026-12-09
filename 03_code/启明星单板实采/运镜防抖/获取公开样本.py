"""Download selected members of the authors' GoPro-IMU ZIP without storing the full video collection."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import binascii
import struct
import zlib
from zipfile import ZipFile
import requests

URL = "https://www.cvl.isy.liu.se/research/datasets/gopro-imu-dataset/gopro-imu-dataset.zip"
DEST = Path(__file__).resolve().parent / "公开数据" / "GoPro-IMU"


def get_range(byte_range):
    last = None
    for host in (URL, URL.replace("www.cvl.", "cvl."), "https://zenodo.org/records/19608739/files/gopro-imu_dataset.zip?download=1"):
        try:
            with requests.get(host,headers={"Range":"bytes="+byte_range,"Accept-Encoding":"identity"},
                              stream=True,timeout=(12,50)) as r:
                r.raise_for_status()
                if r.status_code!=206:
                    raise ValueError("The source did not return the requested partial content")
                bounds,total=r.headers["Content-Range"].split(" ")[1].split("/")
                start,end=map(int,bounds.split("-")); total=int(total)
                if byte_range.startswith("-"):
                    expected=(max(0,total-int(byte_range[1:])),total-1)
                else:
                    a,b=byte_range.split("-");expected=int(a),min(total-1,int(b))
                if (start,end)!=expected:raise ValueError(f"Range mismatch: {bounds}")
                data=r.content
                if len(data)!=end-start+1:raise ValueError("Incomplete partial download")
                return start,data,total
        except (requests.RequestException,ValueError) as err:last=err
    raise RuntimeError(f"Could not read range {byte_range}") from last


def directory():
    start,tail,_=get_range("-65536")
    end=tail.rfind(b"PK\x05\x06"); e=struct.unpack_from("<4s4H2IH",tail,end)
    pos=e[6]-start
    if pos<0:raise ValueError("ZIP central directory exceeds tail window")
    entries={}
    for _ in range(e[4]):
        c=struct.unpack_from("<4s6H3I5H2I",tail,pos)
        if c[0]!=b"PK\x01\x02":raise ValueError("Invalid ZIP index")
        name=tail[pos+46:pos+46+c[10]].decode("utf-8")
        entries[name]=(c[4],c[7],c[8],c[9],c[16])
        pos+=46+sum(c[10:13])
    return entries


def fetch(member):
    name,(codec,crc,compressed,size,offset)=member
    rel=Path(name).relative_to("gopro-imu-dataset")
    if rel.is_absolute() or ".." in rel.parts:raise ValueError(name)
    out=DEST/rel
    if out.is_file() and out.stat().st_size==size and binascii.crc32(out.read_bytes())==crc:return
    # Include the local filename and extra field. Video payloads use bounded chunks.
    small=compressed<4*1024*1024
    _,prefix,_=get_range(f"{offset}-{offset+(compressed+511 if small else 29)}")
    header=prefix[:30]
    sig,_,_,_,_,_,_,_,_,fn,extra=struct.unpack("<4s5H3I2H",header)
    if sig!=b"PK\x03\x04":raise ValueError(name)
    at=offset+30+fn+extra
    step=4*1024*1024
    chunks=[f"{lo}-{min(lo+step,at+compressed)-1}" for lo in range(at,at+compressed,step)]
    if small and len(prefix)>=30+fn+extra+compressed:
        blob=prefix[30+fn+extra:30+fn+extra+compressed]
    else:
        with ThreadPoolExecutor(max_workers=min(4,len(chunks))) as workers:
            blob=b"".join(q[1] for q in workers.map(get_range,chunks))
    if codec==8:blob=zlib.decompress(blob,-15)
    elif codec!=0:raise ValueError("Unknown ZIP compression")
    if len(blob)!=size or binascii.crc32(blob)!=crc:raise ValueError("Incomplete ZIP member "+name)
    out.parent.mkdir(parents=True,exist_ok=True);temp=out.with_suffix(out.suffix+".part");temp.write_bytes(blob);temp.replace(out)
    print(rel.as_posix(),size,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--video",choices=["playground1","playground3","barn3","rccar_barn1","apple3"]);ap.add_argument("--list",action="store_true")
    ap.add_argument("--archive",type=Path,help="Use the upstream ZIP already downloaded to disk")
    ap.add_argument("--gpmf",action="store_true",help="Fetch the two original GoPro sample MP4s and upstream attribution files")
    args=ap.parse_args()
    def selected_name(n):return n.endswith((".h5",".yml",".txt")) or (args.video and n.endswith("/"+args.video+"/video.mp4"))
    if args.gpmf:
        directory_gpmf=DEST.parent/"GoPro-GPMF";directory_gpmf.mkdir(parents=True,exist_ok=True)
        for name in ("samples/hero5.mp4","samples/hero6.mp4","samples/SAMPLES.md","LICENSE.txt","AUTHORS.md"):
            r=requests.get("https://raw.githubusercontent.com/gopro/gpmf-parser/main/"+name,timeout=(12,45))
            r.raise_for_status();(directory_gpmf/Path(name).name).write_bytes(r.content)
        raise SystemExit(0)
    if args.archive:
        with ZipFile(args.archive) as z:
            for item in z.infolist():
                if args.list:print(item.filename,item.file_size);continue
                if selected_name(item.filename):
                    rel=Path(item.filename).relative_to("gopro-imu-dataset")
                    if ".." in rel.parts or rel.is_absolute():raise ValueError(rel)
                    out=DEST/rel;out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(z.read(item))
        raise SystemExit(0)
    index=directory()
    if args.list:
        for n,e in index.items():print(n,e[3],e[2])
    else:
        selected=[(n,e) for n,e in index.items() if selected_name(n)]
        with ThreadPoolExecutor(max_workers=5) as pool:list(pool.map(fetch,selected))
