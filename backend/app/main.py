import json
import uuid
import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from fastapi.responses import PlainTextResponse, FileResponse
from pydantic import BaseModel
from .storage import connect, rows
from .demo import seed
from .service import envelope, security, material, latest_date, do_scan, chart_bars, export_signals, now
from .adapters import REGISTRY, fetch
from .core import r3_yoy


@asynccontextmanager
async def lifespan(app):
    db=connect(); seed(db)
    from .normalization import refresh_industry_labels
    refresh_industry_labels(db)
    from .journal import migrate_legacy
    migrate_legacy(db)
    db.execute("UPDATE jobs SET status='INTERRUPTED' WHERE kind IN ('download','etf_download','company_refresh','daily_update','institution_history','journal_rebuild') AND status='RUNNING'")
    db.commit();db.close()
    yield


from .release import APP_VERSION, RELEASE_DATE, CHANGES
app=FastAPI(title="Stock Yao Scout API",version=APP_VERSION,lifespan=lifespan)


class ScanIn(BaseModel):
    as_of:str="latest"
    strategy_version:str|None=None
    mode:str="demo"


class JobIn(BaseModel):
    source:str
    dataset:str|None=None
    start:str|None=None
    end:str|None=None
    mode:str="live"

class HistoryRangeIn(BaseModel):
    start:str
    end:str
    datasets:list[str]=['prices']
    only_missing:bool=False


class DownloadIn(BaseModel):
    price_months:int=8
    revenue_months:int=36


class ReviewIn(BaseModel): signal_id:str
class WatchlistIn(BaseModel): name:str
class ItemIn(BaseModel): security_id:str; scan_id:str|None=None
class WatchContextIn(BaseModel): category:str="未註記"; reason:str=""
class NoteIn(BaseModel): security_id:str; body:str; signal_id:str|None=None; price_date:str|None=None
class BacktestIn(BaseModel): start:str|None=None; end:str|None=None; strategy_version:str|None=None; mode:str="demo"; slippage_bps:int=10
class DecisionIn(BaseModel): security_id:str; action:str; reason:str; equity:float=1000000; entry_price:float|None=None; signal_id:str|None=None
class ListUpdate(BaseModel): name:str|None=None; position:int|None=None
class ItemOrder(BaseModel): security_ids:list[str]
class PreferenceIn(BaseModel): value:dict


@app.get("/health")
def health(): return {"status":"OK","service":"Stock Yao Scout","time":now()}


@app.get('/api/history/coverage')
def history_coverage(mode:str='live',start:str|None=None,end:str|None=None):
    from .history_coverage import coverage
    if mode not in ['live','demo']:raise HTTPException(422,'不支援資料模式')
    db=connect()
    try:result=coverage(db,mode,start,end)
    except ValueError as exc:raise HTTPException(422,str(exc))
    finally:db.close()
    return envelope(result,mode)


@app.get("/api/data-health")
def data_health(mode:str="demo"):
    db=connect(); date=latest_date(db,mode)
    total=db.execute("SELECT COUNT(*) FROM securities WHERE mode=? AND instrument_type='COMMON'",(mode,)).fetchone()[0]
    with_price=db.execute("SELECT COUNT(DISTINCT security_id) FROM bars WHERE mode=? AND trade_date=? AND security_id IN (SELECT id FROM securities WHERE instrument_type='COMMON')",(mode,date)).fetchone()[0] if date else 0
    history=db.execute("SELECT COUNT(*),MIN(trade_date),MAX(trade_date) FROM bars WHERE mode=? AND security_id IN (SELECT id FROM securities WHERE instrument_type='COMMON')",(mode,)).fetchone()
    ready=db.execute("SELECT COUNT(*) FROM (SELECT security_id FROM bars WHERE mode=? AND security_id IN (SELECT id FROM securities WHERE instrument_type='COMMON') GROUP BY security_id HAVING COUNT(*)>=121)",(mode,)).fetchone()[0]
    revenue=db.execute('SELECT COUNT(*),COUNT(DISTINCT security_id),MIN(month),MAX(month) FROM months WHERE mode=?',(mode,)).fetchone()
    revenue_ready=db.execute('SELECT COUNT(*) FROM (SELECT security_id FROM months WHERE mode=? GROUP BY security_id HAVING COUNT(*)>=15)',(mode,)).fetchone()[0]
    coverage_gaps=[]
    for sec in db.execute("SELECT id,symbol,name FROM securities WHERE mode=? AND instrument_type='COMMON' ORDER BY symbol",(mode,)).fetchall():
        stats=db.execute('SELECT COUNT(*),MAX(trade_date) FROM bars WHERE security_id=? AND mode=?',(sec['id'],mode)).fetchone()
        if stats[0]<121 or stats[1]!=date:
            coverage_gaps.append({**dict(sec),'bar_days':stats[0],'last_price_date':stats[1],'issues':(['不足 121 日日線'] if stats[0]<121 else [])+(['最新交易日無行情，原因待來源核對'] if stats[1]!=date else [])})
    gaps=[] if mode=="demo" else ["原始行情尚未套用除權息調整；交易狀態與參考價待補", "營收與財報原始公告時刻缺失，僅供目前研究，歷史回放不使用未證實的公告時間", "單季營益由同年累計值相減；缺上一季不推算；歷史現金流與公告仍待補"]
    sources={}
    for name,entry in REGISTRY.items():
        record=db.execute("SELECT fetched_at,status FROM source_records WHERE source=? ORDER BY fetched_at DESC LIMIT 1",(name,)).fetchone()
        sources[name]={**entry,"last_fetched_at":record[0] if record else None,"last_status":record[1] if record else "NOT_FETCHED"}
    for name,url in {
        'twse_institutional_history':'https://www.twse.com.tw/rwd/zh/fund/T86',
        'tpex_institutional_history':'https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade',
        'twse_history':'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX',
        'tpex_history':'https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes',
        'tpex_index_history':'https://www.tpex.org.tw/www/zh-tw/indexInfo/inx',
        'twse_revenue_history':'https://mopsov.twse.com.tw/nas/t21/sii/',
        'tpex_revenue_history':'https://mopsov.twse.com.tw/nas/t21/otc/',
        'twse_income_history':'https://mopsov.twse.com.tw/mops/web/ajax_t163sb04',
        'tpex_income_history':'https://mopsov.twse.com.tw/mops/web/ajax_t163sb04',
    }.items():
        record=db.execute('SELECT fetched_at,status FROM source_records WHERE source=? ORDER BY fetched_at DESC LIMIT 1',(name,)).fetchone()
        sources[name]={'url':url,'mapping':'FIXTURE_VERIFIED_HISTORY','history':True,'last_fetched_at':record[0] if record else None,'last_status':record[1] if record else 'NOT_FETCHED'}
    from datetime import date as Date
    stale=not date or (Date.fromisoformat(now()[:10])-Date.fromisoformat(date)).days>4
    result={"last_complete_trade_date":date,"securities":total,"with_price":with_price,"coverage":with_price/total if total else None,"quote_type":"EOD","market_timestamp":date,"received_at":None,"source_name":"SYNTHETIC_DEMO" if mode=="demo" else "OFFICIAL_SNAPSHOT_OR_CSV","stale":stale,"gaps":gaps,"sources":sources,"history":{"bars":history[0],"from":history[1],"to":history[2],"with_121_days":ready},"revenues":{"records":revenue[0],"securities":revenue[1],"from":revenue[2],"to":revenue[3],"with_15_months":revenue_ready}}
    from .daily import market_dates
    result['markets']=market_dates(db) if mode=='live' else []
    result['latest_available_trade_date']=date
    dates=[m['date'] for m in result['markets']]
    result['last_complete_trade_date']=date if mode=='demo' else (min(dates) if dates and all(dates) else None)
    result['coverage_gaps']=coverage_gaps
    result['universe_note']='本版掃描上市、上櫃普通股；ETF 請切換至獨立 ETF 研究；權證、興櫃與 TDR 不在策略範圍。金融股可搜尋；原規格排除金融業營運策略，短線模式僅以價量研究。公司有資料不代表通過選股條件。'
    db.close(); return envelope(result,mode,date,gaps,"DEMO" if mode=="demo" else "PARTIAL")


