"""由六轴估计短笔画的相对形状。输出均为尺度归一化的运动指标。"""
import numpy as np
try:
    from scipy.integrate import cumulative_trapezoid
except ImportError:  # PYNQ 镜像的 SciPy 1.3 使用旧函数名。
    from scipy.integrate import cumtrapz as cumulative_trapezoid
from scipy.ndimage import median_filter
from scipy.signal import butter, sosfiltfilt
from scipy.spatial.transform import Rotation


def trace_features(rows,down,up,*,rest_edges=True):
    r=np.asarray(rows,dtype=float)
    before=r[:,0]<down;after=r[:,0]>=up
    window=np.flatnonzero((r[:,0]>=down-18)&(r[:,0]<=up+18))
    if before.sum()<70 or after.sum()<70 or len(window)<35:return None
    sos=butter(2,4,fs=100,output="sos")
    raw=median_filter(r[:,2:8],size=(3,1),mode="nearest")
    smooth=sosfiltfilt(sos,raw,axis=0)
    acc=smooth[:,:3];spin=smooth[:,3:]
    g0=np.median(spin[before][-70:],axis=0);g1=np.median(spin[after][:70],axis=0)
    spin=spin-(g0+g1)/2
    # Gyro transports the measured acceleration into the frame at the start of the record.
    dr=Rotation.from_rotvec(np.deg2rad((spin[:-1]+spin[1:])*.005)).as_quat()
    q=np.empty((len(r),4));q[0]=[0,0,0,1]
    for i,(a,b,c,d) in enumerate(dr):
        x,y,z,w=q[i]
        q[i+1]=[w*a+x*d+y*c-z*b,w*b+y*d+z*a-x*c,w*c+z*d+x*b-y*a,w*d-x*a-y*b-z*c]
    world=Rotation.from_quat(q).apply(acc)
    start=np.median(world[before][-70:],axis=0);end=np.median(world[after][:70],axis=0)
    vertical=start/np.linalg.norm(start)
    t=np.clip((r[:,0]-down)/(up-down),0,1)[:,None]
    linear=world-((1-t)*start+t*end)
    strength=np.sqrt(np.sum((linear[window]/70)**2,axis=1)+np.sum((spin[window]/15)**2,axis=1))
    mass=np.cumsum(np.maximum(strength-.3,0)**2)
    if mass[-1]<=0:return None
    first,last=np.searchsorted(mass,mass[-1]*np.array([.01,.99]))
    lo=max(0,window[first]-8);hi=min(len(r),window[last]+9)
    if rest_edges:
        # Integrate from just before motion onset through the last slow part of pen-up.
        # A percentile cut alone can impose zero velocity while the hand is still moving.
        noise=np.sqrt(np.sum((linear[before][-70:]/70)**2,axis=1)+np.sum((spin[before][-70:]/15)**2,axis=1))
        active=strength>max(.32,3*np.quantile(noise,.9))
        sustained=np.flatnonzero(np.convolve(active.astype(int),np.ones(9,int),mode="same")>=7)
        if len(sustained)<10:return None
        lo=max(0,window[sustained[0]]-15);hi=min(len(r),window[sustained[-1]]+16)
    if hi-lo<30:return None
    v=cumulative_trapezoid(linear[lo:hi],dx=.01,axis=0,initial=0)
    v-=np.linspace(0,1,len(v))[:,None]*v[-1]
    pos=cumulative_trapezoid(v,dx=.01,axis=0,initial=0)
    arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(pos,axis=0),axis=1))]
    if arc[-1]<.3:return None
    pos/=arc[-1];arc/=arc[-1]
    # Equal distances along the estimated path, independent of how long the pen paused.
    path=np.column_stack([np.interp(np.linspace(0,1,41),arc,axis) for axis in pos.T])
    radius=np.linalg.norm(path,axis=1)
    endpoint=path[-1];tail=endpoint-path[30];rise=path@vertical
    near=18+int(np.argmin(radius[18:37]))
    after_loop=endpoint-path[near]
    turn=cumulative_trapezoid(spin[lo:hi],dx=.01,axis=0,initial=0)
    turn/=max(1.,np.sum(np.linalg.norm(np.diff(turn,axis=0),axis=1)))
    # Net gap, signed upright component, then the extent and orientation of the last quarter.
    net=[radius[-1],endpoint@vertical,np.linalg.norm(endpoint-(endpoint@vertical)*vertical)]
    shape=[*net,np.linalg.norm(tail)/.25,tail@vertical/.25,radius[near],np.linalg.norm(after_loop),
           after_loop@vertical,rise.max()-rise[-1],np.linalg.norm(path[10])/.25]
    # Changes of wrist angle during the approach to and departure from the endpoints.
    angles=turn[np.linspace(0,len(turn)-1,5).astype(int)]
    # A closed loop approaches the seam with a tangent similar to its departure;
    # a descending tail can change both the tangent and end-to-start distance profile.
    def unit(a):
        return a/max(1e-8,np.linalg.norm(a))
    tangents=[]
    for width in (4,8):
        incoming=unit(path[-1]-path[-1-width]);outgoing=unit(path[width])
        tangents.extend([outgoing@incoming,incoming@vertical,outgoing@vertical])
    separation=np.linalg.norm(path-path[-1],axis=1)
    phases=np.arange(5,41,5)
    return np.r_[shape,angles[1],angles[-1]-angles[-2],angles[-1],
                 tangents,radius[phases],separation[phases[:-1]],rise[phases]]
