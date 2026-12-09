"""Display and export the latest ten seconds from the Qimingxing P2 MPU-6050 FIFO."""
import argparse
import csv
from collections import deque
from contextlib import contextmanager
from pathlib import Path
import signal
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from p2_capture import MPU6050
from zynq_lcd import FIELDS, camera_signal, draw_screen, font

PERIOD_MS = 10
SAMPLE = struct.Struct(">6h")


def reset_fifo(sensor):
    sensor.write(0x23, 0)
    sensor.write(0x6A, 0)
    sensor.write(0x6A, 0x04)
    time.sleep(0.002)
    sensor.write(0x6A, 0x40)
    sensor.write(0x23, 0x78)  # Accelerometer + three gyro axes, 12 bytes per sample.


@contextmanager
def configured(sensor):
    cfg = [(0x6B, 1), (0x6C, 0), (0x1A, 3), (0x19, 9), (0x1B, 0), (0x1C, 0)]
    previous = {r: sensor.read(r)[0] for r, _ in cfg}
    previous_fifo = sensor.read(0x23)[0]
    previous_control = sensor.read(0x6A)[0]
    try:
        for reg, value in cfg:
            sensor.write(reg, value)
            if reg == 0x6B:
                time.sleep(0.12)
            if sensor.read(reg)[0] != value:
                raise OSError("IMU register configuration mismatch at %#x" % reg)
        reset_fifo(sensor)
        yield
    finally:
        sensor.write(0x23, 0)
        sensor.write(0x6A, previous_control)
        sensor.write(0x23, previous_fifo)
        for r, _ in reversed(cfg):
            sensor.write(r, previous[r])


def convert(axes, seq, prior):
    ax, ay, az = (round(val * 1000 / 16384) for val in axes[:3])
    gx, gy, gz = (round(val / 131) for val in axes[3:])
    fx, fy = (ax, ay) if prior is None else (round((ax + prior["fx_mg"]) / 2), round((ay + prior["fy_mg"]) / 2))
    # The sample row stays independent of the recognizer's per-stroke result.
    return dict(zip(FIELDS, ("board", seq, seq * PERIOD_MS, ax, ay, az, gx, gy, gz,
                             fx, fy, 0, -1, -1, 1, 0)))


def publish(directory, samples):
    pending = directory / "recent.tmp"
    with pending.open("w", newline="", encoding="ascii") as out:
        table = csv.DictWriter(out, FIELDS, extrasaction="ignore")
        table.writeheader()
        table.writerows(samples)
    pending.replace(directory / "recent.csv")


