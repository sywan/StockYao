#!/usr/bin/env python3
"""Local, architecture-neutral packages. Runs inside Linux Docker on Mac/Windows.
No Docker socket, network, broker, or cloud access. Explicit data replacement only.
"""
import argparse
from contextlib import closing
import fcntl
import hashlib
import io
import json
import os
import re
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tarfile
import uuid
from datetime import datetime, timezone

FORMAT = 'stockyao-portable-v2'
CODE_DIRS = {'android','backend', 'frontend', 'config', 'scripts', 'migration', 'docs'}
CODE_FILES = {'compose.yaml', '.env.example', '.dockerignore', '.gitignore', 'README.md', 'StockYao.command', 'run-local.sh', 'pytest.ini'}
SKIP = {'.git', '.venv', 'node_modules', '__pycache__', '.pytest_cache', 'dist','dist-public','dist-android','build','.gradle','.android-signing', '.vite', '.DS_Store', 'packages', 'backups'}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''): h.update(block)
    return h.hexdigest()


def stamp(): return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]


def standalone(path):
    """Checkpoint only the offline copy, so the portable artifact is one file."""
    with closing(sqlite3.connect(path)) as db:
        if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]: raise RuntimeError('Offline snapshot is busy')
        if db.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower() != 'delete': raise RuntimeError('Cannot finalize offline snapshot')


