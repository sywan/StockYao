import csv
import hashlib
import io
import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from .core import CONFIG, VERSION, evaluate, manifest_hash
from .storage import rows

TZ=ZoneInfo("Asia/Taipei")


def now(): return datetime.now(TZ).isoformat()


def envelope(data, mode="demo", as_of=None, warnings=None, quality=None):
    return {"data":data,"as_of":as_of,"data_mode":mode.upper(),"quality_status":quality or ("DEMO" if mode=="demo" else "PARTIAL"),"warnings":warnings or [],"request_id":str(uuid.uuid4())}


def security(db, sid, mode=None):
    r=db.execute("SELECT * FROM securities WHERE id=?",(sid,)).fetchone()
    return dict(r) if r and (mode is None or r['mode']==mode) else None


def latest_date(db, mode):
    r=db.execute("SELECT MAX(trade_date) FROM bars WHERE mode=? AND security_id IN (SELECT id FROM securities WHERE instrument_type='COMMON')",(mode,)).fetchone()
    return r[0] if r else None


def material(db, sid, mode, as_of, current=False,bar_limit=None):
    sec=security(db,sid,mode)
    bars=[b for b in rows(db,"bars",sid,mode,None if current else as_of,limit=bar_limit) if b['date']<=as_of]
    cutoff=as_of+"T20:30:00+08:00"
    def visible(stamp):
        if not stamp:return False
        if len(stamp)==10:return stamp<as_of
        return stamp<=cutoff
    months=[m for m in rows(db,"months",sid,mode,None if current else as_of) if (current or visible(m.get("published_at"))) and m['month']<=as_of[:7].replace('-','')]
    financials=[f for f in rows(db,"financials",sid,mode,None if current else as_of) if current or visible(f.get("available_at"))]
    benchmark={r[0]:r[1] for r in db.execute("SELECT trade_date,close FROM benchmarks WHERE market=? AND mode=? AND trade_date<=? ORDER BY trade_date",(sec["market"],mode,as_of))} if sec else {}
    # Relative strength requires the same sessions, including suspensions / listing gaps.
    bench=[benchmark[b['date']] for b in bars] if bars and all(b['date'] in benchmark for b in bars) else []
    return sec,bars,months,financials,bench


def do_scan(db, mode="demo", as_of="latest", *, persist=True,settings_override=None,radar_override=None,lifecycle_override=None):
    current=as_of=="latest" and mode=="live"
    as_of=latest_date(db,mode) if as_of=="latest" else as_of
    if not as_of: raise ValueError("沒有可掃描的日價量；請先匯入或採集資料")
    from .criteria import effective
    settings=settings_override or effective(db);conf={**settings["config"]};rule_version=conf["version"]
    from .radar import settings as radar_settings
    radar_config=radar_override or radar_settings(db)
    from .lifecycle import settings as lifecycle_settings
    lifecycle_config=lifecycle_override or lifecycle_settings(db)
    if conf.get('signal_mode')=='price_first':conf.update(include_radar=True,radar_settings=radar_config['values'],radar_version=radar_config['version'],lifecycle_settings=lifecycle_config['values'],lifecycle_version=lifecycle_config['version'])
    manifest=[]
    results=[]
    for row in db.execute("SELECT * FROM securities WHERE mode=? AND instrument_type='COMMON' ORDER BY id",(mode,)):
        sec,bars,months,financials,bench=material(db,row["id"],mode,as_of,current=current,bar_limit=300 if conf.get("signal_mode")=="price_first" else None)
        if not bars: continue
        result=evaluate(sec,bars,months,financials,bench,config=conf)
        if mode=='live' and bars[-1]['date']!=as_of and result.get('research'):
            result['research']['state']='STALE'
            if result.get('radar'):result['radar'].update(stage='STALE',label='行情待更新')
            if result.get('lifecycle'):
                result['lifecycle']['preparation'].update(state='STALE',label='行情待更新')
                result['lifecycle']['continuation'].update(state='STALE',label='行情待更新')
        if conf.get("signal_mode")!="price_first" and not result["strategies"] and len(bars)>130 and bars[-1].get('status')=='NORMAL' and sec.get('industry')!='金融保險':
            for lag in range(1,min(11,len(bars)-120)):
                _,old_bars,old_months,old_financials,old_bench=material(db,row["id"],mode,bars[-lag-1]["date"])
                old=evaluate(sec,old_bars,old_months,old_financials,old_bench,config=conf)
                if old["strategies"] and old.get("B") is not None:
                    later=bars[-lag:]
                    below=any(x["close"]<old["S"] for x in later if old.get("S") is not None) or any(later[j]["close"]<old["B"] and later[j-1]["close"]<old["B"] for j in range(1,len(later)))
                    if below:
                        result.update({"state":"INVALIDATED","strategies":old["strategies"],"B":old["B"],"S":old["S"],"ATR14":old["ATR14"],"reason":"先前突破後連續兩日收於突破位下方或跌破失效位","first_signal_date":bars[-lag-1]["date"]})
                    break
        result.update({"security_id":sec["id"],"symbol":sec["symbol"],"name":sec["name"],"market":sec["market"],"industry":sec["industry"],"close":bars[-1]["close"],"trade_date":bars[-1]["date"],"source":"SYNTHETIC_DEMO" if mode=="demo" else bars[-1].get("source"),"first_signal_date":result.get("first_signal_date") or (as_of if result["strategies"] else None)})
        if result["state"]=="TRIGGERED":
            result["review"] = review(db,result,financials)
            result["state"] = result["review"]["state"]
        results.append(result)
        manifest.append(manifest_hash([sec,bars,months,financials,bench],conf))
    mh=manifest_hash(manifest,conf,"research_visibility_v2_recent_price_context")
    scan_id=hashlib.sha256(f"{mode}|{as_of}|{rule_version}|{mh}".encode()).hexdigest()[:16]
    summary={"scanned":len(results),"numeric_evaluated":sum(bool(x.get('research')) for x in results),"research_triggered":sum(x.get('research',{}).get('state')=='TRIGGERED' for x in results),"research_watch":sum(x.get('research',{}).get('state')=='WATCH' for x in results),"missing_trading_status":sum('交易狀態' in x.get('missing',[]) for x in results),"short_history":sum(any('日價量' in m for m in x.get('missing',[])) for x in results)}
    output={"scan_id":scan_id,"as_of":as_of,"strategy_version":rule_version,"manifest_hash":mh,"items":results,"criteria":settings,"radar_criteria":radar_config,"lifecycle_criteria":lifecycle_config,"analysis_summary":summary,"counts":{k:sum(x["state"]==k for x in results) for k in ["EXCLUDED","INSUFFICIENT_DATA","WATCH","TRIGGERED","REVIEW_PENDING","REVIEW_READY","EXPIRED","INVALIDATED"]}}
    if persist:
        db.execute("INSERT OR REPLACE INTO scans VALUES (?,?,?,?,?,?)",(scan_id,as_of,mode,rule_version,mh,now()))
        db.execute("INSERT OR REPLACE INTO scan_settings VALUES (?,?)",(scan_id,json.dumps({**settings,"radar_criteria":radar_config,"lifecycle_criteria":lifecycle_config},ensure_ascii=False)))
        for r in results:
            db.execute("INSERT OR REPLACE INTO signals VALUES (?,?,?)",(scan_id,r["security_id"],json.dumps(r,ensure_ascii=False)))
        from .journal import capture
        capture(db,output,mode)
        db.commit()
    return output


