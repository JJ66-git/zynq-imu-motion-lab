"""数据单位为 mg、度/秒。推理接口只接受信号和书写提示的起止序号。"""
import csv
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import butter, sosfiltfilt

HERE=Path(__file__).resolve().parent
MODEL=HERE/"抗扰模型.npz"
VERSION="六轴抗扰-v2"
AXES=("ax_mg","ay_mg","az_mg","gx_dps","gy_dps","gz_dps")


def read_board(path):
    with path.open(encoding="utf-8-sig",newline="") as file:
        data=list(csv.DictReader(file))
    if any(r["origin"]!="board" for r in data):
        raise ValueError("不是板端实采")
    return np.array([[float(r[k]) for k in ("seq","ms",*AXES)] for r in data]).reshape(-1,8)


def rest(rows):
    """只看低频姿态和转速，允许高频小幅晃动；用于写字前的准备反馈。"""
    if len(rows)<70:return False
    x=np.asarray(rows[-70:],float)[:,2:8]
    if not np.isfinite(x).all():return False
    # Seven 100-ms means cancel much of the tremor while keeping deliberate turns.
    bins=x.reshape(7,10,6).mean(axis=1)
    centre=np.median(bins,axis=0)
    return bool(780<np.linalg.norm(centre[:3])<1250 and np.linalg.norm(centre[3:])<19
                and np.max(np.ptp(bins[:,:3],axis=0))<100 and np.max(np.ptp(bins[:,3:],axis=0))<13)


def extract(axes,window,cutoff):
    """100 Hz uniform six-axis sequence, window in sample indices (end exclusive)."""
    x=np.asarray(axes,dtype=float)
    if x.ndim!=2 or x.shape[1]!=6 or len(x)<45 or not np.isfinite(x).all():
        raise ValueError("六轴数据不足或有无效值")
    left,right=window
    if not (0<=left<right<=len(x)) or right-left<35:
        raise ValueError("书写窗太短")
    x=median_filter(x,size=(3,1),mode="nearest")
    # Zero-phase filtering is possible because classification happens after pen-up.
    acc=sosfiltfilt(butter(2,[.35,cutoff],fs=100,btype="bandpass",output="sos"),x[:,:3],axis=0)
    bias=np.median(x[:left,3:],axis=0) if left>=25 else np.median(x[:,3:],axis=0)
    gyro=sosfiltfilt(butter(2,cutoff,fs=100,output="sos"),x[:,3:]-bias,axis=0)
    a,w=acc[left:right],gyro[left:right]
    amplitude=np.sqrt(np.sum(a*a,axis=1)/70**2+np.sum(w*w,axis=1)/15**2)
    start_noise=0.
    if left>=60:
        noise=np.sqrt(np.sum(acc[10:left-10]**2,axis=1)/70**2+np.sum(gyro[10:left-10]**2,axis=1)/15**2)
        start_noise=min(1.5,float(np.quantile(noise,.8)))
    active=amplitude>max(.58,1.7*start_noise)
    if active.sum()<24 or np.convolve(active.astype(int),np.ones(16,int),"valid").max()<12:
        raise ValueError("只有小幅晃动或笔画太短")
    a=a/max(30,np.sqrt(np.mean(np.sum(a*a,axis=1))))
    w=w/max(5,np.sqrt(np.mean(np.sum(w*w,axis=1))))
    y=np.column_stack([a,w])
    energy=np.maximum(amplitude-max(.25,start_noise),0)**2
    cum=np.cumsum(energy)
    lo,hi=np.searchsorted(cum,cum[-1]*np.array([.015,.985]))
    y=y[max(0,lo-5):hi+6]
    old=np.linspace(0,1,len(y))
    return np.column_stack([np.interp(np.linspace(0,1,40),old,v) for v in y.T]).astype(np.float32)


