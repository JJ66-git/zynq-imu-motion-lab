"""运行新手教程中三类容易说错的边界：断点、DTW 对角权重、盲测分母。"""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))
import 复现实验 as lab
from 模型 import warp


def filter_checks():
    rows = np.zeros((4, 8))
    rows[:, 0] = [1, 2, 4, 5]
    rows[:, 1] = 10 * rows[:, 0]
    rows[:, 7] = [0, 10, -8, -8]
    assert lab.lowpass(rows, 0) == [0, 10, -8, -8]
    standard = lab.lowpass(rows, 1.5)
    assert 0 < standard[1] < 10 and standard[2:] == [-8, -8]


def dtw_checks():
    x = np.repeat([[0.], [2.]], 6, axis=1)
    z = np.repeat([[0.], [1.]], 6, axis=1)
    np.testing.assert_allclose(warp(x, np.stack([x, z])), [0, np.sqrt(.5)])


def plan_checks():
    rows = lab.evaluate_digits()
    assert sum(r["正确"] for r in rows) == 9
    assert (rows[6]["真值"], rows[6]["输出"]) == (6, 0)
    with TemporaryDirectory() as tmp:
        data = Path(tmp)
        (data / "随机15").mkdir()
        (data / "随机15/测试顺序.json").write_text(json.dumps([0]*15), encoding="utf-8")
        with patch.object(lab, "DATA", data):
            try:
                lab.evaluate_digits()
            except ValueError as exc:
                assert "各五条" in str(exc)
            else:
                raise AssertionError("错误的出题计划也进入了统计")


if __name__ == "__main__":
    filter_checks()
    dtw_checks()
    plan_checks()
    print("旁路和断点、两点 DTW、整场首判与错误分母均通过。")
