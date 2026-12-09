import csv, io, json
from collections import Counter,defaultdict
from pathlib import Path
from zipfile import ZipFile
import numpy as np
from 六轴匹配 import HERE, signature, class_scores, Reader

def main():
    items=[]
    with ZipFile(HERE/"Android-IMU-Digits.zip") as z:
        revision=z.comment.decode()
        for n in sorted(z.namelist()):
            if not n.endswith(".csv"):continue
            rows=list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig"))))
            y=int(rows[0]["label"]); assert all(int(r["label"])==y for r in rows)
            t=np.array([int(r["timestamp"]) for r in rows],dtype=float)/1000
            keys=[prefix+"_"+k for prefix in ("accelerometer","gyroscope") for k in "xyz"]
            axes=np.array([[float(r[k]) for k in keys] for r in rows])
            try:x=signature(t,axes)
            except ValueError:x=None
            items.append(dict(x=x,label=y,session=rows[0]["session_id"],file=Path(n).name,
                              start=t[0],rate=(len(t)-1)/(t[-1]-t[0])))
    for digit in range(10):
        groups=defaultdict(list)
        for r in items:
            if r["label"]==digit:groups[r["session"]].append(r)
        nv=nt=0
        for group in sorted(groups.values(),key=lambda g:max(r["start"] for r in g),reverse=True):
            if nt<10:split="test";nt+=len(group)
            elif nv<10:split="val";nv+=len(group)
            else:split="train"
            for r in group:r["split"]=split
    assert all(len({r["split"] for r in items if r["session"]==s})==1 for s in {r["session"] for r in items})
    train=[r for r in items if r["split"]=="train" and r["x"] is not None];x=np.stack([r["x"] for r in train]);y=np.array([r["label"] for r in train])
    correct=[]
    for r in items:
        if r["split"]=="val" and r["x"] is not None:
            ds=class_scores(x,y,r["x"],3)
            if int(np.argmin(ds))==r["label"]:correct.append(float(min(ds)))
    assert correct
    radius=float(np.quantile(correct,.95));np.savez_compressed(HERE/"公开模板.npz",x=x,y=y,radius=radius)
    model=Reader()
    with (HERE/"公开集划分与输出.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["文件","会话","真值","集合","最近类","含拒识输出"])
        for r in items:
            if r["split"]!="train":
                res=model.predict(r["x"]) if r["x"] is not None else dict(nearest=None,candidate=None)
                r.update(res)
            w.writerow([r["file"],r["session"],r["label"],r["split"],r.get("nearest"),r.get("candidate")])
    test=[r for r in items if r["split"]=="test"]
    scores=dict(raw_revision=revision,class_counts=dict(Counter(r["label"] for r in items)),splits=dict(Counter(r["split"] for r in items)),
                effective_rates=[round(float(v),3) for v in (min(r["rate"] for r in items),np.median([r["rate"] for r in items]),max(r["rate"] for r in items))],
                rejected_preprocessing=sum(r["x"] is None for r in items),radius=radius,
                test_n=len(test),correct=sum(r["candidate"]==r["label"] for r in test),rejected=sum(r["candidate"] is None for r in test),
                nearest_correct=sum(r["nearest"]==r["label"] for r in test),
                per_class={str(d):[sum(r["candidate"]==d for r in test if r["label"]==d),sum(r["label"]==d for r in test)] for d in range(10)})
    (HERE/"公开集结果.json").write_text(json.dumps(scores,ensure_ascii=False,indent=2),encoding="utf-8");print(scores)
if __name__=="__main__":main()
