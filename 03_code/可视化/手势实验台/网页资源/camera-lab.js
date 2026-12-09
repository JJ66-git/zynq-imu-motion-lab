"use strict";
const CameraLab=(()=>{
  const $=id=>document.getElementById(id), tau=2*Math.PI, deg=180/Math.PI;
  const dot=(a,b)=>a.reduce((sum,v,i)=>sum+v*b[i],0);
  const sub=(a,b)=>a.map((v,i)=>v-b[i]);
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const unit=v=>v.map(x=>x/(Math.hypot(...v)||1));
  const limit=(n,a,b)=>Math.max(a,Math.min(b,n));
  const colors={raw:"#ffb773",filtered:"#7eedd1",ink:"#1b393b"};
  let frames=null,rows=[],cursor=0,series=[],fc=1.5,seek=null,hits=[];
  const faces=[];
  function face(points,color,decor=[]){faces.push({points,color,decor});}
  function tier(y,h,r,palette,kind){
    for(let i=0;i<4;i++){
      const a=i*Math.PI/2, nx=Math.sin(a),nz=Math.cos(a);
      const p=(x,v,z=0)=>[nx*(r+z)+nz*x,y+v,nz*(r+z)-nx*x];
      const dec=[];
      const add=(shape,color)=>dec.push([shape.map(([x,v])=>p(x,v,.002)),color]);
      const rect=(x1,x2,y1,y2,c)=>add([[x1,y1],[x2,y1],[x2,y2],[x1,y2]],c);
      if(kind==="clock"){
        const cy=h*.53,cr=.355;
        const circle=(radius,color)=>add(Array.from({length:40},(_,j)=>[radius*Math.cos(j*tau/40),cy+radius*Math.sin(j*tau/40)]),color);
        circle(cr+.034,"#244748");circle(cr+.014,"#b78e4a");circle(cr,"#fff3c8");
        for(let j=0;j<12;j++){
          const b=j*tau/12,d=j%3===0 ? .070 : .042,rx=Math.sin(b),ry=Math.cos(b);
          add([[rx*(cr-d)-ry*.010,cy+ry*(cr-d)+rx*.010],[rx*cr-ry*.010,cy+ry*cr+rx*.010],
            [rx*cr+ry*.010,cy+ry*cr-rx*.010],[rx*(cr-d)+ry*.010,cy+ry*(cr-d)-rx*.010]],"#304646");
        }
        add([[-.019,cy+.006],[-.174,cy+.150],[-.014,cy-.018],[.018,cy-.01]],"#243a3a");
        add([[-.01,cy-.018],[.205,cy+.18],[.014,cy+.018]],"#243a3a");circle(.026,"#936736");
        rect(-r+.015,-r+.065,.02,h-.02,"#dbb484");rect(r-.065,r-.015,.02,h-.02,"#dbb484");
      }else if(kind==="shaft"){
        for(const x of [-.20,.20]){
          rect(x-.085,x+.085,h*.46,h*.79,"#d9c59c");
          rect(x-.059,x+.059,h*.49,h*.765,"#385258");rect(x-.008,x+.008,h*.49,h*.765,"#ac997b");
        }
        rect(-.13,.13,.012,.52,"#504a40");rect(-.105,.105,.02,.46,"#665648");
        for(let j=1;j<=5;j++)rect(-r,r,j*.22,j*.22+.009,"#907c64");
      }
      face([p(-r,0),p(r,0),p(r,h),p(-r,h)],palette[i],dec);
    }
    face([[-r,y+h,-r],[r,y+h,-r],[r,y+h,r],[-r,y+h,r]],palette[1]);
  }
  const stone=["#c2a282","#ae9075","#9a876a","#bda58a"], lip=["#ddd0ad","#c0b28e","#a99e82","#d4c8a4"];
  tier(0,.10,.88,lip);tier(.10,.12,.68,stone);tier(.22,1.46,.43,stone,"shaft");
  tier(1.68,.09,.51,lip);tier(1.77,.92,.49,stone,"clock");tier(2.69,.10,.56,lip);
  const roofColors=["#3f7971","#30645e","#2a5956","#4d8378"];
  for(let i=0;i<4;i++){
    const b=i*Math.PI/2,n=[Math.sin(b),Math.cos(b)],r=.62;
    face([[r*(n[0]-n[1]),2.79,r*(n[1]+n[0])],[r*(n[0]+n[1]),2.79,r*(n[1]-n[0])],[0,3.48,0]],roofColors[i]);
  }
  tier(3.48,.14,.025,["#d1ab70","#b29161","#a38359","#d1ab70"]);
  function orbit(a){
    const az=1.6*limit(a[0],-1.25,1.25)-.48,el=limit(a[1],-.65,.90);
    return [4.1*Math.sin(az),1.40+1.35*Math.sin(el),4.1*Math.cos(az)];
  }
  function perspective(eye,target,roll,focal,cx,cy){
    const forward=unit(sub(target,eye)),right=unit(cross(forward,[0,1,0])),up=cross(right,forward);
    const c=Math.cos(roll),s=Math.sin(roll);
    return p=>{const v=sub(p,eye),z=dot(v,forward);if(z<=.02)return null;
      const x=dot(v,right),y=dot(v,up);
      return [cx+focal*(c*x+s*y)/z,cy-focal*(-s*x+c*y)/z,z];};
  }
  function context(id){
    const c=$(id),w=c.clientWidth,h=c.clientHeight;
    if(!w||!h)return null;
    const dpr=Math.min(2,devicePixelRatio||1);
    if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr);}
    const ctx=c.getContext("2d");ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);return {ctx,w,h};
  }
  function polygon(ctx,pts,fill,color,width=1){
    if(pts.length<2||pts.some(p=>!p))return;
    ctx.beginPath();pts.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));
    if(fill){ctx.closePath();ctx.fillStyle=fill;ctx.fill();}
    if(color){ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();}
  }
  function tower(ctx,project){
    const drawn=faces.map(f=>({f,pts:f.points.map(project)})).filter(x=>x.pts.every(Boolean));
    drawn.forEach(x=>{x.depth=x.pts.reduce((s,p)=>s+p[2],0)/x.pts.length;});
    drawn.sort((a,b)=>b.depth-a.depth);
    for(const {f,pts} of drawn){
      polygon(ctx,pts,f.color);
      for(const [points,fill] of f.decor)polygon(ctx,points.map(project),fill);
    }
  }
  function shot(id,angles){
    const c=context(id);if(!c)return;
    const {ctx,w,h}=c,eye=orbit(angles),pitch=limit(angles[1],-.65,.90);
    const target=[.30*Math.sin(angles[0]),2.05+2.9*pitch,0];
    const proj=perspective(eye,target,limit(angles[2],-.8,.8),h*1.52,w*.5,h*.50);
    const sky=ctx.createLinearGradient(0,0,0,h);sky.addColorStop(0,"#acc9c6");sky.addColorStop(.70,"#f2e8ca");sky.addColorStop(1,"#d9c8a6");
    ctx.fillStyle=sky;ctx.fillRect(0,0,w,h);
    // Distant ridge supplies a horizontal roll reference, projected in world coordinates.
    const ridge=[];for(let i=0;i<100;i++){const a=i*tau/100;ridge.push([16*Math.sin(a),.42+.20*Math.sin(3*a)+.13*Math.cos(7*a),16*Math.cos(a)]);}
    for(let i=0;i<100;i++){const a=ridge[i],b=ridge[(i+1)%100];polygon(ctx,[a,b,[b[0],-4,b[2]],[a[0],-4,a[2]]].map(proj),"#95a99b","#95a99b",.7);}
    tower(ctx,proj);
    const col=id==="camRaw"?colors.raw:colors.filtered;
    ctx.fillStyle="#153437b8";ctx.fillRect(10,10,94,23);ctx.fillStyle="#fff";ctx.font="12px sans-serif";ctx.fillText(id==="camRaw"?"原始镜头":"防抖镜头",28,26);
    ctx.fillStyle=col;ctx.fillRect(17,17,5,9);
    const x=w/2,y=h/2;ctx.strokeStyle="#fff9";ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x-8,y);ctx.lineTo(x-3,y);ctx.moveTo(x+3,y);ctx.lineTo(x+8,y);ctx.moveTo(x,y-8);ctx.lineTo(x,y-3);ctx.moveTo(x,y+3);ctx.lineTo(x,y+8);ctx.stroke();
  }
  function overview(frame){
    const c=context("camMap");if(!c)return;
    const {ctx,w,h}=c;
    const sky=ctx.createLinearGradient(0,0,w,h);sky.addColorStop(0,"#1b383d");sky.addColorStop(1,"#10282b");ctx.fillStyle=sky;ctx.fillRect(0,0,w,h);
    const scale=Math.min(h*.195,w*.082);
    const proj=([x,y,z])=>[w*.5+scale*(.96*x+.28*z),h*.72+scale*(-.90*y+.40*z-.12*x),10+.12*x-.40*z-.26*y];
    for(let i=-5;i<=5;i++){
      polygon(ctx,[proj([i,0,-3]),proj([i,0,5])],null,"#345253");
      if(i>=-3)polygon(ctx,[proj([-5,0,i]),proj([5,0,i])],null,"#345253");
    }
    tower(ctx,proj);
    ctx.setLineDash([3,4]);polygon(ctx,Array.from({length:60},(_,i)=>proj(orbit([-.48+i*.032,0,0]))),null,"#688480",1);ctx.setLineDash([]);
    hits=[];
    if(frame){
      const lo=frame.start,n=cursor-lo+1,stride=Math.max(1,Math.floor(n/500));
      for(const k of ["raw","smooth"]){
        const pts=[];
        for(let i=lo;i<=cursor;i+=stride){const p=proj(orbit(series[i][k]));pts.push(p);if(k==="raw")hits.push([p[0],p[1],i]);}
        pts.push(proj(orbit(frame[k])));
        ctx.setLineDash(k==="raw"?[]:[5,3]);polygon(ctx,pts,null,k==="raw"?colors.raw:colors.filtered,k==="raw"?2:2.3);ctx.setLineDash([]);
        const pos=pts.at(-1);ctx.fillStyle=k==="raw"?colors.raw:colors.filtered;ctx.beginPath();ctx.arc(pos[0],pos[1],k==="raw"?4:3,0,tau);ctx.fill();
      }
      const pp=orbit(frame.raw),central=[0,2.05+2.9*frame.raw[1],0];ctx.setLineDash([2,5]);polygon(ctx,[proj(pp),proj(central)],null,"#b6c5b8");ctx.setLineDash([]);
      const mark=proj(pp);ctx.font="12px sans-serif";ctx.fillStyle="#f6c592";ctx.fillText("机位",mark[0]+9,mark[1]-7);
    }
    ctx.fillStyle="#c8d8d3";ctx.font="12px sans-serif";ctx.fillText("三维机位轨迹 · 虚拟轨道",14,21);
    const startX=w>500?w-191:14,dy=w>500?18:h-12;
    ctx.fillStyle=colors.raw;ctx.fillText("━ 原始",startX,dy);ctx.fillStyle=colors.filtered;ctx.fillText("┄ 平滑",startX+82,dy);
  }
  function calculate(){
    for(let i=series.length;i<frames.length;i++){
      const f=frames[i];
      if(!f?.camera){series.push(null);continue;}
      const prev=series[i-1], fresh=!prev||frames[i-1]?.epoch!==f.epoch;
      const dt=fresh?0:(rows[i].ms-rows[i-1].ms)/1000;
      const gain=fc===0?1:-Math.expm1(-tau*fc*dt);
      // Unwrap each angle across ±pi before smoothing. New epochs start independently.
      const raw=f.camera.map((v,k)=>fresh?v:prev.raw[k]+Math.atan2(Math.sin(v-prev.raw[k]),Math.cos(v-prev.raw[k])));
      const smooth=raw.map((v,k)=>fresh?v:prev.smooth[k]+gain*(v-prev.smooth[k]));
      const omega=rows[i].gz_dps;
      series.push({raw,smooth,start:fresh?i:prev.start,omega,omegaSmooth:fresh?omega:prev.omegaSmooth+gain*(omega-prev.omegaSmooth)});
    }
  }
  function draw(){
    if(!frames||$("cameraPage").hidden)return;
    calculate();const f=series[cursor];
    overview(f);shot("camRaw",f?.raw||[0,0,0]);shot("camSmooth",f?.smooth||[0,0,0]);
    $("camState").textContent=f?"同一输入 · "+((rows[cursor].ms-rows[0].ms)/1000).toFixed(3)+" s":(frames[cursor]?.message||"等待水平静置校准");
    for(const btn of document.querySelectorAll("[data-hz]"))btn.setAttribute("aria-pressed",String(Number(btn.dataset.hz)===fc));
  }
  function present(r,track,i,onSeek){
    if(rows!==r||frames!==track){rows=r;frames=track;series=[];}
    cursor=i;seek=onSeek;draw();
  }
  function setCutoff(value){if(![0,.65,1.5].includes(value))return;fc=value;series=[];draw();}
  for(const btn of document.querySelectorAll("[data-hz]"))btn.onclick=()=>setCutoff(Number(btn.dataset.hz));
  if($("camMap")) $("camMap").onclick=e=>{
    const b=$("camMap").getBoundingClientRect();let best=15,idx=-1;
    for(const [x,y,i] of hits){const d=Math.hypot(x-e.clientX+b.left,y-e.clientY+b.top);if(d<best){best=d;idx=i;}}
    if(idx>=0)seek?.(idx);
  };
  if($("camMap")) new ResizeObserver(draw).observe($("camMap"));
  function drawLive(angles){shot("camRaw",angles[0]);shot("camSmooth",angles[1]);}
  return {present,draw,drawLive,setCutoff,get cutoff(){return fc;},get sample(){return series[cursor]||null;},samples:()=>series};
})();
