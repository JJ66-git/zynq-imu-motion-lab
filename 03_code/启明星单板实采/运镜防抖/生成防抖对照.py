"""Build the offline classroom comparison from public recordings. Playback needs only a browser."""
from pathlib import Path
import csv
import json
import subprocess
import sys
from contextlib import contextmanager

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[1]
APP=PROJECT/"可视化"/"手势实验台"
DEST=APP/"防抖素材"
DEPS=PROJECT/"可视化"/".runtime"
if DEPS.is_dir():sys.path.insert(0,str(DEPS))
import cv2
import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.signal import butter,sosfiltfilt,welch
import imageio_ffmpeg

W,H=512,288
CUTOFFS=(0,1.5,.65)
LABELS=("旁路","标准","加强")
SOURCE="https://github.com/gopro/gpmf-parser/blob/main/samples/SAMPLES.md"
LIU="https://www.cvl.isy.liu.se/research/datasets/gopro-imu-dataset/"
FFMPEG=imageio_ffmpeg.get_ffmpeg_exe()


def lowpass(x,t,fc):
    if fc==0:return x.copy()
    y=np.empty_like(x);y[0]=x[0]
    for i,dt in enumerate(np.diff(t),1):
        y[i]=y[i-1]-np.expm1(-2*np.pi*fc*dt)*(x[i]-y[i-1])
    return y


def ac_rms(x,t):
    w=np.diff(t);span=t[-1]-t[0]
    mean=np.sum((x[1:]+x[:-1])*.5*w)/span
    d=x-mean
    return float(np.sqrt(np.sum((d[1:]**2+d[:-1]**2)*.5*w)/span))


def rotation(theta,dx=0.,dy=0.):
    c,s=np.cos(theta),np.sin(theta)
    return np.array([[c,-s,dx],[s,c,dy],[0.,0.,1.]])


@contextmanager
def frames(file,limit=None):
    args=[FFMPEG,"-v","error","-threads","2","-i",str(file),"-map","0:v:0","-vf",f"scale={W}:{H}","-fps_mode","passthrough"]
    if limit:args+=["-frames:v",str(limit)]
    args+=["-threads","1","-f","rawvideo","-pix_fmt","bgr24","pipe:1"]
    proc=subprocess.Popen(args,stdout=subprocess.PIPE)
    def read():
        while True:
            buf=proc.stdout.read(W*H*3)
            if not buf:break
            if len(buf)!=W*H*3:raise ValueError("Incomplete decoded frame")
            yield np.frombuffer(buf,np.uint8).reshape(H,W,3)
    try:yield read()
    finally:
        proc.stdout.close()
        if proc.poll() is None:proc.terminate()
        proc.wait()


def image_step(old,new,old_mask=None,new_mask=None):
    features=cv2.goodFeaturesToTrack(old,240,.018,8,mask=old_mask,blockSize=5)
    if features is None or len(features)<15:return np.full(3,np.nan)
    nxt,ok,_=cv2.calcOpticalFlowPyrLK(old,new,features,None,winSize=(19,19),maxLevel=3)
    back,ok2,_=cv2.calcOpticalFlowPyrLK(new,old,nxt,None,winSize=(19,19),maxLevel=3)
    mask=ok.ravel().astype(bool)&ok2.ravel().astype(bool)&(np.linalg.norm(features-back,axis=2).ravel()<1.2)
    if new_mask is not None:
        xy=np.rint(nxt.reshape(-1,2)).astype(int)
        mask &= (xy[:,0]>=0)&(xy[:,0]<W)&(xy[:,1]>=0)&(xy[:,1]<H)
        good=np.flatnonzero(mask)
        mask[good]&=new_mask[xy[good,1],xy[good,0]]!=0
    if mask.sum()<15:return np.full(3,np.nan)
    a=features[mask].reshape(-1,2)-[W/2,H/2];b=nxt[mask].reshape(-1,2)-[W/2,H/2]
    mat,inliers=cv2.estimateAffinePartial2D(a,b,method=cv2.RANSAC,ransacReprojThreshold=2.1,maxIters=600)
    if mat is None or inliers.sum()<12 or inliers.mean()<.45:return np.full(3,np.nan)
    return np.array([mat[0,2]/W,mat[1,2]/H,np.arctan2(mat[1,0],mat[0,0])])


def optical(file):
    out=[np.zeros(3)]
    with frames(file) as decoded:
        old=cv2.cvtColor(next(decoded),cv2.COLOR_BGR2GRAY)
        for frame in decoded:
            new=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY);out.append(image_step(old,new));old=new
    return np.array(out)


