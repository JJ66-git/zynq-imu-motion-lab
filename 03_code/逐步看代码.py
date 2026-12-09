"""用报告的原始记录查看五个中间值。只读文件，可逐站按回车前进。"""
import argparse
import json
import numpy as np

import 复现实验 as lab
from 十类波形 import representation


def read_pan_example():
    trial = next(r for r in lab.pan_trials() if (r["分组"], r["组内次序"]) == ("3", "1"))
    return lab.pan_signals(trial)


def sample():
    rows, marked, _ = read_pan_example()
    print("一行八列：seq、ms、ax、ay、az、gx、gy、gz。")
    print("第 1 行 =", rows[0].astype(int).tolist())
    print("整条形状 =", rows.shape, "标注区间 =", int(marked.sum()), "行")


def filter_step():
    rows, _, signals = read_pan_example()
    for seq in (130626, 130627):
        raw, standard, strong = signals[rows[:, 0] == seq][0]
        print(f"seq={seq}：原始 {raw:.0f}，标准 {standard:.4f}，加强 {strong:.4f} °/s")


def spectrum():
    _, marked, signals = read_pan_example()
    freq, psd = lab.band_spectrum(signals[marked])
    selected = (freq >= lab.BAND[0]) & (freq <= lab.BAND[1])
    print("频谱形状 =", psd.shape, "格间距 =", freq[1]-freq[0], "Hz")
    print("频带内首末格 =", freq[selected][[0, -1]].tolist(), "Hz")
    row = next(r for r in lab.evaluate_pan() if r["试次"]=="20261127_213503_499134_pan")
    print(f"单条：标准 {row['标准衰减dB']:.2f} dB，加强 {row['加强衰减dB']:.2f} dB")


def digit():
    folder = lab.DATA / "随机15/试次/20261205_205520_264145"
    receipt = json.loads((folder/"结果.json").read_text(encoding="utf-8"))
    rows = lab.read_board(folder/"六轴.csv")
    down, up = receipt["down"], receipt["up"]
    _, aligned, _, strength = representation(rows, down, up)
    result = lab.classifier().classify(rows, down, up)
    evidence = result["个人参照"]
    print(f"原始 {rows.shape} → 笔画 {aligned.shape}；水平投影长度 {strength:.3f}")
    print(f"距离：个人 0 为 {evidence['距离0']:.3f}，个人 9 为 {evidence['距离9']:.3f}，"
          f"最近外类 {evidence['外类']} 为 {evidence['外类距离']:.3f}")
    print(f"旧判 {result['v4首判']} → 首判 {result['candidate']}；最后揭晓题面 {receipt['真值']}")


def gap():
    folder = lab.DATA / "随机15/试次/20261205_205520_264145"
    receipt = json.loads((folder/"结果.json").read_text(encoding="utf-8"))
    original = lab.read_board(folder/"六轴.csv")
    # 仅在内存副本删除一个时间点，检验缺样时会不会硬猜一个数字。
    broken = np.delete(original, len(original)//2, axis=0)
    result = lab.classifier().classify(broken, receipt["down"], receipt["up"])
    print(f"{len(original)} 行 → {len(broken)} 行；状态 {result['status']}，候选 {result['candidate']}")
    print("原因：", result["reason"])


STEPS = {"样本": sample, "低通": filter_step, "频谱": spectrum, "笔画": digit, "断号": gap}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("步骤", nargs="?", choices=STEPS)
    parser.add_argument("--暂停", action="store_true", help="每站等一次回车")
    args = parser.parse_args()
    steps = [args.步骤] if args.步骤 else list(STEPS)
    for index, name in enumerate(steps):
        if args.暂停 and index:
            input("按回车看下一站……")
        print(f"\n[{name}]")
        STEPS[name]()


if __name__ == "__main__":
    main()
