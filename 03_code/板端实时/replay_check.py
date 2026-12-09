"""对照逐笔现场回执。计时仅覆盖板端判读。"""
import argparse
import csv
import io
import json
import time
from pathlib import Path
from zipfile import ZipFile
import numpy as np
from edge_model import load, read_board


def archived_trials(path):
    axes=("seq","ms","ax_mg","ay_mg","az_mg","gx_dps","gy_dps","gz_dps")
    with ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            if not name.endswith("/结果.json"):continue
            meta=json.loads(archive.read(name))
            with archive.open(name[:-len("结果.json")]+"六轴.csv") as data:
                raw=list(csv.DictReader(io.TextIOWrapper(data,encoding="utf-8-sig")))
            assert all(r["origin"]=="board" for r in raw)
            yield meta,np.asarray([[float(r[k]) for k in axes] for r in raw],dtype=float).reshape(-1,8)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=Path, help="含试次/和测试顺序.json 的目录")
    args = parser.parse_args()
    model = load()
    archived=args.session.is_file()
    if archived:
        trials=archived_trials(args.session)
    else:
        plan = json.loads((args.session / "测试顺序.json").read_text(encoding="utf-8-sig"))
        trials=((json.loads(p.read_text(encoding="utf-8-sig")),read_board(p.with_name("六轴.csv")))
                for p in sorted((args.session/"试次").glob("*/结果.json")))
    records = []
    times=[]
    for meta,rows in trials:
        t = time.perf_counter()
        invalid=archived and meta["判定"]=="采集异常"
        result = dict(status="采集异常",candidate=None) if invalid else model.classify(rows, meta["down"], meta["up"])
        duration=None if invalid else round((time.perf_counter()-t)*1000,2)
        if duration is not None:times.append(duration)
        records.append(dict(index=meta["序号"], truth=meta["真值"], candidate=result["candidate"],
                            status=result["status"], ms=duration,
                            match=(result["candidate"], result["status"]) == (meta["candidate"],meta["status"])))
    records.sort(key=lambda r:r["index"])
    assert [r["index"] for r in records] == list(range(1,len(records)+1))
    if archived:
        assert len(records)==50 and all(sum(r["truth"]==i for r in records)==5 for i in range(10))
    else:
        assert [r["truth"] for r in records]==plan and len(plan)==15
    print(json.dumps(dict(trials=records,correct=sum(r["truth"]==r["candidate"] for r in records),
                          matched=sum(r["match"] for r in records),
                          latency_ms=np.percentile(times,[50,95]).tolist()), ensure_ascii=False))
    if not archived and not all(r["match"] for r in records):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
