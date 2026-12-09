"""保留 v3.1 的首判。仅对弱正分但未通过原稳定性检查的 9 再做交叉核对。"""
from pathlib import Path
import numpy as np
from 最终零九模型 import Reader as PreviousReader
from 最终首尾特征 import trace_features
from 同日零模板 import PersonalZero

VERSION = "六轴抗扰-v3.2-跨场复核"
RECENT = Path(__file__).with_name("跨场复核参数.npz")


class Reader(PreviousReader):
    def __init__(self, model, parameters, correction, recent):
        super().__init__(model, parameters, correction)
        self.recent = PersonalZero(recent)
        with np.load(recent, allow_pickle=False) as f:
            self.min_vote = float(f["min_vote"])
            self.agreement = float(f["agreement"])
        if not np.isfinite([self.min_vote,self.agreement]).all():
            raise ValueError("本场跨场复核参数无效")

    def classify(self, rows, down, up):
        result = super().classify(rows,down,up)
        result["v3.1首判"] = result["candidate"]
        evidence = result.get("零九复核",{})
        if result["candidate"] != 9 or evidence.get("支持0分数",0.) <= 0:
            return result
        features = trace_features(rows,down,up)
        if features is None:return result
        votes=np.sum(np.clip((features[self.columns]-self.means)/self.scales,-5,5)*self.weights,axis=1)
        recent=self.recent.compare(rows,down,up)
        joint=0.
        if recent["建议0"]:
            relative=min(1.,evidence["支持0分数"]/max(1e-8,evidence["单样本影响幅度"]))
            joint=float(relative*recent["相对间隔"])
        minimum=float(min(votes))
        why=("各次拟合均支持0" if minimum>self.min_vote else
             "首尾与近期波形共同支持0" if joint>self.agreement else "")
        result["跨场复核"]=dict(最低支持0分数=minimum,最低分数门限=self.min_vote,
                              联合支持=joint,联合门限=self.agreement,近期对照=recent,状态=why or "保留9")
        if why:result.update(candidate=0,reason=why)
        return result
