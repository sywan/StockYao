import json
import os
import sqlite3
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "raw").mkdir(exist_ok=True)
    database=Path(os.getenv('DATABASE_PATH',str(DATA_DIR / 'stockyao.sqlite3')))
    database.parent.mkdir(parents=True,exist_ok=True)
    legacy=DATA_DIR / 'stockyao.sqlite3'
    if database!=legacy and not database.exists() and legacy.exists():
        source=sqlite3.connect(f'file:{legacy}?mode=ro',uri=True)
        if source.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            source.close();raise RuntimeError('舊資料庫檢查未通過，已保留原檔，請先修復再遷移')
        target=sqlite3.connect(database)
        source.backup(target);target.close();source.close()
    db = sqlite3.connect(database, timeout=60)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS securities (id TEXT PRIMARY KEY, market TEXT, symbol TEXT, name TEXT, industry TEXT, instrument_type TEXT, mode TEXT);
    CREATE TABLE IF NOT EXISTS bars (security_id TEXT, trade_date TEXT, payload TEXT, mode TEXT, PRIMARY KEY(security_id,trade_date,mode));
    CREATE TABLE IF NOT EXISTS months (security_id TEXT, month TEXT, payload TEXT, mode TEXT, PRIMARY KEY(security_id,month,mode));
    CREATE TABLE IF NOT EXISTS financials (security_id TEXT, period TEXT, payload TEXT, mode TEXT, PRIMARY KEY(security_id,period,mode));
    CREATE TABLE IF NOT EXISTS benchmarks (market TEXT, trade_date TEXT, close REAL, mode TEXT, PRIMARY KEY(market,trade_date,mode));
    CREATE TABLE IF NOT EXISTS scan_journal (id TEXT PRIMARY KEY,scan_id TEXT,mode TEXT,as_of TEXT,captured_at TEXT,kind TEXT,settings_hash TEXT,radar_hash TEXT,summary TEXT,items BLOB,payload_hash TEXT,UNIQUE(scan_id,kind,payload_hash));
    CREATE INDEX IF NOT EXISTS scan_journal_dates ON scan_journal(mode,as_of,captured_at);
    CREATE INDEX IF NOT EXISTS bars_dates ON bars(mode,trade_date,security_id);
    CREATE INDEX IF NOT EXISTS bars_security_mode ON bars(security_id,mode,trade_date);
    CREATE TABLE IF NOT EXISTS scans (id TEXT PRIMARY KEY, as_of TEXT, mode TEXT, version TEXT, manifest TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS scan_settings (scan_id TEXT PRIMARY KEY,payload TEXT);
    CREATE TABLE IF NOT EXISTS signals (scan_id TEXT, security_id TEXT, payload TEXT, PRIMARY KEY(scan_id,security_id));
    CREATE TABLE IF NOT EXISTS watchlists (id INTEGER PRIMARY KEY, name TEXT UNIQUE, position INTEGER);
    CREATE TABLE IF NOT EXISTS watchlist_items (list_id INTEGER, security_id TEXT, position INTEGER, PRIMARY KEY(list_id,security_id));
    CREATE TABLE IF NOT EXISTS watch_context (security_id TEXT PRIMARY KEY,added_at TEXT,category TEXT,reason TEXT,snapshot TEXT,updated_at TEXT);
    CREATE INDEX IF NOT EXISTS signals_security ON signals(security_id,scan_id);
    CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, security_id TEXT, body TEXT, created_at TEXT, price_date TEXT, signal_id TEXT);
    CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, kind TEXT, status TEXT, payload TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS source_records (id TEXT PRIMARY KEY, source TEXT, dataset TEXT, fetched_at TEXT, payload_path TEXT, sha256 TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS decisions (id INTEGER PRIMARY KEY, security_id TEXT, action TEXT, reason TEXT, payload TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, payload TEXT);
    CREATE TABLE IF NOT EXISTS fact_versions (dataset TEXT, security_id TEXT, period TEXT, mode TEXT, revision INTEGER, available_at TEXT, raw_sha256 TEXT, payload TEXT, PRIMARY KEY(dataset,security_id,period,mode,revision));
    """)
    db.commit()
    return db


def put_json(db, table, keys, values, payload):
    import hashlib
    from datetime import datetime
    from zoneinfo import ZoneInfo
    stamp=datetime.now(ZoneInfo("Asia/Taipei")).isoformat()
    raw=json.dumps(payload,ensure_ascii=False,sort_keys=True)
    digest=hashlib.sha256(raw.encode()).hexdigest()
    old=db.execute("SELECT revision,raw_sha256 FROM fact_versions WHERE dataset=? AND security_id=? AND period=? AND mode=? ORDER BY revision DESC LIMIT 1",(table,values[0],values[1],values[2])).fetchone()
    if old and old[1]==digest:return
    revision=old[0]+1 if old else 1
    published=payload.get("available_at") or payload.get("published_at") or (str(values[1])+"T18:30:00+08:00" if table=="bars" else stamp)
    available=max(stamp,published) if old else published
    record_id=f"{values[2]}:{table}:{values[0]}:{values[1]}:{revision}"
    flags=payload.get("quality_flags",["SYNTHETIC"] if values[2]=="demo" else ["USER_IMPORTED_UNVERIFIED"])
    payload={**payload,"source_record_id":record_id,"raw_sha256":digest,"revision_id":revision,"ingested_at":stamp,"first_seen_at":stamp,"quality_flags":flags,"version_available_at":available}
    db.execute("INSERT INTO fact_versions VALUES (?,?,?,?,?,?,?,?)",(table,values[0],values[1],values[2],revision,available,digest,json.dumps(payload,ensure_ascii=False)))
    cols = ",".join(keys) + ",payload"
    marks = ",".join("?" for _ in range(len(keys)+1))
    db.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})", (*values,json.dumps(payload,ensure_ascii=False)))


def rows(db, table, security_id, mode="demo", as_of=None, limit=None):
    date_key = {"bars":"trade_date","months":"month","financials":"period"}[table]
    # Historical queries select the version visible then, never today's correction.
    has_versions=db.execute("SELECT 1 FROM fact_versions WHERE dataset=? AND security_id=? AND mode=? LIMIT 1",(table,security_id,mode)).fetchone()
    if has_versions:
        cutoff=(as_of+"T20:30:00+08:00") if as_of else "9999-12-31T23:59:59+08:00"
        where='dataset=? AND security_id=? AND mode=? AND available_at<=?';args=[table,security_id,mode,cutoff]
        if table=='bars' and as_of:where+=' AND period<=?';args.append(as_of)
        if table=='bars' and limit is not None:
            selected=db.execute('SELECT DISTINCT period FROM fact_versions WHERE '+where+' ORDER BY period DESC LIMIT ?',[*args,limit]).fetchall()
            if not selected:return []
            where+=' AND period>=?';args.append(selected[-1][0])
        records=db.execute('SELECT period,payload,revision FROM fact_versions WHERE '+where+' ORDER BY period,revision',args)
        latest={}
        for r in records:
            if table=="bars" and as_of and r[0]>as_of:continue
            latest[r[0]]=json.loads(r[1])
        return [latest[k] for k in sorted(latest)]
    sql = f"SELECT payload FROM {table} WHERE security_id=? AND mode=?"
    args = [security_id,mode]
    if as_of:
        sql += f" AND {date_key}<=?"
        args.append(as_of if table == "bars" else as_of[:7].replace("-", "") if table == "months" else as_of)
    if table=='bars' and limit is not None:
        sql+=' ORDER BY trade_date DESC LIMIT ?';args.append(limit)
        return list(reversed([json.loads(r[0]) for r in db.execute(sql,args)]))
    sql += f" ORDER BY {date_key}"
    return [json.loads(r[0]) for r in db.execute(sql,args)]
