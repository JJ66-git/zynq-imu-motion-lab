"""读取历史 B 回传包，核对题面并还原六轴矩阵。"""
import csv
import io
import json
from zipfile import ZipFile
import numpy as np


def archive_records(path):
    with ZipFile(path) as z:
        if z.testzip():raise ValueError("回传 ZIP 损坏")
        for n in sorted(z.namelist()):
            if not n.endswith("/结果.json"):continue
            info = json.loads(z.read(n))
            start = json.loads(z.read(n.replace("结果.json", "开始.json")))
            assert (info["序号"],info["真值"],info["试次"]) == (start["序号"],start["真值"],start["试次"])
            raw = csv.DictReader(io.StringIO(z.read(n.replace("结果.json","六轴.csv")).decode("utf-8-sig")))
            rows = []
            for row in raw:
                if row["origin"] != "board":raise ValueError("遇到非实采记录")
                rows.append([float(row[k]) for k in ("seq","ms","ax_mg","ay_mg","az_mg","gx_dps","gy_dps","gz_dps")])
            yield info, np.asarray(rows).reshape(-1,8)
