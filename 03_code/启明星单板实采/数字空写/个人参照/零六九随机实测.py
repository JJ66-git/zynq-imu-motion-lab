"""固定个人参照，盲判整笔。全场随机，分五小段提示，段间手动继续。"""
import argparse
from collections import Counter
from pathlib import Path
import random
import time
import tkinter as tk
from 识别窗口 import PersonalSession, Window, ui


class RandomTest(PersonalSession):
    digits = (0,6,9)
    trial_limit = 15

    def load_plan(self,path):
        self.test_name = "操作者 C · 零六九随机实测"
        if not path.exists():
            sequence = list(self.digits)*5
            random.SystemRandom().shuffle(sequence)
            ui.save(path, sequence)
        sequence = ui.load(path)
        if Counter(sequence) != Counter({k:5 for k in self.digits}):
            raise ValueError("本场题目与每类五次的计划不一致")
        return sequence

    def begin(self, baseline, down):
        super().begin(baseline,down)
        path = self.active / "开始.json"
        row = ui.load(path)
        row.update(操作者="操作者 C",模式=self.test_name)
        ui.save(path,row)


class Guide(Window):
    def __init__(self,root,session):
        self.timer = None
        super().__init__(root,session)
        root.title("操作者 C · 0、6、9 随机实测")
        self.heading.set("操作者 C · 0、6、9 随机实测")
        self.big.set("准备好后点开始")
        self.tip.set("每次只写一个字，看到「写」再动，收笔后停住。")
        self.opened = time.time()

    def controls(self):
        super().controls()
        n = len(self.store.results)
        if n < self.store.trial_limit:
            self.prompt.set(f"第 {n+1} / 15 条      目标 {self.store.plan[n]}")
            self.go.config(text=f"开始第 {n+1} 条")
        else:
            self.prompt.set("15 条已保存")
        self.progress.set(f"已保存 {n}/15 条")
        if self.timer is not None:
            self.cancel.config(state="normal")

    def clear_timer(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def start(self):
        self.clear_timer()
        super().start()

    def cancel_attempt(self):
        if self.timer is not None:
            self.clear_timer()
            self.big.set("已暂停")
            self.tip.set("准备好后点绿色开始键。")
            self.controls()
        else:
            super().cancel_attempt()

    def countdown(self,seconds):
        if not seconds:
            self.timer = None
            self.start()
            return
        digit = self.store.plan[len(self.store.results)]
        self.big.set(f"准备 {digit}   ·   {seconds}")
        self.tip.set("手回到舒服的起点，看到「写」再动。点「取消」可暂停。")
        self.timer = self.root.after(1000,lambda:self.countdown(seconds-1))
        self.controls()

    def finish(self,problem=""):
        super().finish(problem)
        n = len(self.store.results)
        if n == 15:
            self.big.set("15 条已保存")
            self.tip.set("可以放下小板了。")
        elif n % 3 and self.store.results[-1]["判定"] != "采集异常":
            self.countdown(4)
        else:
            self.big.set("已保存 · 休息一下")
            self.tip.set("手可以放松。点绿色开始键继续。")

    def show(self,v,replay=False):
        # 让操作者专注于题面。首判照常落盘，收齐后一起看。
        if replay:
            return super().show(v,True)
        self.compare.set("本条已保存")
        self.matches.set("")
        self.result_text.set("已保存")
        self.result_note.set("测完后查看首判")

    def monitor(self, status):
        n = len(self.store.results)
        ui.save(status,dict(time=time.time(),phase=self.phase,n=n,big=self.big.get(),
                            link=self.connection.get(),next=self.store.plan[n] if n<15 else None))
        command=status.with_suffix(".command")
        if command.exists():
            message=ui.load(command)
            command.unlink()
            if message.get("at",0)>=self.opened and message.get("slot")==n+1 and self.phase=="idle" and n<15:
                self.start()
        if not self.dead:
            self.root.after(400,lambda:self.monitor(status))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--status",type=Path)
    args=parser.parse_args()
    ui.HOST="http://127.0.0.1:8771/api/p2-window"
    session=RandomTest(args.folder,True)
    try:
        root=tk.Tk()
        app=Guide(root,session)
        root.lift()
        root.attributes("-topmost",True)
        root.after(1500,lambda:root.attributes("-topmost",False))
        if args.status:
            root.after(100,lambda:app.monitor(args.status))
        root.mainloop()
    finally:
        if not session.lock.closed:
            session.close()


if __name__=="__main__":
    main()
