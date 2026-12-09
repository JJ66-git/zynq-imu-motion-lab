"""Six-axis v2 with an endpoint-distance reranking step for close 0/6/9 candidates."""
import numpy as np

from 模型 import Reader as BaseReader, board_feature, decision, embedding, warp
from 端点判别 import Endpoint, geometry

VERSION = "六轴抗扰-v3-端点"


class Reader(BaseReader):
    def __init__(self, model, parameters):
        super().__init__(model)
        self.endpoint = Endpoint(parameters)

    def classify(self, rows, down, up):
        try:
            x = board_feature(rows, down, up, self.cut)
        except ValueError as exc:
            status = "拒识" if "小幅晃动" in str(exc) else "采集异常"
            return dict(candidate=None, status=status, reason=str(exc), ranking=[],
                        旧版首判=None, 旧版状态=status, 端点=dict(状态="未计算"))
        code = embedding(x, self.mean, self.scale, self.weight)
        distances = warp(x, self.bank) + self.mix * np.sqrt(np.mean((self.codes - code)**2, axis=1))
        scores = np.array([distances[self.labels == d].min() for d in range(10)])
        labels = np.arange(10)
        old = decision(scores, labels, self.limit)
        final = old
        endpoint = dict(状态="未触发")
        if self.endpoint.eligible(scores, self.limit):
            r = np.asarray(rows, dtype=float)
            try:
                left, right = map(int, np.searchsorted(r[:, 0], [down, up]))
                features, data = geometry(r[:, 2:8], left, right)
            except ValueError as exc:
                endpoint = dict(状态="保留原判", 原因=str(exc))
            else:
                final = decision(self.endpoint.rerank(scores, features, self.limit), labels, self.limit)
                endpoint = dict(状态="已比较", **data)
                for k in ("起始样本", "停止样本"):
                    endpoint[k] = int(r[data[k], 0])
        return dict(**final, 旧版首判=old["candidate"], 旧版状态=old["status"], 端点=endpoint)
