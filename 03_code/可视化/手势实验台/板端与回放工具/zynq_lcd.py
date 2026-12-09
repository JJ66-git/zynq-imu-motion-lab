"""Portrait signal monitor for a 4.3-inch Zynq LCD. Reads index.html diagnostic frames."""

import argparse
import csv
import ctypes as ct
import mmap
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FIELDS = "origin seq ms ax_mg ay_mg az_mg gx_dps gy_dps gz_dps fx_mg fy_mg state candidate command page detail".split()
LABEL = {-1: "--", 0: "REJECT", 1: "SHAKE", 2: "FLIP", 3: "CCW", 4: "CW", 5: "LEFT", 6: "RIGHT", 7: "TAP"}
PORTRAIT = (480, 800)
LANDSCAPE = (800, 480)
INK = "#153741"
GREEN = "#00765f"
BLUE = "#455d9c"


class Bits(ct.Structure):
    _fields_ = [(k, ct.c_uint32) for k in ("offset", "length", "msb_right")]


class Var(ct.Structure):
    _fields_ = ([(k, ct.c_uint32) for k in
                 "xres yres xres_virtual yres_virtual xoffset yoffset bits_per_pixel grayscale".split()]
                + [(k, Bits) for k in ("red", "green", "blue", "transp")]
                + [(k, ct.c_uint32) for k in
                   "nonstd activate height width accel_flags pixclock left_margin right_margin upper_margin lower_margin hsync_len vsync_len sync vmode rotate colorspace".split()]
                + [("reserved", ct.c_uint32 * 4)])


class Fixed(ct.Structure):
    _fields_ = [("id", ct.c_char * 16), ("smem_start", ct.c_ulong),
                ("smem_len", ct.c_uint32), ("type", ct.c_uint32), ("type_aux", ct.c_uint32),
                ("visual", ct.c_uint32), ("xpanstep", ct.c_uint16), ("ypanstep", ct.c_uint16),
                ("ywrapstep", ct.c_uint16), ("line_length", ct.c_uint32),
                ("mmio_start", ct.c_ulong), ("mmio_len", ct.c_uint32), ("accel", ct.c_uint32),
                ("capabilities", ct.c_uint16), ("reserved", ct.c_uint16 * 2)]


def framebuffer(fd):
    import fcntl

    def info(code, cls):
        buffer = bytearray(ct.sizeof(cls))
        fcntl.ioctl(fd, code, buffer, True)
        return cls.from_buffer_copy(buffer)

    var, fix = info(0x4600, Var), info(0x4602, Fixed)
    if (var.xres, var.yres) not in (PORTRAIT, LANDSCAPE) or fix.type != 0 or fix.visual != 2 or var.nonstd or var.grayscale:
        raise ValueError("Select an active 800x480 or 480x800 packed true-colour RGB LCD framebuffer.")
    if var.bits_per_pixel not in (16, 24, 32):
        raise ValueError("Supported pixel depths: 16, 24, 32.")
    channels = [var.red, var.green, var.blue, var.transp]
    if any(c.msb_right or c.length > 8 or c.length + c.offset > var.bits_per_pixel for c in channels):
        raise ValueError("Unsupported framebuffer bitfields.")
    step = var.bits_per_pixel // 8
    offset = var.yoffset * fix.line_length + var.xoffset * step
    if ((var.xoffset + var.xres) * step > fix.line_length or
            offset + (var.yres-1) * fix.line_length + var.xres * step > fix.smem_len):
        raise ValueError("Invalid framebuffer dimensions or stride.")
    return mmap.mmap(fd, fix.smem_len, access=mmap.ACCESS_WRITE), channels, step, offset, fix.line_length, (var.xres,var.yres)


