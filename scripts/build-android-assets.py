#!/usr/bin/env python3
"""Package code/static documents only; never reads any data directory or running API."""
import os,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def build():
    for script in ['build-manual.mjs','build-signal-guide.mjs','build-migration-guide.mjs']:subprocess.run(['node','scripts/'+script],cwd=ROOT,check=True)
    subprocess.run(['npm','run','build:android','--prefix','frontend'],cwd=ROOT,check=True)
    output=ROOT/'build/android-assets';python=ROOT/'build/android-python'
    for folder in [output,python]:
        if folder.exists():shutil.rmtree(folder)
        folder.mkdir(parents=True)
    shutil.copytree(ROOT/'frontend/dist-android',output/'ui')
    (output/'engine-config').mkdir();shutil.copy2(ROOT/'config/strategies.yaml',output/'engine-config/strategies.yaml')
    docs={'manual.html':'docs/manual/Stock_Yao_Scout_使用教學手冊.html','signals.html':'docs/guidebook/StockYao_Signal_Guide.html','migration.html':'migration/index.html'}
    for name,source in docs.items():
        html=(ROOT/source).read_text()
        for a,b in {'/api/guides/migration':'./migration.html','/api/guides/signals':'./signals.html','/api/manuals/html':'./manual.html','/api/guides/tools':'https://sywan.github.io/StockYao/migration.html','/api/manuals/docx':'https://sywan.github.io/StockYao/manual.html'}.items():html=html.replace(a,b)
        if name=='manual.html':html=html.replace('location.origin+"/"','location.origin+"/assets/ui/index.html"').replace("location.origin+'/'","location.origin+'/assets/ui/index.html'")
        (output/'ui'/name).write_text(html)
    (output/'ui/downloads').mkdir(exist_ok=True)
    shutil.copy2(ROOT/'docs/manual/Stock_Yao_Scout_使用教學手冊.docx',output/'ui/downloads/Stock_Yao_Scout_Original_Spec.docx')
    shutil.copy2(ROOT/'migration/StockYao_Migration_Tools.zip',output/'ui/downloads/StockYao_Migration_Tools.zip')
    (python/'app').mkdir()
    for p in (ROOT/'backend/app').glob('*.py'):shutil.copy2(p,python/'app'/p.name)
    print('Android assets: static UI + Python code + default criteria. No stock database is bundled.')
if __name__=='__main__':build()
