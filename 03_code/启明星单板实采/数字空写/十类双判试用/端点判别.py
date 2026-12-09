"""Estimate an IMU path between still ends and score 0, 6, 9."""
import json
from pathlib import Path

import numpy as np
try:
    from scipy.integrate import cumulative_trapezoid
except ImportError:  # PYNQ 镜像的 SciPy 1.3 使用旧函数名。
    from scipy.integrate import cumtrapz as cumulative_trapezoid
from scipy.ndimage import median_filter
from scipy.signal import butter, sosfiltfilt
from scipy.spatial.transform import Rotation

GROUP = np.array([0, 6, 9])
PARAMETERS = Path(__file__).with_name("端点判别参数.json")


def geometry(axes, down, up, rate=100):
    """axes use mg and degrees/second; down/up bound the writing interval."""
    axes = np.asarray(axes, dtype=float)
    edge = round(rate * .30)
    if down < edge or len(axes) - up < edge or up - down < rate * .40:
        raise ValueError("前后静止参考不足")
    x = axes[max(0, down - edge * 2):min(len(axes), up + edge * 2)]
    if not np.all(np.isfinite(x)):
        raise ValueError("端点信号含无效值")
    low = sosfiltfilt(butter(2, 4.5, fs=rate, output="sos"),
                     median_filter(x, size=(3, 1)), axis=0)
    first, last = low[:edge], low[-edge:]
    a0, a1 = np.median(first, axis=0), np.median(last, axis=0)
    if any(not 780 < np.linalg.norm(a[:3]) < 1240 or np.linalg.norm(a[3:]) > 25
           or np.max(np.std(samples[:, :3], axis=0)) > 75
           or np.max(np.std(samples[:, 3:], axis=0)) > 9
           for a, samples in ((a0, first), (a1, last))):
        raise ValueError("起点或终点仍在移动")
    phase = np.linspace(0., 1., len(low))[:, None]
    gyro = low[:, 3:] - (a0[3:] + phase * (a1[3:] - a0[3:]))
    increments = Rotation.from_rotvec(np.deg2rad((gyro[1:] + gyro[:-1]) * (.5 / rate)))
    orient = Rotation.from_quat([0., 0., 0., 1.])
    quaternions = [orient.as_quat()]
    for inc in increments:
        orient = orient * inc
        quaternions.append(orient.as_quat())
    world = Rotation.from_quat(quaternions).apply(low[:, :3])
    g0, g1 = np.median(world[:edge], axis=0), np.median(world[-edge:], axis=0)
    vertical = g0 / np.linalg.norm(g0)
    acceleration = (world - g0 - phase * (g1 - g0)) * .00980665
    velocity = cumulative_trapezoid(acceleration, dx=1 / rate, axis=0, initial=0)
    # Enforce zero velocity at the stationary tail by subtracting linear velocity drift.
    velocity -= phase * velocity[-1]
    path = cumulative_trapezoid(velocity, dx=1 / rate, axis=0, initial=0)
    lo = down - max(0, down - edge * 2)
    hi = lo + up - down
    lo, hi = max(edge, lo - round(rate * .15)), min(len(path) - edge + 1, hi + round(rate * .15))
    speed = np.linalg.norm(velocity[lo:hi], axis=1)
    motion = np.maximum(speed - max(.018, .10 * float(speed.max())), 0)
    cumulative = np.cumsum(motion)
    if cumulative[-1] <= 0:
        raise ValueError("端点间有效位移不足")
    i, j = np.searchsorted(cumulative, cumulative[-1] * np.array([.015, .985]))
    stroke = path[lo + i:lo + j + 1]
    if len(stroke) < rate * .25:
        raise ValueError("有效轨迹太短")
    length = float(np.linalg.norm(np.diff(stroke, axis=0), axis=1).sum())
    if length < .035:
        raise ValueError("有效轨迹幅度过小")
    delta = stroke[-1] - stroke[0]
    chord = float(np.linalg.norm(delta))
    height = stroke @ vertical
    height_range = float(np.ptp(height))
    q = max(2, len(stroke) // 5)
    # Besides closure, distinguish a leading tail from a trailing tail.
    start_revisit = np.linalg.norm(stroke[q:] - stroke[0], axis=1).min()
    end_revisit = np.linalg.norm(stroke[:-q] - stroke[-1], axis=1).min()
    features = np.array([chord / length, float(delta @ vertical) / length,
                         height_range / length, start_revisit / length, end_revisit / length])
    return features, dict(估计起止距离_cm=round(chord * 100, 2),
                          起止距轨迹长比=round(chord / length, 4),
                          起始样本=int(lo + i + max(0, down - edge * 2)),
                          停止样本=int(lo + j + max(0, down - edge * 2)))


class Endpoint:
    def __init__(self, path=PARAMETERS):
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        self.mean = np.array(config["mean"])
        self.scale = np.array(config["scale"])
        self.coefficients = np.array(config["coefficients"])
        self.weight = config["weight"]
        self.gate = config["gate"]
        self.centre = config["centre"]

    def eligible(self, scores, limit):
        order = np.argsort(scores)
        if order[0] not in GROUP or scores[order[0]] > limit:
            return False
        return any(d != order[0] and scores[d] <= scores[order[0]] * (1 + self.gate) for d in GROUP)

    def apply(self, scores, features):
        scores = np.asarray(scores, dtype=float)
        best = int(np.argmin(scores))
        logits = np.r_[np.clip((features - self.mean) / self.scale, -3, 3), 1.] @ self.coefficients
        adjusted = scores.copy()
        close = GROUP[scores[GROUP] <= scores[best] * (1 + self.gate)]
        values = logits[np.searchsorted(GROUP, close)]
        centre = np.mean(values) if self.centre else logits[np.searchsorted(GROUP, best)]
        rel = np.clip(values - centre, -2., 2.)
        # Update only close 0/6/9 scores, with a bounded adjustment.
        adjusted[close] = np.maximum(.000001, scores[close] - self.weight * scores[best] * rel)
        return adjusted

    def rerank(self, scores, features, limit):
        adjusted = self.apply(scores, features)
        # Ambiguous geometry should not turn an accepted base result into a rejection.
        if accepted(scores, limit) and not accepted(adjusted, limit):
            return scores
        return adjusted


def accepted(scores, limit):
    a, b = np.sort(scores)[:2]
    return a <= limit and b - a >= .03 * max(b, 1e-8)