def board_feature(rows,down,up,cutoff,*,check_edges=True):
    r=np.asarray(rows,dtype=float)
    if (r.ndim!=2 or r.shape[1]<8 or len(r)<100 or not np.isfinite(r[:,:8]).all()
            or not np.all(np.diff(r[:,0])==1) or not np.all(np.diff(r[:,1])==10)):
        raise ValueError("样本不足、缺号或时间不连续")
    if down is None or up is None or not r[0,0]<=down<up<=r[-1,0]+1:
        raise ValueError("缺少完整书写区间")
    if check_edges:
        if not rest(r[r[:,0]<down]):raise ValueError("起笔前缺少相对平稳的参考段")
        if not rest(r[r[:,0]>=up]):raise ValueError("收笔后仍在移动或末段不完整")
    axes=r[:,2:8]
    if np.any(np.abs(axes)>=np.array([1980]*3+[248]*3),axis=1).mean()>.01:
        raise ValueError("信号超过量程")
    lo,hi=np.searchsorted(r[:,0],[down-18,up+18])
    return extract(axes,(lo,hi),cutoff)


def descriptor(x):
    # Inner products between phases keep changes of direction under a constant mounting rotation.
    z=x.reshape(10,4,6).mean(axis=1)
    tri=np.triu_indices(10)
    return np.concatenate([(z[:,k:k+3]@z[:,k:k+3].T)[tri] for k in (0,3)])


def warp(x,bank):
    """为每条模板算一个 DTW 距离；模板与输入均已插值为相同点数。"""
    n = len(x)
    band = 5
    cost = np.mean((bank[:, :, None, :] - x[None, None, :, :])**2, axis=-1)
    dp = np.full((len(bank), n+1, n+1), np.inf)
    dp[:, 0, 0] = 0
    # 同一条反对角线上的格子互不依赖，可以同时填；只允许 |i-j| <= band。
    for diagonal in range(2, 2*n+1):
        first = max(1, diagonal-n, (diagonal-band+1)//2)
        last = min(n, diagonal-1, (diagonal+band)//2)
        i = np.arange(first, last+1)
        j = diagonal - i
        local = cost[:, i-1, j-1]
        repeat = np.minimum(dp[:, i-1, j], dp[:, i, j-1])
        together = dp[:, i-1, j-1] + local
        dp[:, i, j] = np.minimum(repeat, together) + local
    return np.sqrt(dp[:, n, n] / (2*n))


def embedding(x,mean,scale,weight):
    return np.tanh(((descriptor(x)-mean)/scale).clip(-6,6)@weight)


class Reader:
    def __init__(self,path=MODEL):
        with np.load(path,allow_pickle=False) as f:
            self.cut=float(f["cut"]);self.mix=float(f["mix"]);self.limit=float(f["limit"])
            self.bank=f["bank"];self.labels=f["labels"];self.codes=f["codes"]
            self.mean,self.scale,self.weight=f["mean"],f["scale"],f["weight"]

    def classify(self,rows,down,up):
        try:x=board_feature(rows,down,up,self.cut)
        except ValueError as e:
            status="拒识" if "小幅晃动" in str(e) else "采集异常"
            return dict(candidate=None,status=status,reason=str(e),ranking=[])
        code=embedding(x,self.mean,self.scale,self.weight)
        ds=warp(x,self.bank)+self.mix*np.sqrt(np.mean((self.codes-code)**2,axis=1))
        return decision(ds,self.labels,self.limit)


def decision(ds,labels,limit):
    score=np.array([min(ds[labels==k]) for k in range(10)])
    order=np.argsort(score)
    margin=(score[order[1]]-score[order[0]])/max(score[order[1]],1e-8)
    reason="偏离书写模板" if score[order[0]]>limit else "前两名距离太近" if margin<.03 else ""
    return dict(candidate=None if reason else int(order[0]),status="拒识" if reason else "已识别",reason=reason,
                ranking=[dict(digit=int(k),distance=round(float(score[k]),3)) for k in order[:3]])
