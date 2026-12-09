import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def plot(records, views, out):
    plt.rcParams.update({"font.sans-serif":["Microsoft YaHei","SimHei","DejaVu Sans"],"axes.unicode_minus":False})
    fig, axs = plt.subplots(2,3,figsize=(12.4,7.2),sharex=True,sharey="row")
    fig.subplots_adjust(left=.082,right=.98,bottom=.16,top=.77,hspace=.24,wspace=.10)
    groups = (("B",6,"#475569"),("C",0,"#007f86"),("C",9,"#b94719"))
    time = np.linspace(0,100,40)
    for j,(title,ax) in enumerate(zip(["沿重力","水平侧向","板面法线的水平投影"]*2,axs.flat)):
        ax.axhline(0,color="#a4acb2",lw=.7)
        for person,digit,color in groups:
            vals = np.stack([views[r.uid][:,j] for r in records if (r.person,r.digit)==(person,digit)])
            low,mid,high = np.percentile(vals,[25,50,75],axis=0)
            ax.fill_between(time,low,high,alpha=.10,color=color,lw=0)
            ax.plot(time,mid,color=color,lw=2,label=f"{person} 写 {digit}（{len(vals)} 条）")
        ax.spines[["right","top"]].set_visible(False)
        ax.grid(axis="y",color="#d8dfe1",alpha=.6,lw=.7)
        ax.set_xlim(0,100);ax.set_xticks([0,25,50,75,100])
        if j<3:ax.set_title(title,fontsize=12,pad=10)
    axs[0,0].set_ylabel("加速度 · 归一化")
    axs[1,0].set_ylabel("角速度 · 归一化")
    fig.text(.08,.94,"空写 0、9 时，哪些六轴波形接近 B 的 6？",fontsize=19,weight="bold",ha="left")
    fig.legend(*axs[0,0].get_legend_handles_labels(),loc="upper left",bbox_to_anchor=(.072,.907),
               ncols=3,frameon=False,fontsize=11)
    fig.text(.53,.086,"有效笔画进度（%）",ha="center",fontsize=11)
    fig.text(.08,.029,"板端实采 · 对齐起笔重力方向并将有效动作重采样为 40 点 · 实线为逐点中位数，色带为四分位区间。",fontsize=10,color="#46525d")
    fig.savefig(out/"六轴波形对照.png",dpi=160)
    plt.close(fig)
