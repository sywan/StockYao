"""Public TWSE MIS quote snapshots. Independent of persisted EOD bars and scans."""
import math, os, threading, time
from datetime import datetime, time as Clock, timedelta
from zoneinfo import ZoneInfo
import httpx

TZ=ZoneInfo('Asia/Taipei')
SOURCE='https://mis.twse.com.tw/stock/api/getStockInfo.jsp'
_cache={};_locks={};_guard=threading.Lock()

class QuoteError(Exception):pass

def number(value):
    try:
        n=float(str(value).replace(',',''))
        return n if math.isfinite(n) and n>=0 else None
    except (ValueError,TypeError):return None

def stamp(date,clock):
    try:return datetime.strptime(date+clock,'%Y%m%d%H:%M:%S').replace(tzinfo=TZ).isoformat()
    except (TypeError,ValueError):return None

def normalize(raw,sec,received,query_time=None):
    if raw.get('c')!=sec['symbol'] or raw.get('ex')!={'TWSE':'tse','TPEX':'otc'}[sec['market']]:raise QuoteError('來源證券代號或市場不符')
    date=raw.get('d','');clock=raw.get('t','');trade_time=stamp(date,clock)
    if not trade_time:raise QuoteError('來源缺少可核對的行情日期／時間')
    last=number(raw.get('z'));last=last if last and last>0 else None
    ref=number(raw.get('y'));ref=ref if ref and ref>0 else None
    snap=None
    try:snap=datetime.fromtimestamp(float(raw['tlong'])/1000,TZ).isoformat()
    except (KeyError,ValueError,TypeError,OverflowError,OSError):pass
    def book(price_key,size_key):
        prices=str(raw.get(price_key,'')).split('_');sizes=str(raw.get(size_key,'')).split('_');out=[]
        for i in range(min(5,len(prices))):
            p=number(prices[i]);v=number(sizes[i]) if i<len(sizes) else None
            if p and p>0:out.append({'price':p,'size_lots':v})
        return out
    total=number(raw.get('v'));change=last-ref if last is not None and ref else None
    warnings=['公開網頁行情快照；刷新不是逐筆串流，來源延遲及可用性不保證。','一般交易整張行情；不含零股、逐筆成交序列或可下單認證。']
    if last is None:warnings.append('來源沒有有效最新成交價；不以委買／委賣或盤後資料代填。')
    if datetime.fromisoformat(trade_time)>received+timedelta(seconds=60):warnings.append('來源交易時間晚於本機接收時間，請核對時鐘與來源。')
    return {'security_id':sec['id'],'symbol':sec['symbol'],'name':raw.get('n') or sec['name'],'market':sec['market'],'source':'TWSE_MIS_PUBLIC_SNAPSHOT','source_url':SOURCE,'price':last,'reference_price':ref,'change':change,'change_pct':change/ref if change is not None else None,'open':number(raw.get('o')),'high':number(raw.get('h')),'low':number(raw.get('l')),'volume_lots':total,'volume_shares':total*1000 if total is not None else None,'bids':book('b','g'),'asks':book('a','f'),'trade_time':trade_time,'snapshot_time':snap,'received_at':received.isoformat(),'provider_query_time':query_time,'warnings':warnings,'currency':'TWD','book_unit':'lots_of_1000_shares','basis':'INTRADAY_SNAPSHOT_NOT_EOD_SIGNAL'}

def fetch_quote(sec):
    if sec['market'] not in ['TWSE','TPEX'] or sec['instrument_type'] not in ['COMMON','ETF']:raise QuoteError('目前盤中觀察支援上市／上櫃普通股與ETF，不含TDR')
    key=sec['id']
    with _guard:lock=_locks.setdefault(key,threading.Lock())
    with lock:
        mono=time.monotonic();entry=_cache.get(key)
        if entry and mono-entry['at']<entry['ttl']:
            quote=entry['quote'];age=mono-entry['at'];cached=True
        else:
            ex='tse' if sec['market']=='TWSE' else 'otc'
            try:
                response=httpx.get(SOURCE,params={'ex_ch':f"{ex}_{sec['symbol']}.tw",'json':'1','delay':'0'},timeout=12,headers={'Accept':'application/json'})
                response.raise_for_status();data=response.json()
                if not isinstance(data,dict) or data.get('rtcode')!='0000':raise QuoteError('行情來源回報失敗，請稍後再試')
                records=data.get('msgArray',[])
                if not isinstance(records,list):raise QuoteError('來源行情格式異常')
                found=next((r for r in records if isinstance(r,dict) and r.get('c')==sec['symbol']),None)
                if found is None:raise QuoteError('來源未提供此證券行情；可能無成交、暫停或來源未更新，不能當作零')
                quote=normalize(found,sec,datetime.now(TZ),data.get('queryTime'))
                try:configured=max(15,min(120,int(os.getenv('INTRADAY_REFRESH_SECONDS','15'))))
                except ValueError:configured=15
                ttl=max(configured,min(120,(number(data.get('userDelay')) or 0)/1000))
                entry={'at':time.monotonic(),'quote':quote,'ttl':ttl};_cache[key]=entry;age=0;cached=False
            except QuoteError:raise
            except (httpx.HTTPError,ValueError,TypeError,KeyError) as exc:raise QuoteError('無法取得有效公開行情；請稍後重試（未以舊盤後價格替代）') from exc
    now=datetime.now(TZ);trade=datetime.fromisoformat(quote['trade_time']);date=trade.date()
    phase='REGULAR_HOURS_WINDOW' if now.weekday()<5 and Clock(9)<=now.time().replace(tzinfo=None)<=Clock(13,30) else 'OUTSIDE_REGULAR_HOURS'
    age_seconds=max(0,(now-trade).total_seconds())
    return {**quote,'checked_at':now.isoformat(),'cache_hit':cached,'cache_age_seconds':round(age,1),'refresh_seconds':entry['ttl'],'session_window':phase,'trade_age_seconds':round(age_seconds),'previous_session':date<now.date(),'stale_during_window':phase=='REGULAR_HOURS_WINDOW' and age_seconds>120,'session_note':'一般交易時段判斷未含完整交易日曆；休市、暫停與無成交需另核對。'}