def fit_mapping(t,g,ft,visual,split,*,lags=None):
    angle=cumulative_trapezoid(g,t,axis=0,initial=0)
    def gyro_steps(lag):
        turns=np.column_stack([np.interp(ft+lag,t,a) for a in angle.T])
        return np.vstack((np.zeros(3),np.diff(turns,axis=0)))
    idx=(ft>.4)&(ft<split-.4)&np.isfinite(visual).all(axis=1)
    target=visual[idx]
    if len(target)<40:raise ValueError("Insufficient image correspondences to calibrate")
    scales=np.maximum(np.median(abs(target-np.median(target,axis=0)),axis=0),.001)
    best=None
    for lag in np.arange(-.15,.151,.005) if lags is None else lags:
        gyro=gyro_steps(lag);x=gyro[idx]
        weights=np.ones(len(x));ridge=np.eye(3)*max(1e-9,np.sum(x*x)*.0001)
        for _ in range(4):
            wx=weights[:,None]*x
            m=np.linalg.solve(wx.T@x+ridge,wx.T@target)
            residual=np.sqrt(np.mean(((target-x@m)/scales)**2,axis=1))
            weights=np.minimum(1,1.5/np.maximum(residual,.001))
        loss=np.median(residual)
        if best is None or loss<best[0]:best=loss,float(lag),m,gyro@m
    return best[1:]


def image_jitter(motion,ft,fps):
    ok=np.isfinite(motion).all(axis=1)
    if ok.sum()<.95*len(ok) or not ok[0] or not ok[-1] or len(ok)<3*fps:return None
    # Only bridge isolated failed tracks. Report missing for runs with longer holes.
    holes=np.flatnonzero(ok)
    if np.max(np.diff(holes))>3:return None
    uv=np.column_stack([np.interp(ft,ft[ok],motion[ok,k])*(W,H)[k]*fps for k in range(2)])
    band=sosfiltfilt(butter(2,(2,8),btype="bandpass",fs=fps,output="sos"),uv,axis=0)
    edge=round(fps*.5);return float(np.sqrt(np.mean(np.sum(band[edge:-edge]**2,axis=1))))


def render(file,tag,fps,ft,steps,i0,i1,*,filename=None):
    pt=np.eye(3);paths=[]
    for s in steps:
        pt=rotation(s[2],s[0]*W,s[1]*H)@pt
        paths.append([pt[0,2],pt[1,2],np.arctan2(pt[1,0],pt[0,0])])
    paths=np.array(paths);paths[:,2]=np.unwrap(paths[:,2])
    smooth=[lowpass(paths,ft,v) for v in CUTOFFS]
    name=filename or ("gpmf-"+tag+".mp4");dest=DEST/name
    writer=subprocess.Popen([FFMPEG,"-y","-v","error","-f","rawvideo","-pix_fmt","bgr24","-s",f"{W*3}x{H}","-r",str(fps),"-i","pipe:0","-an","-c:v","libx264","-pix_fmt","yuv420p","-crf","21","-preset","veryfast","-movflags","+faststart",str(dest)],stdin=subprocess.PIPE)
    origin=rotation(0,W/2,H/2);inv_origin=np.linalg.inv(origin)
    masks=[];old=[None]*3;old_mask=None;measures=[[] for _ in CUTOFFS]
    cropx,cropy=round(W*.10),round(H*.10)
    def crop(im):return cv2.resize(im[cropy:H-cropy,cropx:W-cropx],(W,H))
    with frames(file,i1) as decoded:
        for i,frame in enumerate(decoded):
            if i<i0:continue
            if i>=i1:break
            raw=paths[i];inv_raw=np.linalg.inv(rotation(raw[2],*raw[:2]));display=[];empty=[];support=[]
            for j,filtered in enumerate(smooth):
                s=filtered[i];change=origin@rotation(s[2],*s[:2])@inv_raw@inv_origin
                im=frame if j==0 else cv2.warpAffine(frame,change[:2],(W,H),borderMode=cv2.BORDER_CONSTANT)
                full=np.full((H,W),255,np.uint8)
                mask=full if j==0 else cv2.warpAffine(full,change[:2],(W,H),flags=cv2.INTER_NEAREST)
                empty.append(float(np.mean(mask[cropy:H-cropy,cropx:W-cropx]==0)))
                display.append(crop(im))
                support.append(cv2.resize(mask[cropy:H-cropy,cropx:W-cropx],(W,H),interpolation=cv2.INTER_NEAREST))
            common=cv2.erode(np.minimum.reduce(support),np.ones((15,15),np.uint8))
            for j,im in enumerate(display):
                gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
                if old[j] is not None:measures[j].append(image_step(old[j],gray,old_mask,common))
                old[j]=gray
            old_mask=common
            masks.append(empty);writer.stdin.write(np.hstack(display).tobytes())
    writer.stdin.close()
    if writer.wait():raise RuntimeError("MP4 encoding failed")
    metrics=[image_jitter(np.array(x),ft[i0+1:i1],fps) for x in measures]
    return name,metrics,np.max(masks,axis=0).tolist(),[float(np.isfinite(x).all(axis=1).mean()) for x in map(np.asarray,measures)]


