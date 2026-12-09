"""板上只加载判读器与权重，不导入 Windows 采集窗口。"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if (HERE / "models").is_dir():
    runtime = personal = HERE / "models"
else:
    digits = HERE.parent / "启明星单板实采/数字空写"
    runtime, personal = digits / "十类双判试用", digits / "个人参照"
sys.path[:0] = [str(personal), str(runtime)]
from 整笔十类模型 import Reader
from 个人判读 import PersonalReader
from 模型 import rest, read_board


def load():
    names = ("抗扰模型.npz", "端点判别参数.json", "零九复核参数.npz", "跨场复核参数.npz",
             "十类谐波.npz", "十类短卷积.npz")
    return PersonalReader(Reader(*(runtime / n for n in names)), personal / "个人C及十类参照.npz")
