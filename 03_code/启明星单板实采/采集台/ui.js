"use strict";
const $=id=>document.getElementById(id);
const make=(tag,cls,txt)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(txt!==undefined)el.textContent=txt;return el;};
const channels={z:[[6,"原始 Z","#edb672"],[7,"低通 1.5 Hz","#61d9bb"]],g:[[4,"X","#61d9bb"],[5,"Y","#e8b170"],[6,"Z","#a6b7ff"]],a:[[1,"X","#61d9bb"],[2,"Y","#e8b170"],[3,"Z","#a6b7ff"]]};
const cues={pan:"先平放 2 秒，缓慢左右转动。轻抖前后各点一次标记，最后停稳。",still:"保持传感器静止至少 8 秒，可将小板放在绝缘平面上。",digit:"先静止 2 秒，固定肘部写选定的数字，收笔后再停 1 秒。"};
const labels={link:"SSH 已连通",sensor:"P2 六轴出数",sampling:"速率可估计",rest:"模块已静止",disk:"可写入本机"};
let state=null,axis="z",lastId=null,detail=null,detailRequest=0,archiveKey="",timer=null,loginAction="connect",pending=false,updateEpoch=0;
for(let n=0;n<10;n++)$("digit").append(new Option(String(n),String(n)));
for(const [id,label] of Object.entries(labels)){const el=make("div","check");el.id="ck-"+id;el.append(make("i","","·"),make("span","",label));$("checks").append(el);}
function toast(msg){$("toast").textContent=msg;$("toast").hidden=false;clearTimeout(timer);timer=setTimeout(()=>$("toast").hidden=true,5000);}
function gradeClass(grade){return grade==="优质"?"high":grade==="合格"?"pass":"redo";}
function active(){return state&&state.phase!=="idle";}
async function request(path,body){
 const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
 const res=await fetch(path,opts);const data=await res.json();
 if(!res.ok)throw Error(data.error||"无法完成操作");return data;
}
async function action(name,body={}){
 if(pending)return;pending=true;updateEpoch++;
 try{render(await request("/api/"+name,body));}
 catch(e){toast(e.message);}
 finally{pending=false;updateEpoch++;buttons();}
}
function openLogin(which){
 loginAction=which;$("password").value="";
 $("loginTitle").textContent=which==="p2"?"启动板端实采":"连接启明星";
 $("loginInfo").textContent=which==="p2"?"将当前板端显示临时切换到 P2 实采。输入 xilinx 的板端密码。":"通过网线登录 xilinx@192.168.2.99。密码仅用于本次连接。";
 $("loginSubmit").textContent=which==="p2"?"启动 P2 实采":"连接并检查";
 $("login").showModal();$("password").focus();
}
$("loginForm").onsubmit=e=>{e.preventDefault();const password=$("password").value;$("password").value="";$("login").close();action(loginAction,{password});};
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(b.dataset.close).close());
$("rulesBtn").onclick=()=>$("rules").showModal();
$("linkBtn").onclick=()=>{
 if(active()||!state)return;
 if(state.connection!=="online")openLogin("connect");
 else if(["off","replay"].includes(state.mode)||state.stalled)openLogin("p2");
 else action("disconnect");
};
$("folder").onclick=()=>action("folder");$("openTrial").onclick=()=>detail&&action("folder",{id:detail.report.id});
function form(){return {task:$("task").value,subject:$("subject").value.trim(),digit:$("digit").value,note:$("note").value.trim(),prepared:$("prepared").checked};}
$("subject").value=localStorage.getItem("imu-subject")||"";
for(const id of ["subject","task","digit","note","prepared"]){$(id).addEventListener("input",()=>{if(id==="subject")localStorage.setItem("imu-subject",$("subject").value);buttons();});}
$("record").onclick=()=>state?.phase==="idle"?action("start",form()):action("stop");
$("mark").onclick=()=>action("mark");
function buttons(){
 if(!state)return;
 const s=state,on=active(),f=form(),c=s.checks;
 $("digitWrap").hidden=f.task!=="digit";
 for(const id of ["subject","task","digit","note","prepared"])$(id).disabled=on;
 $("record").disabled=pending||(on?s.phase==="stopping":!(c.link&&c.sensor&&c.sampling&&c.disk&&f.prepared&&f.subject&&(f.task!=="digit"||f.digit!=="")));
 $("record").classList.toggle("stop",on);
 $("record").textContent={idle:"●　开始采集",arming:"取消等待",recording:"■　结束并保存",stopping:"正在保存末批…"}[s.phase];
 $("mark").hidden=!(s.phase==="recording"&&f.task==="pan");
 $("mark").disabled=pending||s.marks.end!==undefined;
 $("mark").textContent=s.marks.end!==undefined?"轻抖已标记":s.marks.begin!==undefined?"标记轻抖结束":"标记轻抖开始";
 $("linkBtn").disabled=on||s.connection==="connecting"||s.starting;
 $("linkBtn").textContent=s.starting?"启动中…":s.connection==="connecting"?"连接中…":s.connection==="online"?(s.stalled?"重启 P2 实采":["off","replay"].includes(s.mode)?"启动 P2 实采":"断开板卡"):"连接板卡";
 $("cue").textContent=s.starting?"正在切换到板上的 P2 实采程序，准备检查会自动更新。":s.source_error?s.source_error+"，SSH 已连接，正在重试。":on&&!s.fresh&&s.connection==="online"?`SSH 已连接，等板端补回连续样本，最多 ${s.recovery_s||8} 秒。`:s.phase==="arming"?"保持起始姿态，等下一批样本到达后开始计时。":s.phase==="stopping"?"正在接收按钮按下时的最后一批数据…":s.phase==="recording"?cues[f.task]:
 !s.fresh?(s.stalled?"板端服务在运行，但样本已停止更新。核对供电和四根线后，点右上角「重启 P2 实采」。":s.mode==="p2"?"等待新一批 P2 真机数据。":s.message):!c.sampling?"正在估计板端发布速率…":!f.subject?"请填写操作者代号，以便区分重复试次。":!f.prepared?"固定模块后勾选准备确认。":!c.rest?"模块仍在动，请先平放约两秒。":cues[f.task];
}
function chart(canvas,points,kind,dark,marks={}){
 const rect=canvas.getBoundingClientRect();if(rect.width<10||rect.height<10)return;
 const dpr=window.devicePixelRatio||1,w=rect.width,h=rect.height;canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
 const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);
 const pad={l:w<420?36:46,r:12,t:14,b:29},pw=w-pad.l-pad.r,ph=h-pad.t-pad.b;
 const cols=channels[kind],minAmp=kind==="a"?250:5;
 let maxVal=minAmp;for(const q of points)for(const [idx] of cols)maxVal=Math.max(maxVal,Math.abs(q[idx]));
 const power=10**Math.floor(Math.log10(maxVal)),amp=Math.ceil(maxVal/power*2)/2*power;
 const span=points.length?Math.max(.01,points.at(-1)[0]):5;
 const X=t=>pad.l+t/span*pw,Y=v=>pad.t+(amp-v)/(2*amp)*ph;
 ctx.font='11px Consolas, "Microsoft YaHei", sans-serif';ctx.lineWidth=1;
 if(marks.begin!==undefined&&points.length){
   const find=n=>{const i=points.findIndex(q=>q[8]>=n);return i<0?span:points[i][0];};
   const left=X(find(marks.begin)),right=X(marks.end===undefined?span:find(marks.end));
   ctx.fillStyle=dark?"#514c39":"#fff1d7";ctx.fillRect(left,pad.t,Math.max(0,right-left),ph);
 }
 for(const v of [-amp,-amp/2,0,amp/2,amp]){
   ctx.strokeStyle=dark?(v===0?"#4c6769":"#2c464c"):(v===0?"#b1c2bb":"#dfe7e1");ctx.beginPath();ctx.moveTo(pad.l,Y(v));ctx.lineTo(w-pad.r,Y(v));ctx.stroke();
   ctx.textAlign="right";ctx.fillStyle=dark?"#9ab4b4":"#5b716a";ctx.fillText(String(+v.toFixed(1)),pad.l-6,Y(v)+4);
 }
 for(let k=0;k<=5;k++){const t=span*k/5,x=X(t);ctx.strokeStyle=dark?"#2b4349":"#e6ece6";ctx.beginPath();ctx.moveTo(x,pad.t);ctx.lineTo(x,h-pad.b);ctx.stroke();ctx.fillStyle=dark?"#a1bbbb":"#61716a";ctx.textAlign=k===5?"right":k===0?"left":"center";ctx.fillText(t.toFixed(span<20?1:0)+(k===5?" s":""),x,h-8);}
 ctx.save();ctx.beginPath();ctx.rect(pad.l,pad.t,pw,ph);ctx.clip();
 for(const [idx,,color] of cols){ctx.beginPath();ctx.strokeStyle=dark?color:(idx===6?"#996221":"#00796c");ctx.lineWidth=idx===7?2.1:1.5;points.forEach((q,i)=>{if(!i||q[9])ctx.moveTo(X(q[0]),Y(q[idx]));else ctx.lineTo(X(q[0]),Y(q[idx]));});ctx.stroke();}
 ctx.restore();
}
function paint(){
 if(!state)return;
 const els=channels[axis].map(([,name,colour])=>{const e=make("span","leg"),i=make("i");i.style.background=colour;e.append(i,document.createTextNode(name));return e;});$("legend").replaceChildren(...els);
 $("plotTitle").textContent={z:"Z 轴角速度",g:"三轴角速度",a:"三轴加速度"}[axis];$("plotUnit").textContent=axis==="a"?"mg":"°/s";
 chart($("live"),state.preview||[],axis,true,state.marks);
 if(detail&&!$("result").hidden)chart($("resultPlot"),detail.points,"z",false,detail.report.marks);
}
document.querySelectorAll("[data-axis]").forEach(b=>b.onclick=()=>{axis=b.dataset.axis;document.querySelectorAll("[data-axis]").forEach(k=>k.classList.toggle("sel",k===b));paint();});
new ResizeObserver(()=>paint()).observe($("live").parentElement);
window.addEventListener("resize",paint);
function history(s){
 const key=s.history.map(r=>r.id).join("|");if(key===archiveKey&&$("history").childElementCount)return;archiveKey=key;
 const box=$("history");box.replaceChildren();
 if(!s.history.length){box.append(make("div","empty","还没有录制。结束采集后，原始数据和质量评估会保存在这里。"));return;}
 for(const r of s.history){const b=make("button","recordrow");const title=make("span");title.append(make("b","",r.task),document.createElement("br"),make("small","",r.saved.slice(0,19).replace("T"," ")));b.append(title,make("span","",r.subject),make("span","count",r.n+" 组"),make("b","grade "+gradeClass(r.grade),r.grade),make("span","arrow","↗"));b.onclick=()=>showTrial(r.id,true);box.append(b);}
}
async function showTrial(id,scroll){
 const ticket=++detailRequest;
 try{
  const data=await request("/api/trial/"+id);if(ticket!==detailRequest)return;detail=data;
  const r=data.report;$("result").hidden=false;$("grade").textContent=r.grade;$("grade").className="grade "+gradeClass(r.grade);
  $("resultTask").textContent=r.task_name+" / "+r.trial.subject+(r.trial.digit?" / 数字 "+r.trial.digit:"");
  const failed=r.checks.filter(c=>!c.ok),good=r.checks.filter(c=>c.ok);
  $("verdict").textContent=r.n+" 组 · "+r.seconds.toFixed(2)+" s · "+(r.grade==="优质"?"满足本任务的全部采集条件。":r.grade==="合格"?"可用于基本分析。可补足下列条件提高对照价值。":"本段已保存。请根据下列原因复录，原记录可用于失败分析。");
  const list=$("reasons");list.replaceChildren();
  const tips={"记录完整":"核对接线和实时波形，重新录完整一段。","记录时长":"延长本次录制。","传感器量程":"减小动作幅度后重录。","起始静止":"按开始后先平放 2 秒。","起始姿态":"让模块 X 轴沿水平的小臂。","有效转动":"把模块平放，绕竖直方向缓慢转动。","双向运镜":"向左和向右各转一次。","书写动作":"固定肘部，用小臂写完整一笔。","结束停稳":"收尾后停约 1 秒再结束。","轻抖区间标注":"在轻抖前后分别点标记按钮。","标注段有可见波动":"在标记区内轻抖 1–2 秒。"};
  const reason=c=>{const e=make("div","reason"+(c.ok?" ok":""));e.append(make("b","",(c.ok?"✓ ":"未满足 · ")+c.label+"　"),document.createTextNode(c.detail+(!c.ok&&tips[c.label]?"。"+tips[c.label]:"")));return e;};
  failed.forEach(c=>list.append(reason(c)));const d=make("details");d.open=!failed.length;d.append(make("summary","",good.length+" 项已满足"));good.forEach(c=>d.append(reason(c)));list.append(d);
  $("rms").textContent=r.rms?"轻抖段 "+r.rms.n+" 组，交流 RMS 从 "+r.rms.raw+" 到 "+r.rms.filtered+" °/s"+(r.rms.change===null?"。原始波动较小，略去百分比。":"，变化 "+r.rms.change+"%（正值为下降）。"):"";
  for(const k of ["csv","svg","json"])$(k).href="/api/trial/"+id+"/"+k;
  $("replay").href="/replay/index.html?trial="+encodeURIComponent(id);
  $("savePath").textContent=id;paint();if(scroll)$("result").scrollIntoView({behavior:"smooth",block:"start"});
 }catch(e){toast(e.message);}
}
function render(s){
 const previous=state;state=s;
 if(s.active){$("task").value=s.active.task;$("subject").value=s.active.subject;$("note").value=s.active.note;$("digit").value=s.active.digit||"";$("prepared").checked=true;}
 $("phase").textContent={idle:"待开始",arming:"等待起始帧",recording:"正在采集",stopping:"正在保存"}[s.phase];
 const pill=$("liveTag");pill.className="pill "+(s.phase==="recording"?"hot":s.fresh?"good":"");pill.querySelector("span").textContent=s.phase==="recording"?"正在采集":s.fresh?"P2 实时信号":s.connection==="connecting"?"连接中":s.connection==="online"?"等待出数":"等待连接";
 $("noWave").hidden=s.fresh;$("noWave").textContent=s.preview.length?"数据已暂停，保留末帧":s.connection==="online"?"等待板端发布实测波形":"连接板卡后显示最近 5 秒波形";
 $("rate").textContent=s.rate===null?"—":s.rate.toFixed(1);$("elapsed").textContent=s.elapsed.toFixed(1);$("samples").textContent=s.n.toLocaleString();
 for(const [k,ok] of Object.entries(s.checks)){const el=$("ck-"+k);el.classList.toggle("ok",ok);el.firstChild.textContent=ok?"✓":"·";}
 $("checkCount").textContent=Object.values(s.checks).filter(Boolean).length+" / 5";
 if(previous&&previous.connection!=="offline"&&s.connection==="offline")toast(s.message);
 buttons();history(s);paint();
 if(s.last&&lastId!==s.last){const auto=Boolean(lastId||previous?.phase==="recording"||previous?.phase==="stopping");lastId=s.last;showTrial(lastId,auto);}
}
async function poll(){const gen=updateEpoch;try{const s=await request("/api/state");if(gen===updateEpoch&&!pending)render(s);}catch{if(!$("login").open){$("cue").textContent="本机采集服务未响应，请重新双击启动入口。";$("record").disabled=true;}}finally{setTimeout(poll,550);}}
poll();
