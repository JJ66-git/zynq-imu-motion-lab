"""Offline-first entry point for the two course experiments."""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox
import webbrowser
import json
import time
from urllib.parse import quote
from urllib.request import ProxyHandler, build_opener

BASE=Path(__file__).resolve().parent
COURSE=BASE.parent
WEB=COURSE/"可视化"/"手势实验台"

def stage():
    host="http://127.0.0.1:8771"
    opener=build_opener(ProxyHandler({}))
    def station():
        try:
            with opener.open(host+"/api/identity",timeout=1) as f:
                info=json.load(f)
            if info.get("app")=="imu-p2-capture" and info.get("project") and Path(info["project"]).resolve()==COURSE:
                return "here"
            return "other"
        except (OSError,ValueError):
            return "absent"
    status=station()
    if status=="absent":
        subprocess.Popen([sys.executable,"-B",str(BASE/"采集台"/"server.py"),"--no-browser","--port","8771"],
                         cwd=str(COURSE),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        for _ in range(12):
            time.sleep(.2)
            status=station()
            if status!="absent":break
    if status=="here":webbrowser.open(host+"/replay/"+quote("防抖数据对照.html")+"?stage=1")
    else:webbrowser.open((WEB/"五分钟现场投影.html").as_uri())

def main():
    if "--stage" in sys.argv:
        stage()
        return
    root = tk.Tk()
    root.title("六轴实验台")
    tools = [
        ("实板采集", lambda: os.startfile(COURSE / "启动动作采集台.cmd")),
        ("C 的数字识别", lambda: os.startfile(COURSE / "操作者C_数字识别.cmd")),
        ("同帧防抖对照", lambda: webbrowser.open((WEB / "防抖数据对照.html").as_uri())),
        ("三维回放", lambda: webbrowser.open((WEB / "index.html").as_uri())),
        ("五分钟现场投影", stage),
    ]
    for label, action in tools:
        tk.Button(root, text=label, command=action, width=27, pady=7).pack(padx=18, pady=3)
    root.mainloop()


if __name__ == "__main__":
    main()
