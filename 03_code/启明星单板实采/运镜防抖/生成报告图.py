"""Make the course report figure from the exported metrics, without decoding videos again."""
import csv
from pathlib import Path
from statistics import median
import numpy as np
from matplotlib import font_manager,pyplot as plt
from matplotlib.lines import Line2D

root=Path(__file__).resolve().parent
with (root/"公开防抖试次.csv").open(encoding="utf-8-sig",newline="") as stream:
    rows={(r["序列"],float(r["滤波Hz_0为旁路"])):r for r in csv.DictReader(stream)}
font=Path("C:/Windows/Fonts/msyh.ttc")
if font.exists():
    font_manager.fontManager.addfont(str(font));plt.rcParams["font.family"]=font_manager.FontProperties(fname=str(font)).get_name()
plt.rcParams.update({"pdf.fonttype":42,"axes.unicode_minus":False,"font.size":10})
colors=["#9a663c","#087c70","#5666aa"]
fig,(left,right)=plt.subplots(1,2,figsize=(10.3,4.9),gridspec_kw={"width_ratios":[1.35,1]})
fig.subplots_adjust(left=.15,right=.96,top=.71,bottom=.23,wspace=.5)
fig.text(.055,.91,"同一段实测运动，三种滤波档位",color="#17383e",fontsize=19,weight="bold")
handles=[Line2D([],[],linestyle="none",marker=m,color=c,label=l) for c,m,l in zip(colors,("o","s","^"),["旁路","标准 1.5 Hz","加强 0.65 Hz"])]
fig.legend(handles=handles,loc="upper left",bbox_to_anchor=(.048,.87),ncol=3,frameon=False)
for ax,keys,names,field,title,unit in [
    (left,["apple3","barn3","playground1","playground3","rccar_barn1"],["手持 apple3","手持 barn3","胸前 playground1","胸前 playground3","遥控车 rccar_barn1"],"Z交流RMS_dps","A　研究数据的机身信号","Z 轴交流 RMS (°/s)"),
    (right,["hero5","hero6"],["HERO5","HERO6"],"画面2至8Hz抖动_px_s","B　留出视频的画面运动","画面抖动 RMS (px/s，2–8 Hz)")]:
    for i,key in enumerate(keys):
        values=[float(rows[key,fc][field]) for fc in [0,1.5,.65]]
        ax.plot(values,[i]*3,color="#b4c1ba",lw=1.6,zorder=1)
        for j,v in enumerate(values):ax.scatter(v,i,marker=("o","s","^")[j],s=45,color=colors[j],zorder=2)
    ax.set_yticks(range(len(keys)),names);ax.set_ylim(len(keys)-.54,-.52);ax.set_xlim(left=0)
    ax.set_title(title,loc="left",fontsize=12,pad=12);ax.set_xlabel(unit);ax.grid(axis="x",color="#dce5df",lw=.7)
    ax.spines[["top","right"]].set_visible(False)
local=median(float(rows[f"G{g}-R{r}",1.5]["Z降幅_pct"]) for g in (1,2,3) for r in (1,2,3))
fig.text(.055,.095,"A 按 IMU 原始坐标统计，五段采用统一截取规则。B 使用相同大小和裁切的画面，在共同有效区域跟踪角点。",fontsize=9)
fig.text(.055,.045,f"本机九次运镜另外按人工标注的轻抖区间计算，标准档 Z 轴交流 RMS 降幅中位数为 {local:.1f}%。",fontsize=9)
fig.savefig(root/"公开防抖结果图.pdf");plt.close(fig)
