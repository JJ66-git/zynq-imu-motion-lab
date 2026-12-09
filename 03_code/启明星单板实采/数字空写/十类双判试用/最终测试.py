"""Final live recognition and 50 independently scored random prompts."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import shutil
import tkinter as tk
from tkinter import messagebox
from zipfile import ZipFile, ZIP_DEFLATED

from 模型 import MODEL
from 端点判别 import PARAMETERS
from 最终模型 import Reader as V3Reader, VERSION as V3_VERSION
from 最终零九模型 import Reader as V31Reader, VERSION as V31_VERSION, PARAMETERS_09
from 最终跨场模型 import Reader, VERSION, RECENT
from 窗口 import DATA, Session, Window, save


def atomic_text(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(value, encoding="utf-8-sig")
    temp.replace(path)


def atomic_csv(path, rows):
    temp = path.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as stream:
        csv.writer(stream).writerows(rows)
    temp.replace(path)


def display(candidate, status):
    return str(candidate) if candidate is not None else (status or "—")


class FinalSession(Session):
    trial_limit = 50
    version = VERSION

    def __init__(self, folder, test, source=MODEL, *, resume_v3=False, quick09=False):
        self.resume_v3 = resume_v3
        self.test_name = "零九专项短测" if quick09 else "随机数字测试"
        if quick09:
            self.digits = (0, 9)
            self.trial_limit = 10
        self.version = V3_VERSION if resume_v3 else VERSION
        super().__init__(folder, test, source)

    def create_reader(self, model):
        parameters = self.folder / "本场端点参数.json"
        correction = self.folder / "本场零九复核参数.npz"
        recent = self.folder / "本场跨场复核参数.npz"
        if not self.resume_v3 and not correction.exists():
            if parameters.exists() or (self.folder / "测试顺序.json").exists():
                raise ValueError("这是原 v3 的场次目录，请从正常入口另开新版场次。")
            pending = recent.with_suffix(".tmp")
            shutil.copyfile(RECENT, pending)
            pending.replace(recent)
            pending = correction.with_suffix(".tmp")
            shutil.copyfile(PARAMETERS_09, pending)
            pending.replace(correction)
        if not parameters.exists():
            if self.resume_v3:raise ValueError("旧场次缺少本场端点参数")
            pending = parameters.with_suffix(".tmp")
            shutil.copyfile(PARAMETERS, pending)
            pending.replace(parameters)
        if self.resume_v3:return V3Reader(model, parameters)
        if recent.exists():return Reader(model, parameters, correction, recent)
        self.version = V31_VERSION
        return V31Reader(model, parameters, correction)

    def update(self):
        self.results = sorted(
            (json.loads(path.read_text(encoding="utf-8")) for path in self.trials.glob("*/结果.json")),
            key=lambda r: r["序号"])
        if not self.test:
            return
        if any(row["序号"] != i or i > len(self.plan) or row["真值"] != self.plan[i - 1]
               or row["模型"] != self.version for i, row in enumerate(self.results, 1)):
            raise ValueError("试次记录与本场题目顺序或模型版本不一致")
        categories = ("正确", "错分", "拒识", "采集异常")
        self.counts = {k: sum(r["判定"] == k for r in self.results) for k in categories}
        n = len(self.results)
        baseline_correct = sum(r.get("旧版首判") == r["真值"] for r in self.results)
        table = [["目标", "已测", *categories, "正确率", "v2正确"]]
        confusion = [["目标", *range(10), "拒识", "采集异常"]]
        report = [f"启明星 IMU {self.test_name} · {self.folder.name} · {self.version}",
                  f"进度 {n}/{self.trial_limit}    正确 {self.counts['正确']}    "
                  f"错分 {self.counts['错分']}    拒识 {self.counts['拒识']}    采集异常 {self.counts['采集异常']}",
                  f"本版累计正确率 {self.counts['正确']/n:.1%}    同条 v2 正确率 {baseline_correct/n:.1%}"
                  if n else "等待首条数据", "", "目标  已测  正确  错分  拒识  异常  正确率  v2正确"]
        for digit in self.digits:
            group = [r for r in self.results if r["真值"] == digit]
            counts = Counter(r["判定"] for r in group)
            class_acc = f"{counts['正确']/len(group):.1%}" if group else "—"
            old = sum(r.get("旧版首判") == digit for r in group)
            values = [digit, len(group), *(counts[k] for k in categories), class_acc, old]
            table.append(values)
            report.append("    ".join(map(str, values)))
            outputs = Counter(display(r["candidate"], r["status"]) for r in group)
            confusion.append([digit, *(outputs[str(d)] for d in range(10)), outputs["拒识"], outputs["采集异常"]])
        rows = [["序号", "目标", "首次输出", "判定", "原因", "v2首判", "端点判别", "起止距离估计厘米", "起止距轨迹长比", "试次"]]
        if not self.resume_v3:
            rows[0].extend(["v3同段首判", "零九复核"])
        if self.version==VERSION:
            rows[0].extend(["v3.1同段首判","跨场复核"])
        report.extend(["", "序号  目标  本版首判  判定  v2首判  端点距离估计(cm)"])
        for r in self.results:
            endpoint = r.get("端点", {})
            result = display(r["candidate"], r["status"])
            before = display(r.get("旧版首判"), r.get("旧版状态", "采集异常"))
            cm = endpoint.get("估计起止距离_cm", "")
            rows.append([r["序号"], r["真值"], result, r["判定"], r["reason"], before,
                         endpoint.get("状态", ""), cm, endpoint.get("起止距轨迹长比", ""), r["试次"]])
            if not self.resume_v3:
                rows[-1].extend([display(r.get("v3首判"), r.get("v3状态","采集异常")),
                                 r.get("零九复核",{}).get("状态","")])
            if self.version==VERSION:
                rows[-1].extend([display(r.get("v3.1首判"),r.get("status","采集异常")),r.get("跨场复核",{}).get("状态","")])
            report.append(f"{r['序号']:02d}    {r['真值']}    {result}    {r['判定']}    {before}    {cm}")
        focus = [r for r in self.results if r["真值"] in (0, 6, 9)]
        summary = dict(模式=self.test_name, 模型=self.version, 已测=n, 计划=self.trial_limit, 总计=self.counts,
                       准确率=self.counts["正确"]/n if n else None, v2正确=baseline_correct,
                       重点数字=dict(已测=len(focus), 正确=sum(r["判定"] == "正确" for r in focus),
                                     v2正确=sum(r.get("旧版首判") == r["真值"] for r in focus)))
        atomic_csv(self.folder / "逐条首判.csv", rows)
        atomic_csv(self.folder / "各数字统计.csv", table)
        atomic_csv(self.folder / "混淆矩阵.csv", confusion)
        atomic_text(self.folder / "测试汇总.txt", "\n".join(report) + "\n")
        save(self.folder / "复测统计.json", summary)

    def export(self):
        if self.active or not self.results:
            raise ValueError("等本条保存后即可导出，至少需要一条测试记录。")
        dest = self.folder.parent / f"{self.folder.name}_{self.test_name}_{len(self.results)}条.zip"
        if not self.resume_v3:
            dest = dest.with_stem(dest.stem + ("_v3.2跨场复核" if self.version==VERSION else "_零九修订"))
        pending = dest.with_suffix(".zip.tmp")
        try:
            with ZipFile(pending, "w", ZIP_DEFLATED) as archive:
                for file in sorted(self.folder.rglob("*")):
                    if file.is_file() and file.suffix not in (".tmp", ".lock"):
                        archive.write(file, file.relative_to(self.folder.parent).as_posix())
            pending.replace(dest)
        finally:
            pending.unlink(missing_ok=True)
        return dest