@app.get("/api/securities")
def securities(q:str="",mode:str="demo",instrument_type:str|None=None):
    from .search import search_securities
    db=connect(); records=search_securities(db,q,mode,instrument_type); db.close()
    return envelope(records,mode)


@app.post("/api/scans")
def scan(body:ScanIn):
    if body.mode not in ["demo","live"]: raise HTTPException(422,"mode 必須為 demo 或 live")
    if body.strategy_version not in [None,"A_B_C_v0.1","PV_SHORT_v1"]: raise HTTPException(409,"策略版本不存在")
    db=connect()
    try:
        from .criteria import effective
        if body.strategy_version and body.strategy_version!=effective(db)["config"]["version"]:raise HTTPException(409,"指定版本與目前訊號模式不符，請先調整設定")
        result=do_scan(db,body.mode,body.as_of)
    except ValueError as exc: raise HTTPException(409,str(exc))
    finally: db.close()
    return envelope({k:v for k,v in result.items() if k!="items"},body.mode,result["as_of"],quality="DEMO" if body.mode=="demo" else "PARTIAL")


@app.get("/api/signals")
def signals(scan_id:str|None=None,strategy:str|None=None,state:str|None=None,mode:str="demo"):
    db=connect()
    if not scan_id:
        existing=db.execute("SELECT id FROM scans WHERE mode=? ORDER BY created_at DESC LIMIT 1",(mode,)).fetchone()
        scan_id=existing[0] if existing else do_scan(db,mode)["scan_id"]
    scan_row=db.execute("SELECT * FROM scans WHERE id=?",(scan_id,)).fetchone()
    if not scan_row: raise HTTPException(404,"掃描不存在")
    items=[json.loads(r[0]) for r in db.execute("SELECT payload FROM signals WHERE scan_id=?",(scan_id,))]
    if strategy: items=[x for x in items if strategy in x["strategies"]]
    if state: items=[x for x in items if x["state"]==state]
    items.sort(key=lambda x:(0 if x["strategies"] else 1,x.get("extension") if x.get("extension") is not None else 99,-(x.get("rs20") or 0),x["security_id"]))
    db.close(); return envelope({"scan_id":scan_id,"items":items},scan_row["mode"],scan_row["as_of"],quality="DEMO" if scan_row["mode"]=="demo" else "PARTIAL")


@app.get("/api/securities/{sid}/snapshot")
def snapshot(sid:str,mode:str="demo",as_of:str|None=None):
    db=connect(); sec,bars,_,_,_=material(db,sid,mode,as_of or latest_date(db,mode) or "9999-12-31",current=as_of is None and mode=="live")
    if not sec: raise HTTPException(404,"股票不存在")
    bar=bars[-1] if bars else None
    from datetime import date as Date
    stale=not bar or (Date.fromisoformat(now()[:10])-Date.fromisoformat(bar['date'])).days>4
    result={"security":sec,"bar":bar,"quote_type":"EOD","market_timestamp":bar["date"] if bar else None,"received_at":None,"source_name":bar.get("source") if bar else None,"stale":stale,"change":bar["close"]-bar["reference_price"] if bar and bar.get("reference_price") is not None else None,"change_pct":bar["close"]/bar["reference_price"]-1 if bar and bar.get("reference_price") else None,"history_days":len(bars),"previous_close":bars[-2]["close"] if len(bars)>1 else None,"previous_close_date":bars[-2]["date"] if len(bars)>1 else None}
    db.close(); return envelope(result,mode,bar["date"] if bar else None,["缺官方參考價"] if bar and bar.get("reference_price") is None else [])


@app.get("/api/securities/{sid}/bars")
def bars(sid:str,timeframe:str="1d",from_date:str|None=Query(None,alias="from"),to:str|None=None,as_of:str|None=None,adjustment:str="raw",mode:str="demo"):
    if timeframe not in ["1d","1w","1mo","3mo","1y"]: raise HTTPException(422,"不支援週期")
    if adjustment!="raw": raise HTTPException(409,"尚無可驗證的調整因子")
    db=connect()
    if not security(db,sid,mode): raise HTTPException(404,"股票不存在")
    cutoff=min(x for x in [as_of,to] if x) if as_of or to else None
    values=rows(db,"bars",sid,mode,cutoff)
    if from_date: values=[x for x in values if x["date"]>=from_date]
    result=chart_bars(values,timeframe)
    db.close(); return envelope({"items":result,"timeframe":timeframe,"adjustment":"raw","price_unit":"TWD","volume_unit":"shares"},mode,cutoff or (result[-1]["date"] if result else None))


