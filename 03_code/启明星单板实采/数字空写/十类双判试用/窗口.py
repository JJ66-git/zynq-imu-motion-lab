"""抗扰版测试和自由识别共用同一个六轴判读器。"""
import argparse
import csv
import json
import msvcrt
import os
from pathlib import Path
import queue
import random
import shutil
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from datetime import datetime
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
from scipy.signal import butter, sosfiltfilt
from 模型 import HERE, MODEL, VERSION, Reader, read_board, rest
HEADER = "origin,seq,ms,ax_mg,ay_mg,az_mg,gx_dps,gy_dps,gz_dps,fx_mg,fy_mg,state,candidate,command,page,detail"


def save(path, obj):
    """写完一条 JSON 后再替换正式文件，避免窗口读到半条记录。"""
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(path)


DATA=HERE.parents[3]/"04_data"/"新采集"
HOST="http://127.0.0.1:8768/api/p2-window"
INK="#183330"; MUTED="#48625b"; GREEN="#116753"; PAPER="#f4f5ec"; AMBER="#a15d21"


def load(path):return json.loads(path.read_text(encoding="utf-8"))


class Session:
    trial_limit = 30
    digits = tuple(range(10))
    version = VERSION

    def create_reader(self, model):
        return Reader(model)

    def __init__(self,folder,test,source=MODEL):
        self.folder=folder;self.test=test;folder.mkdir(parents=True,exist_ok=True)
        self.lock=(folder/"采集占用.lock").open("a+b")
        if not self.lock.tell():self.lock.write(b"0");self.lock.flush()
        self.lock.seek(0)
        try:msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            self.lock.close();raise ValueError("这个窗口已经打开，请回到原窗口。")
        try:
            model=folder/"本场模型.npz"
            if not model.exists():
                tmp=model.with_suffix(".tmp");shutil.copyfile(source,tmp);tmp.replace(model)
            self.reader=self.create_reader(model);self.trials=folder/"试次";self.trials.mkdir(exist_ok=True)
            self.raw=None;self.active=None;self.rows=[]
            self.plan=self.load_plan(folder/"测试顺序.json") if test else []
            for p in sorted(self.trials.glob("*/开始.json")):
                if not p.with_name("结果.json").exists():
                    self.active=p.parent;self.finish(None,"上次录制中断")
            self.update()
        except Exception:
            self.lock.close();raise

    def load_plan(self,plan):
        group_size=len(self.digits)
        if not plan.exists():
            rng=random.SystemRandom();save(plan,sum([rng.sample(self.digits,group_size) for _ in range(self.trial_limit//group_size)],[]))
        sequence=load(plan)
        if len(sequence)!=self.trial_limit or any(sorted(sequence[i:i+group_size])!=sorted(self.digits) for i in range(0,self.trial_limit,group_size)):
            raise ValueError("本场测试顺序文件损坏")
        return sequence

    def update(self):
        self.results=[load(p) for p in sorted(self.trials.glob("*/结果.json"))]
        self.results.sort(key=lambda r:r["序号"])
        if not self.test:return
        counts={k:sum(r["判定"]==k for r in self.results) for k in ("正确","错分","拒识","采集异常")}
        self.counts=counts
        save(self.folder/"复测统计.json",dict(模型=self.version,已测=len(self.results),计划=self.trial_limit,总计=counts))
        path=self.folder/"逐条首判.csv";tmp=path.with_suffix(".tmp")
        with tmp.open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f);w.writerow(["序号","试次","真值","首次输出","判定","原因"])
            for r in self.results:
                w.writerow([r["序号"],r["试次"],r["真值"],r["candidate"],r["判定"],r["reason"]])
        tmp.replace(path)

    def begin(self,baseline,down):
        idx=len(self.results)
        if self.test and idx>=len(self.plan):raise ValueError("本场已经测完")
        key=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        folder=self.trials/key;folder.mkdir()
        save(folder/"开始.json",dict(试次=key,序号=idx+1,真值=self.plan[idx] if self.test else None,
                                    模式="独立测试" if self.test else "自由识别",模型=self.version,down=down))
        self.active=folder;self.rows=[]
        self.raw=(folder/"六轴.csv").open("x",encoding="utf-8",newline="")
        self.writer=csv.writer(self.raw);self.writer.writerow(HEADER.split(","));self.append(baseline)

    def append(self,rows):
        self.writer.writerows([["board",*r] for r in rows]);self.raw.flush();self.rows.extend(rows)

    def finish(self,up,problem=""):
        if self.raw:self.raw.close();self.raw=None
        rec=load(self.active/"开始.json")
        value=(dict(candidate=None,status="采集异常",reason=problem,ranking=[]) if problem else
               self.reader.classify(self.rows,rec["down"],up))
        category=value["status"]
        if self.test and value["candidate"] is not None:category="正确" if value["candidate"]==rec["真值"] else "错分"
        result=dict(**rec,up=up,判定=category,**value)
        save(self.active/"结果.json",result)
        self.active=None;self.rows=[];self.update()
        return result

    def close(self):
        try:
            if self.active:self.finish(None,"操作者关闭窗口")
        finally:self.lock.close()

    def export(self):
        if self.active or not self.results:raise ValueError("先等本条保存，至少要有一条测试记录。")
        n=len(self.results);dest=self.folder.parent/f"B抗扰复测回传_{n}条.zip"
        temp=dest.with_suffix(".zip.tmp")
        try:
            with ZipFile(temp,"w",ZIP_DEFLATED) as z:
                for path in sorted(self.folder.rglob("*")):
                    if path.is_file() and path.suffix not in (".lock",".tmp"):
                        z.write(path,path.relative_to(self.folder.parent).as_posix())
            temp.replace(dest)
        finally:temp.unlink(missing_ok=True)
        return dest


class Window:
    def __init__(self,root,session,poll=True):
        self.root=root;self.store=session;self.test=session.test
        self.phase="idle";self.last=None;self.epoch=None;self.resets=None;self.seen=0
        self.snap=None;self.up=None;self.dead=False;self.inbox=queue.Queue(maxsize=1)
        self.projector=None;self.result_text=tk.StringVar(root,"待书写");self.result_note=tk.StringVar(root,"收笔后显示首次输出")
        root.title("抗扰数字独立测试" if self.test else "手持六轴 · 自由识别")
        root.geometry("840x640");root.minsize(625,570);root.configure(bg=PAPER)
        body=tk.Frame(root,bg=PAPER,padx=22,pady=12);body.pack(fill="both",expand=True)
        def label(parent,text,size,fg=INK,bg=PAPER):
            var=tk.StringVar(value=text)
            tk.Label(parent,textvariable=var,font=("Microsoft YaHei UI",size),fg=fg,bg=bg,anchor="w",justify="left").pack(fill="x")
            return var
        def action(parent,text,fn,primary=False):
            return tk.Button(parent,text=text,command=fn,relief="flat",padx=12,pady=6,
                    bg=GREEN if primary else "#dce6da",fg="white" if primary else INK,font=("Microsoft YaHei UI",11))
        self.heading=label(body,"数字独立测试 · B" if self.test else "自由空写 · 算法首判",19)
        self.connection=label(body,"等待读取采集台",11,MUTED)
        panel=tk.Frame(body,bg="#133934",padx=18,pady=9);panel.pack(fill="x",pady=(8,5))
        self.prompt=label(panel,"",13,"#b2dec8","#133934")
        self.big=label(panel,"准备",37,"#ffffff","#133934")
        self.tip=label(panel,"右手持板，芯片朝外。",12,"#d1e4d5","#133934")
        self.compare=label(body,"",12);self.matches=label(body,"",11,MUTED)
        label(body,"Z 轴角速度    橙色 原始  /  绿色 低通    (°/s)",10,MUTED)
        self.graph=tk.Canvas(body,height=83,bg="#ffffff",highlightthickness=0);self.graph.pack(fill="x",pady=3)
        self.progress=label(body,"",11,MUTED)
        row=tk.Frame(body,bg=PAPER);row.pack(fill="x",pady=7)
        self.go=action(row,"开始本条",self.start,True);self.go.pack(side="left")
        self.stop=action(row,"写完 / 收笔",self.pen_up);self.stop.pack(side="left",padx=5)
        self.cancel=action(row,"取消／中止",self.cancel_attempt);self.cancel.pack(side="left")
        action(row,"投影判断结果",self.project).pack(side="right")
        foot=tk.Frame(body,bg=PAPER);foot.pack(fill="x")
        action(foot,"打开采集台",self.open_lab).pack(side="left")
        action(foot,"打开记录目录",lambda:os.startfile(self.store.folder)).pack(side="left",padx=5)
        if self.test:action(foot,"导出本场 ZIP",self.export).pack(side="left")
        else:action(foot,"回放已有六轴 CSV",self.replay).pack(side="left")
        root.protocol("WM_DELETE_WINDOW",self.close);self.controls()
        if poll:
            threading.Thread(target=self.poll,daemon=True).start();root.after(100,self.tick)

    def open_lab(self):
        os.startfile(HERE.parents[2]/"启动动作采集台.cmd")

    def export(self):
        try:path=self.store.export()
        except (OSError,ValueError) as e:messagebox.showinfo("导出",str(e));return
        messagebox.showinfo("回传文件",f"把这个 ZIP 发给组员即可。\n{path}")
        os.startfile(path.parent)

    def project(self):
        if self.projector is not None and self.projector.winfo_exists():
            self.projector.lift();return
        w=tk.Toplevel(self.root);self.projector=w;w.title("数字识别结果");w.geometry("760x490")
        w.configure(bg="#133934")
        tk.Label(w,text="六轴空写 · 算法首次判断",bg="#133934",fg="#b4dac8",
                 font=("Microsoft YaHei UI",20)).pack(pady=(25,0))
        value=tk.Label(w,textvariable=self.result_text,bg="#133934",fg="white",font=("Microsoft YaHei UI",65))
        value.pack(fill="both",expand=True)
        tk.Label(w,textvariable=self.result_note,bg="#133934",fg="#d2eedb",wraplength=690,
                 font=("Microsoft YaHei UI",15)).pack(pady=(0,25))
        w.bind("<F11>",lambda e:w.attributes("-fullscreen",not bool(w.attributes("-fullscreen"))))
        w.bind("<Escape>",lambda e:w.attributes("-fullscreen",False))

    def poll(self):
        while not self.dead:
            try:
                with urlopen(HOST,timeout=.85) as f:s=json.load(f)
            except (OSError,ValueError):s={}
            try:self.inbox.get_nowait()
            except queue.Empty:pass
            self.inbox.put_nowait(s)
            time.sleep(.15)

    def controls(self):
        n=len(self.store.results);over=self.test and n>=self.store.trial_limit
        self.go.config(state="normal" if self.phase=="idle" and not over else "disabled")
        self.stop.config(state="normal" if self.phase=="writing" else "disabled")
        self.cancel.config(state="normal" if self.phase!="idle" else "disabled")
        if self.test:
            self.prompt.set(f"第 {n//len(self.store.digits)+1} 轮 · {'下一字' if self.phase=='idle' else '本条目标'} {self.store.plan[n]}" if not over else "独立测试已完成")
            c=self.store.counts
            self.progress.set(f"已保存 {n}/{self.store.trial_limit}     正确 {c['正确']}   错分 {c['错分']}   拒识 {c['拒识']}   采集异常 {c['采集异常']}")
        else:
            self.prompt.set("自己想一个数字，屏幕会在收笔后给出首次判断")
            self.progress.set(f"本机自由书写记录 {n} 条")

    def start(self):
        if self.phase!="idle" or self.test and len(self.store.results)>=self.store.trial_limit:return
        self.phase="waiting";self.big.set("等手稳");self.tip.set("手肘靠稳；等到“写”再动。等待期间可以调整握姿。")
        self.result_text.set("等手稳");self.result_note.set("准备书写")
        self.matches.set("");self.compare.set("");self.controls()

    def pen_up(self):
        if self.phase!="writing":return
        now=time.monotonic()
        if now-self.began<.45:return
        self.up=self.last+1+round(min(1.3,max(0,now-self.seen))*100)
        self.phase="tail";self.big.set("停");self.tip.set("停在最后一笔的位置，正在收末批样本。");self.controls()
        self.result_text.set("收笔");self.result_note.set("正在接收最后一批样本")

    def cancel_attempt(self):
        if self.phase=="waiting":
            self.phase="idle";self.big.set("已取消");self.tip.set("本条还没有开始。");self.controls()
            self.result_text.set("待书写");self.result_note.set("收笔后显示首次输出")
        elif self.store.active:self.finish("操作者写错或中止")

    def finish(self,problem=""):
        self.show(self.store.finish(self.up,problem));self.phase="idle";self.controls()

    def show(self,v,replay=False):
        self.big.set(str(v["candidate"]) if v["candidate"] is not None else v["status"])
        self.tip.set(v["reason"] or "书写结束，以上为模型的首次输出。")
        self.compare.set(("离线回放" if replay else "现场首判")+
                (f"   目标 {v['真值']}   ·   {v['判定']}" if self.test else ""))
        self.matches.set("匹配距离（越小越近）    "+"     ".join(f"{c['digit']}：{c['distance']:.2f}" for c in v["ranking"]) if v["ranking"] else "")
        self.result_text.set(self.big.get())
        self.result_note.set(("离线回放" if replay else "现场识别")+"  ·  "+(v["reason"] or self.matches.get()))

    def draw(self,rows):
        if len(rows)<40:return
        z=np.array([r[7] for r in rows[-450:]],float)
        low=sosfiltfilt(butter(2,self.store.reader.cut,fs=100,output="sos"),z)
        canvas=self.graph;canvas.delete("all");w=max(100,canvas.winfo_width());h=80
        canvas.create_line(0,h/2,w,h/2,fill="#d3dfd4");bound=max(15,np.max(np.abs(z)))
        for x,color in ((z,"#c48750"),(low,"#10775f")):
            take=np.linspace(0,len(x)-1,min(220,len(x)),dtype=int)
            xy=np.column_stack((take*w/(len(x)-1),h/2-(h/2-5)*x[take]/bound))
            canvas.create_line(*xy.ravel().tolist(),fill=color,width=2)

    def consume(self,s,now):
        live=s.get("mode")=="p2" and s.get("fresh") and bool(s.get("rows"))
        if not live:
            self.connection.set("未收到 P2 实测 · 打开采集台，连接板卡并启动 P2")
            if self.store.active and now-self.seen>3:self.finish("数据流中断")
            self.snap=None;return
        rows=s["rows"];end=rows[-1][0]
        reset=self.epoch!=s.get("epoch") or self.resets!=s.get("resets") or self.last is not None and end<self.last
        if reset and self.store.active:self.finish("板卡或 FIFO 重新启动")
        if reset:self.last=None
        self.epoch=s.get("epoch");self.resets=s.get("resets");self.snap=s
        if self.last==end:
            if now-self.seen>3:
                self.connection.set("样本序号停更 · 检查接线和采集台")
                if self.store.active:self.finish("样本序号停止增长")
            return
        previous=self.last;self.last=end;self.seen=now
        ready=rest(rows);self.draw(rows)
        self.connection.set(f"P2 实板   ·   样本 {end}   ·   "+("姿态已稳" if ready else "检测到动作"))
        if self.phase=="waiting" and len(rows)>=100 and ready:
            base=rows[-100:]
            if any(b[0]!=a[0]+1 or b[1]!=a[1]+10 for a,b in zip(base,base[1:])):return
            self.store.begin(base,end+1);self.up=None;self.began=now;self.phase="writing"
            target=self.store.plan[len(self.store.results)] if self.test else ""
            self.big.set(f"写  {target}");self.tip.set("一掌大小，写完可点收笔，也可停在末端等自动收字。");self.controls()
            self.result_text.set("书写中");self.result_note.set("收笔后显示首次输出")
        elif self.phase in ("writing","tail"):
            chunk=[r for r in rows if r[0]>previous]
            if not chunk or chunk[0][0]!=previous+1 or any(b[0]!=a[0]+1 for a,b in zip(chunk,chunk[1:])):
                self.finish("六轴序号不连续");return
            self.store.append(chunk)
            if self.phase=="tail" and end>=self.up+85:
                if ready or end>=self.up+285:self.finish()
                else:self.tip.set("末段还有慢动作，手留在收笔位置，再停一下。")

    def tick(self):
        if self.dead:return
        try:
            try:s=self.inbox.get_nowait()
            except queue.Empty:s=None
            now=time.monotonic()
            if s is not None:self.consume(s,now)
            if self.phase=="writing":
                remaining=5-(now-self.began)
                if remaining<=0:self.pen_up()
                else:self.tip.set(f"书写中   {remaining:.1f} 秒后自动收笔，写完请停在末端。")
        except (OSError,ValueError,KeyError) as e:
            if self.store.active:self.finish(str(e))
            else:self.connection.set(str(e))
        self.root.after(100,self.tick)

    def replay(self):
        if self.phase!="idle":return
        name=filedialog.askopenfilename(title="选择一条已录制的六轴 CSV",filetypes=[("六轴 CSV","*.csv")])
        if not name:return
        try:
            path=Path(name);rows=read_board(path)
            if (path.parent/"结果.json").exists():
                rec=load(path.parent/"结果.json");cues={k:rec.get(k) for k in ("down","up")}
            else:
                cues=load(path.parent/"质量.json").get("cues")
                if cues is None:
                    marks=load(path.parent/"分笔.json")
                    spans=marks["spans"]
                    if not spans or marks.get("interrupted"):
                        raise ValueError("这条旧记录没有完整书写区间")
                    cues={"down":spans[0][0],"up":spans[-1][1]+1}
            self.show(self.store.reader.classify(rows,cues.get("down"),cues.get("up")),True)
            self.draw(rows)
        except (OSError,KeyError,ValueError) as e:messagebox.showerror("回放",str(e))

    def close(self):
        self.dead=True
        self.store.close();self.root.destroy()
