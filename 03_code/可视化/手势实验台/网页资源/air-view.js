"use strict";
const AirView = (() => {
  const $=id=>document.getElementById(id);
  const canvas=$("volume"), ctx=canvas.getContext("2d"), svg=$("paperInk");
  let rows=null, tracker=new AirKinematics.Tracker(), cursor=0, live=false, zeroAt=0;
  let strokes=[], openAt=null, pen="auto", length=28, yaw=-.48,pitch=.22,drag=null;
  let lastParts=[],lastFrame=null,latestEpoch=0, saved=[];
  let guess=null,guessKey="";
  for(let i=0;i<10;i++)$("digitConfirm").add(new Option(String(i),String(i)));
  const key="forearm-inspection-notes-v1";
  try{const parsed=JSON.parse(localStorage.getItem(key)||"[]");if(Array.isArray(parsed))saved=parsed;}catch{}
  function updateCount(){ $("entryCount").textContent="已存 "+saved.length+" 条"; $("saveWork").disabled=!saved.length; }
  updateCount();
  function saveFile(name,text,type){
    const u=URL.createObjectURL(new Blob([text],{type})),a=document.createElement("a");
    a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),2000);
  }
  function rebuild(){
    tracker=new AirKinematics.Tracker();
    guess=null;guessKey="";$("digitConfirm").value="";
    // Nulls before zeroAt keep frame indices aligned to the shared sample clock.
    tracker.frames=Array(zeroAt).fill(null);
  }
  function present(data,index,online){
    if(rows!==data){
      rows=data;zeroAt=0;strokes=[];openAt=null;pen="auto";$("penMode").value=pen;
      $("workMsg").textContent="";rebuild();
    }
    live=online;cursor=index;
    for(let i=tracker.frames.length;i<rows.length;i++)tracker.push(rows[i],i>zeroAt?rows[i-1]:null);
    lastFrame=tracker.frames[cursor];latestEpoch=lastFrame?.epoch;
    if($("digitPage").hidden)return;
    if(openAt!==null && lastFrame && tracker.frames[openAt]?.epoch!==latestEpoch)openAt=null;
    let current=null,prev=-2,m=0;lastParts=[];
    for(let i=zeroAt;i<=cursor&&i<rows.length;i++){
      const frame=tracker.frames[i];
      if(!frame?.p||frame.epoch!==latestEpoch)continue;
      while(m<strokes.length&&i>strokes[m][1])m++;
      const down=pen==="auto"?rows[i].state===1:((m<strokes.length&&i>=strokes[m][0])||(openAt!==null&&i>=openAt));
      if(!down)continue;
      if(i!==prev+1){current=[];lastParts.push(current);}
      current.push(i);prev=i;
    }
    $("tracking").textContent=lastFrame?.p ? (live?"实时采集":"记录回放")+" · "+lastParts.length+" 笔" :
      (lastFrame?.message||"等待采样");
    $("tracking").classList.toggle("warn",!lastFrame?.p);
    $("penSwitch").disabled=pen!=="manual"||!lastFrame?.p;
    $("penSwitch").textContent=openAt===null?"落笔":"抬笔";
    $("rezero").disabled=!rows.length;
    const hasInk=lastParts.some(ids=>ids.length>1);
    const writing=pen==="manual"?openAt!==null:rows[cursor]?.state===1;
    const id=length+"|"+pen+"|"+(writing?"writing":lastParts.map(s=>s[0]+"-"+s.at(-1)).join(","));
    if(id!==guessKey){
      guessKey=id;guess=null;$("digitConfirm").value="";
      if(hasInk&&!writing)guess=DigitReader.classify(lastParts.map(ids=>ids.map(pos)));
    }
    $("digitGuess").textContent=!hasInk?"待书写":writing?"书写中":guess??"未识别";
    $("digitConfirm").disabled=!hasInk||writing;
    $("saveInk").disabled=$("xyzout").disabled=!hasInk;
    draw();
  }
  const pos=i=>tracker.frames[i].p.map(v=>v*length);
  function extent(){
    let min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
    for(const ids of lastParts)for(const i of ids){const p=pos(i);for(let j=0;j<3;j++){min[j]=Math.min(min[j],p[j]);max[j]=Math.max(max[j],p[j]);}}
    return min[0]===Infinity?null:{min,max,span:min.map((v,j)=>max[j]-v)};
  }
  function draw(){
    const rect=canvas.getBoundingClientRect();
    if(!rect.width||!rect.height)return;
    const w=rect.width,h=rect.height,dpr=Math.min(devicePixelRatio||1,2);
    if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    const ex=extent(), reach=ex?Math.max(13,...ex.min.map(Math.abs),...ex.max.map(Math.abs)):14;
    const scale=Math.min(w/(reach*3.15),h/(reach*2.42));
    function project([x,y,z]){
      const xx=x*Math.cos(yaw)+z*Math.sin(yaw), zz=-x*Math.sin(yaw)+z*Math.cos(yaw);
      const yy=y*Math.cos(pitch)-zz*Math.sin(pitch);
      return [w*.51+xx*scale,h*.50-yy*scale];
    }
    function stroke(points,color,width,dash=[]){
      if(points.length<2)return;
      ctx.beginPath();ctx.lineWidth=width;ctx.strokeStyle=color;ctx.setLineDash(dash);
      points.forEach((p,j)=>{const [x,y]=project(p);j?ctx.lineTo(x,y):ctx.moveTo(x,y);});ctx.stroke();ctx.setLineDash([]);
    }
    const plane=(p,z=0)=>[p[0],p[1],z], g=Math.ceil(reach/5)*5;
    ctx.beginPath();[[-g,-g],[-g,g],[g,g],[g,-g]].forEach((a,j)=>{const p=project(plane(a));j?ctx.lineTo(...p):ctx.moveTo(...p);});
    ctx.closePath();ctx.fillStyle="rgba(152,211,175,.035)";ctx.fill();
    for(let k=-g;k<=g;k+=5){
      stroke([[k,-g,0],[k,g,0]],k===0?"#52756c":"#34514e",1);
      stroke([[-g,k,0],[g,k,0]],k===0?"#52756c":"#34514e",1);
      if(Math.abs(yaw)>.05||Math.abs(pitch)>.05)stroke([[k,-g,0],[k,-g,-g]],"#2e4b48",1);
    }
    const tip=lastFrame?.p?.map(v=>v*length);
    if(tip){
      stroke([[0,0,-length],tip],"rgba(197,222,211,.43)",1.2,[5,4]);
      const elbow=project([0,0,-length]);ctx.beginPath();ctx.arc(...elbow,4,0,2*Math.PI);ctx.fillStyle="#87a698";ctx.fill();
      if(Math.abs(yaw)>.06){ctx.font="12px sans-serif";ctx.fillStyle="#abc1b9";ctx.fillText("肘点",elbow[0]+8,elbow[1]+1);}
    }
    ctx.lineCap="round";ctx.lineJoin="round";
    for(const ids of lastParts){
      if(ids.length<2)continue;
      // Subsample only the screen drawing. File export keeps every sample.
      const stride=Math.max(1,Math.ceil(ids.length/1200)),points=ids.filter((_,k)=>k%stride===0).map(pos);
      points.push(pos(ids.at(-1)));
      if(Math.abs(yaw)>.06)stroke(points.map(p=>[p[0],p[1],0]),"rgba(148,175,159,.48)",1.3,[3,4]);
      const grad=ctx.createLinearGradient(0,h*.1,w*.12,h*.88);grad.addColorStop(0,"#f2d689");grad.addColorStop(.55,"#c2ffb0");grad.addColorStop(1,"#5adbc7");
      ctx.shadowColor="#adf2b2";ctx.shadowBlur=7;stroke(points,grad,3.0);ctx.shadowBlur=0;
      const head=project(points[0]);ctx.strokeStyle="#dbe8b7";ctx.lineWidth=1.4;ctx.beginPath();ctx.arc(...head,4,0,2*Math.PI);ctx.stroke();
    }
    if(tip){const xy=project(tip);ctx.fillStyle="#fff1bc";ctx.beginPath();ctx.arc(...xy,4,0,Math.PI*2);ctx.fill();}
    ctx.font="12px 'Segoe UI',sans-serif";ctx.fillStyle="#afc3bd";
    ctx.fillText("网格 5 cm",17,h-9); ctx.textAlign="right";ctx.fillText("拖动旋转",w-17,h-9);ctx.textAlign="left";
    $("extent").textContent=ex?"投影宽 "+ex.span[0].toFixed(1)+" cm　高 "+ex.span[1].toFixed(1)+" cm":"尚无笔迹";
    svg.replaceChildren();
    if(!ex)return;
    const s=Math.min(196/Math.max(ex.span[0],3),112/Math.max(ex.span[1],3));
    const cx=(ex.min[0]+ex.max[0])/2,cy=(ex.min[1]+ex.max[1])/2;
    for(const seg of lastParts){
      const path=document.createElementNS("http://www.w3.org/2000/svg","path");
      const skip=Math.max(1,Math.ceil(seg.length/600));
      path.setAttribute("d",seg.filter((_,k)=>k%skip===0||k===seg.length-1).map((i,k)=>{
        const p=pos(i);return (k?"L":"M")+(120+(p[0]-cx)*s).toFixed(1)+" "+(70-(p[1]-cy)*s).toFixed(1);
      }).join(" "));
      for(const [k,v] of Object.entries({fill:"none",stroke:"#205e4a","stroke-width":"2.9","stroke-linecap":"round","stroke-linejoin":"round"}))path.setAttribute(k,v);
      svg.append(path);
    }
  }
  function refresh(){if(rows)present(rows,cursor,live);}
  function setView(orbit){
    yaw=orbit ? -.48 : 0; pitch=orbit ? .22 : 0;
    $("orbitView").setAttribute("aria-pressed",String(orbit));$("frontView").setAttribute("aria-pressed",String(!orbit));draw();
  }
  $("orbitView").onclick=()=>setView(true);$("frontView").onclick=()=>setView(false);
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY];};
  canvas.onpointermove=e=>{if(!drag)return;yaw+=(e.clientX-drag[0])*.008;pitch=Math.max(-1.1,Math.min(1.1,pitch+(e.clientY-drag[1])*.008));
    drag=[e.clientX,e.clientY];$("orbitView").setAttribute("aria-pressed","true");$("frontView").setAttribute("aria-pressed","false");draw();};
  canvas.onpointerup=canvas.onpointercancel=()=>{drag=null;};
  new ResizeObserver(draw).observe(canvas);
  $("armLength").onchange=()=>{const v=Number($("armLength").value);length=Number.isFinite(v)&&v>=15&&v<=50?v:length;
    $("armLength").value=length;refresh();};
  $("penMode").onchange=()=>{pen=$("penMode").value;openAt=null;refresh();};
  $("penSwitch").onclick=()=>{
    if(openAt===null){openAt=cursor;strokes=strokes.filter(r=>r[1]<cursor);}
    else if(cursor<=openAt){$("workMsg").textContent="请在稍后的样本处抬笔。";return;}
    else{strokes.push([openAt,cursor]);openAt=null;}$("workMsg").textContent="";refresh();
  };
  window.addEventListener("keydown",e=>{
    if(e.code!=="Space"||e.repeat||$("digitPage").hidden||pen!=="manual"||$("penSwitch").disabled||$("archive").open)return;
    if(e.target.closest("input,select,textarea,button,[contenteditable=true]"))return;
    e.preventDefault();$("penSwitch").click();
  });
  function rezero(){
    zeroAt=live?rows.length:cursor;strokes=[];openAt=null;rebuild();refresh();
    $("workMsg").textContent=live?"保持小臂水平静止，等待新零位。":"从游标处重新找零位；可将游标移回静止起点再校零。";
  }
  $("rezero").onclick=rezero;
  function points(){
    return lastParts.flatMap((ids,k)=>ids.map(i=>({stroke:k+1,seq:rows[i].seq,ms:rows[i].ms,
      xyz_cm:pos(i).map(v=>+v.toFixed(4))})));
  }
  $("xyzout").onclick=()=>{
    const text=["origin,stroke,seq,ms,right_cm,up_cm,forward_cm,arm_cm",
      ...points().map(v=>[rows[0].origin,v.stroke,v.seq,v.ms,...v.xyz_cm,length].join(","))].join("\n");
    saveFile(rows[0].origin+"-forearm-xyz.csv",text+"\n","text/csv;charset=utf-8");
  };
  $("saveInk").onclick=()=>{
    const site=$("jobsite").value.trim();
    if(!site){$("workMsg").textContent="请填写这条笔迹所属的工位。";return;}
    if(saved.length>=24){$("workMsg").textContent="已存满 24 条，请先导出工单。";return;}
    const item={site,origin:rows[0].origin,recorded:new Date().toISOString(),arm_cm:length,
      model:"fixed elbow; right/up/forward relative to neutral wrist tip",pen_mode:pen,digit_candidate:guess,confirmed_digit:$("digitConfirm").value||null,points:points()};
    const next=[...saved,item];
    try{localStorage.setItem(key,JSON.stringify(next));}
    catch{$("workMsg").textContent="本地存储空间不足，可先导出轨迹 CSV。";return;}
    saved=next;updateCount();$("workMsg").textContent="已附到 "+site+"，来源为"+(item.origin==="demo"?"合成示例。":"导入或串口记录。");
  };
  $("saveWork").onclick=()=>saveFile("巡检笔迹工单.json",JSON.stringify({version:1,entries:saved},null,1),"application/json");
  function archive(){
    const list=$("archiveRows");list.replaceChildren();
    if(!saved.length)list.textContent="暂无记录。";
    saved.forEach((entry,index)=>{
      const line=document.createElement("div");line.className="savedline";
      const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
      svg.setAttribute("viewBox","0 0 120 85");svg.setAttribute("aria-label","已存笔迹的正投影");
      const coords=entry.points.map(p=>p.xyz_cm);
      const xs=coords.map(p=>p[0]),ys=coords.map(p=>p[1]);
      const xmin=Math.min(...xs), xmax=Math.max(...xs), ymin=Math.min(...ys), ymax=Math.max(...ys);
      const scale=Math.min(102/Math.max(3,xmax-xmin),68/Math.max(3,ymax-ymin));
      const path=document.createElementNS(svg.namespaceURI,"path");
      path.setAttribute("d",entry.points.map((p,i)=>(i&&p.stroke===entry.points[i-1].stroke?"L":"M")
        +(60+(p.xyz_cm[0]-(xmax+xmin)/2)*scale).toFixed(1)+" "+(42-(p.xyz_cm[1]-(ymax+ymin)/2)*scale).toFixed(1)).join(" "));
      path.setAttribute("fill","none");path.setAttribute("stroke","#265e4c");path.setAttribute("stroke-width","2");svg.append(path);
      const text=document.createElement("p");text.textContent=entry.site+" · "+(entry.origin==="demo"?"合成":"板端记录")+" · "+(entry.confirmed_digit!=null?"确认 "+entry.confirmed_digit:"未确认")+" · "+new Date(entry.recorded).toLocaleString();
      const remove=document.createElement("button");remove.textContent="移除";
      remove.onclick=()=>{const next=saved.filter((_,i)=>i!==index);try{localStorage.setItem(key,JSON.stringify(next));}
        catch{$("workMsg").textContent="无法修改本地工单。";return;}saved=next;updateCount();archive();};
      line.append(svg,text,remove);list.append(line);
    });
  }
  $("entryCount").onclick=()=>{archive();$("archive").showModal();};
  $("closeArchive").onclick=()=>$("archive").close();
  function settings(){
    const spans=strokes.map(s=>s.slice());
    if(openAt!==null&&cursor>=openAt)spans.push([openAt,cursor]);
    return {arm_cm:length,zero_index:zeroAt,pen_mode:pen,spans};
  }
  function validate(cfg,n){
    if(!cfg || !Number.isFinite(cfg.arm_cm)||cfg.arm_cm<15||cfg.arm_cm>50||
       !Number.isInteger(cfg.zero_index)||cfg.zero_index<0||cfg.zero_index>=n||
       !["auto","manual"].includes(cfg.pen_mode)||!Array.isArray(cfg.spans))throw Error("书写校准参数无效。");
    let previous=-1;
    for(const a of cfg.spans){
      if(!Array.isArray(a)||a.length!==2||!a.every(Number.isInteger)||a[0]<=previous||a[0]<cfg.zero_index||a[1]<a[0]||a[1]>=n)
        throw Error("书写记录中的分笔区间无效。");
      previous=a[1];
    }
  }
  function restore(cfg){
    length=cfg.arm_cm;zeroAt=cfg.zero_index;pen=cfg.pen_mode;strokes=cfg.spans;openAt=null;
    $("armLength").value=length;$("penMode").value=pen;rebuild();refresh();
  }
  return {present,settings,validate,restore,rezero,get frames(){return tracker.frames;}};
})();
