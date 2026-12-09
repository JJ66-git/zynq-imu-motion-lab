"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const header = "origin,seq,ms,ax_mg,ay_mg,az_mg,gx_dps,gy_dps,gz_dps,fx_mg,fy_mg,state,candidate,command,page,detail";
  const fields = header.split(",");
  const limit = 12000;
  const names = ["拒识","抖动","翻转","逆圈","顺圈","左摆","右摆","敲击"];
  let data = [], eventIndices = [], cursor = 0, playTimer = null, port = null, reader = null;
  let connecting = false, closing = false, receivedAt = 0, drawQueued = false;
  let source = "", gaps = 0;
  let shakeClip = null;
  let mode="camera",replayWhenClosed=false;
  const demoState={};
  const describe = v => v < 0 ? "无" : names[v];
  const pageName = row => row.page + "/5" + (row.detail ? " 详情" : " 总览");
  const note = msg => { $("status").textContent = msg; };

  function parseRow(line, prev) {
    const parts = line.trim().split(",");
    if (parts.length !== fields.length || !["board","demo"].includes(parts[0]))
      throw Error("列数或来源标记有误，请使用配套协议。");
    const row = {origin: parts[0]};
    for (let i = 1; i < fields.length; i++) {
      if (!/^-?\d+$/.test(parts[i])) throw Error("数值列要求整数：" + fields[i]);
      const val = Number(parts[i]);
      if (!Number.isSafeInteger(val)) throw Error("数值超界：" + fields[i]);
      row[fields[i]] = val;
    }
    if (row.seq < 0 || row.seq > 4294967295 || row.ms < 0 || row.ms > 4294967295 ||
        row.page < 1 || row.page > 5 || ![0,1].includes(row.detail) ||
        ![0,1,2].includes(row.state) || row.candidate < -1 || row.candidate > 7 ||
        row.command < -1 || row.command > 7 || row.command === 0 ||
        (row.state !== 2 && (row.command !== -1 || row.candidate !== -1)) ||
        (row.state === 2 && row.candidate === -1) ||
        (row.command > 0 && row.command !== row.candidate)) throw Error("时间、类别或页面状态无效。");
    for (const key of fields.slice(3,11))
      if (Math.abs(row[key]) > 32768) throw Error("信号超出诊断格式范围：" + key);
    if (prev && (prev.origin !== row.origin || row.seq <= prev.seq || row.ms <= prev.ms))
      throw Error("同一段需同源，序号和板端时间戳必须递增。复位后请重新录段。");
    return row;
  }
  const encode = row => fields.map(k => row[k]).join(",");

  function example(type) {
    if(type==="camera")return AirKinematics.cameraDemo();
    if(type.startsWith("digit"))return AirKinematics.demo(type.slice(5));
    const rows = [];
    let fx = 0, fy = 0;
    for (let n = 0; n < 360; n++) {
      const t = (n-60)/180, active = t >= 0 && t < 1, end = n === 249;
      const shape = active ? Math.sin(Math.PI*t)**2 : 0;
      const a = 2*Math.PI*t;
      let x = Math.round(10*Math.sin(.93*n)), y = Math.round(7*Math.cos(.73*n));
      if (type === "circle") {
        x += Math.round(810*shape*Math.cos(a)); y += Math.round(810*shape*Math.sin(a));
      } else {
        x += Math.round(1300*shape*Math.sin(a)); y += Math.round((type === "reject" ? 230 : 70)*shape*Math.cos(a));
      }
      fx += Math.floor((x-fx)/2); fy += Math.floor((y-fy)/2);
      const id = type === "circle" ? 3 : 6;
      rows.push({origin:"demo",seq:n,ms:n*5,ax_mg:x,ay_mg:y,az_mg:1000,gx_dps:0,gy_dps:0,
        gz_dps:Math.round(5*shape*Math.cos(a)),fx_mg:fx,fy_mg:fy,state:end?2:active?1:0,
        candidate:end?id:-1,command:end&&type!=="reject"?id:-1,
        page:type==="right"&&n>=249?2:1,detail:type==="circle"&&n>=249?1:0});
    }
    return rows;
  }
  function stopPlay() { clearInterval(playTimer); playTimer=null; $("play").textContent="播放"; }
  function reset(rows, label) {
    stopPlay(); data=rows; eventIndices=[]; gaps=0; shakeClip=null;
    data.forEach((row,i) => {
      if(row.state===2) eventIndices.push(i);
      if(i) gaps+=row.seq-data[i-1].seq-1;
    });
    cursor=Math.max(0, data.length-1); source=label;
    note(""); render(); renderEvents();
  }
  function renderEvents() {
    const tbody=$("events"); tbody.replaceChildren();
    for (const i of eventIndices.slice(-100).reverse()) {
      const row=data[i], tr=tbody.insertRow(), action=document.createElement("button");
      action.textContent=((row.ms-data[0].ms)/1000).toFixed(3);
      action.disabled=Boolean(port); action.onclick=() => { stopPlay(); cursor=i; render(); };
      tr.insertCell().append(action);
      for (const v of [row.seq,describe(row.candidate),describe(row.command),pageName(row)]) tr.insertCell().textContent=v;
    }
    if (!eventIndices.length) { const c=tbody.insertRow().insertCell(); c.colSpan=5; c.textContent="尚无动作事件"; }
  }
  const ns="http://www.w3.org/2000/svg";
  function svgEl(tag,attrs,content) {
    const out=document.createElementNS(ns,tag);
    Object.entries(attrs).forEach(([k,v])=>out.setAttribute(k,String(v)));
    if(content !== undefined) out.textContent=content;
    return out;
  }
  function base(svg,w,h) {
    svg.replaceChildren(svgEl("rect",{width:w,height:h,fill:"#ffffff"})); svg.setAttribute("viewBox","0 0 "+w+" "+h);
  }
  function label(svg,x,y,value,align="start",size=12) {
    svg.append(svgEl("text",{x,y,fill:"#415c65","font-size":size,"text-anchor":align,"font-family":"sans-serif"},value));
  }
  function line(svg,x1,y1,x2,y2,color="#dce6e4",dash="") {
    svg.append(svgEl("line",{x1,y1,x2,y2,stroke:color,"stroke-dasharray":dash}));
  }
  function path(svg,rows,x,y,color,width=2,dash="") {
    let d="";
    rows.forEach((r,i)=>{ d+=(i===0||r.seq!==rows[i-1].seq+1?" M":" L")+x(r).toFixed(2)+" "+y(r).toFixed(2); });
    svg.append(svgEl("path",{d,fill:"none",stroke:color,"stroke-width":width,"stroke-dasharray":dash}));
  }
  function charts() {
    const svg=$("scope"), phase=$("phase");
    const width=mode==="camera"?Math.max(350,Math.round(svg.clientWidth*242/215)):640;
    base(svg,width,242);base(phase,300,210);
    if(!data.length) return;
    const row=data[cursor], axis=$("axis").value, raw="a"+axis+"_mg", filtered="f"+axis+"_mg";
    const t1=row.ms, first=data[0].ms;
    let start=cursor; while(start>0 && data[start-1].ms>=t1-2000) start--;
    let rows=data.slice(start,cursor+1);
    if(mode==="camera"){
      const series=CameraLab.samples();
      rows=rows.flatMap((r,j)=>series[start+j]?[{...r,[raw]:series[start+j].omega,[filtered]:series[start+j].omegaSmooth}]:[]);
    }
    const lo=Math.max(first,t1-2000), hi=Math.max(lo+5,t1);
    const scale=Math.ceil(Math.max(mode==="camera"?5:100,...rows.map(r=>Math.max(Math.abs(r[raw]),Math.abs(r[filtered])))));
    const x=r=>52+(r.ms-lo)/(hi-lo)*(width-76), y=v=>114-v/scale*79;
    label(svg,52,17,mode==="camera"?"ωz / (°/s)":"a"+axis+" / mg");
    for(const v of [-scale,0,scale]){ line(svg,52,y(v),width-24,y(v)); label(svg,45,y(v)+4,v,"end"); }
    for(let i=0;i<=4;i++){const xx=52+i*(width-76)/4;line(svg,xx,30,xx,199);label(svg,xx,216,((lo+(hi-lo)*i/4-first)/1000).toFixed(2),"middle");}
    label(svg,width/2,239,"采样时间 / s","middle");
    let activeStart=null;
    for(let i=0;i<=rows.length;i++) {
      const r=rows[i], prev=rows[i-1], discontinuity=r&&prev&&r.seq!==prev.seq+1;
      if(activeStart!==null && (!r||r.state!==1||discontinuity)) {
        svg.append(svgEl("rect",{x:activeStart,y:31,width:Math.max(1,x(prev)-activeStart),height:166,fill:"#d7ece6",opacity:.58}));
        activeStart=null;
      }
      if(r?.state===1 && activeStart===null) activeStart=x(r);
      if(r?.state===2) line(svg,x(r),29,x(r),199,"#a45d25","4 3");
    }
    path(svg,rows,x,r=>y(r[raw]),"#536caa",1.4,"4 2"); path(svg,rows,x,r=>y(r[filtered]),"#007663",2);
    if(mode==="camera")return;
    const endEvent=rows.findLastIndex(r=>r.state===2);
    let lastMove=rows.length-1;
    if(row.state!==1&&endEvent>=0)lastMove=endEvent-1;
    while(lastMove>=0&&rows[lastMove].state!==1)lastMove--;
    let firstMove=lastMove;
    while(firstMove>0&&rows[firstMove-1].state===1&&rows[firstMove-1].seq+1===rows[firstMove].seq)firstMove--;
    const arc=lastMove<0?[]:rows.slice(firstMove,lastMove+1);
    const radius=Math.max(100,...arc.map(r=>Math.max(Math.abs(r.fx_mg),Math.abs(r.fy_mg))));
    const px=r=>153+77*r.fx_mg/radius, py=r=>100-77*r.fy_mg/radius;
    for(const j of [-1,0,1]){
      line(phase,76,100-77*j,230,100-77*j);label(phase,67,104-77*j,Math.round(radius*j),"end");
      line(phase,153+77*j,23,153+77*j,177);label(phase,153+77*j,192,Math.round(radius*j),"middle");
    }
    label(phase,75,13,"ay / mg");label(phase,152,208,"ax / mg","middle");
    if(arc.length){path(phase,arc,px,py,"#007663"); const last=arc[arc.length-1];
      phase.append(svgEl("circle",{cx:px(last),cy:py(last),r:3.5,fill:"#a45d25"}));
    }
  }
  function render() {
    const row=data[cursor], ev=eventIndices.findLast(i=>i<=cursor), last=ev===undefined?null:data[ev];
    $("source").textContent=source;
    $("candidate").textContent=last?describe(last.candidate):"—"; $("command").textContent=last?describe(last.command):"—";
    $("step").textContent=row?pageName(row):"—"; $("position").max=Math.max(0,data.length-1); $("position").value=cursor;
    $("clock").textContent=row?((row.ms-data[0].ms)/1000).toFixed(3)+" s":"0.000 s";
    const delta=data.length>1?data.at(-1).ms-data[0].ms:0;
    const hz=delta?((data.at(-1).seq-data[0].seq)*1000/delta).toFixed(1):"—";
    $("metrics").textContent=data.length+" 帧　·　"+hz+" Hz（按序号）　·　序号缺口 "+gaps+"　·　浅绿为动作窗，虚竖线为判决";
    const eventIndex=eventIndices.findLast(i=>i<=cursor);
    const event=eventIndex===undefined?null:data[eventIndex];
    $("candidate").textContent=event?describe(event.candidate):"待命";
    $("command").textContent=event?describe(event.command):"无";
    $("step").textContent=data.length?pageName(data[cursor]):"—";
    $("play").disabled=Boolean(port)||data.length<2; $("position").disabled=Boolean(port)||!data.length;
    ["dump","svgout","phaseout"].forEach(id=>$(id).disabled=!data.length);
    $("example").disabled=$("file").disabled=connecting||Boolean(port); $("serial").disabled=connecting||closing;
    $("serial").textContent=port?"断开串口":"连接板端串口";
    AirView.present(data,cursor,Boolean(port));
    CameraLab.present(data,AirView.frames,cursor,i=>{if(!port){stopPlay();cursor=i;render();}});
    charts();
    $("camReplay").disabled=closing||connecting||data.length<2;
    $("camTrial").disabled=closing||connecting||Boolean(port)||!window.CAMERA_TRIAL_G3_R1;
    $("camShake").hidden=!shakeClip;
    $("camIntro").textContent=shakeClip?"G3-R1 实测六轴驱动的虚拟镜头。左右共用同一段动作，请看塔尖与钟面。":"把同一段六轴数据变成原始机位和平滑机位。";
    $("camZero").disabled=!data.length||closing;
    $("camReplay").textContent=port?"结束采集并重播":"同段重播";
    $("takeout").disabled=!data.length||AirView.settings().zero_index>=data.length;
  }
  function download(name,content,type) {
    const a=document.createElement("a"), url=URL.createObjectURL(new Blob([content],{type}));
    a.href=url; a.download=name; a.click(); setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  function exportPlot(id) {
    const el=$(id).cloneNode(true), scope=id==="scope", w=$(id).viewBox.baseVal.width, h=scope?242:210;
    el.setAttribute("viewBox","0 0 "+w+" "+(h+53));el.setAttribute("width",w);el.setAttribute("height",h+53);
    el.append(svgEl("rect",{x:0,y:h,width:w,height:53,fill:"white"}));
    label(el,9,h+18,scope?"虚线：原始　实线：低通　浅绿：动作窗":"低通双轴相图 · 橙点为末样本");
    const filter=mode==="camera"?(CameraLab.cutoff?CameraLab.cutoff+" Hz 一阶低通":"旁路"):"IIR α=0.5";
    label(el,9,h+37,(data[0].origin==="demo"?"合成示例":"板端标记记录")+"　序号 "+data[cursor].seq+"　"+$("clock").textContent+"　"+filter);
    download(data[0].origin+"-"+id+"-"+data[cursor].seq+".svg",new XMLSerializer().serializeToString(el),"image/svg+xml");
  }
  $("axis").onchange=render;
  function showMode(next){
    mode=next;const cam=next==="camera";
    $("cameraPage").hidden=!cam;$("digitPage").hidden=cam;
    $("toCamera").setAttribute("aria-pressed",String(cam));$("toDigits").setAttribute("aria-pressed",String(!cam));
    document.body.classList.toggle("camera-mode",cam);
    $("takeout").textContent=cam?"保存运镜记录":"保存书写记录";
    document.querySelector(".trace h2").textContent=cam?"Z 轴角速度 · 同档低通对照":"原始与滤波波形";
    $("scope").setAttribute("aria-label",cam?"Z轴角速度原始与平滑曲线":"按采样时间绘制的加速度波形");
    document.querySelector(".keys span").textContent=cam?"原始角速度":"原始加速度";
    document.querySelector(".keys span+span").textContent=cam?"低通角速度":"滤波加速度";
  }
  function switchMode(next){
    if(mode===next)return;
    const select=$("example"),isDemo=select.selectedIndex>=0&&!port;
    if(isDemo)demoState[mode]={value:select.value,data,cursor,geometry:AirView.settings()};
    showMode(next);
    if(isDemo){
      const saved=demoState[next]; select.value=saved?.value||(next==="camera"?"camera":"digit2");
      reset(saved?.data||example(select.value),"合成示例");
      if(saved){cursor=saved.cursor;AirView.restore(saved.geometry);}
      else if(next==="camera")cursor=Math.min(672,data.length-1);
    }
    render();
  }
  $("toCamera").onclick=()=>switchMode("camera");$("toDigits").onclick=()=>switchMode("digits");
  $("example").onchange=()=>{
    const type=$("example").value;showMode(type==="camera"?"camera":"digits");
    reset(example(type),"合成示例");
    if(mode==="camera"){cursor=672;render();}
  };
  document.querySelectorAll("[data-hz]").forEach(b=>b.addEventListener("click",()=>{charts();}));
  function replay(start=0,end=data.length-1){
    if(data.length<2||port)return;
    stopPlay();cursor=start;
    const wall=performance.now(), t=data[cursor].ms;
    $("play").textContent="暂停";render();
    playTimer=setInterval(()=>{const target=t+performance.now()-wall;while(cursor<end&&data[cursor+1].ms<=target)cursor++;
      render();if(cursor===end)stopPlay();},40);
  }
  $("camReplay").onclick=()=>{if(port){replayWhenClosed=true;disconnect();}else replay();};
  $("camShake").onclick=()=>{if(shakeClip)replay(...shakeClip);};
  $("camZero").onclick=()=>{AirView.rezero();render();note("从当前时刻重新校零，请水平静置约一秒。");};
  $("position").oninput=()=>{stopPlay(); cursor=Number($("position").value); render();};
  $("play").onclick=()=>{
    if(playTimer){stopPlay();return;}
    replay(cursor===data.length-1?0:cursor);
  };
  function parseCSV(content){
    const lines=content.trim().split(/\r?\n/);
    if(lines.shift()?.trim()!==header)throw Error("CSV 表头不符，完整字段见使用说明。");
    if(!lines.length||lines.length>limit)throw Error("请导入 1–12000 帧的记录。");
    const rows=[];
    for(const [i,line] of lines.entries()){
      try{rows.push(parseRow(line,rows.at(-1)));}
      catch(err){throw Error("第 "+(i+2)+" 行："+err.message);}
    }
    return rows;
  }
  function showTrial(){
    try{
      const trial=window.CAMERA_TRIAL_G3_R1;
      const rows=parseCSV(trial.csv);
      const first=rows.findIndex(r=>r.seq>=trial.begin);
      const stop=rows.findIndex(r=>r.seq>=trial.end);
      if(first<0||stop<=first)throw Error("轻抖区间与实测记录不符。");
      showMode("camera");
      CameraLab.setCutoff(1.5);
      $("example").selectedIndex=-1;
      reset(rows,"板端实测回放 · G3-R1");
      shakeClip=[Math.max(0,first-40),Math.min(rows.length-1,stop+40)];
      cursor=shakeClip[0];
      render();
    }catch(err){note(err.message);}
  }
  $("camTrial").onclick=showTrial;
  $("file").onchange=async e=>{
    const file=e.target.files[0]; if(!file)return;
    try{
      if(file.size>3e6)throw Error("请截取不超过 12000 帧、3 MB 的单段记录。");
      let content=(await file.text()).replace(/^\uFEFF/,"").trim(),take=null;
      if(content.startsWith("{")){
        take=JSON.parse(content);
        if(take.format!=="forearm-take-v1"||typeof take.csv!=="string")throw Error("请选择书写记录 JSON 或六轴 CSV。");
        content=take.csv.trim();
      }
      const rows=parseCSV(content);
      if(take){
        AirView.validate(take.geometry,rows.length);
        if(take.mode!==undefined&&!["camera","digits"].includes(take.mode))throw Error("实验模式无效。");
        if(take.cutoff!==undefined&&![0,.65,1.5].includes(take.cutoff))throw Error("防抖档位无效。");
        showMode(take.mode||"digits");CameraLab.setCutoff(take.cutoff??1.5);
      }
      $("example").selectedIndex=-1;reset(rows,rows[0].origin==="demo"?"导入 · 合成示例":"导入 · 板端标记记录");
      if(take){AirView.restore(take.geometry);render();}
      note(file.name);
    }catch(err){note(err.message);} finally{e.target.value="";}
  };
  $("dump").onclick=()=>download(data[0].origin+"-imu.csv",[header,...data.map(encode)].join("\n")+"\n","text/csv;charset=utf-8");
  $("takeout").onclick=()=>download(data[0].origin+(mode==="camera"?"-运镜":"-书写")+"记录.json",JSON.stringify({
    format:"forearm-take-v1",mode,cutoff:CameraLab.cutoff,geometry:AirView.settings(),csv:[header,...data.map(encode)].join("\n")
  }),"application/json");
  $("svgout").onclick=()=>exportPlot("scope");$("phaseout").onclick=()=>exportPlot("phase");
  function queueRender() {
    if(drawQueued)return;drawQueued=true;
    setTimeout(()=>{ drawQueued=false;render();if(eventIndices.length!==receivedAt){renderEvents();receivedAt=eventIndices.length;} },60);
  }
  async function disconnect() {
    if(!port||closing)return;
    closing=true;render();
    try{await reader?.cancel();}catch(e){note(e.message);}
  }
  async function connect() {
    if(port){await disconnect();return;}
    if(!navigator.serial){note("串口连接需要桌面 Chrome / Edge 的本地可信页面。可先导入 CSV。");return;}
    connecting=true;render();let selected=null, opened=false, stopReason="";
    try{
      selected=await navigator.serial.requestPort();
      await selected.open({baudRate:230400,dataBits:8,stopBits:1,parity:"none"}); opened=true; port=selected;
      reader=port.readable.getReader();connecting=false;receivedAt=0;$("example").selectedIndex=-1;reset([],"实时串口");note("等待 PG2L100H 输出诊断帧");
      const dec=new TextDecoder();let pending="", synch=false;
      while(!closing){
        const {value,done}=await reader.read(); if(done)break;
        pending+=dec.decode(value,{stream:true});const lines=pending.split("\n");pending=lines.pop();
        if(pending.length>512)throw Error("未读到换行，请核对协议和波特率。");
        for(let l of lines){
          l=l.trim(); if(!l)continue;
          if(!synch){if(l===header){synch=true;continue;} if(!l.startsWith("board,"))continue;synch=true;}
          if(l===header && !data.length)continue;
          const row=parseRow(l,data.at(-1)); if(row.origin!=="board")throw Error("串口只接收 origin=board 的记录。");
          if(data.length)gaps+=row.seq-data.at(-1).seq-1;
          data.push(row);cursor=data.length-1;if(row.state===2)eventIndices.push(cursor);
          if(data.length>=limit){stopReason="已达到 12000 帧，请保存 CSV。";closing=true;break;}
        }
        if(data.length){note("接收中 · "+data.length+" 帧");queueRender();}
      }
      stopReason ||= "已断开串口，记录可回放或导出。";
    }catch(e){stopReason=e.message;}
    finally{
      if(reader){reader.releaseLock();reader=null;}
      if(opened){try{await selected.close();}catch(e){stopReason+=" "+e.message;}}
      port=null;connecting=false;closing=false;render();renderEvents();note(stopReason);
      if(replayWhenClosed){replayWhenClosed=false;replay();}
    }
  }
  $("serial").onclick=connect;
  if(new URLSearchParams(location.search).get("replay")==="G3-R1"&&window.CAMERA_TRIAL_G3_R1)showTrial();
  else{showMode("camera");reset(example("camera"),"合成示例");cursor=672;render();}
})();
