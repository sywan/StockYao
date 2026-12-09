#!/bin/bash
# A consistent SQLite backup from Docker's active named-volume DB; stays local.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T api python - <<'PY'
import os,sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
folder=Path('/data/backups');folder.mkdir(parents=True,exist_ok=True)
path=folder/('stockyao-'+datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y%m%d-%H%M%S')+'.sqlite3')
source=sqlite3.connect('file:'+os.environ['DATABASE_PATH']+'?mode=ro',uri=True)
with sqlite3.connect(path) as target:
    source.backup(target)
    assert target.execute('PRAGMA quick_check').fetchone()[0]=='ok'
source.close()
print('本機備份完成：data/backups/'+path.name+'（不會上傳Git）')
PY