def paint_fb(screen, img, mount="cw"):
    memory, channels, step, offset, stride, size = screen
    if img.size != size:
        if img.size[::-1] != size: raise ValueError("LCD shape does not match rendered image.")
        # mount names the physical rotation from the driver's natural orientation.
        img = img.transpose(Image.Transpose.ROTATE_90 if mount == "cw" else Image.Transpose.ROTATE_270)
    width, height = size
    rgb = np.asarray(img, dtype=np.uint32)
    pixels = np.full((height, width), ((1 << channels[3].length) - 1) << channels[3].offset, dtype=np.uint32)
    for i, c in enumerate(channels[:3]):
        pixels |= ((rgb[:, :, i] * ((1 << c.length) - 1) + 127) // 255) << c.offset
    packed = pixels.astype("<u4", copy=False).view(np.uint8).reshape(height, width, 4)[:, :, :step].copy()
    for y, row in enumerate(packed):
        start = offset + y * stride
        memory[start:start + width * step] = row.tobytes()


def font(size):
    for path in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    raise ValueError("Install DejaVu Sans TrueType font for the LCD.")


def window_metrics(history, raw_key="ay_mg", filtered_key="fy_mg", peak_gate=10):
    """Summaries from the most recent 256 contiguous samples, using board time."""
    view = list(history)[-256:]
    for i in range(len(view)-1, 0, -1):
        if view[i]["seq"] != view[i-1]["seq"] + 1 or view[i]["ms"] - view[i-1]["ms"] > 20:
            view = view[i:]
            break
    result = dict(n=len(view), fs=None, dt=None, raw_rms=None, filt_rms=None, freq=None, amp=None, amp_out=None, peak=None)
    if len(view) < 2:
        return result
    times = np.asarray([r["ms"] for r in view])
    dt = np.diff(times)
    fs = 1000.0 / dt.mean()
    raw = np.array([r[raw_key] for r in view], dtype=float)
    filt = np.array([r[filtered_key] for r in view], dtype=float)
    result.update(fs=fs, dt=(int(dt.min()), int(dt.max())),
                  raw_rms=float(np.sqrt(np.mean((raw-raw.mean())**2))),
                  filt_rms=float(np.sqrt(np.mean((filt-filt.mean())**2))))
    if len(view) < 256 or np.max(np.abs(dt-dt.mean())) > max(1.5, dt.mean()*.3):
        return result
    win = np.hanning(len(raw))
    def spectrum(signal):
        centred = signal - np.average(signal, weights=win)
        amplitude = 2*np.abs(np.fft.rfft(centred*win))/win.sum()
        amplitude[0] = 0
        amplitude[-1] *= .5
        return amplitude
    amp = spectrum(raw)
    amp_out = spectrum(filt)
    freq = np.fft.rfftfreq(len(raw), 1/fs)
    bins = np.nonzero((freq>0) & (freq<=40))[0]
    if not len(bins):
        return result
    k = bins[int(np.argmax(amp[bins]))]
    result.update(freq=freq[bins], amp=amp[bins], amp_out=amp_out[bins], peak=float(freq[k]) if amp[k]>=peak_gate else None)
    return result


def camera_signal(r, prev, cutoff):
    if (cutoff==0 or prev is None or r["seq"]!=prev["seq"]+1 or r["ms"]-prev["ms"]>20):
        r["gz_lp"]=r["gz_dps"]
        return
    gain=-math.expm1(-2*math.pi*cutoff*(r["ms"]-prev["ms"])/1000)
    r["gz_lp"]=prev["gz_lp"]+gain*(r["gz_dps"]-prev["gz_lp"])


def right_text(draw, xy, text, font, fill):
    # PYNQ 2.7 ships Pillow 7, which accepts text anchors but ignores them.
    width = draw.textlength(text, font=font) if hasattr(draw, "textlength") else draw.textsize(text, font=font)[0]
    draw.text((xy[0] - round(width), xy[1]), text, font=font, fill=fill)


def draw_screen(history, event, fonts, gaps, layout="portrait", signal="writing", cutoff=1.5, lcd16=False, p2_fifo=False):
    small, medium, big = fonts
    portrait = layout == "portrait"
    size = PORTRAIT if portrait else LANDSCAPE
    width, height = size
    img = Image.new("RGB", size, "#0c2027")
    d = ImageDraw.Draw(img)
    cam=signal=="camera"
    raw_key, filtered_key, unit = ("gz_dps","gz_lp","deg/s") if cam else ("ay_mg","fy_mg","mg")
    r, m = history[-1], window_metrics(history,raw_key,filtered_key,1 if cam else 10)
    pale, mute, mint, sand = "#edf4e8", "#afc7bd", "#91e0c4", "#ffd18e"
    if lcd16:
        pale, mute, mint, sand = "#ecf5ff", "#768ea3", "#25e6a7", "#ffb347"
    d.text((16,10), "SIGNAL MONITOR", font=big, fill=pale)
    source = "MPU-6050 / P2" if p2_fifo else ("SYNTHETIC" if r["origin"]=="demo" else "BOARD UART")
    right_text(d, (width-18,17), source, font=medium, fill=sand)
    d.line((16,52,width-16,52),fill="#3a5556")
    vals = [("SENSOR ODR" if p2_fifo else "SAMPLE RATE", "--" if m["fs"] is None else "%.1f Hz" % m["fs"]),
            ("NOMINAL INTERVAL" if p2_fifo else "SAMPLE INTERVAL", "--" if m["dt"] is None else "%d-%d ms" % m["dt"]),
            ("AC RMS / IIR", "--" if m["filt_rms"] is None else "%.1f %s" % (m["filt_rms"],unit)),
            ("RAW PEAK / 0-40 Hz", "--" if m["peak"] is None else "%.2f Hz" % m["peak"])]
    columns=2 if portrait else 4
    for i,(title,val) in enumerate(vals):
        x=17+(i%columns)*(width//columns)
        top=62+(i//columns)*66
        d.text((x,top),title,font=small,fill=mute)
        d.text((x,top+19),val,font=big,fill=mint if i in (0,2) else pale)
    wave_rect=(12,199,468,418) if portrait else (12,129,480,378)
    spectrum_rect=(12,430,468,652) if portrait else (490,129,788,378)
    for box in (wave_rect,spectrum_rect):
        if hasattr(d, "rounded_rectangle"):
            d.rounded_rectangle(box,radius=6,fill="#152e34")
        else:
            d.rectangle(box,fill="#152e34")
    l,t,rr,b=wave_rect
    d.text((l+13,t+10),"Z gyro (deg/s)" if cam else "Y acceleration (mg)",font=medium,fill=pale)
    d.text((rr-135,t+14),"RAW",font=small,fill=sand)
    d.text((rr-75,t+14),("%g Hz" % cutoff if cutoff else "BYPASS") if cam else "IIR 1/2",font=small,fill=mint)
    view=[s for s in history if s["ms"]>=r["ms"]-2000]
    amp=math.ceil(max(5 if cam else 100,max(max(abs(s[raw_key]),abs(s[filtered_key])) for s in view)))
    left=max(history[0]["ms"],r["ms"]-2000)
    span=max(5,r["ms"]-left)
    x0,x1,y0,y1=l+65,rr-16,t+54,b-46
    def x(s): return int(x0+(x1-x0)*(s["ms"]-left)/span)
    def y(val): return int((y0+y1)/2-(y1-y0)*val/(2*amp))
    for val in (-amp,0,amp):
        d.line((x0,y(val),x1,y(val)),fill="#355155")
        right_text(d, (x0-8,y(val)-8),str(val),font=small,fill=mute)
    for col,colour in ((raw_key,sand),(filtered_key,mint)):
        prev=None
        for s in view:
            if prev and s["seq"]==prev["seq"]+1 and s["ms"]-prev["ms"]<=20:
                d.line((x(prev),y(prev[col]),x(s),y(s[col])),fill=colour,width=2 if col==filtered_key else 1)
            prev=s
    d.text((x0,b-33),"%.2f s" % (left/1000),font=small,fill=mute)
    right_text(d, (x1,b-33),"%.2f s" % (r['ms']/1000),font=small,fill=mute)
    l,t,rr,b=spectrum_rect
    d.text((l+13,t+10),"Spectrum ("+unit+")",font=medium,fill=pale)
    d.text((rr-86,t+14),"Hann 256",font=small,fill=mute)
    x0,x1,y0,y1=l+53,rr-17,t+56,b-44
    if m["amp"] is None:
        d.text((l+20,(t+b)//2),"Waiting for uniform window",font=small,fill=mute)
    else:
        top=max(10,float(m["amp"].max()),float(m["amp_out"].max()))
        d.line((x0,y0,x0,y1,x1,y1),fill="#536f70")
        right_text(d, (x0-6,y0-9),str(round(top)),font=small,fill=mute)
        right_text(d, (x0-6,y1-9),"0",font=small,fill=mute)
        for hz,mag,after in zip(m["freq"],m["amp"],m["amp_out"]):
            xx=round(x0+(x1-x0)*hz/40)
            d.line((xx-1,y1,xx-1,y1-round((y1-y0)*mag/top)),fill=sand,width=2)
            d.line((xx+1,y1,xx+1,y1-round((y1-y0)*after/top)),fill=mint,width=2)
        for hz in (0,20,40):
            xx=round(x0+(x1-x0)*hz/40)
            if hz == 40:
                right_text(d, (xx,b-32), "40 Hz", small, mute)
            else:
                d.text((xx,b-32),str(hz),font=small,fill=mute)
    footer=b+(13 if portrait else 5)
    raw="--" if m["raw_rms"] is None else "%.1f %s" % (m["raw_rms"],unit)
    df="--" if m["freq"] is None else "%.2f Hz" % (m["fs"]/256)
    d.text((17,footer),"Raw AC RMS: "+raw,font=medium,fill=pale)
    right_text(d, (width-18,footer),"Bin: "+df,font=medium,fill=mute)
    losses = "FIFO resets" if p2_fifo else "Gaps"
    d.text((17,footer+(31 if portrait else 23)),"Samples: %d    %s: %d    Seq: %d" % (m["n"],losses,gaps,r["seq"]),font=small,fill=mute)
    last=LABEL[event["candidate"]] if event else "--"
    cmd=LABEL[event["command"]] if event else "--"
    d.line((16,height-52,width-16,height-52),fill="#3a5556")
    state=["IDLE","MOVE","DECISION"][r["state"]]
    if p2_fifo:
        d.text((17,height-38),"LIVE",font=medium,fill=sand)
        right_text(d, (width-17,height-38),"6-axis IMU",font=medium,fill=pale)
    else:
        d.text((17,height-38),state,font=medium,fill=sand)
        d.text((120,height-36),"G: "+last+"   Cmd: "+cmd,font=small,fill=mute)
        right_text(d, (width-17,height-38),"Step %d/5" % r["page"],font=medium,fill=pale)
    return img


def records(stream, live=False):
    prev=None
    synchronised=not live
    for lineno,parts in enumerate(csv.reader(stream),1):
        if not parts: continue
        parts[0]=parts[0].lstrip("\ufeff")
        if parts==FIELDS and prev is None:
            synchronised=True
            continue
        if not synchronised:
            if parts[0]!="board": continue
            synchronised=True
        if live and parts[0]!="board":
            raise ValueError("UART expects board-labelled rows.")
        if len(parts)!=len(FIELDS) or parts[0] not in ("board","demo"):
            raise ValueError("Invalid record at line %d" % lineno)
        r=dict(zip(FIELDS, [parts[0]]+[int(s) for s in parts[1:]]))
        if not (0 <= r["seq"] <= 4294967295 and 0 <= r["ms"] <= 4294967295 and
                1 <= r["page"] <= 5 and r["detail"] in (0,1) and r["state"] in (0,1,2) and
                r["candidate"] in LABEL and r["command"] in LABEL and r["command"] != 0):
            raise ValueError("Invalid field at line %d" % lineno)
        if (r["state"] != 2 and (r["candidate"] != -1 or r["command"] != -1) or
                r["state"] == 2 and r["candidate"] < 0 or
                r["command"] > 0 and r["command"] != r["candidate"] or
                any(abs(r[k]) > 32768 for k in FIELDS[3:11])):
            raise ValueError("Invalid signal or event at line %d" % lineno)
        if prev and (r["origin"]!=prev["origin"] or r["seq"]<=prev["seq"] or r["ms"]<=prev["ms"]):
            raise ValueError("Source or sample order changed at line %d" % lineno)
        yield r
        prev=r


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input",help="CSV file, otherwise stdin (UART stream)")
    ap.add_argument("--signal",choices=("writing","camera"),default="writing",help="Acceleration or gyroscope comparison")
    ap.add_argument("--cutoff",type=float,choices=(0,.65,1.5),default=1.5,help="Camera reference low-pass cutoff in Hz (0 = bypass)")
    ap.add_argument("--layout",choices=("portrait","landscape"),default="portrait",help="Logical layout, portrait is 480x800")
    ap.add_argument("--mount",choices=("cw","ccw"),default="cw",help="Physical quarter turn when native and logical sizes differ")
    target=ap.add_mutually_exclusive_group(required=True)
    target.add_argument("--fb",help="Linux framebuffer, e.g. /dev/fb0")
    target.add_argument("--preview",help="Write last logical frame as a PNG")
    args=ap.parse_args()
    history=deque(maxlen=500); event=None; gaps=0; screen=None
    fonts=[font(s) for s in (15,19,27)]
    stream=open(args.input, encoding="utf-8-sig",newline="") if args.input else sys.stdin
    fd=None
    try:
        if args.fb:
            fd=os.open(args.fb, os.O_RDWR)
            screen=framebuffer(fd)
        start_wall=time.monotonic(); last_draw=0
        for row in records(stream,live=not args.input):
            if not history: start_ms=row["ms"]
            else: gaps+=row["seq"]-history[-1]["seq"]-1
            if args.signal=="camera": camera_signal(row,history[-1] if history else None,args.cutoff)
            history.append(row)
            if row["state"]==2: event=row
            if screen and args.input:
                time.sleep(max(0, start_wall+(row["ms"]-start_ms)/1000-time.monotonic()))
            now=time.monotonic()
            if screen and (now-last_draw>=.1 or row["state"]==2):
                paint_fb(screen,draw_screen(history,event,fonts,gaps,args.layout,args.signal,args.cutoff),args.mount); last_draw=now
        if not history: raise ValueError("No samples found.")
        img=draw_screen(history,event,fonts,gaps,args.layout,args.signal,args.cutoff)
        if screen: paint_fb(screen,img,args.mount)
        if args.preview: img.save(Path(args.preview))
    finally:
        if screen: screen[0].close()
        if fd is not None: os.close(fd)
        if args.input: stream.close()


if __name__=="__main__":
    main()
