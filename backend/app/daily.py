"""One daily workflow: official dated EOD -> company data -> saved scan.
Shares the historical downloader lock; never turns intraday quotes into EOD bars.
"""
import fcntl
from datetime import datetime,timedelta
from .history import setup,Downloader,normalize_prices,normalize_tpex_index,PRICE_URLS,TZ
from .storage import DATA_DIR
from .service import do_scan,now


def eod_end(at=None):
    at=at or datetime.now(TZ)
    return at.date() if (at.hour,at.minute)>=(15,0) else at.date()-timedelta(days=1)


def market_dates(db):
    result=[]
    for market in ['TWSE','TPEX']:
        day=db.execute("SELECT MAX(b.trade_date) FROM bars b JOIN securities s ON s.id=b.security_id WHERE b.mode='live' AND s.market=? AND s.instrument_type='COMMON'",(market,)).fetchone()[0]
        total=db.execute("SELECT COUNT(*) FROM securities WHERE market=? AND mode='live' AND instrument_type='COMMON'",(market,)).fetchone()[0]
        count=db.execute("SELECT COUNT(*) FROM bars b JOIN securities s ON s.id=b.security_id WHERE b.mode='live' AND s.market=? AND s.instrument_type='COMMON' AND b.trade_date=?",(market,day)).fetchone()[0] if day else 0
        index_rows=db.execute("SELECT trade_date,close FROM benchmarks WHERE market=? AND mode='live' ORDER BY trade_date DESC LIMIT 2",(market,)).fetchall()
        index={'date':index_rows[0][0],'close':index_rows[0][1],'change':index_rows[0][1]-index_rows[1][1] if len(index_rows)>1 else None,'previous_date':index_rows[1][0] if len(index_rows)>1 else None} if index_rows else None
        result.append({'market':market,'date':day,'with_price':count,'securities':total,'index':index})
    return result


def run_daily(db,progress=None):
    setup(db)
    lock=(DATA_DIR/'download.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:lock.close();raise ValueError('已有官方資料下載中，請稍後再更新')
    import time
    downloader=Downloader(db);tasks=[];end=eod_end();start=end-timedelta(days=10)
    from .adapters import fetch
    for source in ['twse_master','tpex_master']:
        tasks.append((source,lambda s=source:fetch(db,s)))
    # Latest dated reports first, then recent gaps. Recheck NO_DATA and the most
    # recent sessions: a previous intraday/holiday query must not poison the cache.
    day=end
    while day>=start:
        if day.weekday()<5:
            for market,template in PRICE_URLS.items():
                url=template.format(compact=day.strftime('%Y%m%d'),slash=day.strftime('%Y/%m/%d'));label=day.isoformat();source=market.lower()+'_history'
                tasks.append((f'{market} 日線 {label}',lambda m=market,l=label,s=source,u=url:downloader.get(s,u,lambda p,u,h:normalize_prices(db,m,p,l,u,h,'ALL'),refresh_daily=True,force=l==end.isoformat())))
        day-=timedelta(days=1)
    # Index reports follow the same official sessions as stock bars.
    for month in sorted({start.replace(day=1),end.replace(day=1)},reverse=True):
        query_day=end if month==end.replace(day=1) else month
        url=f'https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?date={query_day:%Y/%m/%d}&response=json';label=month.strftime('%Y-%m')
        tasks.append((f'TPEX 指數 {label}',lambda u=url,l=label:downloader.get('tpex_index_history',u,lambda p,u,h:normalize_tpex_index(db,p,l,u,h),refresh_daily=True,force=True)))
    for source in ['twse_institutional','tpex_institutional','twse_revenue','tpex_revenue','twse_income','tpex_income','twse_valuation','tpex_valuation','twse_announcements','tpex_announcements']:
        tasks.append((source,lambda s=source:fetch(db,s)))
    result={'completed':0,'total':len(tasks)+1,'errors':[],'current':'準備更新','start':start.isoformat(),'end':end.isoformat(),'started_at':now(),'normalized':0}
    def publish():
        if progress:progress({**result,'errors':list(result['errors'])})
    try:
        for name,action in tasks:
            result['current']=name;publish()
            try:
                result['normalized']+=action().get('normalized',0)
                if '日線' not in name and '指數' not in name:time.sleep(2)
            except Exception as exc:
                db.rollback();result['errors'].append({'task':name,'error':str(exc)})
                if isinstance(exc,PermissionError):break
            result['completed']+=1;publish()
        from .history import derive_quarters
        derive_quarters(db)
        result['current']='依目前條件重新掃描';publish()
        try:
            scan=do_scan(db,'live','latest');result['scan_id']=scan['scan_id'];result['scan_as_of']=scan['as_of'];result['scan_result']={k:v for k,v in scan.items() if k!='items'}
        except Exception as exc:result['errors'].append({'task':'scan','error':str(exc)})
        result['completed']+=1;result['markets']=market_dates(db);result['finished_at']=now()
        dates=[m['date'] for m in result['markets']]
        if len(set(dates))>1:result['errors'].append({'task':'市場日期核對','error':'上市與上櫃最新日期不同，請核對來源狀態並重試。'})
        result['status']='PARTIAL' if result['errors'] else 'COMPLETED';publish();return result
    finally:downloader.close();fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
