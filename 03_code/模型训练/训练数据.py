"""共享的冻结前试次、按类/日期等权拟合。ROOT 指 B 的实录，HERE 指推理代码。"""
from pathlib import Path
import sys
import json
import numpy as np
CODE=Path(__file__).resolve().parent.parent
HERE=CODE/"启明星单板实采/数字空写/十类双判试用"
ROOT=CODE.parent/"04_data/B原始试次"
sys.path.insert(0,str(HERE))
SHORT="第001场_零九专项短测_10条_零九修订.zip"
PREVIOUS=("B抗扰复测回传_30条.zip","B零九专项回传_10条.zip","第001场_随机数字测试_50条.zip")
OUT=CODE.parent/"04_data/模型训练输出"


def collect():
    from 归档试次 import archive_records
    from 模型 import read_board
    old=ROOT/"首场";data=[];by_slot={}
    for path in sorted(old.glob("试次/*/首次输出.json")):
        r=json.loads(path.read_text(encoding="utf-8"))
        if r["mode"]=="本机校准":
            if r.get("calibration_used"):group="校准"
            elif r["quality"]["grade"]=="合格" and [v["name"] for v in r["quality"]["checks"] if not v["ok"]]==["提示窗覆盖"]:
                key=r["slot"];pair=by_slot.get(key)
                if pair is None or pair[0]["quality"]["activity_in_window"]<r["quality"]["activity_in_window"]:
                    by_slot[key]=r,path
                continue
            else:continue
        elif r["mode"]=="独立测试":group="11月29日独立"
        else:continue
        c=r["quality"]["cues"]
        data.append((group,0,r["id"],r["truth"],read_board(path.with_name("六轴.csv")),
                     c.get("down"),c.get("up"),r["first"]["source"]=="采集中断"))
    for r,path in by_slot.values():
        c=r["quality"]["cues"]
        data.append(("校准",0,r["id"],r["truth"],read_board(path.with_name("六轴.csv")),c["down"],c["up"],False))
    for name,day in zip(PREVIOUS,(1,1,2)):
        for r,rows in archive_records(ROOT/name):
            data.append((name,day,r["试次"],r["真值"],rows,r["down"],r["up"],r["判定"]=="采集异常"))
    assert len(data)==len({r[2] for r in data})
    return data


def fit(X,y,days,reg):
    X=np.asarray(X,dtype=np.float64)
    # Equal total weight per class; within a class distribute equally over recording days.
    w=np.zeros(len(y))
    for digit in range(10):
        groups=np.unique(days[y==digit])
        if len(groups)==0:raise ValueError("训练缺类")
        for group in groups:
            take=(y==digit)&(days==group)
            w[take]=1/(10*len(groups)*take.sum())
    mu=w@X;scale=np.sqrt(w@((X-mu)**2))+.08
    z=((X-mu)/scale).clip(-5,5)
    gram=z@z.T/z.shape[1]
    alpha=np.linalg.solve(gram+np.diag(reg/(len(y)*w)),np.eye(10)[y]-.1)
    return mu,scale,z.T@alpha/z.shape[1]
