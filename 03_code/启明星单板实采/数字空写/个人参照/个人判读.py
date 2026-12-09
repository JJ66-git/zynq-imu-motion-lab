"""跨握姿的个人笔画匹配。运行时只接收六轴和笔画起止序号。"""
from pathlib import Path
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "十类双判试用"))
from 十类波形 import representation
from 模型 import warp

VERSION = "六轴十类-v4.1-握姿与个人参照"
# 任一参照握姿 45° 范围内；距离比较对两个数字使用同一姿态条件。
POSE_COS = np.cos(np.deg2rad(45))
MIN_HORIZONTAL_PROJECTION = .35
RIVAL_DISTANCE_RATIO = .90
PERSONAL_DIGITS = (0, 9)


def start_gravity(rows, down):
    data = np.asarray(rows, dtype=float)
    acc = np.median(data[data[:, 0] < down][-70:, 2:5], axis=0)
    return acc / np.linalg.norm(acc)


def reference_arrays(entries):
    """entries = (真实数字, 六轴, down, up)，只由建模程序在校准期间调用。"""
    shapes, poses, labels = [], [], []
    for label, rows, down, up in entries:
        _, wave, _, strength = representation(rows, down, up)
        if strength < MIN_HORIZONTAL_PROJECTION:
            continue
        shapes.append(wave)
        poses.append(start_gravity(rows, down))
        labels.append(label)
    return np.asarray(shapes), np.asarray(poses), np.asarray(labels, dtype=int)


class PersonalReader:
    def __init__(self, previous, profile, *, personal=True):
        self.previous = previous
        self.cut = previous.cut  # 采集窗口用同一截止频率绘制实时滤波曲线。
        with np.load(profile, allow_pickle=False) as f:
            self.b_pose = f["b_pose"]
            self.others = f["b_wave"]
            self.other_labels = f["b_labels"]
            self.own = f["c_wave"]
            self.own_pose = f["c_pose"]
            self.labels = f["c_labels"]
        if (set(self.other_labels.tolist()) != set(range(10))
                or self.others.shape != (len(self.other_labels), 40, 6)
                or self.b_pose.shape != (len(self.others), 3)
                or self.own.shape != (len(self.labels), 40, 6)
                or self.own_pose.shape != (len(self.own), 3)
                or sorted(self.labels.tolist()) != [0, 0, 9, 9]
                or not all(np.isfinite(x).all() for x in (self.others,self.b_pose,self.own,self.own_pose))):
            raise ValueError("个人或十类参照文件不完整")
        self.personal = personal
        self.radius = {}
        for k in (0, 6, 9):
            bank = self.others[self.other_labels == k]
            if len(bank) < 2:
                raise ValueError(f"数字 {k} 的参照不足")
            loo = [np.min(warp(x, np.delete(bank, i, axis=0))) for i,x in enumerate(bank)]
            self.radius[k] = float(np.quantile(loo,.95))
            if k != 6:
                # 两次恰好写得相似时，仍保留较早 B 数据中的正常同类变化。
                pair = self.own[self.labels == k]
                self.radius[k] = max(self.radius[k],float(1.5 * warp(pair[0], pair[1:])[0]))

    def classify(self, rows, down, up):
        original = self.previous.classify(rows, down, up)
        return self.review(original, rows, down, up)

    def review(self, original, rows, down, up):
        old = original["candidate"]
        result = dict(original, v4首判=old)
        if original["status"] == "采集异常" or (old is None and not original["ranking"]):
            return result
        gravity = start_gravity(rows, down)
        if np.max(self.b_pose @ gravity) >= POSE_COS:
            return result

        def abstain(why):
            result.update(candidate=None, status="拒识", reason=why)
            return result

        if old not in (None, 0, 6, 9):
            return result
        if not self.personal or np.max(self.own_pose @ gravity) < POSE_COS:
            return abstain("起笔握姿超出 6 的已有参照范围") if old == 6 else result
        try:
            _, wave, _, strength = representation(rows, down, up)
        except ValueError as error:
            return abstain(str(error))
        if strength < MIN_HORIZONTAL_PROJECTION:
            return abstain("板面朝向不足以对齐笔画")
        distances = warp(wave, self.own)
        own_scores = {digit: float(distances[self.labels == digit].min()) for digit in PERSONAL_DIGITS}
        winner, runner_up = sorted(own_scores, key=own_scores.get)
        # 另八类仍可竞争。即使两个个人模板中有一个最近，也可能写的是 6 等其他数字。
        b_distances = warp(wave, self.others)
        b_scores = np.array([b_distances[self.other_labels == d].min() for d in range(10)])
        other_digit = min((d for d in range(10) if d not in PERSONAL_DIGITS), key=b_scores.__getitem__)
        rival = min(own_scores[runner_up], float(b_scores[other_digit]))
        result["个人参照"] = {"距离0":own_scores[0], "距离9":own_scores[9],
                            "外类":other_digit, "外类距离":float(b_scores[other_digit]),
                            "类内距离上限":float(self.radius[winner])}
        if own_scores[winner] > self.radius[winner] or own_scores[winner] >= RIVAL_DISTANCE_RATIO*rival:
            if (old == 6 and b_scores[6] <= self.radius[6]
                    and b_scores[6] < RIVAL_DISTANCE_RATIO * min(own_scores[winner],np.min(np.delete(b_scores,6)))):
                result["reason"] = "真 6 的对齐波形比个人零九及其他数字更近"
                return result
            return abstain("个人笔画与参照相差较大或有相近的其他数字")
        result.update(candidate=int(winner), status="已识别", reason="个人笔画与同类参照接近，且领先其他候选")
        return result
