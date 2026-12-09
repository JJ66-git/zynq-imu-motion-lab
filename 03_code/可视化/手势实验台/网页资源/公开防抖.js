"use strict";
(()=>{
  const $=id=>document.getElementById(id), data=[...(window.STAB_RECORDS||[]),...(window.DEEPFVS_RECORDS||[])],media=$("media");
  if(new URLSearchParams(location.search).get("stage")==="1"&&Array.isArray(data)&&data.length){
    startClassroomShow(data);return;
  }
  const fc=[0,1.5,.65],names=["旁路","标准","加强"],axis=["X","Y","Z"];
  let rec,mode=1,channel=2,cursor=0,running=false,startClock=0,frameRequest=0,mediaFailed=false;
  if(!Array.isArray(data)||!data.length){$("error").hidden=false;$("error").textContent="没有读到实测记录。请保留页面旁边的“防抖素材”和“网页资源”文件夹。";$("play").disabled=true;return;}
  for(const group of [...new Set(data.map(d=>d.group))]){
    const g=document.createElement("optgroup");g.label=group;
    for(const d of data.filter(d=>d.group===group))g.append(new Option(d.name,d.id));
    $("source").append(g);
  }
  function error(msg){$("error").hidden=!msg;$("error").textContent=msg;}
  function updateInfo(){
    const d=rec,r=d.rms[mode][channel],base=d.rms[0][channel];
    $("rmsLabel").textContent=axis[channel]+" 轴交流 RMS";
    $("rms").textContent=r.toFixed(2)+" °/s";$("rmsSub").textContent="原始 "+base.toFixed(2)+" °/s";
    $("drop").textContent=base>1e-9?(100*(1-r/base)).toFixed(1)+"%":"—";
    const omega=2*Math.PI/d.rate,a=mode?1-Math.exp(-2*Math.PI*fc[mode]/d.rate):1;
    const real=1-(1-a)*Math.cos(omega),imag=(1-a)*Math.sin(omega);
    $("delay").textContent=Math.round(1000*Math.atan2(imag,real)/(2*Math.PI))+" ms";
    $("gain").textContent="理论幅值保留 "+(100*a/Math.hypot(real,imag)).toFixed(1)+"%";
    $("sideTitle").textContent=mode?names[mode]+"档补偿":"旁路 · 原帧";
    $("desc").textContent=d.scene?"左边看原片，右边切档。盯住小路两侧的树干，观察跑步时画面怎样上下跳动。":d.group==="相机视频"?"两幅画面同步播放。看窗框、灯柱等固定边线，再切换档位。":d.group==="研究数据"?"大学研究组实测六轴记录。切换传感器轴，看同一段运动的时域与频域。":"操作者 A 的小臂实测。阴影区是采集时标记的轻抖区间。";
    $("interval").textContent=d.source+"　/　"+d.rate.toFixed(1)+" Hz　/　"+d.n.toLocaleString()+" 组参与统计";
    if(d.video){
      $("imageLabel").textContent="画面抖动 · 2–8 Hz";
      $("image").textContent=d.image[mode]==null?"未估计":d.image[mode].toFixed(1)+" px/s";
      const reference=d.image[0],value=d.image[mode];
      const change=reference>0 && value!=null?100*(1-value/reference):null;
      $("imageSub").textContent="旁路 "+(reference?.toFixed(1)??"—")+" px/s"+(mode&&change!=null?" · "+(change>=0?"降低 ":"增加 ")+Math.abs(change).toFixed(1)+"%":" · 相同裁切");
      $("interpret").textContent="画面指标来自输出帧的背景角点；角速度指标来自机身陀螺仪。切到 X/Y/Z 会改变曲线和角速度统计，画面使用三轴联合补偿。";
      $("method").textContent="GoPro 官方 GPMF 样片 "+d.id+".mp4。前 "+d.calibration_end.toFixed(2)+" s 的角点运动用于拟合三轴陀螺增量到二维画面运动及时间偏移；后半段留 2 s 后，展示原片 "+d.lo.toFixed(2)+"–"+d.hi.toFixed(2)+" s。回放区只用陀螺仪驱动补偿。";
      if(d.scene)$("method").textContent="DeepFVS 官方 Pixel 4 林道跑步样例 "+d.scene+"。使用前 4 秒标定，间隔 2 秒后测量。当前是原片 "+d.lo.toFixed(2)+"–"+d.hi.toFixed(2)+" 秒。连播和三个小段来自同一次拍摄。两档均由手机陀螺仪驱动，未单独补偿光学防抖镜组位移。";
      $("method2").textContent="三个档位同取中央 80% 宽、高并缩放至 512×288。对显示帧重新追踪背景角点，计算画面中心二维速度在 2–8 Hz 的合成 RMS；滤除边缘过渡。当前档有效角点帧对 "+(100*d.track_fraction[mode]).toFixed(1)+"%，最大空边面积 "+(100*d.max_border[mode]).toFixed(1)+"%。";
    }else{
      $("imageLabel").textContent="参与统计的时长";
      $("image").textContent=(d.hi-d.lo).toFixed(2)+" s";
      $("imageSub").textContent=d.window?"人工标注轻抖段":"自视频时间 2 s 起";
      $("interpret").textContent=d.window?"原始与低通 RMS 只取标记区。频谱与 RMS 使用相同的样本；回放仍保留动作全过程。":"公开记录没有手动区分“有意慢转”和“无意轻抖”。这里的降幅描述所选轴的整个分析区间。";
      $("method").textContent=d.window?"来源为启明星 / GY-521 正式实测 "+d.trial+"。三个轴保留机体系定义；样本时刻由 FIFO 标称 10 ms 间隔重建。":"来源为 Ovrén 与 Forssén 的 GoPro-IMU，序列 "+d.id+"。按作者说明拟合采样序号与有效时间戳，减去陀螺零偏，保留 IMU 本体坐标。原始共 "+d.gyro_total+" 组，缺失时间戳 "+d.invalid+" 个，相邻时间戳相同 "+d.repeated+" 次。";
      $("method2").textContent=d.window?"机身角速度分别去均值取总体 RMS，与本组质量记录对应。这里没有同步拍摄的真实相机视频。":"公开原始包还含滚动快门视频和相机标定。此处回放六轴记录中的陀螺通道，以 °/s 显示；全程位姿真值未提供。";
    }
    $("credit").hidden=!d.url;if(d.url)$("credit").href=d.url;
    document.querySelectorAll("[data-f]").forEach(b=>b.setAttribute("aria-pressed",Number(b.dataset.f)===mode));
    document.querySelectorAll("[data-a]").forEach(b=>b.setAttribute("aria-pressed",Number(b.dataset.a)===channel));
  }
  function canvas(id){
    const c=$(id),r=c.getBoundingClientRect(),d=window.devicePixelRatio||1;
    if(r.width<10||r.height<10)return null;
    const w=r.width,h=r.height;
    if(c.width!==Math.round(w*d)||c.height!==Math.round(h*d)){c.width=Math.round(w*d);c.height=Math.round(h*d);}
    const ctx=c.getContext("2d");ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);
    return {ctx,w,h};
  }
  function plot(id,spectral){
    const c=canvas(id);if(!c)return;
    const {ctx,w,h}=c,pts=spectral?rec.spectrum:rec.points;
    const left=51,right=w-12,top=23,bottom=h-25,xmax=spectral?20:rec.clip;
    const idx=[1+channel,1+3*mode+channel],v=val=>spectral?10*Math.log10(Math.max(val,1e-12)):val;
    let max=-Infinity,min=Infinity;
    for(const q of pts){for(const k of [1+channel,4+channel,7+channel]){max=Math.max(max,v(q[k]));min=Math.min(min,v(q[k]));}}
    if(spectral){max=Math.ceil(max/10)*10;min=Math.max(Math.floor(min/10)*10,max-70);if(max<=min)max=min+10;}
    else{const amp=Math.max(2,max,-min),unit=10**Math.floor(Math.log10(amp));max=Math.ceil(amp/unit*2)*unit/2;min=-max;}
    const X=t=>left+t/xmax*(right-left),Y=y=>bottom-(y-min)/(max-min)*(bottom-top);
    ctx.font='11px Consolas, "Microsoft YaHei", sans-serif';ctx.fillStyle="#49625d";ctx.textAlign="left";
    ctx.fillText(spectral?"dB，相对 1 (°/s)²/Hz":"角速度 (°/s)",6,13);
    if(!spectral&&rec.window){ctx.fillStyle="#f9e8c7";ctx.fillRect(X(rec.window[0]),top,X(rec.window[1])-X(rec.window[0]),bottom-top);}
    for(let j=0;j<=4;j++){
      const y=min+(max-min)*j/4;ctx.beginPath();ctx.moveTo(left,Y(y));ctx.lineTo(right,Y(y));ctx.strokeStyle="#d7e0d7";ctx.lineWidth=1;ctx.stroke();
      ctx.textAlign="right";ctx.fillStyle="#52665e";ctx.fillText(String(+y.toFixed(1)),left-6,Y(y)+4);
    }
    for(let j=0;j<=4;j++){const t=xmax*j/4;ctx.textAlign=j===4?"right":j===0?"left":"center";ctx.fillText(t.toFixed(spectral?0:1)+(j===4?(spectral?" Hz":" s"):""),X(t),h-5);}
    ctx.save();ctx.beginPath();ctx.rect(left,top,right-left,bottom-top);ctx.clip();
    for(let j=0;j<(mode?2:1);j++){
      ctx.beginPath();ctx.strokeStyle=j?"#007464":"#a7652d";ctx.lineWidth=j?2:1.4;
      for(let i=0;i<pts.length;i++){const q=pts[i];if(i)ctx.lineTo(X(q[0]),Y(v(q[idx[j]])));else ctx.moveTo(X(q[0]),Y(v(q[idx[j]])));}
      ctx.stroke();
    }
    if(!spectral){ctx.beginPath();ctx.moveTo(X(cursor),top);ctx.lineTo(X(cursor),bottom);ctx.strokeStyle="#27454c";ctx.setLineDash([4,3]);ctx.lineWidth=1.1;ctx.stroke();}
    ctx.restore();
  }
  function drawFrame(){
    if(!rec.video||media.readyState<2||mediaFailed)return;
    const sw=media.videoWidth/3,sh=media.videoHeight;
    for(const [id,i] of [["rawFrame",0],["outFrame",mode]])$(id).getContext("2d").drawImage(media,i*sw,0,sw,sh,0,0,$(id).width,$(id).height);
  }
  function position(){
    $("seek").value=Math.round(cursor/rec.clip*10000);
    $("clock").textContent=cursor.toFixed(2)+" / "+rec.clip.toFixed(2)+" s";
    drawFrame();plot("wave",false);
  }
  function pause(){running=false;cancelAnimationFrame(frameRequest);media.pause();$("play").textContent="▶ 播放";}
  function seek(t){
    cursor=Math.min(rec.clip,Math.max(0,t));startClock=performance.now()-cursor*1000;
    if(rec.video&&media.readyState>=1&&!mediaFailed)media.currentTime=cursor;
    position();
  }
  function animate(){
    if(!running)return;
    cursor=Math.min(rec.clip,rec.video&&!mediaFailed?media.currentTime:(performance.now()-startClock)/1000);
    position();if(cursor>=rec.clip-.015||rec.video&&!mediaFailed&&media.ended){pause();return;}frameRequest=requestAnimationFrame(animate);
  }
  async function toggle(){
    if(running){pause();return;}
    if(cursor>=rec.clip-.08)seek(0);
    if(rec.video&&!mediaFailed){
      try{await media.play();}catch{error("视频未能播放。仍可拖动时间轴查看实测波形。");return;}
    }
    startClock=performance.now()-cursor*1000;running=true;$("play").textContent="Ⅱ 暂停";animate();
  }
  function choose(){
    pause();rec=data.find(d=>d.id===$("source").value)||data[0];cursor=0;mediaFailed=false;error("");
    $("film").hidden=!rec.video;
    if(rec.video){media.src="防抖素材/"+rec.video;$("play").disabled=true;for(const id of ["rawFrame","outFrame"])$(id).getContext("2d").clearRect(0,0,512,288);}
    else{media.removeAttribute("src");media.load();$("play").disabled=false;}
    updateInfo();position();plot("spectrum",true);
  }
  media.addEventListener("loadeddata",()=>{if(rec.video){$("play").disabled=false;drawFrame();}});
  media.addEventListener("seeked",drawFrame);
  media.addEventListener("error",()=>{if(!rec.video||!media.getAttribute("src"))return;mediaFailed=true;$("play").disabled=false;$("film").hidden=true;error(rec.scene?"Pixel 4 影片需先按仓库 docs/复现实验.md 生成。这里仍可查看实测指标和波形。":"未能解码本地 MP4。可继续看波形，或用桌面 Edge / Chrome 打开完整文件夹。");});
  $("source").onchange=()=>{
    const next="#"+$("source").value;
    if(location.hash===next)choose();else location.hash=next;
  };
  $("play").onclick=toggle;$("rewind").onclick=()=>seek(0);
  $("seek").oninput=e=>seek(rec.clip*Number(e.target.value)/10000);
  document.querySelectorAll("[data-f]").forEach(b=>b.onclick=()=>{mode=Number(b.dataset.f);updateInfo();drawFrame();plot("wave",false);plot("spectrum",true);});
  document.querySelectorAll("[data-a]").forEach(b=>b.onclick=()=>{channel=Number(b.dataset.a);updateInfo();plot("wave",false);plot("spectrum",true);});
  $("download").onclick=()=>{
    const rows=[["source","sequence","axis","from_s","until_s_exclusive","n","gyro_rate_hz","cutoff_hz_0_bypass","angular_ac_rms_deg_s","frame_jitter_2to8_px_s","max_black_fraction"]];
    for(let j=0;j<3;j++)for(let k=0;k<3;k++)rows.push([rec.source,rec.id,axis[k],rec.lo,rec.hi,rec.n,rec.rate,fc[j],rec.rms[j][k],rec.image?.[j]??"",rec.max_border?.[j]??""]);
    const blob=new Blob(["\ufeff"+rows.map(r=>r.join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
    const a=document.createElement("a"),u=URL.createObjectURL(blob);a.href=u;a.download=rec.id+"-防抖对照.csv";a.click();setTimeout(()=>URL.revokeObjectURL(u),2000);
  };
  new ResizeObserver(()=>{if(rec){plot("wave",false);plot("spectrum",true);}}).observe($("wave").parentElement);
  function showLinkedRecord(){
    const id=location.hash.slice(1);
    $("source").value=data.some(d=>d.id===id)?id:data[0].id;
    choose();
  }
  $("phoneDemo").hidden=!data.some(d=>d.id==="pixel4-run-full");
  $("phoneDemo").onclick=e=>{
    if(location.hash==="#pixel4-run-full"){e.preventDefault();showLinkedRecord();}
  };
  window.addEventListener("hashchange",showLinkedRecord);
  showLinkedRecord();
})();

// The projector uses the same measured records and same-frame video as the analysis view.
function startClassroomShow(records){
  const get=id=>document.getElementById(id);
  const lookup=new Map(records.map(r=>[r.id,r]));
  const digits=JSON.parse(get("stageEvidence").textContent);
  const trials=records.filter(r=>/^G[1-3]-R[1-3]$/.test(r.id)).sort((a,b)=>a.id.localeCompare(b.id));
  const drop=r=>100*(1-r.rms[1][2]/r.rms[0][2]);
  const ordered=trials.slice().sort((a,b)=>drop(a)-drop(b));
  const typical=ordered[Math.floor(ordered.length/2)];
  if(!typical||!lookup.has("hero5")||!lookup.has("hero6"))return;
  const extra=new URLSearchParams(location.search).get("extra")==="1";
  const order=extra?[0,1,2,3,4]:[1,4,5,2,6];
  const labels=["同帧盲选","运镜防抖","防抖结果","两档对比","数字空写","报告方法","数字结果"];
  const titles=["哪一边的灯柱更稳？","动一次手腕，看两条线","同一个人做九次，还能复现吗？","调得更强，画面一定更稳吗？","写一个数字，看机器的首次答案","同一块小板，怎样处理两种动作？","空写 0、6、9，哪些容易混？"];
  const cues=["先看画面，举手选 A 或 B。","小臂水平，向一侧慢转，再轻抖两下，最后停住。","看九条轻抖段的 Z 轴角速度，再选中位试次看原始读数。","盯住窗框。两边都做了防抖，只改变截止频率。","真值留在观众心里。看完首次输出再揭晓，1:50 回到投影。","沿报告里的框图，从采样讲到低通，再讲整段六轴波形怎样识别数字。","读出本机独立测试的分子和分母，再解释一组错分或拒识。"];
  document.documentElement.lang="zh-CN";document.body.className="onstage";document.title="五分钟现场投影 · 动作与信号";
  document.body.innerHTML=[
    '<main class="show-shell"><header class="show-head"><div><b id="showPhase"></b><span id="showSource" class="show-source"></span></div><div class="show-tools"><span class="clock" id="showClock" title="答辩总用时">00:00</span><button id="timing">开始计时</button><button id="setupReport">选最终报告</button><button id="full">全屏 F</button><a href="防抖数据对照.html">分析页</a></div></header>',
    '<div><h1 id="showTitle"></h1><p id="showCue" class="show-cue"></p></div><section id="showContent" class="show-content">',
    '<div id="filmScene"><div class="show-grid"><figure class="show-pane"><figcaption><span id="sideA"></span><small>同帧、同裁切</small></figcaption><canvas id="aFrame" width="512" height="288"></canvas></figure><figure class="show-pane"><figcaption><span id="sideB"></span><small>同帧、同裁切</small></figcaption><canvas id="bFrame" width="512" height="288"></canvas></figure></div></div>',
    '<div id="signalScene" hidden><div class="show-caps signal-read"><span><b class="amber">原始 Z</b>　<strong id="z0">—</strong></span><span><b class="mint">1.5 Hz 低通</b>　<span id="z1">—</span></span></div><div class="wave-panel"><canvas id="showWave" aria-label="同一坐标轴的原始和低通角速度"></canvas></div></div>',
    '<div id="repeatScene" hidden><div class="show-evidence"><div><div class="median" id="mid"></div><p class="show-statline">轻抖段交流 RMS 降幅中位数</p><p class="show-small" id="range"></p></div><div class="rep-grid" id="repGrid"></div></div><div class="wave-panel cohort-wave"><canvas id="repWave" aria-label="当前试次轻抖区间的原始与低通角速度"></canvas></div></div>',
    '<div id="digitScene" hidden><div class="show-grid"><figure class="show-pane"><figcaption><span>练习一</span><small>固定肘点正投影</small></figcaption><canvas class="practice" id="digitA" width="512" height="288"></canvas></figure><figure class="show-pane"><figcaption><span>练习二</span><small>相同厘米比例</small></figcaption><canvas class="practice" id="digitB" width="512" height="288"></canvas></figure></div></div>',
    '<section id="reportScene" hidden><div id="reportPage"></div><a id="originalPage" target="_blank" rel="noopener" hidden>单独打开这页报告 ↗</a></section>',
    '<p class="show-call" id="showResult" aria-live="polite"></p><div class="show-tools" id="sceneTools"></div><p class="show-small" id="showDetail"></p></section>',
    '<footer class="show-foot"><nav id="stageNav" aria-label="答辩顺序"></nav><div class="show-tools"><span class="hint">← → 翻页　R 揭晓</span><button id="back">上一页</button><button id="next" class="primary">下一页 →</button></div></footer>',
    '<dialog id="reportSetup"><form id="reportForm"><h2>选择最终报告</h2><label>本机 PDF 文件<input id="reportFile" type="file" accept=".pdf,application/pdf"></label><p>填 PDF 阅读器从 1 开始数的页序，同一页可以讲两次。</p><div class="report-inputs"><label>方法<input id="methodPage" type="number" min="1" step="1" required></label><label>防抖结果<input id="motionPage" type="number" min="1" step="1" required></label><label>数字与结论<input id="digitPage" type="number" min="1" step="1" required></label></div><p id="fileNotice" role="status"></p><div class="show-tools"><button type="button" id="cancelSetup">取消</button><button class="primary" type="submit">使用这份报告</button></div></form></dialog></main><video id="stageFilm" muted playsinline preload="auto" hidden></video>'
  ].join("");
  const media=get("stageFilm"), canvases=[get("aFrame"),get("bFrame")];
  const blindSwap=crypto.getRandomValues(new Uint8Array(1))[0]%2;
  let index=0,step=-1, serial=0, selected=typical, revealed=false, tradeShown=false, playing=false;
  let clip=null,position=0,zero=0,useStrip=false,sheet=null,filmOK=false,stripOK=false,playSerial=0;
  let started=null,elapsed=0,frameID=0,timer=0,liveToken=0,signalMode="saved",savedTime=0,savedZero=0;
  let livePoints=[],lastSeq=null,lastAdvance=0,epoch=null,resetCount=null;
  const clipStart=()=>clip.projection.start, clipLength=()=>clip.projection.frames/clip.projection.fps;
  function button(id,label,fn){
    const b=document.createElement("button");b.id=id;b.textContent=label;b.onclick=fn;get("sceneTools").append(b);return b;
  }
  const set=(id,s)=>{get(id).textContent=s;};
  let switched=false,finished=false;
  function startTimer(){if(started===null&&!finished){started=performance.now();set("timing","暂停计时");}}
  function updateClock(){
    const ms=elapsed+(started===null?0:performance.now()-started);
    if(!extra&&!switched&&ms>=120000){
      switched=true;
      if(get("reportSetup").open)get("reportSetup").close();
      if(index<2)goto(2);
    }
    if(!extra&&ms>=300000&&!finished){
      elapsed=300000;started=null;finished=true;set("timing","答辩结束");get("timing").disabled=true;
    }
    const s=Math.floor((finished?elapsed:ms)/1000);
    set("showClock",String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0"));
  }
  get("timing").onclick=()=>{if(started===null)startTimer();else{elapsed+=performance.now()-started;started=null;set("timing","继续计时");updateClock();}};
  setInterval(updateClock,200);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)updateClock();});
  get("full").onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch{set("showDetail","浏览器可用 F11 切换全屏。");}};
  function stopPlay(){playing=false;++playSerial;media.pause();cancelAnimationFrame(frameID);if(get("showPlay"))set("showPlay","播放");}
  function pair(){return step===0?(blindSwap?[1,0]:[0,1]):[1,2];}
  function paintFilm(){
    if(step!==0&&step!==3)return;
    const f=clip.projection,offset=Math.max(0,position-clipStart());
    const n=Math.min(f.frames-1,Math.floor(offset*f.fps)),pairing=pair();
    canvases.forEach((c,j)=>{
      const ctx=c.getContext("2d"),v=pairing[j];
      if(!useStrip&&filmOK&&media.readyState>=2){
        const w=media.videoWidth/3;ctx.drawImage(media,v*w,0,w,media.videoHeight,0,0,c.width,c.height);
      }else if(stripOK){
        const w=f.w/3;ctx.drawImage(sheet,(n%f.cols)*f.w+v*w,Math.floor(n/f.cols)*f.h,w,f.h,0,0,c.width,c.height);
      }
    });
  }
  function filmLabels(){
    const p=pair(),label=["旁路","标准 1.5 Hz","加强 0.65 Hz"];
    set("sideA",step===0&&!revealed?"A":"A · "+label[p[0]]);
    set("sideB",step===0&&!revealed?"B":"B · "+label[p[1]]);
    if(step===0){
      set("showResult",revealed?"全留出片段的画面抖动："+clip.image[0].toFixed(1)+" → "+clip.image[1].toFixed(1)+" px/s（2–8 Hz）。":"看灯柱和车身边线。同一次拍摄，循环播放 4 秒。");
      if(get("answer"))set("answer",revealed?"隐藏答案 R":"揭晓 R");
    }else{
      set("showResult",tradeShown?"画面抖动：标准 "+clip.image[1].toFixed(1)+" px/s　｜　加强 "+clip.image[2].toFixed(1)+" px/s":"请预测：截止频率从 1.5 Hz 降到 0.65 Hz，窗框的抖动还会减小吗？");
      if(get("answer"))set("answer",tradeShown?"隐藏测量 R":"揭晓测量 R");
    }
    let info="公开原片 "+clip.id.toUpperCase()+" · 同一裁切 · 图像指标对应完整留出片段 "+clip.clip.toFixed(2)+" s。";
    if(step===3&&tradeShown){
      const dt=1/clip.rate,lag=hz=>{const a=Math.exp(-2*Math.PI*hz*dt);return Math.round(1000*Math.atan2(a*Math.sin(2*Math.PI*dt),1-a*Math.cos(2*Math.PI*dt))/(2*Math.PI));};
      info+=" 角速度通道对 1 Hz 正弦的理论滞后为 "+lag(1.5)+" / "+lag(.65)+" ms。";
    }
    set("showDetail",info+(useStrip?" 当前使用原片逐帧预览（8 帧/秒）。":""));
    if(get("compat"))set("compat",useStrip?"逐帧预览中":"逐帧预览");
  }
  function fallback(){
    if(step!==0&&step!==3)return;
    ++playSerial;useStrip=true;media.pause();zero=performance.now()-(position-clipStart())*1000;filmLabels();paintFilm();
    if(!stripOK)set("showDetail","正在载入离线逐帧画面。也可以切到下一幕查看本组实测。");
  }
  function animateFilm(){
    if(!playing)return;
    if(useStrip){position=clipStart()+((performance.now()-zero)/1000)%clipLength();}
    else{
      position=media.currentTime;
      if(!media.seeking&&(position>=clipStart()+clipLength()-.025||position<clipStart()-.1))media.currentTime=clipStart();
    }
    paintFilm();frameID=requestAnimationFrame(animateFilm);
  }
  function playFilm(){
    if(playing){stopPlay();return;}
    startTimer();playing=true;set("showPlay","暂停");zero=performance.now()-(position-clipStart())*1000;
    if(!filmOK)fallback();
    if(!useStrip){
      const ticket=++playSerial;
      media.play().catch(()=>{if(ticket===playSerial&&playing)fallback();});
    }
    animateFilm();
  }
  function film(id){
    clip=lookup.get(id);position=clipStart();useStrip=false;stripOK=false;filmOK=false;
    canvases.forEach(c=>c.getContext("2d").clearRect(0,0,c.width,c.height));
    const ticket=serial;sheet=new Image();
    sheet.onload=()=>{if(serial!==ticket)return;stripOK=true;paintFilm();filmLabels();};
    sheet.onerror=()=>{if(serial===ticket&&useStrip)set("showDetail","逐帧素材未能打开，请切到下一幕或使用报告图。");};
    sheet.src=clip.projection.jpeg;
    media.onloadedmetadata=()=>{if(serial===ticket)media.currentTime=clipStart();};
    media.onloadeddata=()=>{if(serial===ticket){filmOK=true;paintFilm();}};
    media.onseeked=()=>{if(serial===ticket)paintFilm();};
    media.onerror=()=>{if(serial===ticket)fallback();};media.src="防抖素材/"+clip.video;
    button("showPlay","播放",playFilm).className="primary";
    if(step===0)button("answer","揭晓 R",()=>{revealed=!revealed;filmLabels();});
    if(step===3)button("answer","揭晓测量 R",()=>{tradeShown=!tradeShown;filmLabels();});
    button("compat","逐帧预览",fallback);
    filmLabels();
  }
  function drawWave(points,shade,marker,id="showWave"){
    const c=get(id),r=c.getBoundingClientRect();if(r.width<40)return;
    const dpr=window.devicePixelRatio||1,w=r.width,h=r.height;
    if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr);}
    const ctx=c.getContext("2d");ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    if(points.length<2)return;
    const l=w<550?44:58,b=h-33,t=20,rr=w-20,start=points[0][0],end=points.at(-1)[0];
    let peak=10;for(const p of points)peak=Math.max(peak,Math.abs(p[1]),Math.abs(p[2]));
    const amp=Math.ceil(peak/10)*10,X=s=>l+(s-start)/Math.max(.01,end-start)*(rr-l),Y=v=>t+(amp-v)/(2*amp)*(b-t);
    ctx.font=(w<550?"12":"16")+'px Consolas, "Microsoft YaHei", sans-serif';
    if(shade){ctx.fillStyle="#514b35";ctx.fillRect(X(shade[0]),t,X(shade[1])-X(shade[0]),b-t);}
    for(const v of [-amp,0,amp]){
      ctx.beginPath();ctx.moveTo(l,Y(v));ctx.lineTo(rr,Y(v));ctx.strokeStyle=v?"#3e5859":"#74948c";ctx.lineWidth=1;ctx.stroke();ctx.fillStyle="#c4d6cd";ctx.textAlign="right";ctx.fillText(String(v),l-7,Y(v)+5);
    }
    for(let j=0;j<5;j++){const s=start+(end-start)*j/4;ctx.textAlign=j===4?"right":j===0?"left":"center";ctx.fillText(s.toFixed(1)+(j===4?" s":""),X(s),h-8);}
    ctx.textAlign="left";ctx.fillText("°/s",3,16);
    for(const i of [1,2]){ctx.strokeStyle=i===1?"#ffc780":"#8ee6c7";ctx.lineWidth=i===1?2:3;ctx.beginPath();
      points.forEach((p,j)=>{if(!j||p[3])ctx.moveTo(X(p[0]),Y(p[i]));else ctx.lineTo(X(p[0]),Y(p[i]));});ctx.stroke();}
    if(marker!=null){ctx.beginPath();ctx.moveTo(X(marker),t);ctx.lineTo(X(marker),b);ctx.strokeStyle="#fff";ctx.lineWidth=2;ctx.stroke();}
  }
  const savedPoints=typical.points.map(p=>[p[0],p[3],p[6]]);
  function savedFrame(){
    const a=typical.window[0]-.9,b=typical.window[1]+.9;
    if(playing)savedTime=a+((performance.now()-savedZero)/1000)%(b-a);
    const q=savedPoints.find(p=>p[0]>=savedTime)||savedPoints.at(-1);
    set("z0",q[1].toFixed(1)+" °/s");set("z1",q[2].toFixed(1)+" °/s");
    drawWave(savedPoints,typical.window,savedTime);
    if(playing)frameID=requestAnimationFrame(savedFrame);
  }
  function switchSaved(){
    ++liveToken;clearTimeout(timer);stopPlay();signalMode="saved";savedTime=typical.window[0];savedZero=performance.now()-900;
    set("showSource","本组已存实测 · "+typical.id+" · 11 月 27 日");
    set("showResult","黄色区间是当时标记的轻抖。按播放可重复查看同一段。");
    set("showDetail","原始角速度与因果一阶低通共用时间轴和纵轴。现场动作在板上按标称 100 Hz 采样。");
    set("showPlay","播放标记段");get("showPlay").disabled=false;savedFrame();
  }
  function showLivePoints(){
    const p=livePoints.at(-1);if(!p)return;
    drawWave(livePoints,null,null);set("z0",p[1].toFixed(1)+" °/s");set("z1",p[2].toFixed(1)+" °/s");
  }
  function loseLive(message){
    ++liveToken;clearTimeout(timer);signalMode="lost";get("showPlay").disabled=true;set("showPlay","已停止更新");
    set("showSource",livePoints.length?"实板中断 · 末帧已保留":"实板尚未出数");set("showResult",message);
    set("showDetail","检查采集台的 P2 状态；点击「播放本组实测」可马上用有试次编号的记录继续。");
  }
  async function connectLive(){
    stopPlay();clearTimeout(timer);const token=++liveToken;signalMode="connecting";livePoints=[];lastSeq=null;epoch=null;resetCount=null;lastAdvance=performance.now();
    drawWave([],null,null);set("z0","—");set("z1","—");get("showPlay").disabled=true;set("showPlay","等待读数");
    set("showSource","等待读取现场 P2");set("showResult","正在核对连续两批样本。");
    if(!/^https?:$/.test(location.protocol)){loseLive("当前从本地文件打开。用「五分钟现场演示」连接采集台，或播放本组实测。");return;}
    async function poll(){
      const ctl=new AbortController(),timeout=setTimeout(()=>ctl.abort(),1600);
      try{
        const response=await fetch("/api/p2-window",{signal:ctl.signal,cache:"no-store"});
        if(token!==liveToken||step!==1)return;
        if(!response.ok)throw Error("无法读取采集台。");
        const s=await response.json();
        if(token!==liveToken||step!==1)return;
        if(!s.fresh||s.mode!=="p2"||!s.rows?.length)throw Error("采集台尚未提供新鲜的 P2 实测样本。");
        if(epoch!==null&&(epoch!==s.epoch||resetCount!=null&&s.resets!=null&&resetCount!==s.resets))throw Error("板端或传感器 FIFO 已重新启动，请重新读取。");
        const end=s.rows.at(-1)[0],now=performance.now(),initial=lastSeq===null;
        if(!initial&&end<lastSeq)throw Error("样本序号已重新开始。");
        if(initial||end>lastSeq){
          let prior=livePoints.at(-1);
          for(const row of s.rows){
            if(!initial&&row[0]<=lastSeq)continue;
            if(![row[0],row[1],row[7]].every(Number.isFinite))throw Error("收到无效的角速度或时间。");
            const sec=row[1]/1000,z=row[7],dt=prior?sec-prior[0]:0;
            const gap=!prior||row[0]!==prior[4]+1||dt<=0||dt>.02001;
            const filtered=gap?z:prior[2]-Math.expm1(-2*Math.PI*1.5*dt)*(z-prior[2]);
            prior=[sec,z,filtered,gap,row[0]];livePoints.push(prior);
          }
          if(livePoints.length>600)livePoints=livePoints.slice(-600);
          epoch=s.epoch;resetCount=s.resets;lastSeq=end;lastAdvance=now;
          if(!initial){
            signalMode="live";get("showPlay").disabled=false;set("showPlay","冻结此段");
            set("showSource","现场实板 · MPU-6050 / P2");set("showResult","请老师指定先转哪边，再轻抖、停稳。");
            set("showDetail","样本序号 "+end+" · 设备约每秒发布一批 · 横轴为板端样本时间。");
            showLivePoints();
          }
        }else if(now-lastAdvance>3200)throw Error("样本序号已停止增长。");
      }catch(e){if(token===liveToken)loseLive(e.name==="AbortError"?"采集台响应超时。":e.message);return;}
      finally{clearTimeout(timeout);}
      if(token===liveToken&&step===1)timer=setTimeout(poll,350);
    }
    poll();
  }
  function signalPlay(){
    if(signalMode==="live"){++liveToken;clearTimeout(timer);signalMode="frozen";set("showSource","已冻结 · 刚才的现场 P2");set("showPlay","继续实板");set("showResult","同一时间段内比较原始尖峰与低通曲线。");return;}
    if(signalMode==="frozen"){connectLive();return;}
    if(signalMode!=="saved")return;
    if(playing){stopPlay();set("showPlay","播放标记段");return;}
    playing=true;startTimer();savedZero=performance.now()-(savedTime-typical.window[0]+.9)*1000;set("showPlay","暂停");savedFrame();
  }
  function repeatInfo(){
    const r=selected;
    const points=r.points.filter(p=>p[0]>=r.window[0]-.85&&p[0]<=r.window[1]+.85).map(p=>[p[0],p[3],p[6]]);
    drawWave(points,r.window,null,"repWave");
    set("showResult",r.id+"　轻抖 "+r.n+" 组：原始 "+r.rms[0][2].toFixed(2)+" → 低通 "+r.rms[1][2].toFixed(2)+" °/s");
    set("showDetail","黄色区域是轻抖标注；橙线为原始 Z，绿线为 1.5 Hz 输出。每格按同一标注段分别去均值计算 RMS。固定 100 Hz 标称采样，标记来自采集时的动作提示。");
    get("repGrid").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.rep===r.id));
  }
  function repeat(){
    set("mid",drop(typical).toFixed(1)+"%");set("range",drop(ordered[0]).toFixed(1)+"% 至 "+drop(ordered.at(-1)).toFixed(1)+"%　·　9 次 / 同一人");const box=get("repGrid");box.replaceChildren();
    for(const r of trials){const b=document.createElement("button"),label=document.createElement("span"),v=document.createElement("b");label.textContent=r.id;v.textContent=drop(r).toFixed(1)+"%";b.dataset.rep=r.id;b.append(label,v);b.onclick=()=>{selected=r;repeatInfo();};box.append(b);}
    selected=typical;repeatInfo();
  }
  let report=null;
  const reportSteps=[5,2,6], pageInputs=["methodPage","motionPage","digitPage"];
  const reportNames=["采样与处理方法","九次运镜的结果","数字识别与结论"];
  function configureReport(){
    get("reportFile").value="";
    pageInputs.forEach((id,i)=>get(id).value=report?.pages[i]??"");
    set("fileNotice",report?"已选 "+report.name+"。可直接修改页序。":"每次重新打开投影时选一次文件。");
    get("reportSetup").showModal();
  }
  get("setupReport").hidden=extra;
  get("setupReport").onclick=configureReport;
  get("cancelSetup").onclick=()=>get("reportSetup").close();
  get("reportForm").onsubmit=async e=>{
    e.preventDefault();
    const file=get("reportFile").files[0],pages=pageInputs.map(id=>get(id).valueAsNumber);
    if(!file&&!report){set("fileNotice","请先选择最终报告 PDF。");return;}
    if(pages.some(n=>!Number.isSafeInteger(n)||n<1)){set("fileNotice","请填写三个从 1 开始的整数页序。");return;}
    try{
      if(file){
        if(!(await file.slice(0,1024).text()).includes("%PDF-")){set("fileNotice","文件中没有读到 PDF 标记，请重新选择。");return;}
        if(!get("reportSetup").open)return;
        const url=URL.createObjectURL(file);
        if(report)URL.revokeObjectURL(report.url);
        report={url,name:file.name,pages};
      }else report.pages=pages;
      get("reportSetup").close();set("setupReport","报告已选");get("setupReport").title=report.name;
      if(index>=2)goto(index);
    }catch{set("fileNotice","浏览器没有读到该文件，请重新选择。");}
  };
  function digitReport(){
    const r=digits;
    set("showSource","操作者 C · 固定参数后的 15 条实板记录");
    set("showResult","初判正确 "+r.correct+"/"+r.tested+"，错分 "+r.wrong+" 条，拒识 "+r.reject+" 条");
    const six=r.by_digit["6"];
    set("showDetail","真 6 共五条，判为 0 的有 "+(six["0"]||0)+" 条，拒识 "+(six["拒识"]||0)+" 条。");
  }
  function renderReport(){
    const i=reportSteps.indexOf(step);
    get("reportScene").hidden=false;
    const page=get("reportPage"),link=get("originalPage");
    page.replaceChildren();link.hidden=true;link.removeAttribute("href");
    if(report){
      set("showSource","最终报告 · PDF 第 "+report.pages[i]+" 页");
      set("showTitle",reportNames[i]);get("showCue").hidden=true;
      const url=report.url+"#page="+report.pages[i]+"&zoom=page-fit";
      const frame=document.createElement("iframe");frame.title=report.name+" · "+reportNames[i];frame.src=url;
      page.append(frame);link.href=url;link.hidden=false;
      return;
    }
    set("showSource","排练提纲 · 尚未选择最终报告 PDF");
    if(step===5){
      set("showResult","GY-521 → 启明星 Zynq-7020 → 竖屏波形与电脑识别");
      set("showDetail","标称 100 Hz 采样。运镜取 Z 轴角速度，经 1.5 Hz 因果低通；数字识别取一次完整书写的六轴序列。");
    }else if(step===2){get("repeatScene").hidden=false;repeat();}
    else{
      digitReport();
    }
  }
  function goto(next){
    if(next<0||next>=order.length)return;
    ++serial;++liveToken;clearTimeout(timer);stopPlay();media.onerror=null;media.onloadeddata=null;media.onseeked=null;media.onloadedmetadata=null;
    index=next;step=order[index];set("showTitle",titles[step]);set("showCue",cues[step]);get("showCue").hidden=false;get("sceneTools").replaceChildren();
    get("reportPage").replaceChildren();get("reportScene").hidden=true;
    const inReport=!extra&&index>=2;
    set("showPhase",extra?"课后对照":inReport?"报告讲解 · 3 分钟":"现场演示 · 2 分钟");
    set("showDetail","");set("showResult","");
    ["filmScene","signalScene","repeatScene","digitScene"].forEach((id,i)=>get(id).hidden=![step===0||step===3,step===1,step===2,step===4][i]);
    get("stageNav").querySelectorAll("button").forEach((b,i)=>{if(i===index)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");});
    get("back").disabled=index===0;get("next").disabled=index===order.length-1;
    set("next",!extra&&index===1?"切到报告 →":"下一页 →");
    if(inReport){get("repeatScene").hidden=true;renderReport();return;}
    if(step===0||step===3){set("showSource","公开相机实拍 · "+(step===0?"GoPro HERO5":"GoPro HERO6"));film(step===0?"hero5":"hero6");}
    if(step===1){button("liveOn","读取实板",()=>{startTimer();connectLive();}).className="primary";button("showPlay","播放标记段",signalPlay);button("savedOn","播放本组实测",()=>{switchSaved();signalPlay();});switchSaved();}
    if(step===2){set("showSource","本组实测 · 2026.11.27 · 操作者 A");repeat();}
    if(step===4){
      get("digitScene").hidden=true;
      digitReport();
      const launch=button("digitLive","C 自由识别",async()=>{
        try{
          const response=await fetch("/api/stage-digit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({mode:"c-free"})});
          const result=await response.json();
          if(!response.ok)throw Error(result.error||"启动失败");
          if(step===4)set("showDetail","看任务栏的操作者 C 窗口。按「开始本条」后等「写」再动。");
        }catch(e){if(step===4)set("showDetail",e.message);}
      });
      launch.disabled=!/^https?:$/.test(location.protocol);
    }
  }
  order.forEach((s,i)=>{const b=document.createElement("button");b.textContent=labels[s];b.onclick=()=>goto(i);get("stageNav").append(b);});
  get("back").onclick=()=>goto(index-1);get("next").onclick=()=>goto(index+1);
  document.addEventListener("keydown",e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||e.repeat||get("reportSetup").open)return;
    if(e.key==="ArrowRight"||e.key==="ArrowLeft"){e.preventDefault();goto(index+(e.key==="ArrowRight"?1:-1));}
    else if(e.key.toLowerCase()==="r"&&(step===0||step===3))get("answer").click();
    else if(e.key.toLowerCase()==="f")get("full").click();
    else if(e.code==="Space"&&get("showPlay")){e.preventDefault();get("showPlay").click();}
  });
  window.addEventListener("resize",()=>{if(step===1){if(signalMode==="saved") {if(!playing)savedFrame();}else showLivePoints();}else if(step===2&&!get("repeatScene").hidden)repeatInfo();});
  goto(0);
}