def signal_summary(t,g,lo,hi):
    if not np.all(np.isfinite(g)) or not np.all(np.diff(t)>0):raise ValueError("Invalid gyro data")
    hz=(len(t)-1)/(t[-1]-t[0]); idx=(t>=lo)&(t<hi)
    if idx.sum()<10:raise ValueError("Empty scoring interval")
    signals=[lowpass(g,t,fc) for fc in CUTOFFS]
    values=np.array([[ac_rms(v[idx,k],t[idx]) for k in range(3)] for v in signals])
    # For spectral display only, interpolate onto a uniform grid inside the scored interval.
    ts=t[idx];grid=np.arange(ts[0],ts[-1],1/hz);spectrum=[];nfft=min(len(grid),max(16,round(2.56*hz)))
    for a in signals:
        sampled=np.column_stack([np.interp(grid,t,v) for v in a.T])
        f,power=welch(sampled,fs=hz,window="hann",nperseg=nfft,noverlap=nfft//2,axis=0)
        spectrum.append(power[f<=20])
    frequency=f[f<=20]
    psd=[[float(freq),*[float(x) for band in spectrum for x in band[i]]] for i,freq in enumerate(frequency)]
    return dict(n=int(idx.sum()),rate=float(hz),duration=float(t[-1]-t[0]),lo=float(lo),hi=float(hi),rms=values.tolist(),spectrum=psd)


def pack_signals(t,g,lo,hi):
    # Precompute at native rate. Browser points are display-only and never used for metrics.
    vals=[lowpass(g,t,fc) for fc in CUTOFFS];chosen=np.flatnonzero((t>=lo)&(t<hi))
    # Preserve the measured extrema of each original axis in each display bin.
    ids={int(chosen[0]),int(chosen[-1])}
    for group in np.array_split(chosen,min(420,len(chosen))):
        for v in vals:
            for k in range(3):ids.update([int(group[np.argmin(v[group,k])]),int(group[np.argmax(v[group,k])])])
    ids=np.array(sorted(ids));return [[round(float(t[i]-lo),5),*[round(float(a),4) for v in vals for a in v[i]]] for i in ids]


def camera(tag):
    data=HERE/"公开数据"/"GoPro-GPMF";file=data/(tag+".mp4")
    gyro=np.loadtxt(data/(tag+"-GYRO.csv"),delimiter=",",skiprows=1)
    t=gyro[:,0];g=gyro[:,1:];cap=cv2.VideoCapture(str(file));fps=cap.get(cv2.CAP_PROP_FPS);cap.release()
    visual=optical(file);ft=np.arange(len(visual))/fps
    end=min(ft[-1],t[-1]);split=end*.5
    lag,mapping,steps=fit_mapping(t,g,ft,visual,split)
    # Keep a separate, fixed two-second warm-up after the temporal split.
    i0=int(np.ceil((split+2)*fps));i1=int(np.floor((end-.2)*fps))
    name,image,missing,valid=render(file,tag,fps,ft,steps,i0,i1)
    lo,hi=ft[i0],ft[i1]
    d=signal_summary(t,np.rad2deg(g),lo,hi)
    d.update(id=tag,name={"hero5":"HERO5 · 室外停车场","hero6":"HERO6 · 室内窗边"}[tag],group="相机视频",time0=float(lo),
             source="GoPro GPMF",url=SOURCE,video=name,fps=fps,clip=(i1-i0)/fps,
             gyro_total=len(t),lag=lag,mapping=mapping.tolist(),calibration_end=split,
             image=image,max_border=missing,track_fraction=valid,
             points=pack_signals(t,np.rad2deg(g),lo,hi))
    return d


def research():
    import h5py
    import yaml
    base=HERE/"公开数据"/"GoPro-IMU"
    names={"apple3":"手持 · Apple","barn3":"手持 · Barn","playground1":"胸前 · Playground 1","playground3":"胸前 · Playground 3","rccar_barn1":"遥控车 · Barn"}
    for tag,title in names.items():
        loc=base/tag
        with h5py.File(loc/"imu.h5") as f:
            raw=f["time"][:];g=f["gyro"][:].T
        config=yaml.safe_load((loc/"calibration.yml").read_text())
        idx=np.arange(len(raw));finite=np.isfinite(raw)
        step,offset=np.polyfit(idx[finite],raw[finite],1)
        if step<=0:raise ValueError("Invalid timestamp fit")
        t=idx*step-config["time_offset"]
        bias=np.array([config["gbias_"+axis] for axis in "xyz"])
        values=np.rad2deg(g-bias)
        lo,hi=2.,float(t[-1]);d=signal_summary(t,values,lo,hi)
        d.update(id=tag,name=title,group="研究数据",source="Linköping · GoPro-IMU",url=LIU,clip=hi-lo,time0=lo,
                 gyro_total=len(raw),invalid=int((~finite).sum()),repeated=int(np.sum(np.diff(raw)==0)),
                 points=pack_signals(t,values,lo,hi))
        yield d


def classroom():
    import re
    records=PROJECT.parent/"04_data"/"采集台"
    found=set()
    for file in sorted(records.glob("20261127_*/质量.json")):
        q=json.loads(file.read_text(encoding="utf-8"));match=re.search(r"扩采G([1-3])R([1-3])",q["trial"]["note"])
        if not match or q["trial"]["task"]!="pan":continue
        tag="G%s-R%s"%match.groups()
        if tag in found:raise ValueError("Duplicate preplanned classroom trial "+tag)
        found.add(tag)
        with (file.parent/"六轴.csv").open(encoding="utf-8",newline="") as stream:rows=list(csv.DictReader(stream))
        if not all(r["origin"]=="board" for r in rows):raise ValueError(tag)
        seq=np.array([int(r["seq"]) for r in rows]);ms=np.array([int(r["ms"]) for r in rows])
        if not np.all(np.diff(seq)==1) or not np.all(np.diff(ms)==10):raise ValueError("Interrupted trial "+tag)
        t=(ms-ms[0])/1000.;g=np.array([[float(r[k]) for k in ("gx_dps","gy_dps","gz_dps")] for r in rows])
        start,end=q["marks"]["begin"],q["marks"]["end"];idx=(seq>=start)&(seq<end)
        lo=t[np.flatnonzero(idx)[0]];hi=(ms[0]+(end-seq[0])*10-ms[0])/1000
        d=signal_summary(t,g,lo,hi)
        # P2 reports an equal weight per FIFO sample. Match its official trial receipt exactly.
        rr=np.array([np.std(lowpass(g,t,fc)[idx],axis=0) for fc in CUTOFFS])
        assert d["n"]==q["rms"]["n"] and abs(rr[1,2]-q["rms"]["filtered"])<.00051
        d.update(id=tag,name="小臂运镜 · "+tag,group="本机实测",source="启明星 P2 · 操作者 A",url="",
                 trial=file.parent.name,clip=float(t[-1])+.01,time0=0,window=[float(lo),float(hi)],gyro_total=len(t),
                 rms=rr.tolist(),points=pack_signals(t,g,0,t[-1]+.001))
        yield d
    if len(found)!=9:raise ValueError("Missing a preplanned P2 trial")


def write(results):
    DEST.mkdir(exist_ok=True)
    public=DEST/"公开序列.js"
    public.write_text("window.STAB_RECORDS="+json.dumps(results,ensure_ascii=False,separators=(",",":"),allow_nan=False)+";\n",encoding="utf-8")
    with (HERE/"公开防抖试次.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["来源","序列","原始采样率Hz","起点s","终点s_不含","样本","滤波Hz_0为旁路","X交流RMS_dps","Y交流RMS_dps","Z交流RMS_dps","Z降幅_pct","画面2至8Hz抖动_px_s","最大空边面积占比","光流有效率"])
        for d in results:
            for j,fc in enumerate(CUTOFFS):
                rr=d["rms"][j];base=d["rms"][0][2];w.writerow([d["source"],d["id"],d["rate"],d["lo"],d["hi"],d["n"],fc,*rr,100*(1-rr[2]/base) if base else None,d.get("image",[None]*3)[j],d.get("max_border",[None]*3)[j],d.get("track_fraction",[None]*3)[j]])


if __name__=="__main__":
    cv2.setNumThreads(2);cv2.setRNGSeed(2026)
    DEST.mkdir(parents=True,exist_ok=True)
    results=[]
    for tag in ("hero5","hero6"):
        d=camera(tag);results.append(d)
        print(tag,"Hz",round(d["rate"],2),"lag",d["lag"],"image",d["image"],"z",[x[2] for x in d["rms"]],"borders",d["max_border"],flush=True)
    from 准备投影素材 import add_filmstrips, write_evidence
    results.extend(research());results.extend(classroom());add_filmstrips(results);write(results);write_evidence()
