"""Run the IMU monitor on the Qimingxing PYNQ image with its LCD1 overlay."""
import argparse
from collections import deque
from contextlib import contextmanager
from pathlib import Path
import sys
import time

from zynq_lcd import camera_signal, draw_screen, font, records


LCD_PACKAGE = Path("/home/xilinx/jupyter_notebooks/lcd1_validation_20261101")


@contextmanager
def open_uart(path):
    import termios
    import tty

    with path.open("r", encoding="utf-8", newline="") as stream:
        fd = stream.fileno()
        previous = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            settings = termios.tcgetattr(fd)
            settings[2] &= ~(termios.CRTSCTS | termios.CSTOPB | termios.PARENB | termios.CSIZE)
            settings[2] |= termios.CS8 | termios.CLOCAL | termios.CREAD
            settings[4] = settings[5] = termios.B230400
            termios.tcsetattr(fd, termios.TCSANOW, settings)
            yield stream
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, previous)


def render_stream(stream, live, lcd, fonts, args):
    history = deque(maxlen=500)
    event = None
    gaps = 0
    next_draw = 0
    next_report = 0
    start = time.monotonic()
    for row in records(stream, live=live):
        if history:
            gaps += row["seq"] - history[-1]["seq"] - 1
        else:
            first_ms = row["ms"]
        if args.signal == "camera":
            camera_signal(row, history[-1] if history else None, args.cutoff)
        history.append(row)
        if row["state"] == 2:
            event = row
        if not live:
            wait = start + (row["ms"] - first_ms) / 1000 - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        if time.monotonic() < next_draw and row["state"] != 2:
            continue
        frame = draw_screen(history, event, fonts, gaps, "portrait", args.signal,
                            args.cutoff, lcd16=True)
        if args.mount == "ccw":
            frame = frame.rotate(180)
        ack = lcd.present(frame)
        now = time.monotonic()
        if now >= next_report:
            print("panel=0x%04x generation=%d scan=%d source=%s seq=%d" %
                  (ack["panel_id"], ack["generation"], ack["scan_frames"],
                   row["origin"], row["seq"]), flush=True)
            next_report = now + 2
        next_draw = now + 0.075
    if not history:
        raise ValueError("Empty IMU recording")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Replay a diagnostic CSV")
    source.add_argument("--uart", type=Path, help="Receive 230400 baud 8N1 diagnostic frames")
    parser.add_argument("--repeat", action="store_true", help="Loop the input CSV")
    parser.add_argument("--signal", choices=("camera", "writing"), default="camera")
    parser.add_argument("--cutoff", type=float, choices=(0, 0.65, 1.5), default=1.5)
    parser.add_argument("--mount", choices=("cw", "ccw"), default="cw")
    args = parser.parse_args()
    if args.repeat and not args.input:
        parser.error("--repeat requires --input")
    if args.input and not args.input.is_file():
        parser.error("Input CSV not found")
    if args.uart and not args.uart.is_char_device():
        parser.error("UART device not found")
    bit = LCD_PACKAGE / "overlay/lcd_framebuffer_20261101/lcd1_guard.bit"
    if not all(path.is_file() for path in (bit, bit.with_suffix(".hwh"), LCD_PACKAGE / "screen/lcd.py")):
        parser.error("The installed LCD1 overlay and driver are required")
    sys.path.insert(0, str(LCD_PACKAGE))
    from screen.lcd import Framebuffer
    from pynq import Overlay

    fonts = [font(size) for size in (15, 19, 27)]
    overlay = Overlay(str(bit))
    lcd = Framebuffer(overlay.lcd)
    if args.uart:
        with open_uart(args.uart) as stream:
            render_stream(stream, True, lcd, fonts, args)
        return
    while True:
        with args.input.open(encoding="utf-8-sig", newline="") as stream:
            render_stream(stream, False, lcd, fonts, args)
        if not args.repeat:
            return


if __name__ == "__main__":
    main()
