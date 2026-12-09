"""用静止重力建立参考系，输出钟楼原始/平滑的三个相对角（弧度）。"""
import math

def dot(a,b):
    return sum(x*y for x,y in zip(a,b))

def unit(v):
    n=math.sqrt(dot(v,v)) or 1.
    return [x/n for x in v]

def cross(a,b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]

def mul(a,b):
    w,x,y,z=a
    v,i,j,k=b
    return [w*v-x*i-y*j-z*k,w*i+x*v+y*k-z*j,w*j-x*k+y*v+z*i,w*k+x*j-y*i+z*v]

def rotate(q,v):
    return mul(mul(q,[0]+list(v)),[q[0],-q[1],-q[2],-q[3]])[1:]

class Pose:
    def __init__(self):
        self.q=[1.,0.,0.,0.]
        self.up=None
        self.raw=self.smooth=None

    def zero(self,rows):
        acc=[sum(r[i] for r in rows)/len(rows) for i in range(2,5)]
        self.up=unit(acc)
        self.bias=[sum(r[i] for r in rows)/len(rows) for i in range(5,8)]
        axis=[1,0,0] if abs(self.up[0])<.8 else [0,1,0]
        self.ray=axis
        self.right=unit(cross(axis,self.up))
        self.forward=cross(self.up,self.right)
        self.q=[1.,0.,0.,0.]
        self.raw=self.smooth=None

    def step(self,row,cutoff):
        if self.up is None:
            return None
        w=[math.radians(row[i+5]-self.bias[i]) for i in range(3)]
        a=row[2:5]
        if abs(math.sqrt(dot(a,a))-1000)<65 and dot(w,w)<math.radians(5)**2:
            q=self.q
            correction=cross(unit(a),rotate([q[0],-q[1],-q[2],-q[3]],self.up))
            w=[u+.8*v for u,v in zip(w,correction)]
        speed=math.sqrt(dot(w,w))
        if speed>1e-10:
            half=speed*.005
            self.q=unit(mul(self.q,[math.cos(half)]+[v*math.sin(half)/speed for v in w]))
        ray=rotate(self.q,self.ray)
        vertical=max(-1.,min(1.,dot(ray,self.up)))
        level=unit([u-v*vertical for u,v in zip(self.up,ray)])
        up=rotate(self.q,self.up)
        angles=[math.atan2(dot(ray,self.right),dot(ray,self.forward)),
                math.asin(vertical)-math.asin(dot(self.ray,self.up)),
                math.atan2(dot(cross(level,up),ray),dot(level,up))]
        if self.raw is None:
            self.raw=self.smooth=angles
        else:
            self.raw=[old+math.atan2(math.sin(new-old),math.cos(new-old)) for old,new in zip(self.raw,angles)]
            gain=-math.expm1(-2*math.pi*cutoff*.01) if cutoff else 1.
            self.smooth=[s+gain*(v-s) for s,v in zip(self.smooth,self.raw)]
        return [self.raw,self.smooth]
