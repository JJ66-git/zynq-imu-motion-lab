"use strict";
// q maps sensor coordinates into the neutral frame established after a quiet interval.
const AirKinematics = (() => {
  const rad = Math.PI / 180;
  const dot = (a,b) => a.reduce((s,v,i)=>s+v*b[i],0);
  const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const unit = a => a.map(v=>v/(Math.hypot(...a)||1));
  const mul = ([a,b,c,d],[e,f,g,h]) =>
    [a*e-b*f-c*g-d*h,a*f+b*e+c*h-d*g,a*g-b*h+c*e+d*f,a*h+b*g-c*f+d*e];
  const inv = ([w,x,y,z]) => [w,-x,-y,-z];
  const rot = (q,v) => mul(mul(q,[0,...v]),inv(q)).slice(1);
  function advance(q,omega,dt) {
    const speed=Math.hypot(...omega);
    if(speed<1e-10)return q;
    const half=speed*dt/2, gain=Math.sin(half)/speed;
    return unit(mul(q,[Math.cos(half),...omega.map(x=>x*gain)]));
  }
  class Tracker {
    constructor(){this.frames=[];this.epoch=0;this.restart();}
    restart(){
      this.q=[1,0,0,0];this.up=null;this.bias=[0,0,0];this.aSum=[0,0,0];
      this.wSum=[0,0,0];this.quietCount=0;this.quietSince=null;this.epoch++;
      this.restGravity=1000;this.startAccel=null;this.startGyro=null;
    }
    push(row,prev) {
      if(prev&&(row.seq!==prev.seq+1||row.ms-prev.ms>20))this.restart();
      const a=[row.ax_mg,row.ay_mg,row.az_mg],w=[row.gx_dps,row.gy_dps,row.gz_dps];
      let message="";
      if(!this.up){
        // Accept the bias of a stationary physical IMU, and check stability across the whole interval.
        const plausible=Math.abs(Math.hypot(...a)-1000)<150&&Math.hypot(...w)<12;
        const steady=this.quietSince===null ||
          (a.every((v,k)=>Math.abs(v-this.startAccel[k])<40) &&
           w.every((v,k)=>Math.abs(v-this.startGyro[k])<3));
        const quiet=plausible&&steady;
        if(quiet){
          if(this.quietSince===null){this.quietSince=row.ms;this.startAccel=a;this.startGyro=w;}
          this.quietCount++;
          for(let k=0;k<3;k++){this.aSum[k]+=a[k];this.wSum[k]+=w[k];}
          if(row.ms-this.quietSince>=640&&this.quietCount>=32){
            const up=unit(this.aSum);
            if(Math.abs(up[0])>.8)message="请将小臂放平";
            else{
              this.up=up;this.right=unit(cross([1,0,0],up));
              // right = X cross up; level forward = up cross right.
              this.forward=unit(cross(up,this.right));
              this.bias=this.wSum.map(v=>v/this.quietCount);
              this.restGravity=Math.hypot(...this.aSum)/this.quietCount;
            }
          }
        }else{
          this.quietCount=0;this.quietSince=null;this.aSum=[0,0,0];this.wSum=[0,0,0];
        }
        message ||= this.up?"零位已建立":"小臂水平静止 0.65 s";
      }else{
        const omega=w.map((v,k)=>(v-this.bias[k])*rad);
        // Only use gravity feedback near rest: dynamic specific force corrupts tilt.
        const quiet=Math.abs(Math.hypot(...a)-this.restGravity)<65&&Math.hypot(...omega)<5*rad;
        if(quiet&&row.state===0){
          const err=cross(unit(a),rot(inv(this.q),this.up));
          for(let k=0;k<3;k++)omega[k]+=0.8*err[k];
        }
        this.q=advance(this.q,omega,(row.ms-prev.ms)/1000);
      }
      let p=null, camera=null;
      if(this.up){
        const ray=rot(this.q,[1,0,0]),d=ray.map((v,i)=>v-(i===0?1:0));
        p=[dot(d,this.right),dot(d,this.up),dot(d,this.forward)];
        const vertical=Math.min(1,Math.max(-1,dot(ray,this.up)));
        const level=unit(this.up.map((v,i)=>v-ray[i]*vertical));
        const cameraUp=rot(this.q,this.up);
        camera=[Math.atan2(dot(ray,this.right),dot(ray,this.forward)),
          Math.asin(vertical)-Math.asin(this.up[0]),
          Math.atan2(dot(cross(level,cameraUp),ray),dot(level,cameraUp))];
      }
      this.frames.push({p,camera,epoch:this.epoch,message});
    }
  }
  const curves = {
    "2":[[[.0,.50],[.34,.94],[.88,.97],[.87,.64]],[[.87,.64],[.88,.42],[.20,.18],[.02,.02]],[[.02,.02],[.29,.03],[.63,.03],[.90,.04]]],
    "3":[[[.05,.82],[.35,1.08],[1.06,.93],[.75,.63]],[[.75,.63],[.61,.52],[.43,.52],[.34,.50]],[[.34,.50],[1.08,.57],[1.10,-.10],[.45,.02]],[[.45,.02],[.23,.02],[.11,.11],[.04,.18]]]
  };
  function target(digit,t){
    if(digit==="8")return [.27*Math.sin(4*Math.PI*t),.39*Math.sin(2*Math.PI*t)];
    const c=curves[digit],pos=t*c.length,i=Math.min(c.length-1,Math.floor(pos));
    const u=pos-i, f=u*u*(3-2*u),b=1-f; // Ease through stroke corners to keep velocity continuous.
    const point=[0,1].map(k=>b*b*b*c[i][0][k]+3*b*b*f*c[i][1][k]+3*b*f*f*c[i][2][k]+f*f*f*c[i][3][k]);
    return [(point[0]-.45)*.76,(point[1]-.48)*.85];
  }
  function demo(digit){
    // Forward model: curve -> prescribed orientation -> gyro and specific force.
    // Only the simulated sensor channels, times and pen state reach the estimator.
    const hz=200,L=.28,start=260,span=620,count=start+span+42;
    const qs=[],dirs=[];
    for(let i=0;i<count;i++){
      const t=Math.min(1,Math.max(0,(i-start)/span));
      const easing=t*t*(3-2*t);
      const prep=Math.min(1,Math.max(0,(i-150)/92));
      const [x,y]=target(digit,easing).map(v=>v*(prep*prep*(3-2*prep)));
      const d=[Math.sqrt(1-x*x-y*y),-x,y];
      dirs.push(d);
      qs.push(unit([1+d[0],0,-d[2],d[1]]));
    }
    let fx=0,fy=0;
    return qs.map((q,i)=>{
      const diff=mul(inv(qs[Math.max(0,i-1)]),q);
      const sn=Math.hypot(...diff.slice(1)), gain=sn?2*Math.atan2(sn,diff[0])*hz/(sn*rad):0;
      const w=diff.slice(1).map((v,k)=>Math.round(v*gain+[1,-1,2][k]));
      const lo=dirs[Math.max(0,i-1)],hi=dirs[Math.min(count-1,i+1)];
      const specific=dirs[i].map((v,k)=>(hi[k]+lo[k]-2*v)*L*hz*hz/9.80665+(k===2?1:0));
      const a=rot(inv(q),specific).map((v,k)=>Math.round(v*1000+4*Math.sin(.92*i+k)));
      fx+=Math.floor((a[0]-fx)/2);fy+=Math.floor((a[1]-fy)/2);
      return {origin:"demo",seq:i,ms:i*5,ax_mg:a[0],ay_mg:a[1],az_mg:a[2],gx_dps:w[0],gy_dps:w[1],gz_dps:w[2],
        fx_mg:fx,fy_mg:fy,state:i>=start&&i<=start+span?1:0,candidate:-1,command:-1,page:1,detail:0};
    });
  }
  function cameraDemo(){
    const rows=[],hz=200, step=(x)=>{const u=Math.max(0,Math.min(1,x));return u*u*(3-2*u);};
    let prev=[1,0,0,0],fx=0,fy=0;
    for(let i=0;i<=1400;i++){
      const t=i/hz, burst=step((t-2.65)/.22)*(1-step((t-3.85)/.22));
      const yaw=.82*step((t-1.05)/4)+.050*burst*Math.sin(2*Math.PI*6*t);
      const tilt=.43*step((t-4.95)/.35)+.045*burst*Math.cos(2*Math.PI*6*t);
      const roll=.065*burst*Math.sin(2*Math.PI*6*t+.4);
      const q=mul(mul([Math.cos(yaw/2),0,0,-Math.sin(yaw/2)],[Math.cos(tilt/2),0,-Math.sin(tilt/2),0]),[Math.cos(roll/2),Math.sin(roll/2),0,0]);
      const dq=mul(inv(prev),q);prev=q;
      const k=Math.hypot(...dq.slice(1)),s=k?2*Math.atan2(k,dq[0])*hz/(k*rad):0;
      const g=dq.slice(1).map((v,j)=>Math.round(v*s+[1,-1,2][j]));
      const a=rot(inv(q),[0,0,1]).map(v=>Math.round(v*1000));
      fx+=Math.floor((a[0]-fx)/2);fy+=Math.floor((a[1]-fy)/2);
      rows.push({origin:"demo",seq:i,ms:i*5,ax_mg:a[0],ay_mg:a[1],az_mg:a[2],gx_dps:g[0],gy_dps:g[1],gz_dps:g[2],
        fx_mg:fx,fy_mg:fy,state:t>=1&&t<=5.5?1:0,candidate:-1,command:-1,page:1,detail:0});
    }
    return rows;
  }
  return {Tracker,demo,cameraDemo};
})();
if(typeof module!=="undefined")module.exports=AirKinematics;
