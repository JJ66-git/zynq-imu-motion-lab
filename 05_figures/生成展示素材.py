"""从已提交的实测数据生成答辩用的三维回放入口与像素抖动对比图。"""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "04_data"
FIGURES = ROOT / "01_report" / "figures"
WEB = ROOT / "03_code" / "可视化" / "手势实验台"


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def board_replay():
    index = read_rows(DATA / "2026-11-27_试次索引.csv")
    trial, = [row for row in index if row["试次ID"] == "20261127_213503_499134_pan"]
    csv_path = DATA / trial["数据路径"]
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    windows = dict(csv=csv_text, begin=int(trial["标记起点_seq_含"]), end=int(trial["标记终点_seq_不含"]))
    (WEB / "演示素材" / "G3-R1.js").write_text(
        "window.CAMERA_TRIAL_G3_R1 = " + json.dumps(windows) + ";\n", encoding="utf-8"
    )


def pixel_comparison():
    source = read_rows(DATA / "手机防抖试次.csv")
    clip = [row for row in source if row["片段"] == "林道跑步 · 连播"]
    by_cutoff = {float(row["截止Hz_0为旁路"]): row for row in clip}
    rows = [by_cutoff[cutoff] for cutoff in (0, 1.5, 0.65)]
    ids = {(row["来源序列"], row["原片起点s"], row["原片终点s_不含"]) for row in rows}
    assert len(clip) == 3 and len(ids) == 1, "三个档位应使用同一段原片"
    values = [float(row["画面2至8Hz抖动_px_s"]) for row in rows]
    rates = [float(row["相对旁路降幅_pct"]) for row in rows]
    plt.rcParams.update({"font.family":"sans-serif", "font.sans-serif":["Microsoft YaHei","SimHei"],
                         "axes.unicode_minus":False, "pdf.fonttype":42})
    fig, ax = plt.subplots(figsize=(6.9, 1.20), layout="constrained")
    y = [2, 1, 0]
    ax.barh(y, values, height=.55, color=["#778993", "#13837a", "#0d5c56"])
    ax.set(yticks=y, yticklabels=["原片", "标准 1.5 Hz", "加强 0.65 Hz"], xlim=(0, 288), ylim=(-.5,2.5))
    ax.tick_params(axis="y", length=0, labelsize=9.5, pad=9)
    ax.xaxis.set_visible(False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for pos, value, rate in zip(y, values, rates):
        suffix = f"（−{rate:.1f}%）" if pos != y[0] else ""
        ax.text(value+5,pos,f"{value:.1f} px/s{suffix}",ha="left",va="center",
                fontsize=9.5,color="#1E293B")
    fig.savefig(FIGURES / "pixel4-effect.pdf", bbox_inches="tight", pad_inches=.04)
    plt.close(fig)


if __name__ == "__main__":
    board_replay()
    pixel_comparison()
