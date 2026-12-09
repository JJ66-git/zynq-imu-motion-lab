"""按完整的 0–9 现场场次统计；逐笔保留当时输出和当前程序的重新计算结果。"""
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "03_code"
DATA = ROOT / "04_data"
OUT = DATA / "复算结果"
FIG = ROOT / "01_report/figures"
sys.path.insert(0, str(CODE))
import 复现实验 as lab
from 实采样本 import samples

SESSIONS = ("11月29日独立", "B抗扰复测回传_30条.zip", "第001场_随机数字测试_50条.zip")
OUTPUTS = [str(i) for i in range(10)] + ["拒识", "采集异常"]


def recorded_outputs():
    source = DATA / "B原始试次"
    records = {}
    for file in (source/"首场/试次").glob("*/首次输出.json"):
        item = json.loads(file.read_text(encoding="utf-8-sig"))
        if item["mode"] != "独立测试":
            continue
        first = item["first"]
        answer = first["candidate"]
        if answer is None:
            answer = "采集异常" if first["source"]=="采集中断" else "拒识"
        records[item["id"]] = (SESSIONS[0], int(item["truth"]), str(answer))
    for session in SESSIONS[1:]:
        with ZipFile(source/session) as archive:
            for name in archive.namelist():
                if not name.endswith("/结果.json"):
                    continue
                item = json.loads(archive.read(name))
                answer = item["candidate"]
                if answer is None:
                    answer = item["判定"]
                assert item["试次"] not in records
                records[item["试次"]] = (session, int(item["真值"]), str(answer))
    return records


def matrix(rows, field):
    counts = Counter((r["书写数字"],r[field]) for r in rows)
    return [[counts[(digit,out)] for out in OUTPUTS] for digit in range(10)]


def main():
    recorded = recorded_outputs()
    reader = lab.classifier()
    archive = {r["试次"]:r for r in lab.csv_rows(DATA/"历史回放/逐条回测.csv")}
    identifiers = []
    for file in ("十类谐波.npz", "十类短卷积.npz"):
        with np.load(lab.BOARD/"数字空写/十类双判试用"/file,allow_pickle=False) as weights:
            identifiers.append(set(weights["ids"].tolist()))
    rows = []
    for sample in samples():
        if sample.person!="B" or sample.session not in SESSIONS:
            continue
        session, digit, result = recorded[sample.uid]
        assert (session,digit)==(sample.session,sample.digit) and result in OUTPUTS
        if sample.invalid:
            new = "采集异常"
        else:
            output = reader.classify(sample.rows,sample.down,sample.up)
            new = str(output["candidate"]) if output["candidate"] is not None else output["status"]
        assert new==archive[sample.uid]["有C参照"]
        rows.append(dict(场次=session,试次=sample.uid,书写数字=digit,现场输出=result,
                         最终程序重算=new,两模型训练均含此笔=int(all(sample.uid in ids for ids in identifiers))))
    assert {r["试次"] for r in rows}==set(recorded) and len(rows)==len(recorded)==110
    cells = []
    groups = [[r for r in rows if r["场次"]==name] for name in SESSIONS]
    for name,group,n in zip(SESSIONS,groups,(3,3,5)):
        assert Counter(r["书写数字"] for r in group)=={d:n for d in range(10)}
    for name,group in [*zip(SESSIONS,groups),("三场合计",rows)]:
        for field in ("现场输出","最终程序重算"):
            for digit,counts in enumerate(matrix(group,field)):
                cells.append({"场次":name,"统计对象":field,"书写数字":digit,
                              **dict(zip(OUTPUTS,counts)),"本类正确":counts[digit],"总数":sum(counts)})
    OUT.mkdir(exist_ok=True)
    lab.write_table(OUT/"十类逐笔核对.csv",rows)
    lab.write_table(OUT/"十类混淆矩阵.csv",cells)
    def correct(group,k):
        return sum(r["现场输出"]==str(k) and r["书写数字"]==k for r in group)
    summary = []
    for digit in range(10):
        results = [correct(group,digit) for group in groups]
        summary.append(f"{digit} & {results[0]}/3 & {results[1]}/3 & {results[2]}/5 & {sum(results)}/11 " + r"\\")
    totals=[sum(correct(g,k) for k in range(10)) for g in groups]
    summary.append(r"\midrule 合计 & "+" & ".join(f"{n}/{len(g)}" for n,g in zip(totals,groups))
                   +f" & {sum(totals)}/{len(rows)} "+r"\\")
    (FIG/"digits-by-session.tex").write_text("\n".join(summary)+"\n",encoding="utf-8")
    lines=[]
    for digit,counts in enumerate(matrix(groups[-1],"现场输出")):
        entries=[r"\textbf{"+str(x)+"}" if x else r"\textcolor{black!55}{0}" for x in counts]
        lines.append(" & ".join([str(digit),*entries])+r" \\")
    (FIG/"digits-matrix.tex").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("现场", [sum(correct(g,k) for k in range(10)) for g in groups],
          "当前程序重算", sum(r["最终程序重算"]==str(r["书写数字"]) for r in rows),
          "十类头训练重叠",sum(r["两模型训练均含此笔"] for r in rows))


if __name__=="__main__":
    main()
