"""重放 B 的十类记录和 C 的五组，生成可用于报告的逐条证据。"""
import csv
import json
from collections import Counter
from itertools import combinations
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
from 实采样本 import HERE, samples, frozen
from 个人判读 import PersonalReader, reference_arrays, start_gravity
from 十类波形 import representation
from 模型 import warp


def dump_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def input_of(r):
    return r.rows, r.down, r.up


def outcome(digit, result):
    if result["candidate"] is None:
        return result["status"]
    return "正确" if digit == result["candidate"] else "错分"


def main():
    records = samples()
    assert [(r.group,r.digit) for r in records if r.person=="C"] == [(g,k) for g in range(1,6) for k in (0,9)]
    old = frozen()
    valids, views = [], {}
    for r in records:
        if r.invalid:
            continue
        try:
            view = representation(*input_of(r))
        except ValueError:
            continue
        views[r.uid] = view[1]
        valids.append(r)
    # 参数只取 B 最早两天和 C 前两组。后续试次不参与距离、姿态或阈值拟合。
    early = [r for r in valids if r.person=="B" and r.group<=1]
    cal = [r for r in valids if r.person=="C" and r.group<=2]
    assert len(cal)==4
    out = HERE.parents[3] / "04_data/模型训练输出/个人C"
    out.mkdir(parents=True, exist_ok=True)
    profile = out / "个人C及十类参照.npz"
    banks = {}
    for name, rows in (("b",early),("c",cal)):
        wave, pose, labels = reference_arrays([(r.digit,*input_of(r)) for r in rows])
        banks.update({name+"_wave":wave, name+"_pose":pose, name+"_labels":labels})
    tmp = profile.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, **banks, c_trials=[r.uid for r in cal])
    tmp.replace(profile)
    cold = PersonalReader(old, profile, personal=False)
    warm = PersonalReader(old, profile)
    rows, tallies = [], {}
    for r in records:
        args = input_of(r)
        a = old.classify(*args) if not r.invalid else dict(candidate=None,status="采集异常",reason="采集时中断或异常",ranking=[])
        if r.logged:
            assert (a["candidate"],a["status"]) == (r.logged["candidate"],r.logged["status"]), r.uid
        b = cold.review(a,*args)
        c = warm.review(a,*args)
        part = ("C校准" if r.group<=2 else "C留出") if r.person=="C" else ("B校准" if r.session=="校准" else "B正式")
        for tag in (part, ) + (("B正式真6",) if part=="B正式" and r.digit==6 else ()):
            counts = tallies.setdefault(tag, {v:Counter() for v in ("旧","无个人参照","有C参照")})
            for name, result in zip(counts, (a,b,c)):
                counts[name][outcome(r.digit,result)] += 1
        def pred(z):
            return z['candidate'] if z['candidate'] is not None else z['status']
        e = c.get("个人参照",{})
        aux = a.get("十类双判",{})
        rows.append(dict(操作者=r.person,场次=r.session,组或日期编号=r.group,试次=r.uid,评估用途=part,真值=r.digit,
                         原模板首选=a["ranking"][0]["digit"] if a["ranking"] else "",
                         v32=a.get("v3.2首判"),谐波=aux.get("谐波候选"),短卷积=aux.get("短卷积候选"),
                         v4现场算法=pred(a),无个人参照=pred(b),有C参照=pred(c),新判定=outcome(r.digit,c),说明=c["reason"],
                         个人0距离=e.get("距离0"),个人9距离=e.get("距离9"),最近外类=e.get("外类"),外类距离=e.get("外类距离")))
    dump_csv(out/"逐条回测.csv", rows)
    (out/"计数.json").write_text(json.dumps(tallies, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(tallies, ensure_ascii=False))
    for row in rows:
        if row['评估用途']=="C留出":
            print(row['组或日期编号'],row['真值'],row['有C参照'],row['个人0距离'],row['个人9距离'],row['外类距离'])
    signals = []
    groups = [(p,k) for p,k in (("C",0),("C",9),("B",6),("B",0),("B",9))]
    for p,k in groups:
        group = [r for r in valids if (r.person,r.digit)==(p,k)]
        for r in group:
            x = r.rows
            base = np.median(x[x[:,0]<r.down][-70:,2:8],axis=0)
            stroke = x[(x[:,0]>=r.down)&(x[:,0]<r.up),2:8]-base
            acc_p90,gyro_p90 = [np.percentile(np.linalg.norm(stroke[:,i:i+3],axis=1),90) for i in (0,3)]
            g = start_gravity(*input_of(r)[:2])
            # 各类最近的 B 实录；比较 B 自己时排除本条。
            distances = {}
            for label in (0,6,9):
                refs = [views[s.uid] for s in valids if s.person=="B" and s.digit==label and s.uid!=r.uid]
                distances[f"至B{label}最近距离"] = float(warp(views[r.uid],np.stack(refs)).min())
            signals.append(dict(人=p,真值=k,试次=r.uid,组或日期=r.group,重力X=g[0],重力Y=g[1],重力Z=g[2],
                                加速度变化P90_mg=acc_p90,角速度变化P90_dps=gyro_p90,**distances))
    dump_csv(out/"六轴比较.csv", signals)
    # 每次取两整组作参照，余下三组评估。十种搭配重复使用同一批试次。
    personal = [r for r in valids if r.person=="C"]
    sensitivity = []
    with TemporaryDirectory() as directory:
        path = Path(directory) / "折内参照.npz"
        for pair in combinations(range(1,6),2):
            take = [r for r in personal if r.group in pair]
            wave,pose,labels = reference_arrays([(r.digit,*input_of(r)) for r in take])
            np.savez_compressed(path, **{k:v for k,v in banks.items() if k.startswith("b_")},
                                c_wave=wave,c_pose=pose,c_labels=labels)
            fitted = PersonalReader(old,path)
            counts = Counter(outcome(r.digit,fitted.classify(*input_of(r))) for r in personal if r.group not in pair)
            sensitivity.append(dict(参照组=f"{pair[0]}、{pair[1]}",测试条数=sum(counts.values()),
                                    正确=counts["正确"],错分=counts["错分"],拒识=counts["拒识"],采集异常=counts["采集异常"]))
    dump_csv(out/"更换校准组.csv", sensitivity)
    print("更换校准组", sensitivity)
    from 波形对照图 import plot
    plot(valids, views, out)


if __name__ == "__main__":
    main()
