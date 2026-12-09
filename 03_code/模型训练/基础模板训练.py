"""用公开样本与 B 的校准动作拟合基础模型；候选权重另存于训练输出。"""
import csv, hashlib, io, json, re
from pathlib import Path
from zipfile import ZipFile
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.linalg import solve
from 训练数据 import HERE, ROOT, OUT
from 模型 import board_feature, decision, descriptor, embedding, read_board, warp
PUBLIC=HERE.parent/"公开数据验证"
WHITE=ROOT.parent/"公开数字来源/Mendeley-End数字子集.zip"


def js(path):return json.loads(path.read_text(encoding="utf-8"))


def seed(name):return int.from_bytes(hashlib.sha256(name.encode()).digest()[:4],"big")


def disturb(x,rng,strength,band=(8,13)):
    """Reproducible 8–13 Hz additive oscillation. Units mg and deg/s."""
    out=x.copy()
    if strength:
        t=np.arange(len(x))[:,None]/100
        for sl,amp in [(slice(0,3),48),(slice(3,6),7)]:
            frequency=rng.uniform(*band,3)
            phase=rng.uniform(0,2*np.pi,3)
            out[:,sl]+=strength*amp*(.85*np.sin(2*np.pi*t*frequency+phase)+.15*rng.normal(size=(len(x),3)))
    return out


def phase_shape(x):
    # Public pens have different units, mounting and in some files only whole-second timestamps.
    # Use sample order for a shape descriptor; do not infer a sampling frequency for those files.
    y=gaussian_filter1d(x.astype(float),max(.65,len(x)/110),axis=0)
    y-=np.median(y,axis=0)
    for c in (0,3):
        g=y[:,c:c+3]
        g/=max(1e-8,np.sqrt(np.mean(np.sum(g*g,axis=1))))
    mass=np.cumsum(np.sum(y*y,axis=1))
    if mass[-1]<=1e-7:raise ValueError("flat")
    a,b=np.searchsorted(mass,mass[-1]*np.array([.015,.985]))
    y=y[max(0,a-1):b+2]
    return np.column_stack([np.interp(np.linspace(0,1,40),np.linspace(0,1,len(y)),v) for v in y.T])


def public_rows(white=WHITE):
    with (PUBLIC/"公开集划分与输出.csv").open(encoding="utf-8-sig") as f:
        split={r["文件"]:r["集合"] for r in csv.DictReader(f)}
    samples=[]
    with ZipFile(PUBLIC/"Android-IMU-Digits.zip") as z:
        sessions={}
        for n in sorted(z.namelist()):
            name=Path(n).name
            if name not in split:continue
            rr=list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig"))))
            session=rr[0]["session_id"]
            assert sessions.setdefault(session,split[name])==split[name]
            x=np.array([[float(r[k+"_"+axis]) for k in ("accelerometer","gyroscope") for axis in "xyz"] for r in rr])
            samples.append((name,int(rr[0]["label"]),split[name],"phone",x))
    if white is None:return samples
    with ZipFile(white) as z:
        seen=set()
        for d in range(10):
            names=sorted(n for n in z.namelist() if re.fullmatch(fr"Data/End/{d}/\d+\.csv",n))
            if not names:raise ValueError(f"白板库缺少数字 {d}")
            # Fixed evenly spaced files; no score-based screening, no overlapping windows.
            for i in np.linspace(0,len(names)-1,min(60,len(names)),dtype=int):
                n=names[i]
                rr=list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig"))))
                x=np.array([[float(r[k]) for k in ("AX","AY","AZ","GX","GY","GZ")] for r in rr])
                key=x.tobytes()
                if len(x)<8 or not np.isfinite(x).all() or key in seen:continue
                seen.add(key);samples.append((n,d,"train","pen",x))
    return samples


def learn(samples,extra):
    x,y,weights=[],[],[]
    for name,label,split,domain,raw in samples:
        if split!="train" or (not extra and domain!="phone"):continue
        rng=np.random.default_rng(seed(name))
        signals=[raw]
        if extra:
            # Duplicate only training traces, perturb phase and add small, axis-scaled noise.
            n=len(raw); t=np.linspace(0,1,n)
            warped=t**rng.uniform(.87,1.15)
            other=np.column_stack([np.interp(warped,t,v) for v in raw.T])
            amplitude=np.quantile(np.abs(raw-np.median(raw,axis=0)),.85,axis=0)
            other+=.10*amplitude*rng.normal(size=raw.shape)
            signals.append(other)
        for signal in signals:
            x.append(descriptor(phase_shape(signal)));y.append(label)
            weights.append(1. if domain=="phone" else .45)
    x=np.array(x);w=np.array(weights);w/=w.mean()
    mu=np.average(x,weights=w,axis=0)
    sd=np.sqrt(np.average((x-mu)**2,weights=w,axis=0))+.10
    x=((x-mu)/sd).clip(-6,6)
    target=np.eye(10)[y]-.1
    beta=solve(x.T@(w[:,None]*x)+15*np.eye(x.shape[1]),x.T@(w[:,None]*target),assume_a="pos")
    return mu,sd,beta


