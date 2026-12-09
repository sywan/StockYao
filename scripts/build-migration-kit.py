"""Rebuild the small public tools ZIP; never includes data or private bundles."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
root=Path(__file__).resolve().parents[1]/'migration'
with ZipFile(root/'StockYao_Migration_Tools.zip','w',ZIP_DEFLATED) as z:
    for name in ['.dockerignore','Dockerfile','transfer.py','stockyao.sh','stockyao.ps1','README.md','index.html']:
        info=ZipInfo('StockYao-Migration/'+name,date_time=(2020,1,1,0,0,0));info.compress_type=ZIP_DEFLATED;info.external_attr=0o100644<<16
        z.writestr(info,(root/name).read_bytes())
print('Built migration/StockYao_Migration_Tools.zip (tools only)')
