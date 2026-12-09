"""Date-bounded backfill using existing official contracts, current known universe and shared lock."""
import csv,fcntl,hashlib,io,json
from datetime import date,datetime,timedelta
from pathlib import Path
from urllib.parse import urlencode
from .history import Downloader,setup,PRICE_URLS,TZ,normalize_prices,normalize_revenues,normalize_quarter_income,normalize_tpex_index,derive_quarters
from .storage import DATA_DIR
from .daily import eod_end

DATASETS={'prices':'日線價量與大盤指數','institutions':'三大法人','revenues':'月營收','financials':'季損益'}
NOTES=['最早資料日不表示中間每一天都完整；分批下載請銜接區間，並查看錯誤及無可匯入項目。依目前已建檔證券名單匯入；不是完整已下市歷史母體。日線含普通股與已建檔ETF，法人以現有普通股契約為準。','日線／法人按交易候選日請求；週末略過，其他無可匯入資料不當成零。日線未還原除權息或分割。','上櫃指數按整月匯入；月營收按區間涵蓋月份，季損益按涵蓋季度並補前季累計作差。部分輔助期間可能超出起訖日。','舊年份可能沒有官方資料或格式不相容，會保留缺漏／錯誤，不保證全部年份可下載。營收／財報保留首次取得時間，不補造當年公告時間。']

def latest_quarter(today):
    if today>=date(today.year,11,15):return today.year*4+2
    if today>=date(today.year,8,15):return today.year*4+1
    if today>=date(today.year,5,16):return today.year*4
    if today>=date(today.year,4,1):return today.year*4-1
    return today.year*4-2

