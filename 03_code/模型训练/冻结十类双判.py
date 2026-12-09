"""在历史跨日一致判别上定支持类别，再逐条核对真实部署函数。"""
from pathlib import Path
import sys,csv,json
import numpy as np
from 训练数据 import ROOT,HERE,OUT,SHORT,collect,fit


def read(name):
    with (OUT/name).open(encoding="utf-8-sig") as f:return {r["试次"]:r for r in csv.DictReader(f)}


def eligible(y,groups,a,b):
    flags=np.zeros(10,bool);table=[]
    for d in range(10):
        mask=(a==d)&(b==d)
        right=int(sum(mask&(y==d)));wrong=int(sum(mask&(y!=d)));days=len(np.unique(groups[mask]))
        flags[d]=right>=5 and wrong==0 and days>=2
        table.append(dict(数字=d,两者同时首选且正确=right,两者同时误选=wrong,覆盖天数=days,通过=bool(flags[d])))
    return flags,table


def run(base):
    import torch
    from 短卷积实验 import fitnet,scores
    from 谐波识别 import harmonic,score
    from 十类波形 import representation
    CNN_FILE=OUT/"十类短卷积.npz"
    SPECTRUM_FILE=OUT/"十类谐波.npz"
    torch.set_num_threads(1)
    h=read("谐波对照.csv");c=read("短卷积对照.csv");earlier=collect()
    good=[r for r in earlier if not r[-1]]
    formal=np.array([r[0]!="校准" for r in good])
    days=np.array([r[1] for r in good]);y=np.array([r[3] for r in good])
    valid=[r for r in good if r[0]!="校准"]
    hs=np.array([int(h[r[2]]["谐波最近类"]) for r in valid]);cs=np.array([int(c[r[2]]["卷积候选"]) for r in valid])
    flags,table=eligible(y[formal],days[formal],hs,cs)
    # Freeze from the three older days, before scoring the latest short session.
    with np.load(OUT/"短卷积参数.npz",allow_pickle=False) as f:
        np.savez_compressed(CNN_FILE,**{k:f[k] for k in f.files},eligible=flags)
    SPECTRUM_FILE.write_bytes((OUT/"谐波参数.npz").read_bytes())
    print("per-class eligibility",table,flush=True)
    # For each outer day, eligibility is separately estimated with only the two remaining days.
    # The model family has already been chosen using old-day data; these are development estimates.
    method=json.loads((OUT/"谐波结果.json").read_text(encoding="utf-8"))["采用"]
    cp,rev=json.loads((OUT/"短卷积结果.json").read_text(encoding="utf-8"))["采用"]
    pose,mode,head=method
    assert head=="ridge"
    ft=[representation(x,l,u) for _,_,_,_,x,l,u,_ in good]
    X=np.stack([harmonic(r[int(pose=="aligned")],r[2],mode) for r in ft])
    A=np.stack([r[2] for r in ft]);C=np.stack([r[cp] for r in ft])
    solo_h=np.zeros((3,len(y)),int);solo_c=np.zeros_like(solo_h)
    for day in range(3):
        tr=days==day;te=~tr
        solo_h[day,te]=score(X[te],head,*fit(X[tr],y[tr],days[tr],.08)).argmax(1)
        solo_c[day,te]=scores(fitnet(C[tr],A[tr],y[tr],days[tr],rev),C[te],A[te]).argmax(1)
    per_fold={}
    for day in range(3):
        a,b=[d for d in range(3) if d!=day]
        tr=formal&(days!=day)
        hh=np.where(days==a,solo_h[b],solo_h[a])
        cc=np.where(days==a,solo_c[b],solo_c[a])
        per_fold[day]=eligible(y[tr],days[tr],hh[tr],cc[tr])[0]
    from 整笔十类模型 import Reader
    from 最终跨场模型 import RECENT
    from 归档试次 import archive_records
    net=Reader(base/"抗扰模型.npz",base/"端点判别参数.json",HERE/"零九复核参数.npz",RECENT,SPECTRUM_FILE,CNN_FILE)
    latest=[(SHORT,3,r["试次"],r["真值"],x,r["down"],r["up"],r["判定"]=="采集异常") for r,x in archive_records(ROOT/SHORT)]
    assert not {r[2] for r in good}.intersection(r[2] for r in latest)
    counts={};rows=[]
    for group,day,uid,truth,x,l,u,bad in earlier+latest:
        if group=="校准":continue
        old=None;new=None;hc=nc=None
        if not bad:
            old=int(c[uid]["v3.2"]) if c[uid]["v3.2"] else None
            hc=int(h[uid]["谐波最近类"]);nc=int(c[uid]["卷积候选"])
            accept=(flags if day==3 else per_fold[day])[hc]
            new=hc if old is not None and hc==nc and accept else old
            if day==3:
                predicted=net.classify(x,l,u)
                assert (predicted["v3.2首判"],predicted["candidate"])==(old,new)
                assert (predicted["十类双判"]["谐波候选"],predicted["十类双判"]["短卷积候选"])==(hc,nc)
                assert abs(predicted["十类双判"]["卷积间隔"]-float(c[uid]["间隔"]))<.0001
        freq=counts.setdefault(group,{v:[0,0,0,0] for v in ("v3.2","双判")})
        for version,v in (("v3.2",old),("双判",new)):
            freq[version][3 if bad else 2 if v is None else 0 if v==truth else 1]+=1
        rows.append([group,uid,truth,old,hc,nc,new,bad])
    (OUT/"双判结果.json").write_text(json.dumps(dict(按类支持=table,分场=counts,各折支持类别={str(k):np.flatnonzero(f).tolist() for k,f in per_fold.items()}),ensure_ascii=False,indent=2),encoding="utf-8")
    with (OUT/"双判逐条.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow("场次 试次 真值 v3.2 谐波候选 学习卷积候选 双判结果 异常".split());w.writerows(rows)
    print(counts,flush=True)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    run(HERE)
