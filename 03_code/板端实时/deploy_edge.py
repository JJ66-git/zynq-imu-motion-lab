"""在 Windows 上部署到本组启明星，服务仅在本次开机有效。"""
import argparse
import getpass
import hashlib
import ipaddress
from pathlib import Path
import shlex
import sys
import time

HERE=Path(__file__).resolve().parent
CODE=HERE.parent
CAPTURE=CODE/"启明星单板实采/采集台"
if (CAPTURE/".runtime").is_dir():sys.path.insert(0,str(CAPTURE/".runtime"))
import paramiko

HOST="192.168.2.99"
PYTHON="/usr/local/share/pynq-venv/bin/python3"
UI="imu-edge-ws.service"
P2="imu-edge-p2.service"
ORIGINAL="fpga-lifecycle.service"


def manifest():
    files={n:HERE/n for n in ("edge_model.py","edge_server.py","pose.py","grip.py","live.html","replay_check.py")}
    lab=CODE/"可视化/手势实验台"
    files["camera-lab.js"]=lab/"网页资源/camera-lab.js"
    for n in ("p2_live.py","p2_capture.py","zynq_lcd.py","lcd.py"):
        files[n]=lab/"板端与回放工具"/n
    board=CODE/"启明星单板实采"
    for n in ("imu_p2.bit","imu_p2.hwh"):files[n]=board/"硬件"/n
    digits=board/"数字空写"
    for n in ("模型.py","端点判别.py","最终模型.py","最终零九模型.py","最终跨场模型.py","最终收笔回差.py",
              "最终首尾特征.py","同日零模板.py","谐波识别.py","十类波形.py","整笔十类模型.py",
              "抗扰模型.npz","端点判别参数.json","零九复核参数.npz","跨场复核参数.npz","十类谐波.npz","十类短卷积.npz"):
        files["models/"+n]=digits/"十类双判试用"/n
    for n in ("个人判读.py","个人C及十类参照.npz"):files["models/"+n]=digits/"个人参照"/n
    return files


def run(ssh,args,password=None,check=True):
    if password is not None:args=["sudo","-S","-p","","--"]+args
    stdin,out,err=ssh.exec_command(" ".join(shlex.quote(s) for s in args),timeout=90)
    if password is not None:stdin.write(password+"\n");stdin.flush()
    stdin.channel.shutdown_write()
    text=out.read().decode("utf-8","replace")+err.read().decode("utf-8","replace")
    status=out.channel.recv_exit_status()
    if check and status:raise RuntimeError(text or str(args))
    return status,text.strip()


def deploy(ssh,password):
    files=manifest()
    digest=hashlib.sha256()
    for name,path in sorted(files.items()):
        digest.update(name.encode());digest.update(path.read_bytes())
    folder="/home/xilinx/imu-edge-"+digest.hexdigest()[:12]
    if run(ssh,["systemctl","is-active","imu-lab-display.service"],check=False)[0]==0:
        raise RuntimeError("旧采集服务正在运行，请先结束旧试次并用 imu-screen.sh restore 退出旧采集。")
    run(ssh,["mkdir","-p",folder+"/models"])
    with ssh.open_sftp() as sftp:
        for name,path in files.items():
            dest=folder+"/"+name
            try:
                if sftp.stat(dest).st_size==path.stat().st_size:continue
            except FileNotFoundError:pass
            sftp.put(str(path),dest+".part")
            sftp.posix_rename(dest+".part",dest)
    previous=None
    if run(ssh,["systemctl","is-active",UI],check=False)[0]==0:
        _,previous=run(ssh,["systemctl","show",UI,"-p","WorkingDirectory","--value"])
        check="import asyncio,json;from tornado.websocket import websocket_connect\nasync def phase():\n w=await websocket_connect('ws://"+HOST+":8772/stream');print(json.loads(await w.read_message())['phase']);w.close()\nasyncio.run(phase())"
        if run(ssh,[PYTHON,"-c",check])[1]!="idle":
            raise RuntimeError("正在采集一笔，请完成当前试次后再部署")
    for unit in (P2,UI):run(ssh,["systemctl","stop",unit],password,False)
    try:
        start_release(ssh,password,folder)
    except Exception:
        for unit in (P2,UI):run(ssh,["systemctl","stop",unit],password,False)
        if previous and previous!=folder:start_release(ssh,password,previous)
        else:run(ssh,["systemctl","start",ORIGINAL],password)
        raise
    return folder


def start_release(ssh,password,folder):
    run(ssh,["systemd-run","--unit="+UI,"--collect","-p","User=xilinx","-p","Environment=OPENBLAS_NUM_THREADS=1",
             "-p","WorkingDirectory="+folder,PYTHON,"-Bu",folder+"/edge_server.py","--host",HOST],password)
    # Model and UI must be ready before taking the LCD away from the prior service.
    for _ in range(25):
        if run(ssh,["curl","--noproxy","*","-fsS","-o","/dev/null","http://"+HOST+":8772/"],check=False)[0]==0:break
        time.sleep(.5)
    else:raise RuntimeError("板端服务未就绪。"+run(ssh,["journalctl","-u",UI,"-n","8","--no-pager"],check=False)[1])
    run(ssh,["systemd-run","--unit="+P2,"--collect","-p","Conflicts="+ORIGINAL,"-p","After="+ORIGINAL,
             "-p","Restart=on-failure","-p","RestartSec=4",
             "-p","WorkingDirectory="+folder,"-p","RuntimeDirectory=imu-p2","-p","Environment=XILINX_XRT=/usr",
             "-p","Environment=BOARD=None","-p","Environment=PYNQ_JUPYTER_NOTEBOOKS=/home/xilinx/jupyter_notebooks",
             PYTHON,"-Bu",folder+"/p2_live.py","--stream","8773"],password)
    for _ in range(30):
        if run(ssh,["test","-s","/run/imu-p2/recent.csv"],check=False)[0]==0:break
        time.sleep(.5)
    else:
        if run(ssh,["test","-s","/run/imu-p2/waiting"],check=False)[0]==0:
            print("WebSocket 已就绪。板端暂未读到 GY-521，正在重试 P2。",flush=True)
        else:raise RuntimeError("未收到 P2 实采。"+run(ssh,["journalctl","-u",P2,"-n","12","--no-pager"],check=False)[1])


def main():
    global HOST
    ap=argparse.ArgumentParser()
    ap.add_argument("--restore",action="store_true")
    ap.add_argument("--host",type=ipaddress.IPv4Address,default=HOST,help="启明星的有线 IPv4 地址")
    args=ap.parse_args()
    HOST=str(args.host)
    password=getpass.getpass("启明星 xilinx 密码：")
    with paramiko.SSHClient() as ssh:
        ssh.load_system_host_keys()
        ssh.connect(HOST,username="xilinx",password=password,allow_agent=False,look_for_keys=False,timeout=5)
        if args.restore:
            for unit in (P2,UI):run(ssh,["systemctl","stop",unit],password,False)
            run(ssh,["systemctl","start",ORIGINAL],password)
        else:
            print(deploy(ssh,password))
            print("实时控制台 http://"+HOST+":8772/")

if __name__=="__main__":main()