def run(sensor, lcd, args):
    fonts = [font(size) for size in (15, 19, 27)]
    recent = deque(maxlen=10000 // PERIOD_MS)
    history = deque(maxlen=500)
    next_draw = next_write = next_report = time.monotonic()
    resets = seq = 0
    stream = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if args.stream else None
    if stream:
        stream.connect(("127.0.0.1", args.stream))
        stream.setblocking(False)
    epoch = time.monotonic_ns()
    packet = struct.Struct("!QId6hf")
    ack = {"panel_id": 0, "generation": 0}
    drawing = None
    def paint(snapshot, drops, cutoff):
        img = draw_screen(snapshot, None, fonts, drops, "portrait", "camera",
                          cutoff, lcd16=True, p2_fifo=True)
        return lcd.present(img.rotate(180) if args.mount == "ccw" else img)
    with configured(sensor), ThreadPoolExecutor(max_workers=1) as display:
        while True:
            status = sensor.read(0x3A)[0]
            count = int.from_bytes(sensor.read(0x72, 2), "big")
            if status & 0x10 or count >= 1024:
                reset_fifo(sensor)
                resets += 1
                recent.clear()
                history.clear()
                seq = 0
                epoch = time.monotonic_ns()
                print("FIFO overflow: new observation window", flush=True)
                continue
            packets = count // SAMPLE.size
            if not packets:
                time.sleep(0.003)
                continue
            while packets:
                batch = 1  # One 12-byte frame fits the 16-byte AXI IIC receive FIFO.
                raw = sensor.read(0x74, batch * SAMPLE.size)
                read_ms = time.monotonic_ns() / 1e6
                for axes in SAMPLE.iter_unpack(raw):
                    prior = history[-1] if history else None
                    row = convert(axes, seq, prior)
                    camera_signal(row, prior, args.cutoff)
                    if stream:
                        try:
                            stream.send(packet.pack(epoch, seq, read_ms, *(row[k] for k in FIELDS[3:9]), row["gz_lp"]))
                            setting = stream.recv(8)
                            if setting in (b"0", b"0.65", b"1.5"):
                                args.cutoff = float(setting)
                        except (BlockingIOError, ConnectionRefusedError):
                            pass
                    recent.append(row)
                    history.append(row)
                    seq += 1
                packets -= batch
            now = time.monotonic()
            if now >= next_draw:
                if not stream:
                    ack = paint(history, resets, args.cutoff)
                elif drawing is None or drawing.done():
                    if drawing is not None:
                        ack = drawing.result()
                    drawing = display.submit(paint, list(history), resets, args.cutoff)
                next_draw = time.monotonic() + 0.07
            if now >= next_write:
                publish(args.export_dir, recent)
                signal.alarm(6)
                next_write = now + 1
            if now >= next_report:
                accel = tuple(row[k] for k in ("ax_mg", "ay_mg", "az_mg"))
                gyro = tuple(row[k] for k in ("gx_dps", "gy_dps", "gz_dps"))
                print("from=P2 panel=0x%04x frame=%d seq=%d fifo_resets=%d accel_mg=%s gyro_dps=%s" %
                      (ack["panel_id"], ack["generation"], seq, resets, accel, gyro), flush=True)
                next_report = now + 4


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mount", choices=("cw", "ccw"), default="cw")
    ap.add_argument("--cutoff", choices=(0, 0.65, 1.5), type=float, default=1.5)
    ap.add_argument("--export-dir", type=Path, default=Path("/run/imu-p2"))
    ap.add_argument("--stream", type=int, help="本机板端识别服务的 UDP 输入端口")
    args = ap.parse_args()
    if not args.export_dir.is_dir():
        ap.error("Missing runtime output directory")
    from lcd import Framebuffer
    from pynq import Overlay
    from pynq.lib.iic import AxiIIC
    overlay = Overlay(str(Path(__file__).resolve().with_name("imu_p2.bit")))
    bus = overlay.cam_iic
    if not isinstance(bus, AxiIIC):
        raise RuntimeError("P2 AXI IIC driver not bound")
    # The vendor driver can block inside native code when the bus stops answering.
    # Use the OS default signal so timeout also takes effect during that native call.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(8)
    lcd = Framebuffer(overlay.lcd)
    def stop(signum, stack):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            signal.alarm(8)
            try:
                sensor = MPU6050(bus)
            except (RuntimeError, OSError) as error:
                if not args.stream:raise
                signal.alarm(0)
                from PIL import Image, ImageDraw
                display = Image.new("RGB", (480,800), "#102830")
                ink = ImageDraw.Draw(display)
                ink.text((26,310),"P2 / WAITING FOR IMU",font=font(27),fill="white")
                ink.text((26,358),"Check VCC, GND, SCL, SDA",font=font(19),fill="#a1d6ca")
                lcd.present(display.rotate(180) if args.mount=="ccw" else display)
                (args.export_dir/"waiting").write_text(str(error),encoding="utf-8")
                print("Waiting for P2 sensor:",error,flush=True)
                time.sleep(2)
                continue
            waiting=args.export_dir/"waiting"
            if waiting.exists():waiting.unlink()
            run(sensor, lcd, args)
            break
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
