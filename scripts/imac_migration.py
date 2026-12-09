#!/usr/bin/env python3
"""Portable local transfer: source tree + consistent SQLite snapshot + raw cache.
Run in the project's API image. No network calls, database overwrite or volume deletion.
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tarfile
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo


def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def inventory(db):
    tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    counts={t:db.execute('SELECT COUNT(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t in tables}
    periods=[]
    if 'bars' in tables:
        periods=[{'mode':r[0],'year':r[1],'days':r[2],'rows':r[3],'from':r[4],'to':r[5]} for r in db.execute('SELECT mode,substr(trade_date,1,4),COUNT(DISTINCT trade_date),COUNT(*),MIN(trade_date),MAX(trade_date) FROM bars GROUP BY 1,2 ORDER BY 1,2')]
    return {'tables':counts,'price_years':periods}


def valid_database(path):
    db=sqlite3.connect('file:'+str(Path(path).resolve())+'?mode=ro',uri=True)
    if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':db.close();raise RuntimeError('SQLite quick_check failed')
    return db


def included(relative):
    parts=relative.parts
    if any(p in {'.git','.venv','node_modules','__pycache__','.pytest_cache','.vite','.DS_Store'} for p in parts):return False
    if relative.as_posix().startswith('frontend/dist/'):return False
    if relative.suffix in {'.pyc','.tsbuildinfo'}:return False
    if parts and parts[0]=='data':
        if len(parts)>1 and parts[1] in {'backups','logs'}:return False
        if relative.name in {'download.lock','live-download-progress.json','imac-transfer.json','imac-restored.json'}:return False
        if '.sqlite' in relative.name or relative.suffix=='.db' or relative.name.endswith(('.db-wal','.db-shm')):return False
    return True


def export_bundle(root,out,database,name=None):
    root=Path(root).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    if not (root/'compose.yaml').is_file():raise ValueError('Source must be the StockYao project root')
    stamp=datetime.now(ZoneInfo('Asia/Taipei'));bundle_id=stamp.strftime('%Y%m%d-%H%M%S')
    name=name or f'StockYao-transfer-{bundle_id}.tar.gz'
    if Path(name).name!=name or not name.endswith('.tar.gz'):raise ValueError('Archive name must be a plain .tar.gz filename')
    archive=out/name;checksum=out/(name+'.sha256');temporary=out/(name+'.partial');snapshot=out/(name+'.snapshot.sqlite3')
    if any(p.exists() for p in [archive,checksum,temporary,snapshot]):raise FileExistsError('Transfer output already exists; choose a new filename')
    # Guard against including an archive currently being written in its own source.
    if out==root or (root in out.parents and not (root/'data'/'backups') in out.parents):raise ValueError('Output inside project must be under data/backups/')
    lock=Path(os.environ.get('DATA_DIR',str(root/'data')))/'download.lock';lock.parent.mkdir(exist_ok=True,parents=True)
    with lock.open('a') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('A download is active. Wait for it to finish before exporting.')
        print('Checking the active Docker database (read-only)…',flush=True)
        source=valid_database(database)
        try:
            if source.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone() and source.execute("SELECT 1 FROM jobs WHERE status='RUNNING' LIMIT 1").fetchone():raise RuntimeError('A background job is RUNNING. Finish it before export.')
            print('Creating a consistent SQLite snapshot…',flush=True)
            with sqlite3.connect(snapshot) as dest:source.backup(dest)
            print('Verifying snapshot and recording table inventory…',flush=True)
            check=valid_database(snapshot)
            try:stats=inventory(check)
            finally:check.close()
            manifest={'format':'stockyao-imac-transfer','version':1,'bundle_id':bundle_id+'-'+uuid.uuid4().hex[:8],'created_at':stamp.isoformat(),'database_sha256':sha256(snapshot),'database_bytes':snapshot.stat().st_size,**stats,'raw_files':0,'raw_bytes':0,'excluded':['Git history','Docker images','virtual environments / node_modules','old data/backups and logs','browser localStorage (export separately)']}
            files=[]
            for folder,dirs,names in os.walk(root,followlinks=False):
                here=Path(folder)
                dirs[:]=sorted(d for d in dirs if not (here/d).is_symlink() and included((here/d).relative_to(root)))
                for n in sorted(names):
                    p=here/n;rel=p.relative_to(root)
                    if p.is_symlink() or not included(rel):continue
                    files.append((p,rel))
                    if rel.as_posix().startswith('data/raw/'):
                        manifest['raw_files']+=1;manifest['raw_bytes']+=p.stat().st_size
            print(f'Archiving {len(files):,} project/data files, {manifest["raw_files"]:,} raw files, plus {snapshot.stat().st_size:,} snapshot bytes…',flush=True)
            with tarfile.open(temporary,'w:gz',compresslevel=1) as tar:
                for i,(p,rel) in enumerate(files,1):
                    tar.add(p,arcname='StockYao/'+rel.as_posix(),recursive=False)
                    if i%1000==0:print(f'Archived {i:,}/{len(files):,} files…',flush=True)
                print('Compressing the database snapshot…',flush=True)
                tar.add(snapshot,arcname='StockYao/data/stockyao.sqlite3')
                raw=json.dumps(manifest,ensure_ascii=False,indent=2).encode();info=tarfile.TarInfo('StockYao/data/imac-transfer.json');info.size=len(raw);info.mode=0o600;tar.addfile(info,io.BytesIO(raw))
            os.chmod(temporary,0o600);temporary.rename(archive)
            print('Computing the complete archive SHA-256…',flush=True)
            digest=sha256(archive);checksum.write_text(digest+'  '+archive.name+'\n');os.chmod(checksum,0o600)
            (out/(name+'.inventory.json')).write_text(json.dumps(manifest,ensure_ascii=False,indent=2));os.chmod(out/(name+'.inventory.json'),0o600)
            print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,'checksum':str(checksum),'inventory':manifest},ensure_ascii=False,indent=2),flush=True)
        finally:
            source.close()
            snapshot.unlink(missing_ok=True)
            temporary.unlink(missing_ok=True)


def restore_database(data,database):
    data=Path(data);target=Path(database);manifest=json.loads((data/'imac-transfer.json').read_text())
    if manifest.get('format')!='stockyao-imac-transfer' or manifest.get('version')!=1:raise ValueError('Unknown transfer manifest')
    source=data/'stockyao.sqlite3';marker=target.with_name(target.name+'.imac-restored.json')
    if target.exists():
        if marker.exists() and json.loads(marker.read_text()).get('bundle_id')==manifest['bundle_id']:
            db=valid_database(target);db.close();print('Already restored from this bundle; existing database preserved.');return
        raise FileExistsError('Destination already has a database. It was NOT overwritten. Use a fresh Compose project / volume.')
    if target.parent.exists() and any(p.name.startswith(target.name) for p in target.parent.iterdir()):raise FileExistsError('Destination database sidecar files exist; use a fresh volume.')
    if sha256(source)!=manifest['database_sha256']:raise RuntimeError('Snapshot SHA-256 mismatch; copy the transfer again')
    db=valid_database(source)
    target.parent.mkdir(parents=True,exist_ok=True);partial=target.with_name(target.name+'.restoring')
    if partial.exists():db.close();raise FileExistsError('Interrupted restore exists; use a fresh volume.')
    try:
        with sqlite3.connect(partial) as dest:db.backup(dest)
        check=valid_database(partial)
        try:
            actual=inventory(check)
            if actual['tables']!=manifest['tables'] or actual['price_years']!=manifest['price_years']:raise RuntimeError('Restored database inventory differs from snapshot')
        finally:check.close()
        # Hard link is atomic and fails if another writer created the final database.
        os.link(partial,target);partial.unlink()
        marker.write_text(json.dumps({'bundle_id':manifest['bundle_id'],'restored_at':datetime.now(ZoneInfo('Asia/Taipei')).isoformat()}))
        print(json.dumps({'status':'RESTORED_AND_VERIFIED',**actual},ensure_ascii=False,indent=2))
    finally:db.close();partial.unlink(missing_ok=True)


def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='action',required=True)
    e=sub.add_parser('export');e.add_argument('root');e.add_argument('out');e.add_argument('--name')
    sub.add_parser('restore');args=p.parse_args();database=os.environ.get('DATABASE_PATH','/database/stockyao.sqlite3')
    if args.action=='export':export_bundle(args.root,args.out,database,args.name)
    else:restore_database(os.environ.get('DATA_DIR','/data'),database)

if __name__=='__main__':main()
