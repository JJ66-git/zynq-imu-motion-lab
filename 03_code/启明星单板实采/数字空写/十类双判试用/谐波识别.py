"""整笔谐波描述量。频率编号的单位是每笔周期数。"""
from pathlib import Path
import numpy as np
from 十类波形 import representation


def harmonic(x,amp,mode):
    sensor=np.column_stack((x,np.linalg.norm(x[:,:3],axis=1),np.linalg.norm(x[:,3:],axis=1)))
    coeff=np.fft.rfft(sensor-sensor.mean(axis=0),axis=0)[1:8]/len(x)
    power=np.abs(coeff)
    fields=[amp,np.log1p(10*power).ravel()]
    # Within a triad, a common phase shift disappears from the cross spectrum.
    # Reversing the order conjugates it. Keep the real and absolute imaginary parts.
    for i,j in ((0,1),(1,2),(2,0),(3,4),(4,5),(5,3),(6,7)):
        cross=coeff[:,i]*coeff[:,j].conj()
        fields.extend((np.arcsinh(25*cross.real),np.arcsinh(25*np.abs(cross.imag))))
    if mode=="two_parts":
        # Coarse time order restores some distinctions lost by global Fourier magnitudes.
        fields.extend([x.reshape(4,10,6).mean(1).ravel(),x[:10].std(0),x[-10:].std(0)])
    return np.concatenate(fields)


class HarmonicReader:
    def __init__(self,path):
        with np.load(path,allow_pickle=False) as f:
            self.pose=str(f["pose"]);self.mode=str(f["mode"]);self.method=str(f["method"])
            self.center=f["center"];self.scale=f["scale"];self.w=f["w"]
            self.reject=float(f["reject"]);self.override=float(f["override"])
        if self.center.shape!=self.scale.shape or np.any(self.scale<=0):raise ValueError("谐波参数无效")

    def predict(self,rows,down,up):
        x,a,amp,strength=representation(rows,down,up)
        if self.pose=="aligned" and strength<.35:
            return dict(candidate=None,reason="板面朝向超出开发范围",ranking=[],margin=0.)
        q=harmonic(a if self.pose=="aligned" else x,amp,self.mode)
        scores=score(q[None,:],self.method,self.center,self.scale,self.w)[0]
        order=np.argsort(scores)[::-1]
        return dict(candidate=int(order[0]),margin=float(scores[order[0]]-scores[order[1]]),
                    ranking=[dict(digit=int(k),score=float(scores[k])) for k in order[:3]],reason="")


def score(X,method,center,scale,w):
    if method=="ridge":return np.clip((X-center)/scale,-5,5)@w
    # 45 pairwise discriminants, each built with examples of just its two digits.
    logits=np.einsum("npc,pc->np",np.clip((X[:,None,:]-center)/scale,-5,5),w)
    logits=np.tanh(logits)
    result=np.zeros((len(X),10));p=0
    for a in range(10):
        for b in range(a+1,10):
            result[:,a]+=logits[:,p];result[:,b]-=logits[:,p];p+=1
    return result/9
