"""试验入口：自由识别和十条盲测使用相同的十类判决。"""
from pathlib import Path
import shutil

from 窗口 import save
from 模型 import MODEL
from 最终测试 import FinalSession,atomic_csv
from 整笔十类模型 import CNN_FILE,SPECTRUM_FILE,VERSION,Reader
from 端点判别 import PARAMETERS
from 最终零九模型 import PARAMETERS_09
from 最终跨场模型 import RECENT


class Trial(FinalSession):
    def create_reader(self,model):
        paths=[]
        for source,name in ((PARAMETERS,"本场端点参数.json"),(PARAMETERS_09,"本场零九复核参数.npz"),
                            (RECENT,"本场跨场复核参数.npz"),(SPECTRUM_FILE,"本场谐波模型.npz"),
                            (CNN_FILE,"本场卷积模型.npz")):
            dest=self.folder/name
            if not dest.exists():
                tmp=dest.with_suffix(".tmp");shutil.copyfile(source,tmp);tmp.replace(dest)
            paths.append(dest)
        self.version=VERSION
        return Reader(model,*paths)

    def update(self):
        super().update()
        if not self.test:return
        rows=[["序号","试次","实际数字","v3.2首判","谐波首选","短卷积首选","最终首判","判定","改判"]]
        old_correct=0
        for r in self.results:
            alt=r.get("十类双判",{})
            before=r.get("v3.2首判")
            old_correct+=before==r["真值"]
            rows.append([r["序号"],r["试次"],r["真值"],before,alt.get("谐波候选"),alt.get("短卷积候选"),
                         r["candidate"],r["判定"],alt.get("采用",False)])
        atomic_csv(self.folder/"两种十类读数.csv",rows)
        save(self.folder/"与v3.2同段对照.json",dict(模型=self.version,已测=len(self.results),
                                       v32正确=int(old_correct),本版正确=self.counts["正确"]))

    def export(self):
        # The underlying session is already exclusive; give this model a distinct archive name.
        from zipfile import ZipFile, ZIP_DEFLATED
        if self.active or not self.results:raise ValueError("等本条保存后再导出。")
        dest=self.folder.parent/f"{self.folder.name}_十类双判复验_{len(self.results)}条.zip"
        tmp=dest.with_suffix(".zip.tmp")
        try:
            with ZipFile(tmp,"w",ZIP_DEFLATED) as z:
                for f in sorted(self.folder.rglob("*")):
                    if f.is_file() and f.suffix not in (".lock",".tmp"):z.write(f,f.relative_to(self.folder.parent).as_posix())
            tmp.replace(dest)
        finally:tmp.unlink(missing_ok=True)
        return dest