@app.get("/api/securities/{sid}/fundamentals")
def fundamentals(sid:str,mode:str="demo",as_of:str|None=None):
    db=connect(); cutoff=as_of or latest_date(db,mode) or "9999-12-31"
    sec,_,months,financials,_=material(db,sid,mode,cutoff,current=as_of is None and mode=="live")
    if not sec: raise HTTPException(404,"股票不存在")
    from .history import setup
    setup(db)
    income=[json.loads(r[0]) for r in db.execute('SELECT payload FROM income_snapshots WHERE security_id=? ORDER BY period',(sid,))] if mode=='live' and as_of is None else []
    db.close(); return envelope({"months":months,"financials":financials,"income_snapshots":income,"r3_yoy":r3_yoy(months),"knowledge_basis":"CURRENT_FIRST_SEEN" if as_of is None else "HISTORICAL_VISIBLE_ONLY"},mode,cutoff,quality='DEMO' if mode=='demo' else 'PARTIAL')


@app.get('/api/securities/{sid}/profile')
def company_profile(sid:str,mode:str='live',as_of:str|None=None):
    from .company import profile
    db=connect()
    try:result=profile(db,sid,mode,as_of)
    finally:db.close()
    if not result:raise HTTPException(404,'股票不存在')
    return envelope(result,mode,result['as_of'])


@app.get('/api/securities/{sid}/institutional')
def institutional(sid:str,mode:str='demo',as_of:str|None=None,limit:int|None=Query(None,ge=1,le=5000),timeframe:str='1d'):
    from .company import institutional as read_institutional
    db=connect()
    try:
        if not security(db,sid,mode):raise HTTPException(404,'股票不存在')
        if timeframe not in ['1d','1w','1mo','3mo','1y']:raise HTTPException(422,'不支援法人週期')
        result=read_institutional(db,sid,mode,as_of,limit,timeframe)
    finally:db.close()
    return envelope(result,mode,result.get('latest_date'))


@app.get("/api/securities/{sid}/announcements")
def announcements(sid:str,mode:str="demo",as_of:str|None=None):
    data=security_research(sid,mode,as_of)['data']
    return envelope({'items':data['announcements'],'note':data['note']},mode)


@app.get("/api/securities/{sid}/evidence")
def evidence(sid:str,as_of:str|None=None,mode:str="demo"):
    db=connect(); scan=do_scan(db,mode,as_of or "latest")
    item=next((x for x in scan["items"] if x["security_id"]==sid),None)
    if not item: raise HTTPException(404,"無此股票資料")
    db.close(); return envelope(item,mode,scan["as_of"])


@app.post("/api/reviews")
def reviews(body:ReviewIn):
    db=connect(); sid=body.signal_id.split("|")[-1]
    if "|" in body.signal_id:
        record=db.execute("SELECT payload FROM signals WHERE security_id=? AND scan_id=?",(sid,body.signal_id.split("|",1)[0])).fetchone()
    else:record=db.execute("SELECT s.payload FROM signals s JOIN scans r ON r.id=s.scan_id WHERE s.security_id=? ORDER BY r.created_at DESC LIMIT 1",(sid,)).fetchone()
    if not record: raise HTTPException(404,"訊號不存在")
    item=json.loads(record[0]); db.close(); return envelope({"id":body.signal_id,"review":item.get("review"),"state":item["state"]})


@app.get("/api/reviews/{rid}")
def get_review(rid:str): return reviews(ReviewIn(signal_id=rid))


@app.get("/api/watchlists")
def watchlists():
    from .watch_context import read as read_watch_context
    db=connect(); lists=[]
    for r in db.execute("SELECT * FROM watchlists ORDER BY position"):
        x=dict(r); x["items"]=[dict(y) for y in db.execute("SELECT s.* FROM watchlist_items i JOIN securities s ON s.id=i.security_id WHERE i.list_id=? ORDER BY i.position",(r["id"],))]
        if r["id"]==2:
            latest=db.execute("SELECT id,as_of,mode,version FROM scans ORDER BY created_at DESC LIMIT 1").fetchone()
            x["source_scan"]=dict(latest) if latest else None
            if latest:
                ids=[json.loads(a[0])["security_id"] for a in db.execute("SELECT payload FROM signals WHERE scan_id=?",(latest[0],)) if json.loads(a[0])["state"] in ["TRIGGERED","REVIEW_PENDING","REVIEW_READY"]]
                x["items"]=[security(db,sid) for sid in ids]
        if r["id"]==1 or r["id"]>3:
            for item in x["items"]:item["watch_context"]=read_watch_context(db,item["id"])
        lists.append(x)
    db.close(); return envelope(lists)


@app.post("/api/watchlists")
def add_watchlist(body:WatchlistIn):
    db=connect()
    try:
        cur=db.execute("INSERT INTO watchlists(name,position) VALUES (?,(SELECT COALESCE(MAX(position),0)+1 FROM watchlists))",(body.name,)); db.commit(); result={"id":cur.lastrowid,"name":body.name}
    except Exception as exc: raise HTTPException(409,str(exc))
    finally: db.close()
    return envelope(result)


@app.patch("/api/watchlists/{list_id}")
def edit_watchlist(list_id:int,body:ListUpdate):
    db=connect()
    if body.name is not None:db.execute("UPDATE watchlists SET name=? WHERE id=?",(body.name,list_id))
    if body.position is not None:db.execute("UPDATE watchlists SET position=? WHERE id=?",(body.position,list_id))
    db.commit();db.close();return envelope({"updated":True})


@app.delete("/api/watchlists/{list_id}")
def delete_watchlist(list_id:int):
    if list_id<=3:raise HTTPException(409,"保留三種基本清單")
    db=connect();db.execute("DELETE FROM watchlist_items WHERE list_id=?",(list_id,));db.execute("DELETE FROM watchlists WHERE id=?",(list_id,));db.commit();db.close();return envelope({"deleted":True})