def load_cal(session):
    cal=[]
    for path in sorted(session.glob("试次/*/开始信息.json")):
        metadata=js(path)
        if metadata["mode"]!="本机校准":continue
        r=js(path.with_name("首次输出.json"))
        fails=[c["name"] for c in r["quality"]["checks"] if not c["ok"]]
        if r["calibration_used"] or (r["quality"]["grade"]=="合格" and fails==["提示窗覆盖"]):
            cal.append((r,read_board(path.with_name("六轴.csv"))))
    return cal


def select_templates(cal,use_extra):
    anchors=[item for item in cal if item[0]["calibration_used"]]
    assert len(anchors)==20 and len({r["slot"] for r,_ in anchors})==20
    if not use_extra:return anchors
    extra={}
    for r,x in cal:
        if r["calibration_used"]:continue
        slot=r["slot"]
        # At most one additional adequate calibration per slot; test records never participate.
        if slot not in extra or r["quality"]["activity_in_window"]>extra[slot][0]["quality"]["activity_in_window"]:
            extra[slot]=(r,x)
    return anchors+list(extra.values())


def feature(r,rows,cut,level,*,check_edges=True):
    x=rows.copy();x[:,2:8]=disturb(x[:,2:8],np.random.default_rng(seed(r["id"]+str(level))),level)
    cues=r["quality"]["cues"]
    return board_feature(x,cues["down"],cues["up"],cut,check_edges=check_edges)


def fit(cal,samples,cut,extra,extended):
    mu,sd,beta=learn(samples,extra)
    items=select_templates(cal,extended)
    bank=np.stack([feature(r,x,cut,0,check_edges=False) for r,x in items])
    labels=np.array([r["truth"] for r,x in items]);fold=np.array([r["slot"]//10 for r,x in items])
    codes=np.stack([embedding(x,mu,sd,beta) for x in bank])
    mix=.35
    def dist(x):
        v=embedding(x,mu,sd,beta)
        return warp(x,bank)+mix*np.sqrt(np.mean((codes-v)**2,axis=1))
    clean=np.stack([dist(x) for x in bank[:20]])
    pair=[min(d[(fold!=fold[i])&(labels==labels[i])]) for i,d in enumerate(clean)]
    limit=float(np.quantile(pair,.95))
    cv=[]
    for level in (0,1,2):
        counts=[0,0,0]
        for i,(r,rows) in enumerate(items[:20]):
            train=fold!=fold[i]
            radius=np.quantile([p for j,p in enumerate(pair) if labels[j]!=labels[i]],.95)
            try:res=decision(dist(feature(r,rows,cut,level))[train],labels[train],radius)["candidate"]
            except ValueError:res=None
            counts[0 if res==labels[i] else 1 if res is not None else 2]+=1
        cv.append(counts)
    return dict(mean=mu,scale=sd,weight=beta,mix=mix,cut=cut,limit=limit,bank=bank,labels=labels,codes=codes,
                ids=np.array([r["id"] for r,_ in items])),cv


def main(session):
    if not (session/"冻结校准.json").is_file():
        raise ValueError(f"请通过 --session 指定 B 原来的校准场次：{session}")
    samples=public_rows();cal=load_cal(session)
    versions=[("手机训练",6,False,False),("双库增强",4,True,False),("双库增强和同槽补充",4,True,True)]
    scores=[];models=[]
    for name,cut,extra,extended in versions:
        model,cv=fit(cal,samples,cut,extra,extended)
        scores.append(dict(方案=name,模板数=len(model["bank"]),校准跨轮=cv));models.append(model)
        print(scores[-1],flush=True)
    pick=max(range(len(scores)),key=lambda i:(sum(r[0] for r in scores[i]["校准跨轮"]),-sum(r[1] for r in scores[i]["校准跨轮"])))
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT/"抗扰模型.npz", **models[pick])


if __name__=="__main__":
    main(ROOT/"首场")
