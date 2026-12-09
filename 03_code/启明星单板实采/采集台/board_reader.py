"""Read the published P2 window as the ordinary xilinx user. Runs over SSH stdout."""
import json
import os
from pathlib import Path
import re
import subprocess
import time

HEADER = "origin,seq,ms,ax_mg,ay_mg,az_mg,gx_dps,gy_dps,gz_dps,fx_mg,fy_mg,state,candidate,command,page,detail"
SOURCE = Path("/run/imu-p2/recent.csv")


def emit(kind, **data):
    print(json.dumps(dict(kind=kind, **data), separators=(",", ":")), flush=True)


def process_info():
    output = subprocess.run(["systemctl", "show", "imu-lab-display.service", "-p", "MainPID", "--value"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=3)
    if output.returncode and not output.stdout.strip():
        # A collected transient unit is normal when P2 is off. Other systemd errors are retryable.
        if output.returncode!=4:
            raise OSError("systemctl status %d" % output.returncode)
    pid = int(output.stdout.strip() or 0)
    if not pid:
        return 0, "off", None
    cmd = Path("/proc/%s/cmdline" % pid).read_bytes().split(b"\0")
    if b"/home/xilinx/imu-lab/p2_live.py" not in cmd:
        return pid, "replay", None
    # The journal supplies a supplementary reset counter. An unprivileged or busy
    # journal must not suppress the CSV from the already identified P2 process.
    try:
        log = subprocess.run(["journalctl", "-b", "_PID=%d" % pid, "-n", "5", "-o", "cat", "--no-pager"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=1)
    except (OSError,subprocess.TimeoutExpired):
        return pid,"p2",None
    if log.returncode:return pid,"p2",None
    counts = re.findall(r"fifo_resets=(\d+)", log.stdout)
    return pid, "p2", int(counts[-1]) if counts else None


def main():
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    emit("hello", node=os.uname().nodename)
    next_check = 0
    seen = None
    actor = None
    last_notice = 0
    while True:
        now = time.monotonic()
        if now >= next_check:
            try:
                pid, mode, resets = process_info()
            except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
                message = "板端状态查询暂缓：" + type(exc).__name__
                if not last_notice or time.monotonic()-last_notice >= 3:
                    emit("probe_error", message=message)
                    last_notice=time.monotonic()
                # Retry the identity check before forwarding samples from a possibly restarted service.
                time.sleep(.4)
                continue
            last_notice=0
            if actor != (pid, mode):
                seen = None
            actor = (pid, mode)
            emit("service", mode=mode, epoch=boot + "/" + str(pid), resets=resets)
            next_check = time.monotonic() + 2.5
        if mode == "p2":
            try:
                with SOURCE.open(encoding="ascii", newline="") as stream:
                    stamp = os.fstat(stream.fileno()).st_mtime_ns
                    if stamp != seen and time.time() - stamp / 1e9 < 4:
                        if stream.readline().rstrip("\r\n") == HEADER:
                            payload=stream.read()
                            if payload:
                                emit("window", epoch=boot + "/" + str(pid), resets=resets, tick=stamp / 1e9, csv=payload)
                        else:
                            emit("probe_error", message="板端数据文件表头异常，等下一批")
                        seen = stamp
            except FileNotFoundError:
                pass
        time.sleep(0.12)


if __name__ == "__main__":
    main()