@app.patch("/api/watchlists/{list_id}/items")
def order_items(list_id:int,body:ItemOrder):
    db=connect()
    existing={r[0] for r in db.execute("SELECT security_id FROM watchlist_items WHERE list_id=?",(list_id,))}
    if set(body.security_ids)!=existing or len(body.security_ids)!=len(existing):raise HTTPException(422,"排序必須完整包含所有項目且不重複")
    for i,sid in enumerate(body.security_ids):db.execute("UPDATE watchlist_items SET position=? WHERE list_id=? AND security_id=?",(i,list_id,sid))
    db.commit();db.close();return envelope({"updated":True})


@app.post("/api/watchlists/{list_id}/items")
def add_item(list_id:int,body:ItemIn):
    db=connect()
    if not security(db,body.security_id): raise HTTPException(404,"股票不存在")
    if list_id==1 or list_id>3:
        from .watch_context import capture_add
        capture_add(db,body.security_id,body.scan_id)
    db.execute("INSERT OR IGNORE INTO watchlist_items VALUES (?,?,(SELECT COALESCE(MAX(position),0)+1 FROM watchlist_items WHERE list_id=?))",(list_id,body.security_id,list_id)); db.commit(); db.close()
    return envelope({"list_id":list_id,"security_id":body.security_id})


@app.delete("/api/watchlists/{list_id}/items/{sid}")
def remove_item(list_id:int,sid:str):
    db=connect(); db.execute("DELETE FROM watchlist_items WHERE list_id=? AND security_id=?",(list_id,sid)); db.commit(); db.close(); return envelope({"deleted":True})


@app.patch('/api/watchlists/context/{sid}')
def update_watch_context(sid:str,body:WatchContextIn):
    from .watch_context import TAGS,read
    if body.category not in TAGS or len(body.reason)>500:raise HTTPException(422,'請選擇有效觀察類型，理由最多500字')
    db=connect()
    try:
        if not db.execute('SELECT 1 FROM watchlist_items WHERE security_id=? AND (list_id=1 OR list_id>3)',(sid,)).fetchone():raise HTTPException(404,'請先加入手動觀察清單')
        db.execute("INSERT INTO watch_context(security_id,category,reason,updated_at) VALUES (?,?,?,?) ON CONFLICT(security_id) DO UPDATE SET category=excluded.category,reason=excluded.reason,updated_at=excluded.updated_at",(sid,body.category,body.reason.strip(),now()));db.commit()
        return envelope(read(db,sid))
    finally:db.close()


@app.get("/api/notes")
def notes(security_id:str):
    db=connect(); result=[dict(r) for r in db.execute("SELECT * FROM notes WHERE security_id=? ORDER BY id DESC",(security_id,))]; db.close(); return envelope(result)


@app.post("/api/notes")
def add_note(body:NoteIn):
    db=connect(); cur=db.execute("INSERT INTO notes(security_id,body,created_at,price_date,signal_id) VALUES (?,?,?,?,?)",(body.security_id,body.body,now(),body.price_date,body.signal_id)); db.commit(); db.close(); return envelope({"id":cur.lastrowid})


@app.patch("/api/notes/{nid}")
def edit_note(nid:int,body:NoteIn):
    db=connect();db.execute("UPDATE notes SET body=? WHERE id=? AND security_id=?",(body.body,nid,body.security_id));db.commit();db.close();return envelope({"updated":True})


@app.delete("/api/notes/{nid}")
def delete_note(nid:int):
    db=connect();db.execute("DELETE FROM notes WHERE id=?",(nid,));db.commit();db.close();return envelope({"deleted":True})


@app.post("/api/decisions")
def decision(body:DecisionIn):
    if body.action not in ["WATCH","EXCLUDE","PAPER"] or not body.reason.strip():raise HTTPException(422,"需選擇有效動作並填寫理由")
    db=connect()
    if not security(db,body.security_id):raise HTTPException(404,"股票不存在")
    payload=body.model_dump();cur=db.execute("INSERT INTO decisions(security_id,action,reason,payload,created_at) VALUES (?,?,?,?,?)",(body.security_id,body.action,body.reason,json.dumps(payload,ensure_ascii=False),now()))
    if body.action=='WATCH':
        from .watch_context import capture_add
        capture_add(db,body.security_id,body.signal_id.split('|')[0] if body.signal_id else None)
        db.execute("UPDATE watch_context SET reason=? WHERE security_id=? AND reason=''",(body.reason.strip(),body.security_id))
    if body.action in ["WATCH","EXCLUDE"]:db.execute("INSERT OR IGNORE INTO watchlist_items VALUES (?,?,999)",(1 if body.action=="WATCH" else 3,body.security_id))
    db.commit();db.close();return envelope({"id":cur.lastrowid,"recorded":True})


@app.get("/api/preferences/{key}")
def preference(key:str):
    db=connect();r=db.execute("SELECT payload FROM preferences WHERE key=?",(key,)).fetchone();db.close();return envelope(json.loads(r[0]) if r else {})


@app.put("/api/preferences/{key}")
def save_preference(key:str,body:PreferenceIn):
    db=connect();db.execute("INSERT OR REPLACE INTO preferences VALUES (?,?)",(key,json.dumps(body.value)));db.commit();db.close();return envelope(body.value)


def execute_ingestion(jid,source):
    db=connect()
    try:result=fetch(db,source);status=result.get('status','RAW_ONLY')
    except Exception as exc:result={"error":str(exc)};status="BLOCKED"
    db.execute("UPDATE jobs SET status=?,payload=? WHERE id=?",(status,json.dumps(result),jid));db.commit();db.close()


@app.post("/api/ingestion/jobs")
def ingestion(body:JobIn,background_tasks:BackgroundTasks):
    if body.mode!="live": raise HTTPException(422,"採集僅供 LIVE")
    db=connect(); jid=str(uuid.uuid4()); db.execute("INSERT INTO jobs VALUES (?,?,?,?,?)",(jid,"ingestion","RUNNING",json.dumps(body.model_dump()),now())); db.commit()
    db.close();background_tasks.add_task(execute_ingestion,jid,body.source)
    return envelope({"job_id":jid,"status":"RUNNING"},"live",quality="PARTIAL")


