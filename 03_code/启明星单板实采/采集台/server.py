import argparse
import csv
import io
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit
from urllib.request import build_opener, ProxyHandler
import webbrowser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / ".runtime"))
import paramiko
from quality import HEADER, TASKS, assessment, svg_chart, trace, window_rest

BOARD = "192.168.2.99"
ACCOUNT = "xilinx"
BASE = HERE.parent
DEFAULT_DATA = BASE.parent.parent / "04_data" / "新采集" / "采集台"
REPLAY = BASE.parent / "可视化" / "手势实验台"
REPLAY_FILES = {"index.html","双入口操作指南.pdf", *("网页资源/"+name for name in
                ("air.css","air-core.js","digit-reader.js","air-view.js","camera-lab.js","scope.js"))}
REPLAY_FILES.update({"防抖数据对照.html","网页资源/公开防抖.js","防抖素材/公开序列.js",
                     "防抖素材/gpmf-hero5.mp4","防抖素材/gpmf-hero6.mp4","防抖素材/手机序列.js"})
REPLAY_FILES.update(f"防抖素材/pixel4-run-{segment}.mp4" for segment in ("full", "a", "b", "c"))
REPLAY_FILES.add("演示素材/G3-R1.js")
TRANSITIONS = {"arming","recording","stopping"}
WINDOW_SECONDS = 10
RECOVERY_SECONDS = 8
SSH_SILENCE_SECONDS = 35  # Includes channel-open/exec acknowledgement as well as stdout reads.
ASSETS = {"/": ("dashboard.html","text/html; charset=utf-8"), "/ui.css": ("ui.css","text/css; charset=utf-8"),
          "/ui.js": ("ui.js","text/javascript; charset=utf-8")}
OUTPUTS = {"csv": ("六轴.csv","text/csv; charset=utf-8"), "json": ("质量.json","application/json; charset=utf-8"),
           "svg": ("波形.svg","image/svg+xml")}


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def save_json(path, obj):
    p = path.with_suffix(".tmp")
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    p.replace(path)


def read_rows(path):
    with path.open(encoding="utf-8",newline="") as f:
        reader = csv.reader(f)
        if ",".join(next(reader, [])) != HEADER:
            raise ValueError("CSV 表头有误")
        return [list(map(int, line[1:])) for line in reader if len(line)==16 and line[0]=="board"]


def parse_live(text):
    rows=[]
    for fields in csv.reader(io.StringIO(text)):
        if len(fields)!=16 or fields[0]!="board":
            raise ValueError("实时数据的列数或来源标记有误")
        row=list(map(int,fields[1:]))
        if row[0]<0 or row[1]<0 or any(abs(v)>32768 for v in row[2:10]):
            raise ValueError("P2 数据数值越界")
        if rows and (rows[-1][0]>=row[0] or rows[-1][1]>=row[1]):
            raise ValueError("P2 窗口时间或序号乱序")
        rows.append(row)
    return rows


def board_message(line):
    """Decode one SSH line. A malformed publication does not close the authenticated link."""
    try:
        pkt=json.loads(line)
        kind=pkt["kind"]
        if kind=="window":
            pkt["rows"]=parse_live(pkt.pop("csv"))
            if not isinstance(pkt["tick"],(int,float)) or not isinstance(pkt["epoch"],str):
                raise ValueError("板端窗口缺少时间或进程标识")
        elif kind=="service":
            if pkt["mode"] not in ("p2","off","replay") or not isinstance(pkt["epoch"],str):
                raise ValueError("板端服务状态字段不匹配")
        elif kind=="probe_error":
            if not isinstance(pkt["message"],str):raise ValueError("板端状态说明缺失")
        elif kind!="hello":raise ValueError("未知板端消息")
        return pkt
    except (ValueError,KeyError,TypeError) as exc:
        return dict(kind="probe_error",message="本批板端消息无法读取："+str(exc)[:100])


