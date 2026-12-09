"""十类波形读数器。部署只需 NumPy 和既有的六轴预处理。"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from 模型 import board_feature


def representation(rows,down,up):
    x=board_feature(rows,down,up,4.)
    r=np.asarray(rows,dtype=float)
    baseline=np.median(r[r[:,0]<down][-70:,2:8],axis=0)
    motion=r[(r[:,0]>=down)&(r[:,0]<up),2:8]-baseline
    magnitudes=np.stack([np.linalg.norm(motion[:,k:k+3],axis=1) for k in (0,3)],axis=1)
    amplitude=np.log1p(np.quantile(magnitudes,[.75,.9,.95],axis=0)).ravel()
    up_axis=baseline[:3]/np.linalg.norm(baseline[:3])
    # Register roll/pitch to gravity. Absolute yaw is unavailable on the six-axis board.
    normal=np.array([0.,0.,1.]);forward=normal-(normal@up_axis)*up_axis
    length=np.linalg.norm(forward)
    forward=forward/max(length,.001)
    basis=np.column_stack((up_axis,np.cross(forward,up_axis),forward))
    aligned=np.column_stack([x[:,k:k+3]@basis for k in (0,3)])
    return x,aligned,amplitude,length


def filters():
    rng=np.random.default_rng(120226)
    result=[]
    for width,stride in ((3,1),(5,1),(5,2),(7,3)):
        kernels=rng.normal(size=(64,8,width))
        # Include both single-sensor and cross-sensor responses.
        mask=rng.random((64,8))>.48
        mask[np.arange(64),np.arange(64)%8]=True
        kernels-=kernels.mean(axis=2,keepdims=True);kernels*=mask[:,:,None]
        kernels/=np.maximum(np.linalg.norm(kernels.reshape(64,-1),axis=1)[:,None,None],1e-8)
        result.append((width,stride,kernels,rng.uniform(-.55,.55,size=64)))
    return result


def describe(x,amp,kernels,kind):
    seq=np.column_stack((x,np.linalg.norm(x[:,:3],axis=1),np.linalg.norm(x[:,3:],axis=1)))
    # Keep signed phase information, changes of direction and physical amplitude.
    phases=x.reshape(8,5,6).mean(axis=1)
    area=[np.cross(x[:-1,k:k+3],x[1:,k:k+3]).mean(axis=0) for k in (0,3)]
    f=[amp,phases.ravel(),(x*x).mean(axis=0),*area]
    if kind=="phase":return np.concatenate(f)
    for width,stride,weights,bias in kernels:
        frames=sliding_window_view(seq,1+(width-1)*stride,axis=0)[:,:,::stride]
        response=frames.reshape(len(frames),-1)@weights.reshape(len(weights),-1).T+bias
        halves=np.array_split(response,2,axis=0)
        f.append(response.max(axis=0))
        f.extend((h>0).mean(axis=0) for h in halves)
    return np.concatenate(f)


class WaveReader:
    def __init__(self,path):
        with np.load(path,allow_pickle=False) as f:
            self.model=str(f["kind"]);self.pose=str(f["pose"])
            self.mean=f["mean"];self.scale=f["scale"];self.weight=f["weight"]
            self.override=float(f["override"]);self.reject=float(f["reject"])
            self.kernels=[(int(f[f"width{i}"]),int(f[f"stride{i}"]),f[f"weights{i}"],f[f"bias{i}"]) for i in range(int(f["groups"]))]
        if self.weight.shape!=(len(self.mean),10) or self.scale.shape!=self.mean.shape or not np.all(self.scale>0):
            raise ValueError("十类判别参数不完整")

    def predict(self,rows,down,up):
        x,a,amp,orientation=representation(rows,down,up)
        if self.pose=="aligned" and orientation<.35:
            return dict(candidate=None,reason="当前板面朝向超出开发范围",ranking=[],margin=0.)
        raw=describe(a if self.pose=="aligned" else x,amp,self.kernels,self.model)
        z=np.clip((raw-self.mean)/self.scale,-5,5)@self.weight
        order=np.argsort(z)[::-1];gap=float(z[order[0]]-z[order[1]])
        return dict(candidate=int(order[0]),reason="",margin=gap,
                    ranking=[dict(digit=int(k),score=float(z[k])) for k in order[:3]])