@app.get("/api/jobs/{jid}")
def job(jid:str):
    db=connect(); row=db.execute("SELECT * FROM jobs WHERE id=?",(jid,)).fetchone(); db.close()
    if not row: raise HTTPException(404,"任務不存在")
    return envelope(dict(row),"live")


@app.post("/api/backtests")
def backtests(body:BacktestIn):
    from .backtest import run_backtest
    db=connect(); date=latest_date(db,body.mode)
    if not date: raise HTTPException(409,"沒有可回測資料")
    if body.slippage_bps<0 or body.slippage_bps>500:raise HTTPException(422,"滑價參數不合理")
    from .criteria import effective
    if body.strategy_version and body.strategy_version!=effective(db)["config"]["version"]:
        db.close();raise HTTPException(409,"指定版本與目前訊號模式不符")
    result=run_backtest(db,body.mode,body.start,body.end,body.slippage_bps)
    result["id"]=str(uuid.uuid4())
    for bps in [10,30,50]:result["sensitivity"][str(bps)]=result["metrics"] if bps==body.slippage_bps else run_backtest(db,body.mode,body.start,body.end,bps)["metrics"]
    db.execute("INSERT INTO jobs VALUES (?,?,?,?,?)",(result["id"],"backtest","EXPLORATORY",json.dumps(result,ensure_ascii=False),now())); db.commit(); db.close()
    return envelope(result,body.mode,date,quality="EXPLORATORY")


@app.get("/api/backtests/{bid}")
def get_backtest(bid:str):
    db=connect();r=db.execute("SELECT payload FROM jobs WHERE id=? AND kind='backtest'",(bid,)).fetchone();db.close()
    if not r:raise HTTPException(404,"回測不存在")
    result=json.loads(r[0]);return envelope(result,result["mode"],result["as_of"],quality="EXPLORATORY")


@app.get("/api/exports/{scan_id}.csv",response_class=PlainTextResponse)
def export(scan_id:str):
    db=connect(); items=[json.loads(r[0]) for r in db.execute("SELECT payload FROM signals WHERE scan_id=?",(scan_id,))]; db.close()
    if not items: raise HTTPException(404,"掃描不存在")
    return PlainTextResponse(export_signals(items),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":f"attachment; filename=stockyao_{scan_id}.csv"})


def execute_download(jid,price_months,revenue_months):
    from .history import run_download
    db=connect()
    def progress(value):
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(value.get('status','RUNNING'),json.dumps(value,ensure_ascii=False),jid));db.commit()
    try:run_download(db,price_months,revenue_months,progress)
    except Exception as exc:progress({'status':'BLOCKED','error':str(exc)})
    finally:db.close()


@app.post('/api/downloads')
def download(body:DownloadIn,background_tasks:BackgroundTasks):
    if not 1<=body.price_months<=36 or not 1<=body.revenue_months<=60:raise HTTPException(422,'日線範圍 1–36 個月，營收範圍 1–60 個月')
    db=connect()
    existing=db.execute("SELECT id,kind FROM jobs WHERE kind IN ('download','etf_download','daily_update','institution_history') AND status='RUNNING' ORDER BY created_at DESC LIMIT 1").fetchone()
    if existing:
        db.close()
        if existing['kind']!='download':raise HTTPException(409,'ETF 或官方盤後資料更新中，請完成後再補齊歷史')
        return envelope({'job_id':existing[0],'status':'RUNNING'},'live',quality='PARTIAL')
    jid=str(uuid.uuid4());payload={'completed':0,'total':0,'current':'準備下載','errors':[]}
    db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'download','RUNNING',json.dumps(payload),now()));db.commit();db.close()
    background_tasks.add_task(execute_download,jid,body.price_months,body.revenue_months)
    return envelope({'job_id':jid,'status':'RUNNING'},'live',quality='PARTIAL')


@app.post('/api/downloads/range/plan')
def history_range_plan(body:HistoryRangeIn):
    from .history_range import plan
    db=connect()
    try:result=plan(body.start,body.end,body.datasets,db=db,only_missing=body.only_missing)
    except ValueError as exc:raise HTTPException(422,str(exc))
    finally:db.close()
    return envelope({k:v for k,v in result.items() if k!='tasks'},'live')


def execute_history_range(jid,body):
    from .history_range import run
    db=connect()
    def progress(value):
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(value.get('status','RUNNING'),json.dumps(value,ensure_ascii=False),jid));db.commit()
    try:run(db,body.start,body.end,body.datasets,progress,only_missing=body.only_missing)
    except Exception as exc:
        db.rollback();last=db.execute('SELECT payload FROM jobs WHERE id=?',(jid,)).fetchone()
        progress({**(json.loads(last[0]) if last else {}),'status':'BLOCKED','error':str(exc)})
    finally:db.close()


@app.post('/api/downloads/range')
def download_history_range(body:HistoryRangeIn,background_tasks:BackgroundTasks):
    from .history_range import plan
    db=connect()
    try:schedule=plan(body.start,body.end,body.datasets,db=db,only_missing=body.only_missing)
    except ValueError as exc:raise HTTPException(422,str(exc))
    finally:db.close()
    if not schedule['total']:raise HTTPException(422,'選取範圍沒有待補項目；可取消僅補缺漏，重新核對整個區間')
    db=connect()
    try:
        if db.execute("SELECT 1 FROM jobs WHERE kind IN ('download','etf_download','daily_update','institution_history','company_refresh') AND status='RUNNING'").fetchone():raise HTTPException(409,'已有官方資料更新中，請完成後再下載選取區間')
        if not db.execute("SELECT 1 FROM securities WHERE mode='live'").fetchone():raise HTTPException(422,'請先用一鍵下載或ETF下載建立官方證券名單')
        jid=str(uuid.uuid4());payload={k:v for k,v in schedule.items() if k!='tasks'}|{'range_download':True,'completed':0,'current':'準備區間下載','errors':[],'no_data':[],'normalized':0,'cached':0}
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'download','RUNNING',json.dumps(payload,ensure_ascii=False),now()));db.commit()
    finally:db.close()
    background_tasks.add_task(execute_history_range,jid,body)
    return envelope({'job_id':jid,'status':'RUNNING'},'live')


