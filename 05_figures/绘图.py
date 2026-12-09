"""从实录绘制报告矢量图。根目录可移动；不依赖当前工作目录。"""
from pathlib import Path
import json
import sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "03_code"))
import 复现实验 as lab
from 实采样本 import samples
from 十类波形 import representation

DEST = ROOT / "01_report/figures"
COLORS = ("#555e64","#006c77","#ad491e")
plt.rcParams.update({"font.family":"sans-serif","font.sans-serif":["Microsoft YaHei","SimHei","DejaVu Sans"],
                     "font.size":9,"axes.unicode_minus":False,"pdf.fonttype":42,
                     "axes.spines.right":False,"axes.spines.top":False,"lines.linewidth":1.35})


def finish(fig,name):
    fig.savefig(DEST / (name+".pdf"),bbox_inches="tight",pad_inches=.06)
    plt.close(fig)


def pan():
    trial=next(x for x in lab.pan_trials() if x["分组"]=="3" and x["组内次序"]=="1")
    rows,mask,signals=lab.pan_signals(trial)
    t=(rows[:,1]-rows[0,1])/1000
    fig, (full,zoom)=plt.subplots(2,1,figsize=(6.45,3.55),layout="constrained")
    labels=("旁路","1.5 Hz","0.65 Hz")
    for i,(color,label) in enumerate(zip(COLORS,labels)):
        full.plot(t,signals[:,i],color=color,label=label)
        zoom.plot(t[mask],signals[mask,i],color=color)
    full.axvspan(t[mask][0],t[mask][-1],color="#ddd6bb",alpha=.5,zorder=-1)
    full.legend(loc="upper left",ncol=3,fontsize=8,frameon=False)
    for ax in (full,zoom):
        ax.set_ylabel("Z 轴角速度（°/s）");ax.grid(axis="y",alpha=.22)
    zoom.set_xlabel("从本条记录开始计时（s）")
    finish(fig,"03-pan")
    freq,p=lab.band_spectrum(signals[mask])
    fig,(psd,rep)=plt.subplots(1,2,figsize=(6.7,2.15),layout="constrained")
    select=(freq>=.39)&(freq<=16)
    for i,(color,label) in enumerate(zip(COLORS,labels)):
        psd.semilogy(freq[select],p[select,i],label=label,color=color)
    psd.axvspan(2,8,color="#ddd6bb",alpha=.5,zorder=-1)
    psd.set(xlabel="频率（Hz）",ylabel="功率谱密度（(°/s)²/Hz）")
    psd.legend(fontsize=7,frameon=False);psd.grid(axis="y",alpha=.22)
    rows=lab.evaluate_pan()
    for i,(key,label) in enumerate((("标准衰减dB","1.5 Hz"),("加强衰减dB","0.65 Hz"))):
        rep.plot(range(1,10),[v[key] for v in rows],"o-",color=COLORS[i+1],label=label,ms=3.8)
    rep.set(xlabel="正式运镜试次（按采集顺序）",ylabel="2–8 Hz 带内衰减（dB）",xticks=range(1,10))
    rep.legend(fontsize=7,frameon=False);rep.grid(axis="y",alpha=.22)
    finish(fig,"04-spectrum")


def digit():
    files=sorted((lab.DATA/"随机15/试次").glob("*/结果.json"))
    path=next(f for f in files if json.loads(f.read_text(encoding="utf-8"))["序号"]==7)
    rec=json.loads(path.read_text(encoding="utf-8"))
    x=lab.read_board(path.with_name("六轴.csv"));down,up=rec["down"],rec["up"]
    _,wave,_,_=representation(x,down,up)
    reader=lab.classifier()
    from 模型 import warp
    refs=[bank[np.argmin(warp(wave,bank))] for bank in
          (reader.own[reader.labels==0],reader.others[reader.other_labels==6])]
    fig,(raw,feat)=plt.subplots(1,2,figsize=(6.7,2.3),layout="constrained")
    t=(x[:,0]-down)/lab.FS
    for i,label in enumerate(("X","Y","Z")):
        raw.plot(t,x[:,5+i],color=COLORS[i],label=label)
    raw.axvspan(0,(up-down)/lab.FS,color="#ddd6bb",alpha=.4,zorder=-1)
    raw.set(xlabel="相对提示起笔时刻（s）",ylabel="原始角速度（°/s）")
    raw.legend(ncol=3,fontsize=7,loc="upper left",frameon=False)
    for color,z,label in zip(COLORS,[wave,*refs],["本条真 6","C 的 0 参照","B 的 6 参照"]):
        feat.plot(np.linspace(0,100,len(z)),z[:,3],color=color,label=label)
    feat.set(xlabel="有效动作进度（%）",ylabel="沿重力方向角速度（归一化）")
    feat.legend(fontsize=7,frameon=False)
    for ax in (raw,feat):ax.grid(axis="y",alpha=.22)
    finish(fig,"05-digit")


def digit_steps():
    """用最近一次十类现场测试的一笔 2 显示识别前的波形变化。"""
    trial = next(sample for sample in samples() if sample.uid == "20261202_205809_909081")
    rows = trial.rows
    writing = rows[(rows[:, 0] >= trial.down) & (rows[:, 0] < trial.up)]
    seconds = (writing[:, 1] - writing[0, 1]) / 1000
    prepared, _, _, _ = representation(rows, trial.down, trial.up)

    fig, (raw, feature) = plt.subplots(1, 2, figsize=(6.45, 1.90), layout="constrained")
    for axis, color, letter in zip(range(3), COLORS, "XYZ"):
        raw.plot(seconds, writing[:, 5 + axis], color=color, label=letter)
        feature.plot(np.arange(1, 41), prepared[:, 3 + axis], color=color, label=letter)
    raw.set(title="原始三轴角速度", xlabel="起笔后时间（s）", ylabel="角速度（°/s）")
    feature.set(title="送去匹配的 40 个进度点", xlabel="进度点序号", ylabel="归一化角速度")
    feature.set_xticks((1, 10, 20, 30, 40))
    raw.legend(ncol=3, frameon=False, fontsize=7)
    for ax in (raw, feature):
        ax.grid(axis="y", alpha=.22)
    finish(fig, "fig7-digit-steps")


if __name__=="__main__":
    DEST.mkdir(parents=True,exist_ok=True)
    pan()
    digit()
    digit_steps()
