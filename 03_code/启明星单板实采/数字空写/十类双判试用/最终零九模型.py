"""复用既有的 v3 判读，对 v2 和 v3 均给出 9 的波形再检查收笔。"""
from pathlib import Path
import numpy as np

from 最终模型 import Reader as V3Reader
from 最终收笔回差 import return_ratio
from 最终首尾特征 import trace_features

VERSION = "六轴抗扰-v3.1-零九复核"
PARAMETERS_09 = Path(__file__).with_name("零九复核参数.npz")


class Reader(V3Reader):
    def __init__(self, model, parameters, correction):
        super().__init__(model, parameters)
        with np.load(correction, allow_pickle=False) as f:
            self.limit09 = float(f["return_limit"])
            self.columns = f["endpoint_columns"]
            self.means, self.scales, self.weights = (
                f["endpoint_" + name] for name in ("means", "scales", "weights"))
        if (self.columns.ndim != 1 or self.means.ndim != 2 or len(self.means) < 2
                or self.means.shape[1] != len(self.columns)
                or self.means.shape != self.scales.shape or self.means.shape != self.weights.shape
                or np.any(self.scales <= 0)
                or not all(np.isfinite(a).all() for a in (self.means, self.scales, self.weights, self.limit09))):
            raise ValueError("本场零九复核参数不完整")

    def classify(self, rows, down, up):
        result = super().classify(rows, down, up)
        result.update(v3首判=result["candidate"], v3状态=result["status"])
        if result["candidate"] != 9 or result["旧版首判"] != 9:
            return result
        ratio = return_ratio(rows, down, up)
        evidence = dict(状态="保留9", 收笔回差=ratio, 回差阈值=self.limit09)
        result["零九复核"] = evidence
        if ratio is not None and ratio <= self.limit09:
            evidence["状态"] = "回差支持0"
        else:
            features = trace_features(rows, down, up)
            if features is None:
                evidence["状态"] = "特征不足，保留9"
                return result
            votes = np.sum(np.clip((features[self.columns]-self.means)/self.scales,-5,5)*self.weights, axis=1)
            influence = float(np.max(np.abs(votes[1:]-votes[0])))
            evidence.update(首尾直距占路程=float(features[0]), 末段离开距离占路程=float(features[6]),
                            支持0分数=float(votes[0]), 单样本影响幅度=influence)
            if votes[0] <= influence:
                return result
            evidence["状态"] = "首尾和末笔支持0"
        result.update(candidate=0, reason=evidence["状态"])
        return result