def plan(start,end,datasets,available=None,db=None,only_missing=False):
    try:start=date.fromisoformat(start);end=date.fromisoformat(end)
    except (TypeError,ValueError):raise ValueError('請填寫有效起訖日期（YYYY-MM-DD）')
    available=available or eod_end()
    if start>end:raise ValueError('起始日期不得晚於結束日期')
    if (end-start).days>=366:raise ValueError('單次最多366個日曆日，請分批向前補齊')
    if end>available:raise ValueError(f'結束日不得晚於可請求盤後日期 {available}')
    if not datasets or len(datasets)!=len(set(datasets)) or any(x not in DATASETS for x in datasets):raise ValueError('請選擇至少一種有效資料，且不可重複')
    today=datetime.now(TZ).date();tasks=[];day=end
    while day>=start:
        if day.weekday()<5:
            for kind in ['prices','institutions']:
                if kind in datasets:
                    for market in ['TWSE','TPEX']:tasks.append({'kind':kind,'market':market,'date':day.isoformat()})
        day-=timedelta(days=1)
    months=[];serial=start.year*12+start.month-1;last=end.year*12+end.month-1
    while serial<=last:
        y,m=divmod(serial,12);months.append((y,m+1));serial+=1
    if 'prices' in datasets:
        tasks.extend({'kind':'index','market':'TPEX','month':f'{y:04d}-{m:02d}'} for y,m in months)
    deferred=[]
    if 'revenues' in datasets:
        for y,m in months:
            if (y,m)>=(today.year,today.month):deferred.append(f'營收 {y}-{m:02d}：尚未完結月份');continue
            for market in ['TWSE','TPEX']:tasks.append({'kind':'revenues','market':market,'month':f'{y:04d}{m:02d}'})
    if 'financials' in datasets:
        quarters=set(range(start.year*4+(start.month-1)//3,end.year*4+(end.month-1)//3+1))
        quarters|={q-1 for q in list(quarters) if q%4>0}
        for serial in sorted(quarters):
            y,q=divmod(serial,4);q+=1
            if serial>latest_quarter(today):deferred.append(f'損益 {y}-Q{q}：尚未到保守申報季');continue
            for market in ['TWSE','TPEX']:tasks.append({'kind':'financials','market':market,'year':y,'quarter':q})
    original_total=len(tasks)
    if only_missing and db is not None:
        known=stored_sources(db,str(start),str(end))
        tasks=[t for t in tasks if not task_saved(db,t,known)]
    counts={k:sum(t['kind']==k or k=='prices' and t['kind']=='index' for t in tasks) for k in datasets}
    return {'start':str(start),'end':str(end),'datasets':datasets,'calendar_days':(end-start).days+1,'only_missing':only_missing,'skipped':original_total-len(tasks),'total':len(tasks),'counts':counts,'deferred':deferred,'notes':NOTES,'tasks':tasks,'max_days':366,'available_end':str(available)}

def task_url(task):
    kind=task['kind'];market=task['market']
    if kind in ['prices','institutions']:
        if kind=='prices':templates=PRICE_URLS
        else:
            from .institution_history import URLS
            templates=URLS
        d=date.fromisoformat(task['date']);return templates[market].format(compact=d.strftime('%Y%m%d'),slash=d.strftime('%Y/%m/%d'))
    if kind=='index':return f'https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?date={task["month"].replace("-","/")}/01&response=json'
    if kind=='revenues':
        month=task['month'];folder='sii' if market=='TWSE' else 'otc';return f'https://mopsov.twse.com.tw/nas/t21/{folder}/t21sc03_{int(month[:4])-1911}_{int(month[4:])}.csv'
    form={'encodeURIComponent':'1','step':'1','firstin':'1','off':'1','isQuery':'Y','TYPEK':'sii' if market=='TWSE' else 'otc','year':str(task['year']-1911),'season':f'{task["quarter"]:02d}'}
    return 'https://mopsov.twse.com.tw/mops/web/ajax_t163sb04?'+urlencode(form)


def stored_sources(db,start,end):
    records={r['url']:r for r in db.execute('SELECT url,status,path FROM download_requests')} if db.execute("SELECT 1 FROM sqlite_master WHERE name='download_requests'").fetchone() else {}
    days={}
    for kind,table in [('prices','bars'),('institutions','institutional')]:
        days[kind]=set()
        if db.execute('SELECT 1 FROM sqlite_master WHERE name=?',(table,)).fetchone():
            days[kind]={(r[0],r[1]) for r in db.execute(f"SELECT s.market,b.trade_date FROM {table} b JOIN securities s ON s.id=b.security_id WHERE s.mode='live' AND b.trade_date BETWEEN ? AND ?"+(" AND b.mode='live'" if kind=='prices' else '')+' GROUP BY s.market,b.trade_date',(start,end))}
    return records,days


def task_saved(db,task,known=None):
    # Recent reports can be revised or published late; always recheck them.
    if task.get('date','')>=(eod_end()-timedelta(days=7)).isoformat():return False
    if known is None:known=stored_sources(db,task.get('date','0001-01-01'),task.get('date','9999-12-31'))
    record=known[0].get(task_url(task))
    if not record or record['status'] not in ['NORMALIZED','NORMALIZED_YTD','NO_DATA']:return False
    path=Path(record['path'] or '')
    if not path.is_file() and not (DATA_DIR/'raw'/path.name).is_file():return False
    if record['status']=='NO_DATA':return True
    kind=task['kind']
    if kind in ['prices','institutions']:
        return (task['market'],task['date']) in known[1][kind]
    return True


def reuse(db,downloader,source,url,parser,fmt='json',form=None,refresh=False):
    cached=db.execute('SELECT * FROM download_requests WHERE url=?',(url,)).fetchone()
    if cached and cached['status'] in ['NORMALIZED','NORMALIZED_YTD','NO_DATA'] and (not refresh or cached['fetched_at'][:10]==datetime.now(TZ).date().isoformat()):
        path=Path(cached['path']);path=path if path.exists() else DATA_DIR/'raw'/path.name
        if path.exists():
            raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()==cached['sha256']:
                payload=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))) if fmt=='csv' else raw.decode('utf-8') if fmt=='html' else json.loads(raw)
                return {**parser(payload,url,cached['sha256']),'cached':True}
    # Missing/corrupt raw file is fetched, not silently counted as complete.
    return downloader.get(source,url,parser,fmt,form,force=True)