def review(db, signal, financials):
    cashflows=[f.get("cashflow") for f in financials[-4:]]
    checks=[
        {"name":"最新季營業利益正值","result":"PASS" if financials and financials[-1]["op"]>0 else "FAIL" if financials else "UNKNOWN","value":financials[-1]["op"] if financials else None},
        {"name":"最近四季營業現金流", "result":"PASS" if len(cashflows)==4 and all(x is not None for x in cashflows) and sum(cashflows)>0 else "UNKNOWN", "value":sum(cashflows) if len(cashflows)==4 and all(x is not None for x in cashflows) else None},
        {"name":"公告風險檢查", "result":"UNKNOWN", "value":None},
        {"name":"財報一次性損益與負債異常", "result":"UNKNOWN", "value":None},
        {"name":"進場位置", "result":"PASS" if signal["S"] is not None and signal["S"]<signal["close"] and (signal["close"]-signal["S"])/signal["close"]<=.10 else "FAIL", "value":signal["S"]},
    ]
    state="REVIEW_PENDING" if any(c["result"]=="UNKNOWN" for c in checks) else "REVIEW_READY" if all(c["result"]=="PASS" for c in checks) else "EXCLUDED"
    return {"state":state,"checks":checks,"summary":"第一層條件通過；公告與財務風險資料未完整，保留人工審查。"}


def period_key(day,timeframe):
    d=datetime.fromisoformat(day).date()
    if timeframe=='1w':return f'{d.isocalendar().year}-W{d.isocalendar().week:02}'
    if timeframe=='1mo':return day[:7]
    if timeframe=='3mo':return f'{d.year}-Q{(d.month-1)//3+1}'
    if timeframe=='1y':return str(d.year)
    return day


def aggregate(bars,timeframe):
    if timeframe=='1d':return bars
    groups={}
    for b in bars:
        key=period_key(b['date'],timeframe)
        if key not in groups:
            groups[key]={**b,'period':key,'period_start':b['date'],'sessions':1,'turnover':b.get('turnover',0)}
        else:
            g=groups[key];g['high']=max(g['high'],b['high']);g['low']=min(g['low'],b['low'])
            g['close']=b['close'];g['volume']+=b['volume'];g['turnover']+=b.get('turnover',0)
            g['date']=b['date'];g['sessions']+=1
    return list(groups.values())


def chart_bars(bars,timeframe):
    result=aggregate(bars,timeframe)
    for i,b in enumerate(result):
        for n in [5,10,20,60,120]:
            b[f"sma{n}"]=sum(x["close"] for x in result[i-n+1:i+1])/n if i>=n-1 else None
    return result


def export_signals(items):
    out=io.StringIO(); writer=csv.writer(out)
    writer.writerow(["security_id","name","state","strategies","trade_date","close","r3_yoy","rvol","B","S","reason"])
    for x in items: writer.writerow([x.get(k) if k!="strategies" else "+".join(x.get(k,[])) for k in ["security_id","name","state","strategies","trade_date","close","r3_yoy","rvol","B","S","reason"]])
    return out.getvalue()
