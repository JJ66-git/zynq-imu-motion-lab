"""启明星实时接口。采集进程只投递本机小报文；推理和网页发送各自运行。"""
import argparse
import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import struct
import time
import uuid

import numpy as np
import tornado.web
import tornado.websocket
from tornado.ioloop import PeriodicCallback
from edge_model import load, rest
from grip import Grip
from pose import Pose

HERE = Path(__file__).resolve().parent
PACKET = struct.Struct("!QId6hf")

def now_ms():
    return time.monotonic_ns()/1e6

class Station(asyncio.DatagramProtocol):
    def __init__(self, model):
        self.data = Path.home()/"imu-edge-data"
        self.trials = self.data/"trials"
        self.trials.mkdir(parents=True,exist_ok=True)
        self.model = model
        selected=self.data/"current-grip.txt"
        profile=selected.read_text().strip() if selected.is_file() else "default"
        self.grip=Grip(model,self.data/"profiles"/profile)
        self.use_grip=False
        self.last_trial=None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.clients = set()
        self.history = deque(maxlen=100)
        self.batch = deque(maxlen=100)
        self.phase = "idle"
        self.owner = self.result = self.camera = self.epoch = None
        self.pose = Pose()
        self.cutoff = 1.5
        self.last_read = 0.
        self.gaps = 0
        self.active = []

    def state(self):
        return dict(type="state",phase=self.phase,result=self.result,cutoff=self.cutoff,
                    live=now_ms()-self.last_read<500 and bool(self.history),gaps=self.gaps,
                    refs=self.grip.counts(),use_grip=self.use_grip)

    def notify(self):
        for c in list(self.clients):
            c.send(self.state())

    def connection_made(self, transport):
        self.transport = transport
        self.producer = None

    def stop_trial(self,source="button"):
        self.up=self.history[-1][0]+1
        self.phase="tail"
        self.stop_time=now_ms()
        self.stop_source=source
        self.notify()

    def command(self, client, action, value):
        if action=="display" and isinstance(value,dict):
            entry=self.last_trial
            if entry and value.get("trial")==entry["trial"] and "pc_display" not in entry:
                ms=value.get("ms")
                if type(ms) in (float,int) and math.isfinite(ms) and 0<=ms<=60000 and value.get("method") in ("click","clock"):
                    entry["pc_display"]=dict(ms=ms,method=value["method"])
                    self.save(entry)
            return
        if action=="start" and self.phase=="idle" and self.state()["live"]:
            self.owner=client
            self.result=None
            self.phase="waiting"
        elif action=="stop" and self.phase=="writing" and self.owner is client and self.history[-1][0]-self.down>=44:
            self.stop_trial()
            return
        elif action=="cancel" and self.owner is client and self.phase in ("writing","waiting","tail"):
            self.abort("已取消")
            return
        elif action=="zero" and self.phase=="idle" and self.state()["live"] and rest(list(self.history)):
            self.pose.zero(list(self.history)[-70:])
        elif action=="cutoff" and value in (0,.65,1.5) and self.phase=="idle":
            self.cutoff=float(value)
            self.send_cutoff()
        elif action=="label" and self.phase=="idle" and isinstance(value,dict):
            self.label(value)
        elif action=="toggle_grip" and self.phase=="idle" and min(self.grip.counts().values())>=2:
            self.use_grip=not self.use_grip
        elif action=="new_grip" and self.phase=="idle":
            profile=uuid.uuid4().hex
            self.grip=Grip(self.model,self.data/"profiles"/profile)
            self.use_grip=False
            selected=self.data/"current-grip.txt"
            temp=selected.with_suffix(".tmp")
            temp.write_text(profile)
            temp.replace(selected)
        else:
            client.send(dict(type="error",message="当前状态不能执行该操作，请检查连接、握稳小板或等待当前试次。"))
            return
        self.notify()

    def save(self,entry):
        path=self.trials/(entry["trial"]+".json")
        temp=path.with_suffix(".tmp")
        temp.write_text(json.dumps(entry,ensure_ascii=False),encoding="utf-8")
        temp.replace(path)

    def label(self,value):
        entry=self.last_trial
        if entry is None or value.get("trial")!=entry["trial"] or not self.result or self.result.get("trial")!=entry["trial"]:
            raise ValueError("请选择刚刚完成的那一笔")
        truth=value.get("truth")
        if type(truth) is not int or not 0<=truth<=9 or "truth" in entry:
            raise ValueError("该笔已标注，或标签无效")
        if value.get("train") is True:
            self.grip.add(truth,entry["trial"],np.asarray(entry["rows"]),entry["down"],entry["up"])
        entry.update(truth=truth,usage="校准" if value.get("train") is True else "复测")
        self.save(entry)
        self.result.update(truth=truth,usage=entry["usage"])

    def send_cutoff(self):
        if self.producer:
            self.transport.sendto(("%g"%self.cutoff).encode("ascii"),self.producer)

    def abort(self, reason):
        self.active=[]
        self.owner=None
        self.phase="idle"
        self.result=dict(status=reason,candidate=None)
        self.notify()

    def datagram_received(self, data, addr):
        if len(data)!=PACKET.size:return
        epoch,seq,read_ms,*values=PACKET.unpack(data)
        if self.epoch!=epoch or (self.history and seq!=self.history[-1][0]+1):
            if self.epoch is not None:self.gaps+=1
            self.history.clear()
            self.batch.clear()
            self.pose=Pose()
            if self.phase in ("waiting","writing","tail"):self.abort("采集异常：序号中断")
            self.epoch=epoch
        row=[seq,seq*10]+values[:6]
        self.history.append(row)
        self.batch.append([seq,read_ms,row[7],values[6]])
        self.last_read=read_ms
        if addr!=self.producer or seq%100==0:
            self.producer=addr
            self.send_cutoff()
        if self.pose.up is None and seq%10==0 and len(self.history)==100 and rest(list(self.history)):
            self.pose.zero(list(self.history)[-70:])
        self.camera=self.pose.step(row,self.cutoff)
        if self.phase=="waiting" and seq%5==0 and len(self.history)==100 and rest(list(self.history)):
            self.down=seq+1
            self.active=list(self.history)
            self.phase="writing"
            self.notify()
        elif self.phase in ("writing","tail"):
            self.active.append(row)
            if self.phase=="writing" and seq-self.down>=499:self.stop_trial("auto")
            if self.phase=="tail" and seq>=self.up+85 and (seq>=self.up+285 or rest(list(self.history))):
                self.phase="processing"
                rows,self.active=self.active,[]
                self.notify()
                asyncio.ensure_future(self.finish(rows,self.down,self.up,self.stop_time))

    async def finish(self,rows,down,up,stop_time):
        start=now_ms()
        trial=uuid.uuid4().hex
        result={}
        try:
            reader=self.grip if self.use_grip else self.model
            result=await asyncio.get_running_loop().run_in_executor(self.worker,reader.classify,np.asarray(rows),down,up)
            self.result={key:result.get(key) for key in ("status","candidate","reason")}
        except Exception as error:
            self.result=dict(status="判读异常",candidate=None,reason=str(error))
        self.result.update(compute_ms=round(now_ms()-start,2),up=up,trial=trial,stop_source=self.stop_source)
        self.last_trial=dict(trial=trial,rows=rows,down=down,up=up,result=self.result,
                             epoch=self.epoch,use_grip=self.use_grip,
                             diagnostics={k:result[k] for k in ("个人参照","十类双判","grip_distances","before_grip","v4首判") if k in result})
        try:self.save(self.last_trial)
        except OSError as error:self.result["save_error"]=str(error)
        self.result.update(stop_to_result_ms=round(now_ms()-stop_time,2),board_stop_ms=stop_time)
        self.phase="idle"
        self.owner=None
        self.notify()

    def flush(self):
        if self.phase in ("waiting","writing","tail") and not self.state()["live"] and now_ms()-self.last_read>1500:
            self.abort("采集异常：停更")
        if not self.batch:return
        msg=dict(type="wave",epoch=str(self.epoch),points=list(self.batch),angles=self.camera)
        self.batch.clear()
        if not self.clients:return
        data=json.dumps(msg,separators=(",",":"),allow_nan=False)
        for c in list(self.clients):
            if c.pending is None or c.pending.done():
                c.pending=c.send(data)

