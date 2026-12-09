"""操作者 C 的自由识别与单条离线回放，两者共用采集时的判读器。"""
import argparse
import json
import os
import shutil
import tkinter as tk
from pathlib import Path

from 个人判读 import HERE, VERSION, PersonalReader
import 窗口 as ui
from 整笔十类试用 import Trial
from 模型 import read_board

PROFILE = HERE / "个人C及十类参照.npz"
DATA = ui.DATA / "操作者C_个人采集" / "个人参照v4.1_自由识别"


class PersonalSession(Trial):
    def create_reader(self, model):
        previous = super().create_reader(model)
        profile = self.folder / "本场个人参照.npz"
        if not profile.exists():
            tmp = profile.with_suffix(".tmp")
            shutil.copyfile(PROFILE,tmp)
            tmp.replace(profile)
        self.version = VERSION
        return PersonalReader(previous, profile)


class Window(ui.Window):
    def open_lab(self):
        os.startfile(ui.HOST.replace("/api/p2-window", "/"))

    def show(self, result, replay=False):
        super().show(result,replay)
        e = result.get("个人参照")
        if e:
            self.matches.set(f"个人 0  {e['距离0']:.2f}      个人 9  {e['距离9']:.2f}      "
                             f"最近外类 {e['外类']}  {e['外类距离']:.2f}    （越小越近）")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8771, help="当前个人采集台端口，通用采集台可用 8768")
    parser.add_argument("--replay", type=Path, help="任意一条附有起止记录的六轴 CSV")
    args = parser.parse_args()
    if args.replay:
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            session = PersonalSession(Path(directory), False)
            try:
                data = args.replay
                meta = json.loads(data.with_name("结果.json").read_text(encoding="utf-8-sig"))
                if meta.get("判定") == "采集异常":
                    value = dict(candidate=None, status="采集异常", reason=meta.get("reason","录制中断"))
                else:
                    value = session.reader.classify(read_board(data), meta["down"], meta["up"])
                print(json.dumps(value,ensure_ascii=False))
            finally:
                session.close()
        return
    ui.HOST = f"http://127.0.0.1:{args.port}/api/p2-window"
    session = PersonalSession(DATA,False)
    try:
        root = tk.Tk()
        app = Window(root,session)
        root.title("操作者 C · 数字自由识别")
        app.heading.set("操作者 C · 数字自由识别")
        root.mainloop()
    finally:
        if not session.lock.closed:
            session.close()


if __name__ == "__main__":
    main()