def run(db,start,end,datasets,progress=None,only_missing=False):
    setup(db);schedule=plan(start,end,datasets,db=db,only_missing=only_missing)
    if not db.execute("SELECT 1 FROM securities WHERE mode='live'").fetchone():raise ValueError('請先用一鍵下載或ETF下載建立官方證券名單')
    lock=(DATA_DIR/'download.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:lock.close();raise ValueError('已有官方資料下載中，請稍後重試')
    downloader=Downloader(db)
    result={k:v for k,v in schedule.items() if k!='tasks'}|{'range_download':True,'completed':0,'normalized':0,'cached':0,'no_data':[],'errors':[],'current':'準備區間下載'}
    def report():
        if progress:progress({**result,'errors':list(result['errors']),'no_data':list(result['no_data'])})
    try:
        report()
        for task in schedule['tasks']:
            kind=task['kind'];market=task['market'];period=task.get('date') or task.get('month') or f"{task['year']}-Q{task['quarter']}"
            name=f'{market} {DATASETS.get(kind,"上櫃指數")} {period}';result['current']=name;report()
            try:
                refresh=task.get('date','')>=(eod_end()-timedelta(days=7)).isoformat() if kind in ['prices','institutions'] else False
                fmt='json';form=None
                if kind=='prices':
                    d=date.fromisoformat(task['date']);url=PRICE_URLS[market].format(compact=d.strftime('%Y%m%d'),slash=d.strftime('%Y/%m/%d'));source=market.lower()+'_history'
                    parser=lambda p,u,h,m=market,d=task['date']:normalize_prices(db,m,p,d,u,h,instrument_type='ALL')
                elif kind=='institutions':
                    from .institution_history import URLS,normalize
                    d=date.fromisoformat(task['date']);url=URLS[market].format(compact=d.strftime('%Y%m%d'),slash=d.strftime('%Y/%m/%d'));source=market.lower()+'_institutional_history'
                    parser=lambda p,u,h,m=market,d=task['date']:normalize(db,m,p,d,u,h)
                elif kind=='index':
                    month=task['month'];url=f'https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?date={month.replace("-","/")}/01&response=json';source='tpex_index_history';parser=lambda p,u,h,m=month:normalize_tpex_index(db,p,m,u,h)
                elif kind=='revenues':
                    month=task['month'];y=int(month[:4]);m=int(month[4:]);folder='sii' if market=='TWSE' else 'otc';url=f'https://mopsov.twse.com.tw/nas/t21/{folder}/t21sc03_{y-1911}_{m}.csv';source=market.lower()+'_revenue_history';fmt='csv';parser=lambda p,u,h,m=market,l=month:normalize_revenues(db,m,p,l,u,h)
                else:
                    y,q=task['year'],task['quarter'];form={'encodeURIComponent':'1','step':'1','firstin':'1','off':'1','isQuery':'Y','TYPEK':'sii' if market=='TWSE' else 'otc','year':str(y-1911),'season':f'{q:02d}'};url='https://mopsov.twse.com.tw/mops/web/ajax_t163sb04?'+urlencode(form);source=market.lower()+'_income_history';fmt='html';parser=lambda p,u,h,m=market,y=y,q=q:normalize_quarter_income(db,m,p,y,q,u,h)
                got=reuse(db,downloader,source,url,parser,fmt,form,refresh)
                result['normalized']+=got.get('normalized',0);result['cached']+=bool(got.get('cached'))
                if got.get('status')=='NO_DATA':result['no_data'].append(name)
            except Exception as exc:
                db.rollback();result['errors'].append({'task':name,'error':str(exc)})
                if isinstance(exc,PermissionError):break
            result['completed']+=1;report()
        if 'financials' in datasets:result['derived_quarters']=derive_quarters(db)
        result['status']='PARTIAL' if result['errors'] else 'COMPLETED';report();return result
    finally:downloader.close();fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
