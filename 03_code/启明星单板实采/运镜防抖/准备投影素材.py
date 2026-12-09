"""Attach offline projection assets from the existing, measured course data."""
import base64
import io
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image

BASE = Path(__file__).resolve().parents[2]
APP = BASE / "可视化" / "手势实验台"
sys.path.insert(0, str(BASE / "可视化" / ".runtime"))


def add_filmstrips(records):
    import imageio_ffmpeg
    for rec in records:
        if rec["id"] not in ("hero5", "hero6"):
            continue
        start = 4 if rec["id"] == "hero5" else 2
        w, h, count, cols = 768, 144, 32, 4
        raw = subprocess.check_output([
            imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-ss", str(start),
            "-i", str(APP / "防抖素材" / rec["video"]), "-an", "-vf", f"fps=8,scale={w}:{h}",
            "-frames:v", str(count), "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
        stride = 3*w*h
        if len(raw) != stride*count:
            raise ValueError("投影片段不完整")
        sheet = Image.new("RGB", (w*cols, h*(count//cols)))
        for i in range(count):
            sheet.paste(Image.frombytes("RGB", (w,h), raw[i*stride:(i+1)*stride]), (w*(i%cols),h*(i//cols)))
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=80, optimize=True)
        rec["projection"] = dict(start=start, fps=8, frames=count, cols=cols, w=w, h=h,
                                 jpeg="data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode("ascii"))


def digit_evidence():
    import csv
    from collections import Counter
    path = BASE.parent / "04_data/随机15/本场六轴与首判核对.csv"
    with path.open(encoding="utf-8-sig",newline="") as stream:
        rows = list(csv.DictReader(stream))
    counts = Counter(r["判定"] for r in rows)
    by_digit = {d: dict(Counter(r["新版首判"] for r in rows if r["提示数字"]==d)) for d in ("0","6","9")}
    return dict(tested=len(rows),correct=counts["正确"],wrong=counts["错分"],reject=counts["拒识"],by_digit=by_digit)


def write_evidence():
    # Loaded alongside regular replay data to keep file and loopback playback identical.
    page = APP/"防抖数据对照.html"
    text = page.read_text(encoding="utf-8")
    before, rest = text.split('<script type="application/json" id="stageEvidence">',1)
    _, after = rest.split("</script>",1)
    page.write_text(before+'<script type="application/json" id="stageEvidence">'+
                    json.dumps(digit_evidence(),ensure_ascii=False,separators=(",",":"))+"</script>"+after,encoding="utf-8")


if __name__ == "__main__":
    file = APP/"防抖素材"/"公开序列.js"
    items = json.loads(file.read_text(encoding="utf-8").split("=",1)[1].rstrip(";\n"))
    add_filmstrips(items)
    file.write_text("window.STAB_RECORDS="+json.dumps(items,ensure_ascii=False,separators=(",",":"),allow_nan=False)+";\n",encoding="utf-8")
    write_evidence()
