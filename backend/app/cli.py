"""Local operations. LIVE ingestion stores raw snapshots until source contracts pass."""
import argparse
import csv
import json
import sqlite3
import sys
import time
from pathlib import Path
from .adapters import REGISTRY, fetch
from .demo import seed
from .service import do_scan
from .storage import DATA_DIR, connect, put_json


def doctor(db):
    results={"data_dir":{"status":"OK" if DATA_DIR.exists() and DATA_DIR.is_dir() else "BLOCKED","path":str(DATA_DIR)},"sqlite":{"status":"OK" if sqlite3.sqlite_version_info>=(3,35) else "BLOCKED","version":sqlite3.sqlite_version}}
    for name,entry in REGISTRY.items():
        if entry["mapping"]!="UNVERIFIED":
            try:
                result=fetch(db,name)
                results[name]={"status":"OK","history_support":False,"snapshot":result}
            except Exception as exc:results[name]={"status":"SCHEMA_CHANGED" if "SCHEMA_CHANGED" in str(exc) else "BLOCKED","error":str(exc)}
            time.sleep(2)
        else:results[name]={"status":"BLOCKED","history_support":entry["history"],"note":"欄位、單位與歷史契約未驗證；不宣告已支援"}
    print(json.dumps(results,ensure_ascii=False,indent=2))


def ingest(db,args):
    if args.mode!="live": raise ValueError("ingest 只接受 --mode live")
    selected=[args.source] if args.source else list(REGISTRY)
    for i,source in enumerate(selected,1):
        print(f"[{i}/{len(selected)}] {source}",flush=True)
        try: print(json.dumps(fetch(db,source),ensure_ascii=False),flush=True)
        except Exception as exc: print(json.dumps({"source":source,"status":"BLOCKED","error":str(exc)},ensure_ascii=False),flush=True)
        if i<len(selected): time.sleep(2)
    print("完整歷史下載：python -m app.cli download --price-months 8 --revenue-months 36")


FIELDS={
 "prices":["market","symbol","trade_date","open","high","low","close","volume_shares","turnover_ntd","reference_price","trading_status","source_url"],
 "revenues":["market","symbol","revenue_month","revenue_ntd","published_at","source_url"],
 "financials":["market","symbol","period_end","fiscal_year","quarter","operating_profit","operating_margin","operating_cash_flow","published_at","source_url"],
}


def import_csv(db,dataset,file):
    if dataset not in FIELDS: raise ValueError(f"dataset 必須為 {', '.join(FIELDS)}")
    with Path(file).open(newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f)
        missing=set(FIELDS[dataset])-set(reader.fieldnames or [])
        if missing: raise ValueError(f"缺少欄位：{', '.join(sorted(missing))}")
        count=0
        for r in reader:
            sid=f"{r['market']}:{r['symbol']}"
            db.execute("INSERT OR IGNORE INTO securities VALUES (?,?,?,?,?,?,?)",(sid,r["market"],r["symbol"],r["symbol"],"待補","COMMON","live"))
            if dataset=="prices":
                obj={"date":r["trade_date"],"open":float(r["open"]),"high":float(r["high"]),"low":float(r["low"]),"close":float(r["close"]),"volume":int(r["volume_shares"]),"turnover":float(r["turnover_ntd"]),"reference_price":float(r["reference_price"]) if r["reference_price"] else None,"status":r["trading_status"],"source":r["source_url"]}
                if not(obj["low"]<=min(obj["open"],obj["close"])<=max(obj["open"],obj["close"])<=obj["high"]) or obj["volume"]<0: raise ValueError(f"OHLC 或成交量異常：{sid} {obj['date']}")
                put_json(db,"bars",["security_id","trade_date","mode"],[sid,obj["date"],"live"],obj)
            elif dataset=="revenues":
                obj={"month":r["revenue_month"],"revenue":int(r["revenue_ntd"]),"published_at":r["published_at"] or None,"source":r["source_url"]}
                put_json(db,"months",["security_id","month","mode"],[sid,obj["month"],"live"],obj)
            else:
                obj={"period":r["period_end"],"year":int(r["fiscal_year"]),"quarter":int(r["quarter"]),"op":int(r["operating_profit"]),"opm":float(r["operating_margin"]),"cashflow":int(r["operating_cash_flow"]) if r["operating_cash_flow"] else None,"available_at":r["published_at"] or "9999-12-31T23:59:59+08:00","source":r["source_url"]}
                put_json(db,"financials",["security_id","period","mode"],[sid,obj["period"],"live"],obj)
            count+=1
    db.commit(); print(json.dumps({"dataset":dataset,"imported":count,"mode":"LIVE","warning":"CSV 來源及歷史完整性由使用者提供；缺同市場指數與公告仍阻擋完整訊號"},ensure_ascii=False))


def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("doctor"); a=sub.add_parser("ingest");a.add_argument("--mode",default="live");a.add_argument("--lookback-months",type=int,default=36);a.add_argument("--source")
    s=sub.add_parser("scan");s.add_argument("--as-of",default="latest");s.add_argument("--mode",default="demo")
    c=sub.add_parser("import-csv");c.add_argument("--dataset",required=True);c.add_argument("--file",required=True)
    d=sub.add_parser('download');d.add_argument('--price-months',type=int,default=8);d.add_argument('--revenue-months',type=int,default=36)
    sub.add_parser("worker");sub.add_parser("backup")
    args=p.parse_args();db=connect();seed(db)
    try:
        if args.cmd=="doctor": doctor(db)
        elif args.cmd=="ingest": ingest(db,args)
        elif args.cmd=="scan":
            result=do_scan(db,args.mode,args.as_of)
            print(json.dumps({k:v for k,v in result.items() if k!="items"},ensure_ascii=False,indent=2))
        elif args.cmd=="import-csv": import_csv(db,args.dataset,args.file)
        elif args.cmd=='download':
            from .history import run_download
            def progress(value):
                if value.get('completed',0)%10==0:print(json.dumps(value,ensure_ascii=False),flush=True)
            result=run_download(db,args.price_months,args.revenue_months,progress)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            if result['status']!='COMPLETED':sys.exit(1)
        elif args.cmd=='backup':
            from datetime import datetime
            target=DATA_DIR/'backups'/('stockyao-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.sqlite3')
            target.parent.mkdir(parents=True,exist_ok=True)
            dest=sqlite3.connect(target);db.backup(dest);dest.close()
            print(str(target))
        elif args.cmd=="worker":
            print("Worker ready. Scheduled LIVE publishing disabled until source contracts are validated.",flush=True)
            while True: time.sleep(3600)
    except Exception as exc:
        print(f"ERROR: {exc}",file=sys.stderr);sys.exit(1)
    finally:db.close()

if __name__=="__main__":main()
