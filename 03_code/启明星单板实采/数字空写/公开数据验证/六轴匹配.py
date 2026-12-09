"""Public-data signal baseline. Accelerations in m/s², gyro in rad/s, time in seconds."""
from pathlib import Path
import csv
import json
import numpy as np
from scipy.signal import butter, sosfiltfilt

HERE=Path(__file__).resolve().parent
DIGITS=np.arange(10)
RATE=50
BINS=40


def signature(t, axes):
    t=np.asarray(t,dtype=float);x=np.asarray(axes,dtype=float)
    if len(t)<20 or x.shape!=(len(t),6) or not np.all(np.isfinite(x)) or not np.all(np.isfinite(t)):
        raise ValueError("六轴数据不足或含无效数值")
    dt=np.diff(t)
    if np.any(dt<=0) or dt.max()>.1:
        raise ValueError("时间乱序或断开超过 100 ms")
    t=t-t[0];grid=np.arange(0,t[-1]+1e-9,1/RATE)
    if len(grid)<25:raise ValueError("动作不足半秒")
    # Smooth the complete uniform sequence before time-normalizing the gesture.
    z=np.column_stack([np.interp(grid,t,x[:,j]) for j in range(6)])
    z=sosfiltfilt(butter(2,6,fs=RATE,output="sos"),z,axis=0)
    a,w=z[:,:3],z[:,3:]
    # Estimate gravity from the quietest part without assuming a fixed package axis.
    centre=np.median(a,axis=0)
    activity=np.linalg.norm(w,axis=1)+.20*np.linalg.norm(a-centre,axis=1)
    quiet=activity<=np.quantile(activity,.15)
    a0=np.median(a[quiet],axis=0);w0=np.median(w[quiet],axis=0)
    g=np.linalg.norm(a0)
    if not 6<=g<=14:raise ValueError("静态参考的重力估计超出范围")
    up=a0/g;a=a-a0;w=w-w0
    an=np.linalg.norm(a,axis=1);wn=np.linalg.norm(w,axis=1)
    if np.quantile(an,.95)<.30 and np.quantile(wn,.95)<.12:raise ValueError("有效动作太弱")
    # Use integrated motion energy to trim idle ends, preserving pauses inside one digit.
    energy=np.maximum(an-.15,0)**2+4*np.maximum(wn-.04,0)**2
    cum=np.cumsum(energy); lo=max(0,int(np.searchsorted(cum,cum[-1]*.015))-3)
    hi=min(len(w),int(np.searchsorted(cum,cum[-1]*.985))+4)
    if hi-lo<12:raise ValueError("有效动作过短")
    a=a[lo:hi]/max(.5,np.sqrt(np.mean(an[lo:hi]**2)))
    w=w[lo:hi]/max(.18,np.sqrt(np.mean(wn[lo:hi]**2)))
    av,wv=a@up,w@up
    ah=a-av[:,None]*up;wh=w-wv[:,None]*up
    features=np.column_stack([av,np.linalg.norm(ah,axis=1),wv,np.linalg.norm(wh,axis=1),
                              .5*np.sum(ah*wh,axis=1),.5*(np.cross(ah,wh)@up)])
    phases=np.linspace(0,1,len(a));query=np.linspace(0,1,BINS)
    return np.column_stack([np.interp(query,phases,np.clip(v,-4,4)) for v in features.T]).astype("float32")


def distance(bank, item):
    # A global shift of up to two phase bins handles small timing offsets.
    scores=[]
    for shift in (-2,-1,0,1,2):
        k=np.clip(np.arange(BINS)+shift,0,BINS-1)
        scores.append(np.sqrt(np.mean((bank-item[k])**2,axis=(1,2))))
    return np.min(scores,axis=0)


def class_scores(bank, labels, item, neighbours):
    ds=distance(bank,item)
    return np.array([np.mean(np.sort(ds[labels==k])[:neighbours]) for k in DIGITS])


def from_board(path, spans=None):
    with Path(path).open(encoding="utf-8-sig",newline="") as f:rows=list(csv.DictReader(f))
    if spans:
        lo,hi=spans[0][0],spans[-1][1];rows=[r for r in rows if lo<=int(r["seq"])<=hi]
    if not rows or any(r["origin"]!="board" for r in rows):raise ValueError("没有实采数据")
    if any(int(b["seq"])!=int(a["seq"])+1 for a,b in zip(rows,rows[1:])):raise ValueError("样本缺号")
    t=np.array([int(r["ms"])/1000 for r in rows])
    axes=np.array([[float(r[k]) for k in ("ax_mg","ay_mg","az_mg","gx_dps","gy_dps","gz_dps")] for r in rows])
    axes[:,:3]*=9.80665/1000;axes[:,3:]*=np.pi/180
    return signature(t,axes)


class Reader:
    def __init__(self,model=None):
        with np.load(model or HERE/"公开模板.npz",allow_pickle=False) as f:
            self.x=f["x"];self.y=f["y"];self.radius=float(f["radius"])
    def predict(self,item,local=None):
        public=class_scores(self.x,self.y,item,3)
        margin_min=.03
        scores=public;near=public.min()<=self.radius;source="公开模板"
        if local is not None:
            lx,ly=local
            if set(map(int,ly))!=set(range(10)):raise ValueError("本机校准库还未覆盖 0–9")
            personal=class_scores(lx,ly,item,1)
            scores=.5*public/max(1e-8,np.median(public))+.5*personal/max(1e-8,np.median(personal))
            near=near or personal.min()<=self.radius
            source="公开模板＋本机校准"
        order=np.argsort(scores);a,b=order[:2]
        margin=float((scores[b]-scores[a])/max(scores[b],1e-8))
        accepted=near and margin>=margin_min
        return dict(candidate=int(a) if accepted else None,nearest=int(a),source=source,
                    margin=round(margin,4),public_distance=round(float(public.min()),4),
                    reason="" if accepted else ("距离超出公开验证范围" if not near else "前两名过于接近"))
