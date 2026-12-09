"""用同一操作者较近的十类完整波形检查漏掉的 0。输入不包含题目。"""
from pathlib import Path

import numpy as np
from 模型 import board_feature, warp

PARAMETERS = Path(__file__).with_name("同日模板参数.npz")


def signals(rows, down, up, cutoff=4.):
    r = np.asarray(rows, dtype=float)
    x = board_feature(r, down, up, cutoff)
    baseline = np.median(r[r[:, 0] < down][-70:, 2:8], axis=0)
    gravity = baseline[:3] / np.linalg.norm(baseline[:3])
    # Project the board's normal into the horizontal plane; right-handed axes
    # align hand-held traces to gravity while retaining signed writing directions.
    normal = np.array([0., 0., 1.])
    forward = normal - gravity * (normal @ gravity)
    strength = np.linalg.norm(forward)
    basis = None
    if strength >= .35:
        forward /= strength
        basis = np.column_stack([gravity, np.cross(forward, gravity), forward])
    stroke = r[(r[:, 0] >= down) & (r[:, 0] < up), 2:8] - baseline
    amplitude = np.maximum([30., 5.], [np.quantile(np.linalg.norm(stroke[:, i:i+3], axis=1), .90) for i in (0, 3)])
    aligned = None if basis is None else np.column_stack([x[:, :3] @ basis, x[:, 3:] @ basis])
    return x, aligned, np.log(amplitude)


def class_evidence(query, amp, bank, amps, labels, weight):
    distances = warp(query, bank)
    if weight:
        distances += weight * np.mean(np.abs(amps - amp), axis=1)
    scores = np.array([np.sort(distances[labels == d])[:2].mean() for d in range(10)])
    rival = 1 + int(np.argmin(scores[1:]))
    margin = (scores[rival] - scores[0]) / max(scores[rival], 1e-8)
    return float(scores[0]), rival, float(margin)


class PersonalZero:
    def __init__(self, path):
        with np.load(path, allow_pickle=False) as f:
            self.bank, self.amps, self.labels = (f[k] for k in ("bank", "amps", "labels"))
            self.aligned, self.weight = bool(f["aligned"]), float(f["weight"])
            self.radius, self.margin = float(f["radius"]), float(f["margin"])
            self.cut = float(f["cut"])
        n = len(self.labels)
        if (self.bank.shape != (n, 40, 6) or self.amps.shape != (n, 2)
                or set(self.labels.tolist()) != set(range(10))
                or min(np.sum(self.labels == d) for d in range(10)) < 2
                or not all(np.isfinite(v).all() for v in (self.bank, self.amps, [self.radius, self.margin, self.cut, self.weight]))):
            raise ValueError("本场个人模板文件不完整")

    def compare(self, rows, down, up):
        x, aligned, amp = signals(rows, down, up, self.cut)
        q = aligned if self.aligned else x
        if q is None:
            return dict(建议0=False, 原因="板面朝向超出校准范围")
        dz, rival, gap = class_evidence(q, amp, self.bank, self.amps, self.labels, self.weight)
        return dict(建议0=bool(gap > self.margin and dz <= self.radius), 零距离=dz,
                    最近其他类=rival, 相对间隔=gap, 间隔门限=self.margin, 零距离上限=self.radius)
