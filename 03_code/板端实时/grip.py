"""可选的 0/6/9 握法校准。只接受人标记的实采样本，先对齐方向再比距离。"""
from pathlib import Path
import numpy as np
import edge_model  # 同时支持工程目录与板端的扁平部署目录。
from 个人判读 import start_gravity, POSE_COS, MIN_HORIZONTAL_PROJECTION, RIVAL_DISTANCE_RATIO
from 十类波形 import representation
from 模型 import warp

DIGITS=(0,6,9)

class Grip:
    def __init__(self,base,folder):
        self.base=base
        self.folder=Path(folder)
        self.folder.mkdir(parents=True,exist_ok=True)
        self.refs={d:[] for d in DIGITS}
        for digit in DIGITS:
            for path in sorted(self.folder.glob("%s_*.npz"%digit))[-8:]:
                with np.load(path,allow_pickle=False) as z:self.refs[digit].append((z["pose"],z["wave"]))

    def counts(self):
        return {str(d):len(self.refs[d]) for d in DIGITS}

    def add(self,digit,key,rows,down,up):
        if digit not in DIGITS:raise ValueError("校准数字只能选 0、6、9")
        _,wave,_,strength=representation(rows,down,up)
        if strength<MIN_HORIZONTAL_PROJECTION:raise ValueError("这笔握姿不能对齐，请重录")
        pose=start_gravity(rows,down)
        if any(self.folder.glob("*_"+key+".npz")):raise ValueError("这笔已做过校准")
        path=self.folder/("%s_%s.npz"%(digit,key))
        temp=path.with_suffix(".tmp")
        with temp.open("wb") as out:np.savez(out,pose=pose,wave=wave)
        temp.replace(path)
        self.refs[digit]=(self.refs[digit]+[(pose,wave)])[-8:]

    def classify(self,rows,down,up):
        value=self.base.classify(rows,down,up)
        if min(map(len,self.refs.values()))<2 or value["candidate"] not in (*DIGITS,None):return value
        if value["status"]=="采集异常" or not value["ranking"]:return value
        pose=start_gravity(rows,down)
        banks={d:[wave for gravity,wave in refs if np.dot(gravity,pose)>=POSE_COS] for d,refs in self.refs.items()}
        if min(map(len,banks.values()))<2:return value
        try:_,wave,_,strength=representation(rows,down,up)
        except ValueError:return value
        if strength<MIN_HORIZONTAL_PROJECTION:return value
        scores={d:float(warp(wave,np.array(bank)).min()) for d,bank in banks.items()}
        first,second,_=sorted(scores,key=scores.get)
        competitor=scores[second]
        if value["candidate"] is None:
            other=self.base.others[~np.isin(self.base.other_labels,DIGITS)]
            competitor=min(competitor,float(warp(wave,other).min()))
        within=self.base.radius[first]
        value=dict(value,grip_distances=scores,before_grip=value["candidate"])
        if scores[first]<=within and scores[first]<RIVAL_DISTANCE_RATIO*competitor:
            value.update(status="已识别",candidate=first,reason="与当前握法的参考笔画接近")
        return value
