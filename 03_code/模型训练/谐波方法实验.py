import csv,json,sys
from pathlib import Path

import numpy as np
from 训练数据 import HERE,ROOT,SHORT,OUT,collect,fit


def pair_fit(X,y,g,reg):
    heads=[]
    for a in range(10):
        for b in range(a+1,10):
            take=(y==a)|(y==b);x,labels,groups=X[take],y[take],g[take]
            w=np.zeros(len(x))
            for d in (a,b):
                days=np.unique(groups[labels==d])
                for day in days:
                    mask=(labels==d)&(groups==day);w[mask]=1/(2*len(days)*mask.sum())
            m=w@x;s=np.sqrt(w@((x-m)**2))+.08;z=np.clip((x-m)/s,-5,5)
            kernel=z@z.T/z.shape[1]
            alpha=np.linalg.solve(kernel+np.diag(reg/(len(w)*w)),np.where(labels==a,1.,-1.))
            heads.append((m,s,z.T@alpha/z.shape[1]))
    return tuple(np.stack(col) for col in zip(*heads))


def run(base):
    from 十类波形 import representation,WaveReader
    from 谐波识别 import harmonic,score,HarmonicReader
    from 最终跨场模型 import Reader as V32,RECENT
    from 归档试次 import archive_records
    all_rows=collect();data=[r for r in all_rows if not r[-1]]
    y=np.array([r[3] for r in data]);g=np.array([r[1] for r in data]);formal=np.array([r[0]!="校准" for r in data])
    reps=[representation(x,l,h) for _,_,_,_,x,l,h,_ in data]
    opts=[];best=None
    for pose in ("raw","aligned"):
        for mode in ("spectrum","two_parts"):
            x=np.stack([harmonic(rep[int(pose=="aligned")],rep[2],mode) for rep in reps])
            for method in ("ridge","ovo"):
                learner=fit if method=="ridge" else pair_fit
                scores=np.zeros((len(x),10))
                for day in np.unique(g):
                    tr=g!=day;head=learner(x[tr],y[tr],g[tr],.08)
                    scores[~tr]=score(x[~tr],method,*head)
                pred=scores.argmax(1);rec=[np.mean(pred[formal&(y==d)]==d) for d in range(10)]
                key=(np.mean(rec),np.mean([rec[0],rec[9]]),sum((pred==y)&formal))
                opts.append(dict(坐标=pose,描述=mode,判别=method,宏召回=float(key[0]),正确=int(key[2]),
                                 零=int(sum(formal&(y==0)&(pred==0))),九=int(sum(formal&(y==9)&(pred==9)))))
                if best is None or key>best[0]:
                    best=key,pose,mode,method,learner(x,y,g,.08),scores
    _,pose,mode,method,(mu,sd,w),scores=best
    pred=scores.argmax(1);gap=np.sort(scores,axis=1)[:,-1]-np.sort(scores,axis=1)[:,-2]
    wrong=formal&(pred!=y)
    lo=float(np.quantile(gap[formal],.05));hi=float(np.quantile(gap[wrong],.9)) if wrong.any() else lo
    file=OUT/"谐波参数.npz"
    np.savez_compressed(file,pose=pose,mode=mode,method=method,center=mu,scale=sd,w=w,reject=lo,override=hi,ids=np.array([r[2] for r in data]))
    model=HarmonicReader(file);wave=WaveReader(OUT/"十类判别参数.npz")
    print(opts,'selected',pose,mode,method,lo,hi,flush=True)
    with (OUT/"整笔对照.csv").open(encoding="utf-8-sig") as f:wave_oof={r["试次"]:r for r in csv.DictReader(f)}
    old=V32(base/"抗扰模型.npz",base/"端点判别参数.json",HERE/"零九复核参数.npz",RECENT)
    oof={r[2]:(int(pred[i]),gap[i]) for i,r in enumerate(data)}
    new=[(SHORT,3,r["试次"],r["真值"],x,r["down"],r["up"],r["判定"]=="采集异常") for r,x in archive_records(ROOT/SHORT)]
    assert not set(oof).intersection(r[2] for r in new)
    results=[];counts={}
    for group,day,uid,truth,x,l,h,bad in all_rows+new:
        if group=="校准":continue
        current=raw=margin=hf=combined=agreed=None
        if not bad:
            baseline=old.classify(x,l,h);current=baseline["candidate"];bad=baseline["status"]=="采集异常"
            if group==SHORT:
                v=model.predict(x,l,h);raw=v["candidate"];margin=v["margin"]
            else:raw,margin=oof[uid]
            if not bad:
                hf=raw if margin>=lo else None
                combined=raw if margin>hi else current
                other=wave_oof[uid]
                same=(raw==int(other["卷积最近类"]))
                agreed=raw if same and (margin>=lo or float(other["卷积间隔"])>=wave.reject) else current
        methods=("v3.2","谐波","强谐波复核","谐波与卷积一致复核")
        summary=counts.setdefault(group,{s:[0,0,0,0] for s in methods})
        for s,v in zip(methods,(current,hf,combined,agreed)):
            summary[s][3 if bad else 2 if v is None else 0 if v==truth else 1]+=1
        results.append([group,uid,truth,bad,current,raw,margin,hf,combined,agreed])
    (OUT/"谐波结果.json").write_text(json.dumps(dict(候选=opts,采用=[pose,mode,method],结果=counts),ensure_ascii=False,indent=2),encoding="utf-8")
    with (OUT/"谐波对照.csv").open("w",encoding="utf-8-sig",newline="") as f:
        cw=csv.writer(f);cw.writerow("场次 试次 真值 异常 v3.2 谐波最近类 谐波间隔 谐波首判 强谐波复核 谐波卷积复核".split());cw.writerows(results)
    print(counts,flush=True)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    run(HERE)
