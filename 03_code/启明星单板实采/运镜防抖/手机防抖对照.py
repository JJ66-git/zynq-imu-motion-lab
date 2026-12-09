"""用 DeepFVS 的 Pixel 4 原片和陀螺，复用课堂现有两档画面补偿。"""
import csv
import json
from pathlib import Path
import re
import subprocess
import numpy as np
import 生成防抖对照 as lab

SCENE = "s_114_outdoor_running_trail_daytime"
SOURCE = "https://github.com/googleinterns/deep-stabilization#data-preparation"
# 按时间先定区间。各小段互不重叠，连播覆盖三个小段。
WINDOWS = [
    ("full","林道跑步 · 连播",6,15.9),
    ("a","林道跑步 · 前段",6,9.3),
    ("b","林道跑步 · 中段",9.3,12.6),
    ("c","林道跑步 · 后段",12.6,15.9),
]


def presentation_times(file):
    output = subprocess.run([lab.FFMPEG,"-hide_banner","-i",str(file),"-vf",
                             "scale=48:27,showinfo","-an","-f","null","-"],
                            stderr=subprocess.PIPE,check=True).stderr.decode(errors="replace")
    values = re.findall(r"\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([\d.e+-]+)",output)
    times = np.asarray(values,float)
    if len(times)<2 or not np.all(np.diff(times)>0):
        raise ValueError("视频时间戳缺失或重复")
    return times-times[0]


def build():
    folder = lab.HERE/"公开数据"/"DeepFVS"/SCENE
    file = next(folder.glob("ControlCam_*.mp4"))
    raw = np.loadtxt(next(folder.glob("*gyro_log*.txt")))
    frame = np.loadtxt(next(folder.glob("*frame_timestamps*.txt")))
    # 按原作者对曝光中心与半帧滚动读出的定义得到图像中心时刻。
    log_time = (frame[:,0] - .5*frame[:,1] + .5*frame[:,3])*1e-9
    t = raw[:,0]*1e-6 - log_time[0]
    g = raw[:,[2,1,3]]   # 原作者 LoadGyroData 的通道顺序，rad/s。
    ft = presentation_times(file)
    if not np.all(np.diff(t)>0) or not np.all(np.diff(log_time)>0):
        raise ValueError("传感器时间戳不连续")
    fps = (len(ft)-1)/ft[-1]
    if np.max(np.abs(np.diff(ft)*fps-1))>.02:
        raise ValueError("该样例帧间隔不适用于等帧率的 2–8 Hz 指标")
    visual = lab.optical(file)
    if len(visual)!=len(ft):
        raise ValueError("解码帧和时间戳数量不一致")
    split = 4.
    # 帧日志包含编码前后额外的采集帧，不能把两份文件的第 1 行直接当作同一帧。
    surplus = (log_time[-1]-log_time[0])-ft[-1]
    lags = np.arange(-.04,max(.04,surplus+.04)+1e-5,.005)
    lag,_,steps = lab.fit_mapping(t,g,ft,visual,split,lags=lags)
    if not t[0] <= ft[0]+lag < ft[-1]+lag <= t[-1]:
        raise ValueError("对齐后的陀螺仪未覆盖全部输入帧")
    t = t-lag
    degrees = np.rad2deg(g)
    results = []
    for suffix,title,start,end in WINDOWS:
        i,j = np.searchsorted(ft,[start,end])
        tag = "pixel4-run-"+suffix
        name,image,border,valid = lab.render(file,tag,fps,ft,steps,i,j,filename=tag+".mp4")
        lo,hi = float(ft[i]),float(ft[j])
        d = lab.signal_summary(t,degrees,lo,hi)
        d.update(id=tag,name=title,group="Pixel 4 手机实拍",source="DeepFVS · Pixel 4",
                 url=SOURCE,scene=SCENE,video=name,clip=float(j-i)/fps,fps=float(fps),
                 time0=lo,calibration_end=split,lag=float(lag),gyro_total=len(raw),frames=int(j-i),
                 image=image,max_border=border,track_fraction=valid,
                 points=lab.pack_signals(t,degrees,lo,hi))
        results.append(d)
        print(tag,lo,hi,"RMS",image,"border",border,"tracking",valid,flush=True)
    print("alignment",lag,"video frames",len(ft),"frame log rows",len(frame),
          "gyro samples",len(g),"gyro rate",results[0]["rate"],flush=True)
    return results


def main():
    lab.cv2.setNumThreads(2)
    lab.cv2.setRNGSeed(2026)
    records = build()
    target = lab.DEST/"手机序列.js"
    payload=json.dumps(records,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    target.write_text("window.DEEPFVS_RECORDS="+payload+";\n",encoding="utf-8")
    with (lab.HERE/"手机防抖试次.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        w=csv.writer(stream)
        w.writerow(["来源序列","片段","原片起点s","原片终点s_不含","视频帧数","截止Hz_0为旁路",
                    "画面2至8Hz抖动_px_s","相对旁路降幅_pct","最大空边_pct","有效帧对_pct"])
        for d in records:
            base=d["image"][0]
            for j,fc in enumerate(lab.CUTOFFS):
                value=d["image"][j]
                w.writerow([SCENE,d["name"],d["lo"],d["hi"],d["frames"],fc,value,
                            100*(1-value/base) if base and value is not None else None,
                            100*d["max_border"][j],100*d["track_fraction"][j]])


if __name__=="__main__":
    main()
