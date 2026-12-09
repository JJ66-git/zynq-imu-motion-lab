"""读取已归档的 B 和 C 试次。保留中断样本和采集顺序。"""
from dataclasses import dataclass
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parent / "十类双判试用"
ROOT = HERE.parents[2]
DATA = ROOT.parent / "04_data"
sys.path[:0] = [str(RUNTIME), str(ROOT / "模型训练")]
from 训练数据 import collect, SHORT
from 归档试次 import archive_records
from 模型 import read_board
from 整笔十类模型 import Reader


@dataclass
class Sample:
    person: str
    session: str
    group: int
    uid: str
    digit: int
    rows: object
    down: int
    up: int
    invalid: bool
    logged: dict | None = None


def samples():
    records = [Sample("B", name, day, uid, int(y), rows, l, h, bad)
               for name, day, uid, y, rows, l, h, bad in collect()]
    for r, rows in archive_records(DATA / "B原始试次" / SHORT):
        records.append(Sample("B", SHORT, 3, r["试次"], r["真值"], rows, r["down"], r["up"],
                              r["判定"] == "采集异常"))
    personal = DATA / "操作者C_个人采集"
    for folder in ("2026-12-05_零九第一组/数字空写", "2026-12-05_零九续采_第2至5组"):
        for path in sorted((personal / folder).glob("试次/*/结果.json")):
            r = json.loads(path.read_text(encoding="utf-8-sig"))
            assert r["操作者"] == "操作者 C"
            records.append(Sample("C", folder, r["组"], r["试次"], r["真值"],
                                  read_board(path.with_name("六轴.csv")), r["down"], r["up"],
                                  r["判定"] == "采集异常", r))
    assert len(records) == len({r.uid for r in records})
    return records


def frozen():
    names = ("抗扰模型.npz", "端点判别参数.json", "零九复核参数.npz", "跨场复核参数.npz",
             "十类谐波.npz", "十类短卷积.npz")
    return Reader(*(RUNTIME / n for n in names))