@app.get('/api/downloads/latest')
def latest_download():
    db=connect();row=db.execute("SELECT * FROM jobs WHERE kind='download' ORDER BY created_at DESC LIMIT 1").fetchone();db.close()
    return envelope({**dict(row),'payload':json.loads(row['payload'])} if row else None,'live',quality='PARTIAL')


@app.get('/api/version')
def app_version():
    return envelope({'version':APP_VERSION,'display_version':'V'+APP_VERSION,'released_at':RELEASE_DATE,'changes':CHANGES},'live')


@app.get('/api/distribution')
def distribution():
    from pathlib import Path
    root=Path('/srv/distribution') if Path('/srv/distribution').is_dir() else Path(__file__).resolve().parents[2]/'docs/distribution'
    manifest=root/'release.json'
    value=json.loads(manifest.read_text()) if manifest.is_file() else {'version':APP_VERSION,'manifest_url':'https://sywan.github.io/StockYao/downloads/release.json'}
    return envelope(value,'live')


@app.get('/api/distribution/{kind}')
def distribution_file(kind:str):
    from pathlib import Path
    if kind not in ['code','checksum']:raise HTTPException(404,'沒有這個下載項目')
    root=Path('/srv/distribution') if Path('/srv/distribution').is_dir() else Path(__file__).resolve().parents[2]/'docs/distribution'
    if not (root/'release.json').is_file():raise HTTPException(404,'請由公開網頁下載最新純程式套件')
    manifest=json.loads((root/'release.json').read_text());name=manifest['code' if kind=='code' else 'code_sha256']
    if Path(name).name!=name:raise HTTPException(404,'無效套件名稱')
    path=root/name
    if not path.is_file():raise HTTPException(404,'套件尚未安裝')
    return FileResponse(path,filename=name,media_type='application/gzip' if kind=='code' else 'text/plain')


@app.get('/api/manuals/{kind}')
def manual(kind:str,download:bool=False):
    from pathlib import Path
    import os
    formats={'html':('Stock_Yao_Scout_使用教學手冊.html','text/html; charset=utf-8'),'docx':('Stock_Yao_Scout_使用教學手冊.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document')}
    if kind not in formats:raise HTTPException(404,'沒有這份手冊')
    filename,mime=formats[kind]
    root=Path(os.getenv('MANUAL_DIR',str(Path(__file__).resolve().parents[2]/'docs/manual')))
    path=root/filename
    if not path.is_file():raise HTTPException(404,'手冊尚未安裝')
    return FileResponse(path,media_type=mime,filename=filename if download or kind=='docx' else None,content_disposition_type='attachment' if download or kind=='docx' else 'inline')


@app.get('/api/guides/{kind}')
def guidebook(kind:str,download:bool=False):
    from pathlib import Path
    import os
    root=Path(os.getenv('GUIDE_DIR',str(Path(__file__).resolve().parents[2])))
    files={'signals':('docs/guidebook/StockYao_Signal_Guide.html','text/html; charset=utf-8'),
           'migration':('migration/index.html','text/html; charset=utf-8'),
           'tools':('migration/StockYao_Migration_Tools.zip','application/zip')}
    if kind not in files:raise HTTPException(404,'沒有這份指南')
    filename,mime=files[kind];path=root/filename
    if not path.is_file():raise HTTPException(404,'指南尚未安裝')
    attachment=download or kind=='tools'
    return FileResponse(path,media_type=mime,filename=path.name if attachment else None,content_disposition_type='attachment' if attachment else 'inline')


class StrategySettingsIn(BaseModel):
    profile:str
    values:dict[str,float]
    enabled:list[str]
    signal_mode:str="original"
    price_values:dict[str,float]|None=None


@app.get('/api/strategy-settings')
def strategy_settings():
    from .criteria import schema
    db=connect()
    try:return envelope(schema(db),'live')
    finally:db.close()


@app.put('/api/strategy-settings')
def save_strategy_settings(body:StrategySettingsIn):
    from .criteria import validate,schema
    try:chosen=validate(body.profile,body.values,body.enabled,body.signal_mode,body.price_values)
    except ValueError as exc:raise HTTPException(422,str(exc))
    db=connect()
    try:
        db.execute("INSERT OR REPLACE INTO preferences VALUES (?,?)",('strategy_settings',json.dumps(chosen)))
        db.commit();return envelope(schema(db),'live')
    finally:db.close()


@app.get('/api/etfs')
def etf_research():
    from .etf import research
    db=connect()
    try:result=research(db)
    finally:db.close()
    return envelope(result,'live',result['as_of'],result['limitations'])


def execute_etf_download(jid,price_months):
    from .etf import run_download
    db=connect()
    def progress(value):
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(value.get('status','RUNNING'),json.dumps(value,ensure_ascii=False),jid));db.commit()
    try:run_download(db,price_months,progress)
    except Exception as exc:progress({'status':'BLOCKED','error':str(exc)})
    finally:db.close()


@app.post('/api/etfs/downloads')
def etf_download(background_tasks:BackgroundTasks,price_months:int=Query(8,ge=1,le=36)):
    db=connect()
    existing=db.execute("SELECT id,kind FROM jobs WHERE kind IN ('download','etf_download','daily_update','institution_history') AND status='RUNNING' ORDER BY created_at DESC LIMIT 1").fetchone()
    if existing:
        db.close()
        if existing['kind']=='etf_download':return envelope({'job_id':existing['id'],'status':'RUNNING'},'live')
        raise HTTPException(409,'一般股票資料下載中，請完成後再下載 ETF')
    jid=str(uuid.uuid4());db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'etf_download','RUNNING',json.dumps({'completed':0,'total':0,'current':'準備 ETF 下載','errors':[]}),now()));db.commit();db.close()
    background_tasks.add_task(execute_etf_download,jid,price_months)
    return envelope({'job_id':jid,'status':'RUNNING'},'live')


@app.get('/api/etfs/downloads/latest')
def latest_etf_download():
    db=connect();row=db.execute("SELECT * FROM jobs WHERE kind='etf_download' ORDER BY created_at DESC LIMIT 1").fetchone();db.close()
    return envelope({**dict(row),'payload':json.loads(row['payload'])} if row else None,'live')