def inventory(path):
    with closing(sqlite3.connect(f'file:{Path(path).resolve()}?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok': raise ValueError('SQLite quick_check failed')
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: db.execute('SELECT COUNT(*) FROM "' + t.replace('"', '""') + '"').fetchone()[0] for t in tables}
        years = list(db.execute('SELECT mode,substr(trade_date,1,4),COUNT(DISTINCT trade_date),COUNT(*),MIN(trade_date),MAX(trade_date) FROM bars GROUP BY 1,2 ORDER BY 1,2')) if 'bars' in tables else []
    return {'tables': counts, 'price_years': [list(r) for r in years]}


def code_path(rel):
    return not any(p in SKIP for p in rel.parts) and rel.name not in {'.env','local.properties'} and rel.suffix not in {'.pyc','.tsbuildinfo','.jks','.keystore','.pem','.key','.p12','.pfx','.apk','.aab'} and (rel.parts[0] in CODE_DIRS or rel.as_posix() in CODE_FILES)


def export(root, out, database, kind):
    root, out = Path(root).resolve(), Path(out).resolve()
    if not (root / 'compose.yaml').is_file(): raise ValueError('Select the StockYao project root')
    if out == root or root in out.parents and not root / 'migration' / 'packages' in [out, *out.parents] and not root / 'data' / 'backups' in [out, *out.parents]:
        raise ValueError('Inside this project, output must be migration/packages/ or data/backups/')
    out.mkdir(parents=True, exist_ok=True)
    version_file = root / 'backend/app/release.py'
    match = re.search(r"APP_VERSION\s*=\s*['\"]([0-9]+\.[0-9]+)['\"]", version_file.read_text()) if version_file.is_file() else None
    version = match.group(1) if match else 'unknown'
    ident = stamp(); name = f'StockYao-{kind}-V{version}-{ident}.tar.gz'; archive = out / name
    snapshot = out / (name + '.snapshot'); partial = out / (name + '.partial')
    manifest = {'format': FORMAT, 'kind': kind, 'app_version': version, 'bundle_id': ident, 'files': {}, 'inventory': None}
    files = []
    lock = root / 'data' / 'download.lock'; lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with lock.open('a') as handle:
            try: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError: raise RuntimeError('Download active; wait before export')
            if kind in {'full', 'data'}:
                print('Checking active Docker database and creating consistent snapshot…', flush=True)
                source = sqlite3.connect(f'file:{Path(database).resolve()}?mode=ro', uri=True)
                try:
                    if source.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone() and source.execute("SELECT 1 FROM jobs WHERE status='RUNNING' LIMIT 1").fetchone(): raise RuntimeError('A background job is RUNNING; finish it first')
                    with closing(sqlite3.connect(snapshot)) as target: source.backup(target)
                finally: source.close()
                standalone(snapshot)
                manifest['inventory'] = inventory(snapshot)
                files.append((snapshot, 'data/stockyao.sqlite3'))
                raw = root / 'data' / 'raw'
                if raw.exists():
                    for p in sorted(raw.rglob('*')):
                        if p.is_file() and not p.is_symlink() and not any(a.is_symlink() for a in p.parents): files.append((p, p.relative_to(root).as_posix()))
            if kind in {'full', 'code'}:
                for folder, dirs, names in os.walk(root, followlinks=False):
                    here = Path(folder)
                    dirs[:] = sorted(d for d in dirs if not (here / d).is_symlink() and code_path((here / d).relative_to(root)))
                    for n in sorted(names):
                        p = here / n; rel = p.relative_to(root)
                        if p.is_file() and not p.is_symlink() and code_path(rel): files.append((p, rel.as_posix()))
                if kind == 'full' and (root / '.env').is_file(): files.append((root / '.env', '.env'))
            print(f'Hashing and compressing {len(files):,} files. Large databases may take several minutes…', flush=True)
            with tarfile.open(partial, 'w:gz', compresslevel=1) as tar:
                for i, (p, rel) in enumerate(files, 1):
                    manifest['files'][rel] = {'sha256': digest(p), 'bytes': p.stat().st_size}
                    tar.add(p, arcname=rel, recursive=False)
                    if i % 500 == 0 or rel == 'data/stockyao.sqlite3': print(f'Packed {i:,}/{len(files):,}: {rel}', flush=True)
                content = json.dumps(manifest, ensure_ascii=False, indent=2).encode(); info = tarfile.TarInfo('bundle.json'); info.size = len(content); info.mode = 0o600; tar.addfile(info, io.BytesIO(content))
            partial.rename(archive); os.chmod(archive, 0o600)
            (out / (name + '.sha256')).write_text(digest(archive) + '  ' + name + '\n')
            (out / (name + '.inventory.json')).write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
            print(f'COMPLETE: {archive}\nBytes: {archive.stat().st_size:,}\nKeep data/full bundles private (all saved research and settings).', flush=True)
            return archive
    finally:
        for p in [snapshot, Path(str(snapshot) + '-wal'), Path(str(snapshot) + '-shm'), partial]: p.unlink(missing_ok=True)


def safe_name(name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name or str(p) != name: raise ValueError('Unsafe archive path: ' + name)
    return p


def verify(archive, stage=None):
    archive = Path(archive); checksum = Path(str(archive) + '.sha256')
    if not checksum.is_file(): raise ValueError('Copy the companion .sha256 alongside the archive')
    expected = checksum.read_text().split()[0]
    if digest(archive) != expected: raise ValueError('Archive SHA256 mismatch; copy again')
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers(); names = [m.name for m in members]
        if len(names) != len({n.casefold() for n in names}): raise ValueError('Duplicate/case-colliding archive entry')
        for m in members:
            safe_name(m.name)
            if not m.isfile(): raise ValueError('Links/directories/devices are not supported')
        if 'bundle.json' not in names: raise ValueError('Use a new V0.60 portable package; old iMac bundles use the old restore guide')
        manifest = json.load(tar.extractfile('bundle.json'))
        if manifest.get('format') != FORMAT or manifest.get('kind') not in {'full', 'code', 'data'}: raise ValueError('Unknown bundle format')
        if not isinstance(manifest.get('bundle_id'), str) or not manifest['bundle_id'].replace('-', '').isalnum(): raise ValueError('Invalid bundle ID')
        if set(manifest['files']) != set(names) - {'bundle.json'}: raise ValueError('Manifest file list mismatch')
        for i, m in enumerate(members, 1):
            if m.name == 'bundle.json': continue
            rel = safe_name(m.name); kind = manifest['kind']
            allowed = code_path(rel) if kind == 'code' else (m.name == 'data/stockyao.sqlite3' or m.name.startswith('data/raw/')) if kind == 'data' else code_path(rel) or m.name == '.env' or m.name == 'data/stockyao.sqlite3' or m.name.startswith('data/raw/')
            if not allowed: raise ValueError('Unexpected bundle content: ' + m.name)
            h = hashlib.sha256(); size = 0; dest = None
            if stage:
                path = Path(stage) / m.name; path.parent.mkdir(parents=True, exist_ok=True); dest = path.open('xb')
            try:
                with tar.extractfile(m) as src:
                    for block in iter(lambda: src.read(1024 * 1024), b''):
                        h.update(block); size += len(block)
                        if dest: dest.write(block)
            finally:
                if dest: dest.close()
            if {'sha256': h.hexdigest(), 'bytes': size} != manifest['files'][m.name]: raise ValueError('File verification failed: ' + m.name)
            if i % 500 == 0: print(f'Verified {i:,}/{len(members):,} entries…', flush=True)
    if stage:
        if manifest['inventory'] is not None and inventory(Path(stage) / 'data/stockyao.sqlite3') != manifest['inventory']: raise ValueError('Database inventory mismatch')
        (Path(stage) / 'bundle.json').write_text(json.dumps(manifest, ensure_ascii=False))
    return manifest


def no_symlinks(root, relative):
    current = Path(root)
    if current.is_symlink(): raise ValueError('Destination may not be a symlink')
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink(): raise ValueError('Destination path contains symlink: ' + str(current))


def apply(archive, dest, operation):
    archive = Path(archive)
    if not archive.is_file(): raise FileNotFoundError('Migration archive not found: ' + str(archive))
    checksum = Path(str(archive) + '.sha256')
    if not checksum.is_file(): raise FileNotFoundError('Companion checksum not found: ' + str(checksum))
    dest = Path(dest); created_dest = not dest.exists(); dest.mkdir(parents=True, exist_ok=True)
    if operation == 'install' and any(dest.iterdir()): raise ValueError('New installation requires an empty destination folder')
    if operation != 'install' and not (dest / 'compose.yaml').is_file(): raise ValueError('Select the existing installation root (compose.yaml)')
    backup = dest / 'data' / 'backups' / ('migration-' + stamp())
    no_symlinks(dest, 'data/backups'); stage = backup / 'incoming'
    try:
        stage.mkdir(parents=True)
        print('Verifying every archive entry before changing application files…', flush=True)
        manifest = verify(archive, stage)
        if operation == 'import-data' and manifest['kind'] != 'data': raise ValueError('Data import requires a data-only package')
        if operation == 'update' and manifest['kind'] != 'code': raise ValueError('Update requires a code-only package')
        if operation == 'install' and manifest['kind'] not in {'full', 'code'}: raise ValueError('Install requires full or code package')
    except Exception:
        shutil.rmtree(backup, ignore_errors=True)
        for parent in [dest / 'data' / 'backups', dest / 'data']:
            try: parent.rmdir()
            except OSError: pass
        if created_dest:
            try: dest.rmdir()
            except OSError: pass
        raise
    if operation != 'import-data':
        for rel in manifest['files']:
            if rel.startswith('data/') or rel == '.env' and (dest / '.env').exists(): continue
            no_symlinks(dest, rel); target = dest / rel
            if target.exists():
                saved = backup / 'previous-code' / rel; saved.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(target, saved)
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(stage / rel, target)
        if not (dest / '.env').exists(): shutil.copy2(dest / '.env.example', dest / '.env')
    if manifest['kind'] in {'data', 'full'}:
        no_symlinks(dest, 'data/migration-pending.json')
        (dest / 'data/migration-pending.json').write_text(json.dumps({'stage': stage.relative_to(dest).as_posix(), 'operation': operation, 'bundle_id': manifest['bundle_id']}))
    print(f'FILES_VERIFIED: {manifest["kind"]}; retained staging/backup: {backup}', flush=True)
    return manifest


def restore(root, database, replace=False):
    root, target = Path(root), Path(database)
    pending = root / 'data/migration-pending.json'
    if not pending.exists(): print('No pending data. Existing database preserved.'); return
    job = json.loads(pending.read_text()); safe_name(job['stage']); stage = root / job['stage']; no_symlinks(root, job['stage'])
    manifest = json.loads((stage / 'bundle.json').read_text()); source = stage / 'data/stockyao.sqlite3'
    if digest(source) != manifest['files']['data/stockyao.sqlite3']['sha256'] or inventory(source) != manifest['inventory']: raise ValueError('Staged snapshot verification failed')
    marker = target.with_name(target.name + '.portable-restored.json')
    if marker.exists() and target.exists() and json.loads(marker.read_text()).get('bundle_id') == job['bundle_id']:
        print('Same bundle already restored; preserving later target edits.'); pending.unlink(); return
    if target.exists() and (not replace or job['operation'] != 'import-data'): raise FileExistsError('Existing database preserved. Full install requires a fresh Compose project; data replacement needs import-data --replace-data.')
    backup = stage.parent / 'previous-data'; backup.mkdir(exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True); incoming = target.with_name(target.name + '.incoming')
    if incoming.exists(): raise FileExistsError('Interrupted incoming database exists. Inspect it before retrying.')
    # Host wrapper stops all Compose services first; snapshot any existing WAL safely.
    if target.exists():
        old = sqlite3.connect(target)
        try:
            with closing(sqlite3.connect(backup / 'stockyao.sqlite3')) as saved: old.backup(saved)
            if old.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]: raise RuntimeError('Destination database is still busy; stop other writers before import')
        finally: old.close()
        standalone(backup / 'stockyao.sqlite3')
    raw = root / 'data/raw'; old_raw = backup / 'raw'; moved_old = False; moved_new = False
    no_symlinks(root, 'data/raw')
    if old_raw.exists(): raise FileExistsError('Previous raw backup already exists; inspect previous restore before retrying')
    switched = False
    try:
        with closing(sqlite3.connect(f'file:{source}?mode=ro', uri=True)) as src, closing(sqlite3.connect(incoming)) as new: src.backup(new)
        standalone(incoming)
        if inventory(incoming) != manifest['inventory']: raise ValueError('Destination verification failed')
        if raw.exists(): raw.rename(old_raw); moved_old = True
        source_raw = stage / 'data/raw'
        if source_raw.exists(): source_raw.rename(raw)
        else: raw.mkdir(parents=True)
        moved_new = True
        os.replace(incoming, target); switched = True
        marker.write_text(json.dumps({'bundle_id': job['bundle_id'], 'restored_at': stamp()})); pending.unlink()
        print(f'DATA_RESTORED_AND_VERIFIED. Previous data backup: {backup}', flush=True)
    except Exception:
        if switched:
            if (backup / 'stockyao.sqlite3').exists():
                shutil.copy2(backup / 'stockyao.sqlite3', incoming); os.replace(incoming, target)
            else: target.unlink(missing_ok=True)
        if moved_new and raw.exists(): raw.rename(stage / 'failed-new-raw')
        if moved_old and old_raw.exists(): old_raw.rename(raw)
        raise
    finally: incoming.unlink(missing_ok=True)


def rollback(root, relative, database):
    root = Path(root); rel = safe_name(relative)
    if not str(rel).startswith('data/backups/') or rel.name != 'previous-data': raise ValueError('Choose a retained data/backups/.../previous-data folder')
    no_symlinks(root, relative); source = root / relative
    stats = inventory(source / 'stockyao.sqlite3')
    stage = root / 'data/backups' / ('rollback-' + stamp()) / 'incoming'; (stage / 'data').mkdir(parents=True)
    shutil.copy2(source / 'stockyao.sqlite3', stage / 'data/stockyao.sqlite3')
    if (source / 'raw').exists(): shutil.copytree(source / 'raw', stage / 'data/raw')
    ident = stamp(); manifest = {'bundle_id': ident, 'inventory': stats, 'files': {'data/stockyao.sqlite3': {'sha256': digest(stage / 'data/stockyao.sqlite3')}}}
    (stage / 'bundle.json').write_text(json.dumps(manifest))
    (root / 'data/migration-pending.json').write_text(json.dumps({'stage': stage.relative_to(root).as_posix(), 'operation': 'import-data', 'bundle_id': ident}))
    restore(root, database, True)


def main():
    parser = argparse.ArgumentParser(); sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('export'); p.add_argument('kind', choices=['full', 'code', 'data']); p.add_argument('root'); p.add_argument('out'); p.add_argument('--database', default='/database/stockyao.sqlite3')
    p = sub.add_parser('apply'); p.add_argument('archive'); p.add_argument('destination'); p.add_argument('operation', choices=['install', 'update', 'import-data'])
    p = sub.add_parser('verify'); p.add_argument('archive')
    p = sub.add_parser('check-empty'); p.add_argument('--database', default=os.environ.get('DATABASE_PATH','/database/stockyao.sqlite3'))
    p = sub.add_parser('restore'); p.add_argument('root'); p.add_argument('--database', default='/database/stockyao.sqlite3'); p.add_argument('--replace-data', action='store_true')
    p = sub.add_parser('rollback'); p.add_argument('root'); p.add_argument('relative_backup'); p.add_argument('--database', default='/database/stockyao.sqlite3')
    a = parser.parse_args()
    if a.action == 'export': export(a.root, a.out, a.database, a.kind)
    elif a.action == 'apply': apply(a.archive, a.destination, a.operation)
    elif a.action == 'verify': print(json.dumps(verify(a.archive), ensure_ascii=False, indent=2))
    elif a.action == 'check-empty':
        if Path(a.database).exists(): raise FileExistsError('This Compose project already has a database. Existing services were not stopped; use update or select a fresh Compose project.')
    elif a.action == 'rollback': rollback(a.root, a.relative_backup, a.database)
    else: restore(a.root, a.database, a.replace_data)


if __name__ == '__main__': main()
