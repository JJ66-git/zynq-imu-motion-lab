"""三条已知错例及数据断号经现场 Session 的回归检查。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from 识别窗口 import PersonalSession
from 实采样本 import samples


def main():
    records = samples()
    c = {(r.group,r.digit):r for r in records if r.person=="C"}
    b = [r for r in records if r.person=="B" and r.digit==6 and r.session!="校准" and not r.invalid]
    with TemporaryDirectory() as directory:
        session = PersonalSession(Path(directory),False)
        try:
            reader = session.reader
            for key, expected in [((3,0),0),((3,9),None),((5,9),9)]:
                r = c[key]
                args = r.rows,r.down,r.up
                assert reader.previous.classify(*args)["candidate"] == 6
                assert reader.classify(*args)["candidate"] == expected
            for r in b:
                assert reader.classify(r.rows,r.down,r.up)["candidate"] == 6
            r = c[5,9]
            broken = np.delete(r.rows,len(r.rows)//2,axis=0)
            v = reader.classify(broken,r.down,r.up)
            assert v["candidate"] is None and v["status"]=="采集异常"
        finally:
            session.close()
    print(f"已核对三条 C 的错分、{len(b)} 条 B 的真 6，以及断号输入。")


if __name__=="__main__":
    main()