def execute_company_refresh(jid):
    db=connect();result={'completed':0,'total':4,'errors':[]}
    try:
        for source in ['twse_master','tpex_master','twse_institutional','tpex_institutional']:
            result['current']=source
            try:fetch(db,source)
            except Exception as exc:db.rollback();result['errors'].append({'source':source,'error':str(exc)})
            result['completed']+=1
            db.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(result,ensure_ascii=False),jid));db.commit()
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',('PARTIAL' if result['errors'] else 'COMPLETED',json.dumps(result,ensure_ascii=False),jid));db.commit()
    finally:db.close()


@app.post('/api/company-data/refresh')
def refresh_company_data(background_tasks:BackgroundTasks):
    db=connect();existing=db.execute("SELECT id,kind FROM jobs WHERE kind IN ('company_refresh','daily_update','institution_history') AND status='RUNNING' ORDER BY created_at DESC LIMIT 1").fetchone()
    if existing:
        db.close()
        if existing['kind']=='institution_history':raise HTTPException(409,'法人歷史下載中，請完成後再更新公司資料')
        return envelope({'job_id':existing[0]},'live')
    jid=str(uuid.uuid4());db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'company_refresh','RUNNING',json.dumps({'completed':0,'total':4,'errors':[]}),now()));db.commit();db.close()
    background_tasks.add_task(execute_company_refresh,jid)
    return envelope({'job_id':jid},'live')


@app.get('/api/watchlists/overview')
def watchlist_overview(mode:str='live'):
    if mode not in ['live','demo']:raise HTTPException(422,'mode 必須為 live 或 demo')
    from .watch_overview import overview
    db=connect()
    try:result=overview(db,mode)
    finally:db.close()
    return envelope(result,mode,result['as_of'])


@app.get('/api/securities/{sid}/intraday')
def intraday_quote(sid:str):
    from .intraday import fetch_quote,QuoteError
    db=connect()
    try:sec=security(db,sid,'live')
    finally:db.close()
    if not sec:raise HTTPException(404,'沒有這檔LIVE證券，請先下載公司名單')
    if sec['instrument_type'] not in ['COMMON','ETF']:raise HTTPException(422,'此類證券尚未支援盤中觀察')
    try:result=fetch_quote(sec)
    except QuoteError as exc:raise HTTPException(502,str(exc))
    return envelope(result,'live',result['trade_time'],result['warnings'],'PUBLIC_SNAPSHOT')


def execute_daily_update(jid):
    from .daily import run_daily
    db=connect()
    def progress(value):
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(value.get('status','RUNNING'),json.dumps(value,ensure_ascii=False),jid));db.commit()
    try:run_daily(db,progress)
    except Exception as exc:progress({'status':'BLOCKED','error':str(exc)})
    finally:db.close()


@app.post('/api/market-updates')
def start_market_update(background_tasks:BackgroundTasks):
    db=connect()
    existing=db.execute("SELECT id,kind FROM jobs WHERE kind IN ('download','etf_download','daily_update','institution_history','company_refresh') AND status='RUNNING' ORDER BY created_at DESC LIMIT 1").fetchone()
    if existing:
        db.close()
        if existing['kind']=='daily_update':return envelope({'job_id':existing['id'],'status':'RUNNING'},'live')
        raise HTTPException(409,'已有資料下載或更新中，請完成後再更新盤後資料')
    jid=str(uuid.uuid4())
    db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'daily_update','RUNNING',json.dumps({'current':'準備下載最新盤後資料','completed':0,'total':1,'errors':[]}),now()));db.commit();db.close()
    background_tasks.add_task(execute_daily_update,jid)
    return envelope({'job_id':jid,'status':'RUNNING'},'live')


@app.get('/api/market-updates/latest')
def latest_market_update():
    db=connect();row=db.execute("SELECT * FROM jobs WHERE kind='daily_update' ORDER BY created_at DESC LIMIT 1").fetchone();db.close()
    return envelope({**dict(row),'payload':json.loads(row['payload'])} if row else None,'live')


@app.get('/api/securities/{sid}/research-data')
def security_research(sid:str,mode:str='live',as_of:str|None=None):
    from .research_data import read
    db=connect()
    try:
        if not security(db,sid,mode):raise HTTPException(404,'股票不存在')
        data=read(db,sid,as_of) if mode=='live' else {'valuation':None,'announcements':[],'news':[],'note':'DEMO 不提供合成公告與新聞。'}
    finally:db.close()
    return envelope(data,mode,as_of)


@app.post('/api/securities/{sid}/news/refresh')
def update_security_news(sid:str):
    from .research_data import refresh_news
    db=connect()
    try:
        sec=security(db,sid,'live')
        if not sec:raise HTTPException(404,'LIVE 股票不存在')
        return envelope(refresh_news(db,sec),'live')
    except (ValueError, httpx.HTTPError) as exc:raise HTTPException(502,'新聞更新失敗：'+str(exc))
    finally:db.close()


@app.get('/api/radar-settings')
def get_radar_settings():
    from .radar import settings
    db=connect()
    try:return envelope(settings(db),'live')
    finally:db.close()


@app.put('/api/radar-settings')
def save_radar_settings(body:PreferenceIn):
    from .radar import validate,settings
    try:values=validate(body.value)
    except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc))
    db=connect()
    try:
        db.execute("INSERT OR REPLACE INTO preferences VALUES ('radar_settings',?)",(json.dumps(values),));db.commit()
        return envelope(settings(db),'live')
    finally:db.close()


class DateRangeIn(BaseModel):
    start:str
    end:str


def execute_institution_history(jid,start,end):
    from .institution_history import run
    db=connect()
    def progress(value):
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(value.get('status','RUNNING'),json.dumps(value,ensure_ascii=False),jid));db.commit()
    try:run(db,start,end,progress)
    except Exception as exc:progress({'status':'BLOCKED','error':str(exc)})
    finally:db.close()