class WS(tornado.websocket.WebSocketHandler):
    def initialize(self, station):self.station=station
    def open(self):
        self.set_nodelay(True)
        self.pending=None
        self.station.clients.add(self)
        self.send(self.station.state())
    def send(self,data):
        if self.ws_connection is None:return None
        try:return self.write_message(data)
        except tornado.websocket.WebSocketClosedError:return None
    def on_message(self,text):
        try:
            msg=json.loads(text)
            if not isinstance(msg,dict):raise ValueError()
            if msg.get("action")=="ping":
                self.send(dict(type="pong",id=msg.get("id"),board_ms=now_ms()))
            else:self.station.command(self,msg.get("action"),msg.get("value"))
        except (ValueError,TypeError,OSError) as error:
            self.send(dict(type="error",message=str(error) or "命令格式错误"))
    def on_close(self):
        s=self.station
        s.clients.discard(self)
        if s.owner is self and s.phase in ("waiting","writing","tail"):s.abort("操控端断开")

class Asset(tornado.web.RequestHandler):
    def get(self, name="live.html"):
        if name=="camera-lab.js":
            self.set_header("Content-Type","application/javascript; charset=utf-8")
        else:self.set_header("Content-Type","text/html; charset=utf-8")
        self.set_header("Cache-Control","no-store")
        self.finish((HERE/name).read_bytes())

class Status(tornado.web.RequestHandler):
    def initialize(self,station):self.station=station
    def get(self):self.write(self.station.state())

async def serve(host,port):
    station=Station(load())
    loop=asyncio.get_running_loop()
    transport,_=await loop.create_datagram_endpoint(lambda:station,local_addr=("127.0.0.1",8773))
    app=tornado.web.Application([(r"/",Asset),(r"/(camera-lab\.js)",Asset),(r"/status",Status,dict(station=station)),(r"/stream",WS,dict(station=station))],
                               websocket_max_message_size=2048,websocket_ping_interval=15)
    app.listen(port,address=host)
    timer=PeriodicCallback(station.flush,20)
    timer.start()
    try:await asyncio.Event().wait()
    finally:
        transport.close()
        timer.stop()
        station.worker.shutdown()

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--host",default="192.168.2.99")
    ap.add_argument("--port",default=8772,type=int)
    args=ap.parse_args()
    asyncio.run(serve(args.host,args.port))
