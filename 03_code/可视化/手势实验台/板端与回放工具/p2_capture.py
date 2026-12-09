"""Identify a GY-521 at the Qimingxing P2 camera connector and save raw IMU samples."""
import argparse
import csv
import struct
import time
from pathlib import Path

from cffi import FFI


class MPU6050:
    def __init__(self, bus):
        self.bus = bus
        self.ffi = FFI()
        self.address = self.identify()

    def read_at(self, address, register, count=1):
        command = self.ffi.new("unsigned char[]", [register])
        reply = self.ffi.new("unsigned char[]", count)
        if self.bus.send(address, command, 1, self.bus.REPEAT_START) != 1:
            raise OSError("Incomplete I2C register pointer")
        if self.bus.receive(address, reply, count) != count:
            raise OSError("Incomplete I2C register read")
        return bytes(self.ffi.buffer(reply, count))

    def write(self, register, value):
        data = self.ffi.new("unsigned char[]", [register, value])
        if self.bus.send(self.address, data, 2) != 2:
            raise OSError("Incomplete I2C register write")
        self.bus.wait()

    def read(self, reg, count=1):
        return self.read_at(self.address, reg, count)

    def identify(self):
        for address in (0x68, 0x69):
            try:
                first = self.read_at(address, 0x75)[0]
                second = self.read_at(address, 0x75)[0]
            except (OSError, RuntimeError) as err:
                print("address=0x%02x no valid reply (%s)" % (address, err), flush=True)
                continue
            print("address=0x%02x WHO_AM_I=0x%02x repeat=0x%02x" %
                  (address, first, second), flush=True)
            if first == second == 0x68:
                return address
        raise RuntimeError("MPU-6050 identification failed on P2")


def capture(bus, args):
    sensor = MPU6050(bus)
    if args.output is None:
        return

    # DLPF 3, 100 Hz output, +/-2 g and +/-250 deg/s. Restore the prior settings.
    settings = [(0x6B, 1), (0x6C, 0), (0x1A, 3), (0x19, 9), (0x1B, 0), (0x1C, 0)]
    original = {reg: sensor.read(reg)[0] for reg, _ in settings}
    with args.output.open("x", encoding="ascii", newline="") as out:
        table = csv.writer(out)
        table.writerow(["read_us", "ax_raw", "ay_raw", "az_raw", "gx_raw", "gy_raw", "gz_raw"])
        try:
            for reg, val in settings:
                sensor.write(reg, val)
                if reg == 0x6B:
                    time.sleep(0.12)
                if sensor.read(reg)[0] != val:
                    raise RuntimeError("Register 0x%02x configuration mismatch" % reg)
            time.sleep(0.1)
            start = time.monotonic()
            deadline = start + args.seconds
            rows = 0
            while time.monotonic() < deadline:
                if not sensor.read(0x3A)[0] & 1:
                    time.sleep(0.001)
                    continue
                data = struct.unpack(">7h", sensor.read(0x3B, 14))
                elapsed = round((time.monotonic() - start) * 1000000)
                axes = data[:3] + data[4:]
                table.writerow((elapsed,) + axes)
                if not rows:
                    print("first accel[g]=%.3f,%.3f,%.3f gyro[deg/s]=%.2f,%.2f,%.2f" %
                          tuple([x / 16384 for x in axes[:3]] + [x / 131 for x in axes[3:]]), flush=True)
                rows += 1
            if not rows:
                raise RuntimeError("No data-ready samples")
            print("rows=%d seconds=%.3f output=%s" % (rows, time.monotonic()-start, args.output), flush=True)
        finally:
            for reg, _ in reversed(settings):
                sensor.write(reg, original[reg])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New CSV file. Omit for identification only.")
    parser.add_argument("--seconds", type=float, default=3)
    parser.add_argument("--overlay", default="ov5640_lcd_7020.bit", help="Overlay exposing cam_iic on P2")
    args = parser.parse_args()
    if not 0 < args.seconds <= 120:
        parser.error("Duration must be between 0 and 120 seconds")
    if args.output is not None and args.output.exists():
        parser.error("Choose a new CSV path")
    from pynq import Overlay
    from pynq.lib.iic import AxiIIC
    overlay = Overlay(args.overlay, download=False)
    if not overlay.ip_dict.get("cam_iic", {}).get("type", "").startswith("xilinx.com:ip:axi_iic:"):
        parser.error("Overlay lacks the P2 AXI IIC controller")
    overlay.download()
    bus = overlay.cam_iic
    if not isinstance(bus, AxiIIC):
        raise RuntimeError("P2 AXI IIC driver not bound")
    capture(bus, args)
