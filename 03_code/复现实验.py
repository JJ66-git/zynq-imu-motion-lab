"""从原始实录复算报告中的九次运镜和十五次首判。可在任意工作目录启动。"""
import argparse
from collections import Counter
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import welch

CODE = Path(__file__).resolve().parent
DATA = CODE.parent / "04_data"
BOARD = CODE / "启明星单板实采"
PERSONAL = BOARD / "数字空写/个人参照"
sys.path[:0] = [str(PERSONAL), str(BOARD / "采集台")]

from 个人判读 import PersonalReader
from 整笔十类模型 import Reader
from 模型 import read_board
from quality import lowpass

FS = 100
BAND = (2, 8)
MODELS = ("抗扰模型.npz", "端点判别参数.json", "零九复核参数.npz",
          "跨场复核参数.npz", "十类谐波.npz", "十类短卷积.npz")


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_table(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def pan_trials():
    index = csv_rows(DATA / "2026-11-27_试次索引.csv")
    return [r for r in index if r["阶段"] == "预排扩采" and r["任务"] == "运镜防抖"]


def pan_signals(trial):
    rows = read_board(DATA / trial["数据路径"])
    if not (np.all(np.diff(rows[:, 0]) == 1) and np.all(np.diff(rows[:, 1]) == 10)):
        raise ValueError(f"{trial['试次ID']} 的样本不连续")
    begin, end = (int(trial[k]) for k in ("标记起点_seq_含", "标记终点_seq_不含"))
    if end - begin < 128:
        raise ValueError("轻抖标注至少需要 128 点才能按本报告的 Welch 窗长计算")
    marked = (rows[:, 0] >= begin) & (rows[:, 0] < end)
    if marked.sum() != end - begin:
        raise ValueError("标记超出本条记录范围")
    # 先滤完整段再截取标记，保证首个标记样本继承真实的滤波状态。
    channels = [rows[:, 7], lowpass(rows, 1.5), lowpass(rows, .65)]
    return rows, marked, np.column_stack(channels)


def band_spectrum(x):
    return welch(x, fs=FS, window="hann", nperseg=128, noverlap=64,
                 nfft=256, detrend="constant", axis=0, scaling="density")


def evaluate_pan():
    outputs = []
    for trial in pan_trials():
        _, mask, signals = pan_signals(trial)
        segment = signals[mask]
        rms = segment.std(axis=0)
        freq, spectrum = band_spectrum(segment)
        in_band = (freq >= BAND[0]) & (freq <= BAND[1])
        power = spectrum[in_band].sum(axis=0) * (freq[1] - freq[0])
        if not np.isfinite(power).all() or np.any(power <= 0) or rms[0] == 0:
            raise ValueError(f"{trial['试次ID']} 的带内功率或原始波动不足，无法计算衰减")
        attenuation = 10 * np.log10(power[0] / power[1:])
        if abs(rms[1] - float(trial["低通交流RMS_度每秒"])) > .00051:
            raise ValueError("复算与采集回执不一致")
        outputs.append(dict(试次=trial["试次ID"],标记点数=int(mask.sum()),原始RMS=rms[0],
                            标准RMS=rms[1],加强RMS=rms[2],标准降幅=100*(1-rms[1]/rms[0]),
                            加强降幅=100*(1-rms[2]/rms[0]),标准衰减dB=attenuation[0],加强衰减dB=attenuation[1]))
    return outputs


def classifier():
    runtime = BOARD / "数字空写/十类双判试用"
    base = Reader(*(runtime / name for name in MODELS))
    return PersonalReader(base, PERSONAL / "个人C及十类参照.npz")


def evaluate_digits():
    reader = classifier()
    outputs = []
    session = DATA / "随机15"
    plan = json.loads((session / "测试顺序.json").read_text(encoding="utf-8"))
    if Counter(plan) != {0: 5, 6: 5, 9: 5}:
        raise ValueError("正式测试顺序应有 15 条，0、6、9 各五条")
    for path in sorted((session / "试次").glob("*/结果.json")):
        receipt = json.loads(path.read_text(encoding="utf-8-sig"))
        samples = read_board(path.with_name("六轴.csv"))
        # 先盲判整笔，再拿当时的题面计分；真值不传给模型。
        result = reader.classify(samples, receipt["down"], receipt["up"])
        if (result["candidate"], result["status"]) != (receipt["candidate"], receipt["status"]):
            raise ValueError(f"{path.parent.name} 的重放与现场首判不一致")
        truth = receipt["真值"]
        pred = result["candidate"]
        outputs.append(dict(序号=receipt["序号"], 真值=truth, 输出=pred if pred is not None else result["status"],
                            正确=int(pred==truth), 样本数=len(samples), 试次=path.parent.name))
    outputs.sort(key=lambda row: row["序号"])
    if ([row["序号"] for row in outputs] != list(range(1,len(plan)+1))
            or [row["真值"] for row in outputs] != plan):
        raise ValueError("试次序号或题面与保存的出题顺序不一致")
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DATA / "复算结果")
    args = parser.parse_args()
    pans, digits = evaluate_pan(), evaluate_digits()
    if len(pans)!=9 or len(digits)!=15:
        raise ValueError("提交包应含 9 次正式运镜和 15 条随机数字")
    write_table(args.out / "九次运镜.csv", pans)
    write_table(args.out / "十五次盲判.csv", digits)
    for key in ("标准降幅", "加强降幅", "标准衰减dB", "加强衰减dB"):
        print(key, round(float(np.median([r[key] for r in pans])),2))
    print("现场数字重放",sum(r["正确"] for r in digits),"/",len(digits))
    print(args.out.resolve())


if __name__=="__main__":
    main()