@app.post('/api/institutional-history/downloads')
def institutional_history_download(body:DateRangeIn,background_tasks:BackgroundTasks):
    from datetime import date
    from .daily import eod_end
    try:
        start=date.fromisoformat(body.start);end=date.fromisoformat(body.end)
        if not 0<=(end-start).days<=366 or end>eod_end():raise ValueError('每次最多367個日曆日，結束日不得晚於可請求盤後日期')
    except ValueError as exc:raise HTTPException(422,str(exc))
    db=connect();existing=db.execute("SELECT id,kind FROM jobs WHERE kind IN ('download','etf_download','daily_update','institution_history','company_refresh') AND status='RUNNING' ORDER BY created_at DESC LIMIT 1").fetchone()
    if existing:
        db.close()
        if existing['kind']=='institution_history':return envelope({'job_id':existing['id']},'live')
        raise HTTPException(409,'已有官方資料下載中，請稍後再補齊法人歷史')
    jid=str(uuid.uuid4());db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'institution_history','RUNNING',json.dumps({'start':body.start,'end':body.end,'current':'準備法人歷史下載','completed':0,'total':1}),now()));db.commit();db.close()
    background_tasks.add_task(execute_institution_history,jid,body.start,body.end)
    return envelope({'job_id':jid},'live')


@app.get('/api/institutional-history/downloads/latest')
def latest_institution_history():
    db=connect();row=db.execute("SELECT * FROM jobs WHERE kind='institution_history' ORDER BY created_at DESC LIMIT 1").fetchone();db.close()
    return envelope({**dict(row),'payload':json.loads(row['payload'])} if row else None,'live')


@app.get('/api/research-journal')
def research_journal(mode:str='live',start:str|None=None,end:str|None=None,kind:str|None=None):
    from .journal import list_runs
    if mode not in ['live','demo'] or kind not in [None,'CAPTURED','LEGACY','RECONSTRUCTED']:raise HTTPException(422,'模式或紀錄類型不支援')
    db=connect()
    try:return envelope(list_runs(db,mode,start,end,kind),mode)
    finally:db.close()


@app.get('/api/research-journal/{rid}')
def research_journal_detail(rid:str,category:str='CANDIDATES',q:str='',offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=200)):
    from .journal import detail
    if category not in ['CANDIDATES','ALL','TRIGGERED','WATCH','SETUP','FOLLOW_UP','INVALIDATED','STALE','READY','CARRY','RISK','PREP_EXPIRED']:raise HTTPException(422,'不支援此階段')
    db=connect()
    try:result=detail(db,rid,category,q,offset,limit)
    finally:db.close()
    if result is None:raise HTTPException(404,'保存紀錄不存在')
    return envelope(result,result['mode'],result['as_of'])


class JournalRangeIn(DateRangeIn):
    mode:str='live'


def execute_journal_rebuild(jid,mode,start,end):
    from .journal import rebuild
    db=connect()
    def progress(value):
        db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(value.get('status','RUNNING'),json.dumps(value,ensure_ascii=False),jid));db.commit()
    try:rebuild(db,mode,start,end,progress)
    except Exception as exc:progress({'status':'BLOCKED','error':str(exc)})
    finally:db.close()


@app.post('/api/research-journal/rebuild')
def research_journal_rebuild(body:JournalRangeIn,background_tasks:BackgroundTasks):
    from datetime import date
    try:
        start=date.fromisoformat(body.start);end=date.fromisoformat(body.end)
        if not 0<=(end-start).days<=30 or body.mode not in ['live','demo']:raise ValueError('每次最多31個日曆日，mode須為live或demo')
    except ValueError as exc:raise HTTPException(422,str(exc))
    db=connect();existing=db.execute("SELECT id FROM jobs WHERE kind='journal_rebuild' AND status='RUNNING' ORDER BY created_at DESC LIMIT 1").fetchone()
    if existing:db.close();return envelope({'job_id':existing[0]},body.mode)
    jid=str(uuid.uuid4());db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'journal_rebuild','RUNNING',json.dumps({'current':'準備歷史雷達回算','completed':0,'total':1}),now()));db.commit();db.close()
    background_tasks.add_task(execute_journal_rebuild,jid,body.mode,body.start,body.end)
    return envelope({'job_id':jid},body.mode)


@app.get('/api/research-journal-jobs/latest')
def latest_journal_job():
    db=connect();row=db.execute("SELECT * FROM jobs WHERE kind='journal_rebuild' ORDER BY created_at DESC LIMIT 1").fetchone();db.close()
    return envelope({**dict(row),'payload':json.loads(row['payload'])} if row else None,'live')


class HoldingIn(BaseModel):
    security_id:str
    mode:str='live'
    entry_date:str
    entry_price:float
    initial_stop:float
    kind:str='SCENARIO'
    note:str=''

class HoldingCloseIn(BaseModel):
    note:str

@app.get('/api/lifecycle-settings')
def lifecycle_settings():
    from .lifecycle import settings
    db=connect()
    try:return envelope(settings(db),'live')
    finally:db.close()

@app.put('/api/lifecycle-settings')
def save_lifecycle_settings(body:PreferenceIn):
    from .lifecycle import settings,validate
    db=connect()
    try:
        values=validate(body.value)
        db.execute("INSERT OR REPLACE INTO preferences VALUES ('lifecycle_settings',?)",(json.dumps(values),));db.commit()
        return envelope(settings(db),'live')
    except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc))
    finally:db.close()

@app.get('/api/holding-plans/stock/{sid}')
def holding_stock(sid:str,mode:str='live',as_of:str|None=None):
    from .holding import stock
    if mode not in ['live','demo']:raise HTTPException(422,'不支援模式')
    if as_of:
        from datetime import date
        try:date.fromisoformat(as_of)
        except ValueError:raise HTTPException(422,'無效回放日期')
    db=connect()
    try:
        result=stock(db,sid,mode,as_of)
        if result is None:raise HTTPException(404,'找不到股票')
        return envelope(result,mode)
    finally:db.close()

@app.post('/api/holding-plans')
def create_holding(body:HoldingIn):
    from .holding import create
    db=connect()
    try:return envelope({'id':create(db,body.security_id,body.mode,body.entry_date,body.entry_price,body.initial_stop,body.kind,body.note)},body.mode)
    except ValueError as exc:raise HTTPException(422,str(exc))
    finally:db.close()

@app.post('/api/holding-plans/{identifier}/close')
def close_holding(identifier:str,body:HoldingCloseIn):
    from .holding import close
    db=connect()
    try:close(db,identifier,body.note);return envelope({'status':'CLOSED'},'live')
    except ValueError as exc:raise HTTPException(422,str(exc))
    finally:db.close()