def outputs(folder, rows, trial, issues, marks, hz):
    summary = assessment(rows, trial, issues, marks, hz)
    report = dict(summary, id=folder.name, trial=trial, marks=marks, issues=issues, saved=now_text(),
                  hardware=dict(board="启明星 Zynq-7020", port="P2", imu="MPU-6050", address="0x68",
                                odr_hz=100, accel_g=2, gyro_dps=250, lowpass_hz=1.5),
                  time_basis="ms 由 FIFO 序号按 10 ms 重建；发布速率按板端文件发布时间独立估计。",
                  rms_method="标注段内分别去均值后计算原始 Z 和因果一阶 1.5 Hz 低通输出的 RMS；原始 RMS 小于 1 °/s 时不报百分比。",
                  marker_method="轻抖标记按最近一批的样本序号与电脑单调时钟估算，适合段级对照。")
    (folder/"波形.svg").write_text(svg_chart(rows,report,marks),encoding="utf-8")
    save_json(folder/"质量.json",report)
    return report


class Lab:
    def __init__(self, data):
        self.data = data
        self.data.mkdir(parents=True,exist_ok=True)
        self.lock = threading.RLock()
        self.connection = "offline"
        self.message = "连接启明星后会自动检查传感器和数据流。"
        self.mode = "unknown"
        self.mode_since = time.monotonic()
        self.epoch = None
        self.reset_count = None
        self.instance = time.time_ns()
        self.generation = 0
        self.source_error = ""
        self.latest = []
        self.preview = []
        self.arrival = 0
        self.rates = deque(maxlen=12)
        self.available = {}
        self.phase = "idle"
        self.active = None
        self.last = None
        self.client = None
        self.reader_seen = 0
        self.serial = 0
        self.starting_service = False
        self.disk_test_at = -100
        self.can_write = False
        self.recover()

    def disk_ready(self):
        if time.monotonic()-self.disk_test_at>12:
            self.disk_test_at=time.monotonic()
            try:
                with NamedTemporaryFile(dir=self.data,prefix=".write-",suffix=".tmp") as probe:
                    probe.write(b"P2");probe.flush()
                self.can_write=shutil.disk_usage(self.data).free>=50*1024*1024
            except OSError:
                self.can_write=False
        return self.can_write

    def recover(self):
        for folder in sorted(self.data.iterdir(),reverse=True):
            if not folder.is_dir() or not (folder/"采集信息.json").is_file():
                continue
            try:
                if not (folder/"质量.json").exists() and (folder/"六轴.csv").is_file():
                    rows=read_rows(folder/"六轴.csv")
                    info=json.loads((folder/"采集信息.json").read_text(encoding="utf-8"))
                    outputs(folder,rows,info,["上次采集意外退出，保留已写入的样本"],{},None)
                report=json.loads((folder/"质量.json").read_text(encoding="utf-8"))
                self.available[folder.name]=report
            except (OSError,ValueError,KeyError):
                continue
        self.last = next(iter(self.available),None)

    def hz(self):
        if len(self.rates)<3:
            return None
        a,b=self.rates[0],self.rates[-1]
        return round((b[1]-a[1])/(b[0]-a[0]),2) if b[0]-a[0]>=2 else None

    def fresh(self):
        return self.connection=="online" and self.mode=="p2" and bool(self.latest) and time.monotonic()-self.arrival<4

    def p2_window(self):
        fresh=self.fresh()
        return dict(fresh=fresh,epoch=self.epoch,resets=self.reset_count,mode=self.mode,
                    rows=self.latest if fresh else [],connection=self.connection,
                    age_s=round(time.monotonic()-self.arrival,2) if self.latest else None,
                    history_s=WINDOW_SECONDS,stream_id=f"{self.instance}:{self.generation}",
                    source_error=self.source_error)

    def stalled(self):
        return self.mode=="p2" and not self.fresh() and time.monotonic()-max(self.arrival,self.mode_since)>8

    def estimated_seq(self):
        return self.latest[-1][0] + max(0,round((time.monotonic()-self.arrival)*100))

    def begin(self, form):
        if self.phase in TRANSITIONS:
            raise ValueError("已有一段正在记录")
        if not self.fresh() or len(self.latest)<100 or self.hz() is None:
            raise ValueError("请等板端连续出数、速率检查完成后开始")
        if not self.disk_ready():
            raise ValueError("实测目录无法写入，或可用空间不足 50 MB")
        task=form.get("task")
        if task not in TASKS or form.get("prepared") is not True:
            raise ValueError("请选实验类型，并确认模块已固定、导线留有余量")
        subject=str(form.get("subject","")).strip()[:48]
        if not subject:
            raise ValueError("请填操作者或组员代号")
        digit=str(form.get("digit","")) if task=="digit" else ""
        if task=="digit" and digit not in list("0123456789"):
            raise ValueError("请选择本次准备书写的数字")
        trial=dict(task=task,subject=subject,digit=digit,note=str(form.get("note","")).strip()[:240],requested=now_text())
        self.active=dict(trial=trial, request=time.monotonic(),rows=[],marks={},issues=[],folder=None,fp=None,
                         rates=[], stop_seq=None)
        self.phase="arming"

    def arm(self, rows):
        a=self.active
        key=datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_"+a["trial"]["task"]
        folder=self.data/key
        folder.mkdir()
        a["folder"]=folder
        a["trial"]["started"]=now_text()
        a["trial"]["first_expected"]=rows[-1][0]+1
        save_json(folder/"采集信息.json",a["trial"])
        a["fp"]=(folder/"六轴.csv").open("x",encoding="utf-8",newline="")
        a["writer"]=csv.writer(a["fp"])
        a["writer"].writerow(HEADER.split(","))
        a["fp"].flush()
        a["cursor"]=rows[-1][0]
        a["cursor_ms"]=rows[-1][1]
        a["started_clock"]=time.monotonic()
        self.phase="recording"

    def stop(self):
        if self.phase=="arming":
            self.phase="idle"
            self.active=None
            return
        if self.phase=="stopping":
            return
        if self.phase!="recording":
            raise ValueError("当前没有正在记录的动作")
        self.phase="stopping"
        a=self.active
        a["stop_seq"]=max(a["cursor"], self.estimated_seq())
        if a["stop_seq"]<=a["cursor"]:
            self.finish()

    def mark(self):
        if self.phase!="recording" or self.active["trial"]["task"]!="pan":
            raise ValueError("请在运镜录制期间标记轻抖区间")
        m=self.active["marks"]
        if "end" in m:
            raise ValueError("本次轻抖区间已经标记")
        m["end" if "begin" in m else "begin"]=self.estimated_seq()

    def finish(self, reason=None):
        a=self.active
        if not a:
            return
        try:
            if a["fp"]:
                a["fp"].close()
            if a["folder"] and a["fp"]:
                if reason:
                    a["issues"].append(reason)
                a["trial"]["ended"]=now_text()
                hz=None
                if len(a["rates"])>=2:
                    t0,n0=a["rates"][0]; t1,n1=a["rates"][-1]
                    if t1-t0>=2: hz=round((n1-n0)/(t1-t0),2)
                report=outputs(a["folder"],a["rows"],a["trial"],a["issues"],a["marks"],hz)
                self.last=report["id"]
                self.available[self.last]=report
        finally:
            self.active=None
            self.phase="idle"

    def reset_stream(self, why):
        self.generation+=1
        if self.phase in TRANSITIONS:
            self.finish(why)
        self.rates.clear()
        self.latest=[]
        self.preview=[]

    def incoming(self, pkt):
        kind=pkt["kind"]
        if kind=="probe_error":
            self.source_error=pkt["message"]
            self.message=self.source_error+"；SSH 已连接，正在重新检查"
            return
        if kind=="hello":
            self.connection="online"
            self.message="SSH 已连接，正在检查板端实采服务。"
            return
        if kind=="service":
            mode,epoch,resets=pkt["mode"],pkt["epoch"],pkt.get("resets")
            self.source_error=""
            if self.epoch!=epoch or mode!=self.mode:
                self.mode_since=time.monotonic()
            if self.epoch!=epoch or mode!=self.mode or (resets is not None and self.reset_count is not None and resets!=self.reset_count):
                self.reset_stream("实采服务或 FIFO 在本段中重新启动")
                self.reset_count=None
            self.epoch,self.mode=epoch,mode
            if resets is not None:self.reset_count=resets
            if not self.starting_service:
                self.message={"p2":"P2 实采服务运行中","replay":"板上正在运行回放，可点击「启动 P2 实采」。",
                              "off":"板端实采尚未启动，可点击「启动 P2 实采」。"}[mode]
            return
        rows=pkt["rows"]
        if kind!="window" or not rows or pkt["epoch"]!=self.epoch:
            return
        end=rows[-1][0]
        if self.latest:
            prior=self.latest[-1]
            if end<prior[0]:
                self.reset_stream("FIFO 序号倒退")
            elif (rows[0][0]>prior[0] and pkt.get("resets") is None
                  and time.monotonic()-self.arrival>=4):
                self.reset_stream("恢复时缺少 FIFO 计数，两个滚动窗口没有重叠样本")
            elif rows[0][0]<=prior[0]<=end:
                overlap=next((row for row in reversed(rows) if row[0]<=prior[0]),None)
                if overlap!=prior:
                    self.reset_stream("相同序号的板端原始窗口发生变化")
        if self.latest and end==self.latest[-1][0]:
            return
        self.latest,self.arrival=rows,time.monotonic()
        self.rates.append((pkt["tick"],end))
        self.preview=trace(rows[-500:],440,all_axes=True)
        if self.phase=="arming":
            self.arm(rows)
            self.active["rates"].append((pkt["tick"],end))
        elif self.phase in ("recording","stopping"):
            a=self.active
            a["rates"].append((pkt["tick"],end))
            cutoff=a["stop_seq"] if self.phase=="stopping" else end
            new=[r for r in rows if a["cursor"]<r[0]<=cutoff]
            if new:
                new=new[:12000-len(a["rows"])]
                prev_seq,prev_ms=a["cursor"],a["cursor_ms"]
                problem=None
                for i,row in enumerate(new):
                    if row[0]!=prev_seq+1 or row[1]!=prev_ms+10:
                        problem="窗口之间缺号或板端时间不连续"
                        new=new[:i]
                        break
                    prev_seq,prev_ms=row[:2]
                a["writer"].writerows(["board",*r] for r in new)
                a["fp"].flush()
                a["rows"].extend(new)
                a["cursor"],a["cursor_ms"]=prev_seq,prev_ms
                if problem:
                    self.finish(problem)
                    return
            if len(a["rows"])>=12000 or (self.phase=="stopping" and end>=cutoff):
                self.finish()

    def connect(self,password):
        if self.connection in ("connecting","online"):
            return
        self.serial+=1
        self.connection="connecting"
        self.message="正在连接 192.168.2.99…"
        threading.Thread(target=self.reader,args=(password,self.serial),daemon=True).start()

    def reader(self,password,serial):
        client=paramiko.SSHClient()
        cause="板端连接已结束。"
        try:
            client.load_system_host_keys()
            client.connect(BOARD,username=ACCOUNT,password=password or None,timeout=5,auth_timeout=7,banner_timeout=6,
                           allow_agent=not password,look_for_keys=not password)
            password=None
            client.get_transport().set_keepalive(5)
            command="python3 -u -c "+shlex.quote((HERE/"board_reader.py").read_text(encoding="utf-8"))
            with self.lock:
                if serial!=self.serial: return
                self.client=client
                self.reader_seen=time.monotonic()
            transport=client.get_transport()
            unanswered=0
            cause="板端 SSH 传输已结束，请重新连接板卡。"
            while transport.is_active():
                with self.lock:
                    if serial!=self.serial: return
                answered=False
                reason="板端读取进程已退出"
                try: _,stdout,_=client.exec_command(command,timeout=15)
                except (OSError,EOFError,paramiko.SSHException):
                    reason="SSH 读流通道未建立"
                else:
                    try:
                        while True:
                            try:line=stdout.readline()
                            except (OSError,EOFError,paramiko.SSHException):
                                reason="SSH 读流通道暂时无响应"
                                break
                            if not line:break
                            pkt=board_message(line)
                            if pkt["kind"] in ("service","window"):answered=True
                            with self.lock:
                                if serial!=self.serial:return
                                self.reader_seen=time.monotonic()
                                self.incoming(pkt)
                    finally:stdout.channel.close()
                if transport.is_active():
                    unanswered=0 if answered else unanswered+1
                    if unanswered>=2:
                        cause="连续两次 SSH 读流通道没有返回有效板端状态或采样，已关闭本次连接，请检查板端并重连。"
                        break
                    with self.lock:
                        if serial!=self.serial:return
                        self.incoming(dict(kind="probe_error",message=reason))
                    time.sleep(1)
        except paramiko.AuthenticationException:
            cause="登录未成功，请核对 xilinx 账户密码后重连。"
        except paramiko.BadHostKeyException:
            cause="板卡主机公钥与本项目记录不一致，已停止连接。"
        except TimeoutError:
            cause="SSH 连接超时或板端读流通道长时间未响应，请检查网线后重新连接。"
        except (OSError,EOFError,paramiko.SSHException,ValueError,KeyError) as exc:
            cause="连接或读取失败："+str(exc)[:180]
        finally:
            password=None
            client.close()
            with self.lock:
                if serial==self.serial:
                    self.client=None
                    self.starting_service=False
                    self.connection="offline"
                    self.reset_stream(cause+" 已保存收到的样本")
                    self.mode="unknown"; self.epoch=None; self.reset_count=None
                    self.source_error=""
                    self.message=cause

    def disconnect(self,reason="手动断开连接"):
        self.serial+=1
        self.reset_stream(reason)
        client,self.client=self.client,None
        self.connection="offline"; self.mode="unknown"; self.epoch=None; self.reset_count=None
        self.source_error=""
        self.starting_service=False
        self.message=reason+"，可重新连接。"
        if client: threading.Thread(target=client.close,daemon=True).start()

    def board_start(self,password):
        if not self.client or self.phase!="idle" or self.starting_service or (self.mode=="p2" and not self.stalled()):
            raise ValueError("当前状态不需要启动板端程序")
        if not password: raise ValueError("切换实采需输入板端账户密码")
        self.starting_service=True
        self.message="正在切换到板上已有的 P2 实采程序…"
        threading.Thread(target=self.switch,args=(self.client,password,self.serial),daemon=True).start()

    def switch(self,client,password,serial):
        msg="已提交启动命令，正在等待 P2 数据。"
        try:
            ch=client.get_transport().open_session(timeout=5)
            try:
                ch.get_pty()
                ch.exec_command("LC_ALL=C sh /home/xilinx/imu-lab/imu-screen.sh p2")
                end=time.monotonic()+110
                line=""; prompts=0
                while not ch.exit_status_ready() and time.monotonic()<end:
                    if ch.recv_ready():
                        line=(line+ch.recv(2048).decode(errors="replace"))[-600:]
                        if "[sudo] password for xilinx:" in line:
                            if prompts: raise ValueError("板端管理员认证未通过")
                            ch.sendall((password+"\n").encode()); prompts+=1; line=""
                    else: time.sleep(.1)
                if not ch.exit_status_ready() or ch.recv_exit_status()!=0: raise ValueError("板端实采未启动，请检查接线和板端程序")
            finally: ch.close()
        except Exception as exc:
            msg=str(exc)[:150]
        finally:
            password=None
            with self.lock:
                if serial==self.serial:
                    self.starting_service=False; self.message=msg

    def tick(self):
        with self.lock:
            if self.client is not None and time.monotonic()-self.reader_seen>=SSH_SILENCE_SECONDS:
                self.disconnect(f"SSH 读流通道已连续 {SSH_SILENCE_SECONDS} 秒无消息")
                return
            if self.phase in TRANSITIONS and time.monotonic()-self.arrival>=RECOVERY_SECONDS:
                self.finish(f"连续 {RECOVERY_SECONDS} 秒未收到新一批板端数据，中断保存")

    def state(self):
        a=self.active
        ready=self.fresh()
        n=len(a["rows"]) if a else 0
        checks=dict(link=self.connection=="online",sensor=ready,sampling=ready and self.hz() is not None,
                    rest=ready and window_rest(self.latest[-100:]),disk=self.disk_ready())
        return dict(connection=self.connection,mode=self.mode,phase=self.phase,message=self.message,board=BOARD,
                    source_error=self.source_error,recovery_s=RECOVERY_SECONDS,
                    fresh=ready,checks=checks,rate=self.hz() if ready else None,resets=self.reset_count,
                    preview=self.preview,series_end=self.latest[-1][0] if self.latest else None,
                    active=dict(a["trial"]) if a else None, n=n,elapsed=round(time.monotonic()-a["started_clock"],1) if a and "started_clock" in a else 0,
                    marks=dict(a["marks"]) if a else {}, last=self.last,starting=self.starting_service,
                    stalled=self.stalled(),history=[dict(id=r["id"],grade=r["grade"],task=r["task_name"],saved=r["saved"],
                                  n=r["n"],subject=r["trial"]["subject"]) for r in sorted(self.available.values(),key=lambda v:v["id"],reverse=True)[:40]])


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass

    def reply(self,code,body,mime="application/json; charset=utf-8",filename=None):
        if isinstance(body,(dict,list)): body=json.dumps(body,ensure_ascii=False,allow_nan=False).encode("utf-8")
        if isinstance(body,str): body=body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type",mime); self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        if filename:self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
        self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass

    def valid_host(self):
        return self.headers.get("Host")==self.server.authority

    def do_GET(self):
        if not self.valid_host(): return self.reply(403,{})
        path=urlsplit(self.path).path
        lab=self.server.lab
        if path in ASSETS:
            name,mime=ASSETS[path]
            return self.reply(200,(HERE/name).read_bytes(),mime)
        if path.startswith("/replay/"):
            name=unquote(path[len("/replay/"):])
            if name=="take.js":return self.reply(200,(HERE/"take.js").read_bytes(),"text/javascript; charset=utf-8")
            if name not in REPLAY_FILES:return self.reply(404,{})
            if name.endswith(".mp4"):
                file=REPLAY/name;size=file.stat().st_size;requested=self.headers.get("Range")
                start,end=0,size-1
                if requested:
                    match=re.fullmatch(r"bytes=(\d*)-(\d*)",requested)
                    if match and any(match.groups()):
                        if match[1]:
                            start=int(match[1]);end=min(size-1,int(match[2])) if match[2] else size-1
                        else:start=max(0,size-int(match[2]))
                    else:start=size
                    if start>=size or start>end:
                        self.send_response(416);self.send_header("Content-Range",f"bytes */{size}");self.end_headers();return
                self.send_response(206 if requested else 200)
                self.send_header("Content-Type","video/mp4");self.send_header("Accept-Ranges","bytes")
                if requested:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length",str(end-start+1));self.end_headers()
                with file.open("rb") as stream:
                    stream.seek(start)
                    try:self.wfile.write(stream.read(end-start+1))
                    except (BrokenPipeError,ConnectionResetError):pass
                return
            mime={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",
                  ".css":"text/css; charset=utf-8",".pdf":"application/pdf"}[Path(name).suffix]
            body=(REPLAY/name).read_bytes()
            if name=="index.html":
                body=body.replace(b"</body>",b'<script src="take.js"></script></body>')
            return self.reply(200,body,mime)
        if path in ("/api/state","/api/p2-window"):
            with lab.lock:
                payload=lab.state() if path=="/api/state" else lab.p2_window()
            return self.reply(200,payload)
        if path=="/api/identity":
            return self.reply(200,{"app":"imu-p2-capture","v":1,"project":str(BASE.parent.resolve()),"data":str(lab.data.resolve())})
        if path=="/api/stage-digit":return self.reply(200,{"available":(BASE/"数字空写"/"个人参照"/"个人C及十类参照.npz").is_file()})
        if path=="/api/summary.csv":
            with lab.lock:reports=list(lab.available.values())
            buf=io.StringIO(newline="")
            wr=csv.writer(buf)
            wr.writerow(["试次","保存时间","实验类型","操作者","数字真值","备注","质量","样本数","时长_s","缺号","近满量程组数","估计发布率_组每秒","轻抖原始RMS_度每秒","轻抖低通RMS_度每秒","未满足项目"])
            def safe(value):
                return "'"+value if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")) else value
            for r in sorted(reports,key=lambda a:a["id"]):
                t=r["trial"]; m=r["rms"] or {}
                wr.writerow(map(safe,[r["id"],r["saved"],r["task_name"],t["subject"],t["digit"],t["note"],r["grade"],r["n"],r["seconds"],r["gaps"],r["near"],r["observed_hz"],m.get("raw"),m.get("filtered"),"、".join(c["label"] for c in r["checks"] if not c["ok"])]))
            return self.reply(200,buf.getvalue().encode("utf-8-sig"),"text/csv; charset=utf-8","P2-trials.csv")
        match=re.fullmatch(r"/api/trial/([0-9_]+[a-z]+)/?(csv|svg|json)?",path)
        if match:
            with lab.lock:report=lab.available.get(match[1])
            if report is not None:
                folder=lab.data/match[1]; kind=match[2]
                if not kind:return self.reply(200,dict(report=report,points=trace(read_rows(folder/"六轴.csv"),800)))
                fname,mime=OUTPUTS[kind]
                return self.reply(200,(folder/fname).read_bytes(),mime,match[1]+"."+kind)
        self.reply(404,{"error":"未找到记录"})

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin")!="http://"+self.server.authority or self.headers.get_content_type()!="application/json":
            return self.reply(403,{})
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=8192: raise ValueError("请求长度有误")
            data=json.loads(self.rfile.read(length))
            if not isinstance(data,dict):raise ValueError("请求无效")
            lab=self.server.lab
            status=200; response=None
            with lab.lock:
                if self.path=="/api/connect": lab.connect(str(data.get("password","")))
                elif self.path=="/api/disconnect": lab.disconnect()
                elif self.path=="/api/p2": lab.board_start(str(data.get("password","")))
                elif self.path=="/api/start": lab.begin(data)
                elif self.path=="/api/stop": lab.stop()
                elif self.path=="/api/mark": lab.mark()
                elif self.path=="/api/stage-digit":
                    if lab.phase!="idle" or not lab.fresh():
                        raise ValueError("需要空闲且正在连续出数的 P2 实板")
                    if data.get("mode","c-free")!="c-free":
                        raise ValueError("请选择操作者 C 的自由识别")
                    tool=BASE/"数字空写"/"个人参照"/"识别窗口.py"
                    command=[sys.executable,"-B",str(tool),"--port",str(self.server.server_port)]
                    process_key="digit_window"
                    process=getattr(self.server,process_key,None)
                    if process is None or process.poll() is not None:
                        child=subprocess.Popen(command,cwd=str(BASE.parent),creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                        setattr(self.server,process_key,child)
                    response={"opened":True}
                elif self.path=="/api/folder":
                    key=data.get("id","")
                    if key and key not in lab.available:raise ValueError("记录不存在")
                    os.startfile(lab.data/key)
                else:status=404;response={}
                if response is None:response=lab.state()
            return self.reply(status,response)
        except (OSError,ValueError,KeyError) as exc:
            return self.reply(400,{"error":str(exc)[:220]})


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address=False

    def server_bind(self):
        if os.name=="nt":
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--port",type=int,default=8768)
    ap.add_argument("--data",type=Path,default=DEFAULT_DATA)
    ap.add_argument("--no-browser",action="store_true")
    args=ap.parse_args()
    authority=f"127.0.0.1:{args.port}"
    url="http://"+authority
    try: server=LocalServer(("127.0.0.1",args.port),Handler)
    except OSError:
        local=build_opener(ProxyHandler({}))
        with local.open(url+"/api/identity",timeout=2) as f:
            other=json.load(f)
        if other.get("app")!="imu-p2-capture":raise
        if (os.path.normcase(other.get("project",""))!=os.path.normcase(str(BASE.parent.resolve()))
                or os.path.normcase(other.get("data",""))!=os.path.normcase(str(args.data.resolve()))):
            raise SystemExit("端口已被旧版或另一目录的采集台占用。请先保存其当前录制，关闭原服务命令窗口，再从本项目启动。")
        if not args.no_browser:webbrowser.open(url)
        return
    server.authority=authority
    server.lab=Lab(args.data)
    def monitor():
        while True:
            time.sleep(.4); server.lab.tick()
    threading.Thread(target=monitor,daemon=True).start()
    print("P2 采集台  "+url+"   关闭这个窗口会结束本机服务。",flush=True)
    if not args.no_browser:webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        with server.lab.lock: server.lab.disconnect()
        server.server_close()


if __name__=="__main__":
    main()
