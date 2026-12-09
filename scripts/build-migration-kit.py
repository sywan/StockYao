"""Rebuild the small public tools ZIP; never includes data or private bundles."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
root=Path(__file__).resolve().parents[1]/'migration'
with ZipFile(root/'StockYao_Migration_Tools.zip','w',ZIP_DEFLATED) as z:
    for name in ['.dockerignore','Dockerfile','transfer.py','stockyao.sh','stockyao.ps1','README.md','index.html']:
        z.write(root/name,'StockYao-Migration/'+name)
print('Built migration/StockYao_Migration_Tools.zip (tools only)')
