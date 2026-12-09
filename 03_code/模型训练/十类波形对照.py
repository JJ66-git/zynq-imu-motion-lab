import csv,json
from collections import Counter
import numpy as np
from 训练数据 import HERE, ROOT, OUT, SHORT, collect, fit


def predict(X,head):
    m,s,w=head
    return np.clip((X-m)/s,-5,5)@w


def train(out, data):
    from 十类波形 import filters,representation,describe
    kernels=filters();usable=[];reps=[]
    for row in data:
        if row[-1]:continue
        _,_,_,_,x,l,h,_=row
        reps.append(representation(x,l,h));usable.append(row)
    y=np.array([r[3] for r in usable]);days=np.array([r[1] for r in usable])
    official=np.array([r[0]!="校准" for r in usable])
    reports=[];best=None
    for kind in ("phase","conv"):
        for pose in ("raw","aligned"):
            X=np.stack([describe(a if pose=="aligned" else x,amp,kernels,kind) for x,a,amp,_ in reps])
            for reg in (.05,.5):
                scores=np.zeros((len(X),10))
                for g in np.unique(days):
                    train=days!=g
                    scores[~train]=predict(X[~train],fit(X[train],y[train],days[train],reg))
                pred=scores.argmax(axis=1);gap=np.sort(scores,axis=1)[:,-1]-np.sort(scores,axis=1)[:,-2]
                recalls=[float(np.mean(pred[official&(y==d)]==d)) for d in range(10)]
                key=(np.mean(recalls),np.mean(recalls[:1]+recalls[9:]),np.mean(pred[official]==y[official]))
                reports.append(dict(特征=kind,坐标=pose,正则=reg,宏召回=float(key[0]),
                      全十类命中=int(sum((pred==y)&official)),零=int(sum((pred==0)&(y==0)&official)),
                      九=int(sum((pred==9)&(y==9)&official))))
                if best is None or key>best[0]:
                    best=(key,kind,pose,reg,X,scores.copy(),gap.copy())
    _,kind,pose,reg,X,scores,gap=best
    # Margin, not a probability: calibrate using whole-day out-of-fold mistakes only.
    mistakes=official&(scores.argmax(axis=1)!=y)
    override=float(np.quantile(gap[mistakes],.9)) if mistakes.any() else .05
    reject=float(np.quantile(gap[official],.05))
    head=fit(X,y,days,reg)
    params=dict(kind=kind,pose=pose,mean=head[0],scale=head[1],weight=head[2],override=override,reject=reject,
                groups=len(kernels) if kind=="conv" else 0,ids=np.array([r[2] for r in usable]))
    if kind=="conv":
        for i,(width,stride,weights,bias) in enumerate(kernels):
            for k,v in (("width",width),("stride",stride),("weights",weights),("bias",bias)):params[k+str(i)]=v
    np.savez_compressed(out/"十类判别参数.npz",**params)
    return dict(候选=reports,采用=[kind,pose,reg],正式可判开发数=int(official.sum()),校准数=int((~official).sum()),
                各日入训数=Counter(map(str,days)),强证据门限=override,拒识门限=reject),usable,scores,gap


def run(base):
    from 最终跨场模型 import Reader as V32,RECENT
    from 归档试次 import archive_records
    from 十类波形 import WaveReader
    data=collect();OUT.mkdir(exist_ok=True)
    report,usable,scores,gap=train(OUT,data)
    print(report,flush=True)
    model=WaveReader(OUT/"十类判别参数.npz")
    legacy=V32(base/"抗扰模型.npz",base/"端点判别参数.json",HERE/"零九复核参数.npz",RECENT)
    heldout=[(SHORT,3,r["试次"],r["真值"],x,r["down"],r["up"],r["判定"]=="采集异常") for r,x in archive_records(ROOT/SHORT)]
    assert not {r[2] for r in data}.intersection(r[2] for r in heldout)
    oof={r[2]:(int(s.argmax()),float(m)) for r,s,m in zip(usable,scores,gap)}
    rows=[];counts={}
    for group,day,uid,y,x,l,h,invalid in data+heldout:
        if group=="校准":continue
        old=None;fresh=None;merged=None;margin=None
        if not invalid:
            b=legacy.classify(x,l,h);old=b["candidate"]
            if b["status"]=="采集异常":invalid=True
            elif group==SHORT:
                v=model.predict(x,l,h);fresh,margin=v["candidate"],v["margin"]
            else:fresh,margin=oof[uid]
            if not invalid:
                merged=fresh if fresh is not None and margin>model.override else old
                if margin<model.reject:fresh=None
        c=counts.setdefault(group,{m:[0,0,0,0] for m in ("v3.2","独立十类","分歧复核")})
        for m,value in zip(c,(old,fresh,merged)):c[m][3 if invalid else 2 if value is None else 0 if value==y else 1]+=1
        rows.append([group,uid,y,invalid,old,fresh,margin,merged])
    report["分场结果_正确错分拒识异常"]=counts
    with (OUT/"验证.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["场次","试次","真值","异常","v3.2","独立十类","十类间隔","分歧复核"]);w.writerows(rows)
    (OUT/"开发结果.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(counts,flush=True)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    run(HERE)
