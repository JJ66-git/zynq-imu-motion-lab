"""Two independent ten-class predictions, one spectral and one convolutional.
The deployment path uses NumPy/SciPy, including the trained convolutional network.
"""
from pathlib import Path
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from 最终跨场模型 import Reader as PreviousReader
from 十类波形 import representation
from 谐波识别 import HarmonicReader,harmonic,score

VERSION="六轴十类-v4.0-双模型"
CNN_FILE=Path(__file__).with_name("十类短卷积.npz")
SPECTRUM_FILE=Path(__file__).with_name("十类谐波.npz")


class ShortConvReader:
    def __init__(self,path):
        with np.load(path,allow_pickle=False) as f:
            self.pose=int(f["pose"]);self.mean=f["mean"];self.scale=f["scale"]
            self.layers=[(f[k+".weight"],f[k+".bias"]) for k in ("c1","c2","c3","fc","head")]
            self.eligible=f["eligible"].astype(bool)
        shapes=((24,8,5),(32,24,5),(32,32,3),(48,166),(10,48))
        if (self.pose not in (0,1) or self.eligible.shape!=(10,) or self.mean.shape!=(6,)
                or self.scale.shape!=(6,) or not np.all(self.scale>0)
                or not all(w.shape==s and b.shape==(s[0],) and np.isfinite(w).all() and np.isfinite(b).all()
                           for (w,b),s in zip(self.layers,shapes))):
            raise ValueError("本场短卷积模型参数有误")

    def scores(self,x,amp):
        x=np.column_stack([x,np.linalg.norm(x[:,:3],axis=1),np.linalg.norm(x[:,3:],axis=1)]).astype(np.float32)
        for i,(weight,bias) in enumerate(self.layers[:3]):
            width=weight.shape[-1];n=len(x)
            frames=sliding_window_view(np.pad(x,((width//2,width//2),(0,0))),width,axis=0)
            x=np.maximum(0,frames.reshape(n,-1)@weight.reshape(len(weight),-1).T+bias)
            if i==0:x=x.reshape(20,2,-1).mean(axis=1)
        a=np.clip((amp-self.mean)/self.scale,-5,5)
        f=np.r_[x.T.reshape(32,4,5).mean(axis=2).ravel(),x.max(axis=0),a].astype(np.float32)
        w,b=self.layers[3];hidden=np.maximum(0,w@f+b);w,b=self.layers[4]
        logits=w@hidden+b;prob=np.exp(logits-logits.max());return prob/prob.sum()


class Reader(PreviousReader):
    def __init__(self,model,parameters,correction,recent,spectrum,cnn):
        super().__init__(model,parameters,correction,recent)
        self.spectrum=HarmonicReader(spectrum);self.cnn=ShortConvReader(cnn)

    def classify(self,rows,down,up):
        result=super().classify(rows,down,up)
        previous=result["candidate"];result["v3.2首判"]=previous
        if previous is None:return result
        raw,aligned,amp,strength=representation(rows,down,up)
        if strength<.35 and (self.spectrum.pose=="aligned" or self.cnn.pose):
            result["十类双判"]=dict(采用=False,依据="姿态超出对齐范围")
            return result
        hs=self.spectrum
        feat=harmonic(aligned if hs.pose=="aligned" else raw,amp,hs.mode)
        spec=score(feat[None,:],hs.method,hs.center,hs.scale,hs.w)[0]
        conv=self.cnn.scores(aligned if self.cnn.pose else raw,amp)
        a,b=int(np.argmax(spec)),int(np.argmax(conv))
        allow=bool(a==b and self.cnn.eligible[a])
        change=allow and a!=previous
        result["十类双判"]=dict(谐波候选=a,短卷积候选=b,类别有跨日支持=bool(self.cnn.eligible[a]),
                               采用=change,谐波间隔=float(np.sort(spec)[-1]-np.sort(spec)[-2]),
                               卷积间隔=float(np.sort(conv)[-1]-np.sort(conv)[-2]))
        if change:
            result.update(candidate=a,reason=f"谐波与短卷积均选 {a}，旧版为 {previous}")
        return result
