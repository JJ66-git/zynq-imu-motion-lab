"""竖直平面书写的相对回差指标。模型只读六轴与起止序号。"""
import numpy as np
try:
    from scipy.integrate import cumulative_trapezoid
except ImportError:  # PYNQ 镜像的 SciPy 1.3 使用旧函数名。
    from scipy.integrate import cumtrapz as cumulative_trapezoid
from scipy.signal import butter, sosfiltfilt


def return_ratio(rows, down, up):
    r=np.asarray(rows,dtype=float)
    before=r[:,0]<down
    writing=np.flatnonzero((r[:,0]>=down-18)&(r[:,0]<=up+18))
    if before.sum()<70 or len(writing)<35:
        return None
    low=butter(2,4,fs=100,output="sos")
    acc=sosfiltfilt(low,r[:,2:5],axis=0)
    gyro=sosfiltfilt(low,r[:,5:8]-np.median(r[before,5:8][-100:],axis=0),axis=0)
    motion=sosfiltfilt(butter(2,[.35,4],fs=100,btype="bandpass",output="sos"),acc,axis=0)
    strength=np.sqrt(np.sum((gyro[writing]/15)**2,axis=1)+np.sum((motion[writing]/70)**2,axis=1))
    mass=np.cumsum(np.maximum(strength-.25,0)**2)
    if mass[-1]<=0:return None
    first,last=np.searchsorted(mass,mass[-1]*np.array([.01,.99]))
    left=max(0,writing[first]-8);right=min(len(r),writing[last]+9)
    z=np.linalg.norm(acc,axis=1)
    dynamic=z[left:right]-np.median(z[before][-70:])
    if len(dynamic)<25 or np.sqrt(np.mean(dynamic**2))<10:
        return None
    # Relative vertical-motion proxy. The motion starts and ends at rest.
    v=cumulative_trapezoid(dynamic,dx=.01,initial=0.)
    v-=np.linspace(0.,1.,len(v))*v[-1]
    displacement=cumulative_trapezoid(v,dx=.01,initial=0.)
    span=np.ptp(displacement)
    return float(abs(displacement[-1])/span) if span>1e-8 else None
