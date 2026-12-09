"""Resumable official bulk downloads. Raw quotes are unadjusted; first-seen fundamentals are not replay-safe."""
import calendar
import csv
import fcntl
import hashlib
import io
import json
import time
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
import httpx
from .storage import DATA_DIR, put_json
from .normalization import number, official_date

TZ=ZoneInfo('Asia/Taipei')
PRICE_URLS={
 'TWSE':'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={compact}&type=ALLBUT0999&response=json',
 'TPEX':'https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={slash}&id=&response=json',
}

def setup(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS download_requests (url TEXT PRIMARY KEY,source TEXT,status TEXT,path TEXT,sha256 TEXT,records INTEGER,fetched_at TEXT);
    CREATE TABLE IF NOT EXISTS income_snapshots (security_id TEXT,period TEXT,payload TEXT,PRIMARY KEY(security_id,period));
    ''');db.commit()


def month_shift(day, offset):
    n=day.year*12+day.month-1+offset
    return date(n//12,n%12+1,1)


def normalize_prices(db,market,payload,requested,source_url,digest,instrument_type="COMMON"):
    if not isinstance(payload,dict):raise ValueError('SCHEMA_CHANGED: historical quote must be an object')
    status=str(payload.get('stat','')).lower()
    if status not in ['ok','很抱歉，沒有符合條件的資料!','很抱歉，沒有符合條件的資料！']:
        if '沒有' in status or 'no data' in status:return {'normalized':0,'status':'NO_DATA'}
        raise ValueError(f'Unexpected market response: {status[:160]}')
    if status!='ok':return {'normalized':0,'status':'NO_DATA'}
    if official_date(payload.get('date',''))!=requested:raise ValueError('Requested/returned quote date mismatch')
    tables=payload.get('tables',[])
    code='證券代號' if market=='TWSE' else '代號'
    table=next((t for t in tables if code in (t.get('fields') or [])),None)
    if table is None:raise ValueError('SCHEMA_CHANGED: missing quote table')
    fields={'open':'開盤價','high':'最高價','low':'最低價','close':'收盤價','volume':'成交股數','turnover':'成交金額'} if market=='TWSE' else {'open':'開盤','high':'最高','low':'最低','close':'收盤','volume':'成交股數','turnover':'成交金額(元)'}
    if not {code,*fields.values()}.issubset(table['fields']):raise ValueError('SCHEMA_CHANGED: quote columns changed')
    masters={r[0] for r in db.execute("SELECT id,instrument_type FROM securities WHERE market=? AND mode='live'",(market,)) if r[1] in (["COMMON","ETF"] if instrument_type=="ALL" else [instrument_type])}
    count=0;missing=0
    for values in table.get('data',[]):
        row=dict(zip(table['fields'],values));sid=f'{market}:{str(row[code]).strip()}'
        if sid not in masters:continue
        obj={key:number(row[name]) for key,name in fields.items()}
        if any(obj[k] is None for k in fields):missing+=1;continue
        if not(0<obj['low']<=min(obj['open'],obj['close'])<=max(obj['open'],obj['close'])<=obj['high']) or obj['volume']<0:raise ValueError(f'Invalid OHLC: {sid} {requested}')
        obj.update(date=requested,volume=int(obj['volume']),reference_price=None,status=None,source=market.lower()+'_history',source_url=source_url,upstream_raw_sha256=digest,quality_flags=['OFFICIAL_UNADJUSTED','TRADING_STATUS_UNVERIFIED','REFERENCE_PRICE_MISSING','EOD_AVAILABILITY_ASSUMED'],unit_original='shares / TWD')
        put_json(db,'bars',['security_id','trade_date','mode'],[sid,requested,'live'],obj);count+=1
    # Same-date market benchmark; indices are not inferred from a stock basket.
    if market=='TWSE':
        for t in tables:
            if '指數' not in (t.get('fields') or []):continue
            for values in t.get('data',[]):
                r=dict(zip(t['fields'],values))
                if r.get('指數')=='發行量加權股價指數':
                    value=number(r['收盤指數'])
                    if value is not None:db.execute('INSERT OR REPLACE INTO benchmarks VALUES (?,?,?,?)',(market,requested,value,'live'))
    db.commit();return {'normalized':count,'missing_quotes':missing,'status':'NORMALIZED' if count else 'NO_DATA'}


def normalize_revenues(db,market,payload,month,source_url,digest):
    if not isinstance(payload,list) or not payload:raise ValueError('SCHEMA_CHANGED: empty revenue CSV')
    required={'資料年月','公司代號','營業收入-當月營收'}
    if not required.issubset(payload[0]):raise ValueError('SCHEMA_CHANGED: revenue columns changed')
    masters={r[0] for r in db.execute("SELECT id FROM securities WHERE market=? AND mode='live'",(market,))}
    count=0;stamp=datetime.now(TZ).isoformat()
    for row in payload:
        sid=f"{market}:{row['公司代號'].strip()}"
        if sid not in masters:continue
        parts=str(row['資料年月']).replace('/','').replace('-','')
        got=f'{int(parts[:3])+1911:04d}{int(parts[3:]):02d}' if '/' not in row['資料年月'] else f"{int(row['資料年月'].split('/')[0])+1911:04d}{int(row['資料年月'].split('/')[1]):02d}"
        if got!=month:raise ValueError(f'Revenue month mismatch: {month} != {got}')
        revenue=number(row['營業收入-當月營收'])
        if revenue is None:continue
        # Export date is NOT the original corporate disclosure timestamp.
        obj={'month':month,'revenue':int(revenue*1000),'published_at':None,'available_at':stamp,'source':market.lower()+'_revenue_history','source_url':source_url,'upstream_raw_sha256':digest,'unit_original':'TWD thousands','quality_flags':['OFFICIAL_REVENUE','PUBLICATION_TIME_UNKNOWN','FIRST_SEEN_ONLY']}
        # A repeated download does not create a revision just because retrieval time changed.
        old=db.execute("SELECT payload FROM months WHERE security_id=? AND month=? AND mode='live'",(sid,month)).fetchone()
        if old:
            previous=json.loads(old[0])
            if previous.get('revenue')==obj['revenue'] and previous.get('source')==obj['source']:count+=1;continue
        put_json(db,'months',['security_id','month','mode'],[sid,month,'live'],obj);count+=1
    db.commit();return {'normalized':count,'status':'NORMALIZED'}


def normalize_income(db,market,payload,url,digest):
    if not isinstance(payload,list) or not payload:raise ValueError('SCHEMA_CHANGED: empty income data')
    count=0;stamp=datetime.now(TZ).isoformat()
    for row in payload:
        code=row.get('公司代號',row.get('SecuritiesCompanyCode'));sid=f'{market}:{code}'
        if not db.execute("SELECT 1 FROM securities WHERE id=? AND mode='live'",(sid,)).fetchone():continue
        year=int(row.get('年度',row.get('Year')))+1911;q=int(row.get('季別',row.get('Season')))
        op=number(row['營業利益（損失）']);revenue=number(row['營業收入'])
        if op is None or revenue is None:continue
        obj={'period':f'{year}-Q{q}','year':year,'quarter':q,'op':op*1000,'revenue':revenue*1000,'opm':op/revenue if revenue else None,'basis':'YTD','available_at':stamp,'source':market.lower()+'_income','source_url':url,'upstream_raw_sha256':digest,'quality_flags':['OFFICIAL_CUMULATIVE_INCOME','NOT_SINGLE_QUARTER','FIRST_SEEN_ONLY']}
        db.execute('INSERT OR REPLACE INTO income_snapshots VALUES (?,?,?)',(sid,obj['period'],json.dumps(obj,ensure_ascii=False)));count+=1
    db.commit();return {'normalized':count,'status':'NORMALIZED_YTD'}


class Downloader:
    def __init__(self,db):
        self.db=db;self.last_request=0
        self.client=httpx.Client(timeout=30,follow_redirects=False,headers={'User-Agent':'StockYaoScout/0.1 research'})
    def close(self):self.client.close()
    def get(self,source,url,parser,fmt='json',form=None,refresh_daily=False,force=False):
        cached=self.db.execute('SELECT * FROM download_requests WHERE url=?',(url,)).fetchone()
        if not force and cached and cached['status'] in ['NORMALIZED','NORMALIZED_YTD'] and (not refresh_daily or cached['fetched_at'][:10]==datetime.now(TZ).date().isoformat()):
            return {'source':source,'status':'CACHED','normalized':cached['records']}
        last=None
        for attempt in range(3):
            time.sleep(max(0,2-(time.monotonic()-self.last_request)))
            self.last_request=time.monotonic()
            try:
                response=self.client.post(url.split('?')[0],data=form) if form else self.client.get(url)
                if response.status_code in [403,401]:raise PermissionError(f'{source}: HTTP {response.status_code}; source blocked')
                if response.status_code==429:
                    header=response.headers.get('Retry-After','')
                    try:delay=float(header)
                    except ValueError:
                        try:delay=max(0,(parsedate_to_datetime(header)-datetime.now(TZ)).total_seconds())
                        except (ValueError,TypeError):delay=2**(attempt+1)
                    time.sleep(delay);continue
                response.raise_for_status()
                if fmt=='csv':
                    text=response.content.decode('utf-8-sig')
                    if '<html' in text[:500].lower() or '<!doctype' in text[:500].lower():raise ValueError('SCHEMA_CHANGED: expected CSV, received HTML')
                    payload=list(csv.DictReader(io.StringIO(text)))
                elif fmt=='html':payload=response.text
                elif fmt=='html-big5':payload=response.content.decode('big5')
                else:payload=response.json()
                digest=hashlib.sha256(response.content).hexdigest();path=DATA_DIR/'raw'/f'{source}_{digest}.{fmt}'
                path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(response.content)
                result=parser(payload,url,digest);stamp=datetime.now(TZ).isoformat()
                self.db.execute('INSERT OR REPLACE INTO download_requests VALUES (?,?,?,?,?,?,?)',(url,source,result['status'],str(path),digest,result['normalized'],stamp))
                self.db.execute('INSERT OR REPLACE INTO source_records VALUES (?,?,?,?,?,?,?)',(hashlib.sha256(url.encode()).hexdigest(),source,source.split('_',1)[1],stamp,str(path),digest,result['status']))
                self.db.commit();return {'source':source,**result}
            except (httpx.HTTPError,ValueError,KeyError) as exc:
                self.db.rollback();last=str(exc)
                if attempt<2:time.sleep(2**(attempt+1))
        raise RuntimeError(last or f'{source}: rate limited')


def run_download(db,price_months=8,revenue_months=36,progress=None):
    if not 1<=price_months<=36 or not 1<=revenue_months<=60:raise ValueError('下載範圍超出支援上限')
    setup(db)
    # Prevent UI / CLI workers from competing or violating request pacing.
    lock=(DATA_DIR/'download.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:lock.close();raise ValueError('已有官方資料下載中，請等待目前工作完成')
    downloader=Downloader(db);tasks=[];today=datetime.now(TZ).date()
    from .daily import eod_end
    end=eod_end();start=month_shift(end,-price_months)
    from .adapters import REGISTRY,fetch
    for source in ['twse_master','tpex_master','twse_prices','tpex_prices']:
        tasks.append((source,lambda s=source:fetch(db,s)))
    for market in ['TWSE','TPEX']:
        source=market.lower()+'_income';url=REGISTRY[source]['url']
        tasks.append((source,lambda m=market,s=source,u=url:downloader.get(s,u,lambda p,u,h:normalize_income(db,m,p,u,h),refresh_daily=True)))
    for offset in range(price_months+1):
        month=month_shift(end,-offset);label=month.strftime('%Y-%m');query_day=end if offset==0 else month;url=f'https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?date={query_day:%Y/%m/%d}&response=json'
        tasks.append((f'tpex_index_history {label}',lambda m=label,u=url,r=offset==0:downloader.get('tpex_index_history',u,lambda p,u,h:normalize_tpex_index(db,p,m,u,h),refresh_daily=r,force=r)))
    # Conservative filing-season selection (not an assertion of original publication time).
    if today>=date(today.year,11,15):latest_year,latest_q=today.year,3
    elif today>=date(today.year,8,15):latest_year,latest_q=today.year,2
    elif today>=date(today.year,5,16):latest_year,latest_q=today.year,1
    elif today>=date(today.year,4,1):latest_year,latest_q=today.year-1,4
    else:latest_year,latest_q=today.year-1,3
    for offset in range(12,-1,-1):
        serial=latest_year*4+latest_q-1-offset;year=serial//4;quarter=serial%4+1
        for market,folder in [('TWSE','sii'),('TPEX','otc')]:
            form={'encodeURIComponent':'1','step':'1','firstin':'1','off':'1','isQuery':'Y','TYPEK':folder,'year':str(year-1911),'season':f'{quarter:02d}'}
            from urllib.parse import urlencode
            url='https://mopsov.twse.com.tw/mops/web/ajax_t163sb04?'+urlencode(form);source=market.lower()+'_income_history'
            tasks.append((f'{source} {year}-Q{quarter}',lambda m=market,y=year,q=quarter,s=source,u=url,f=form,r=offset==0:downloader.get(s,u,lambda p,u,h:normalize_quarter_income(db,m,p,y,q,u,h),'html',f,refresh_daily=r)))
    for offset in range(revenue_months):
        month=month_shift(today,-offset-1);label=month.strftime('%Y%m')
        for market,folder in [('TWSE','sii'),('TPEX','otc')]:
            url=f'https://mopsov.twse.com.tw/nas/t21/{folder}/t21sc03_{month.year-1911}_{month.month}.csv';source=market.lower()+'_revenue_history'
            tasks.append((f'{source} {label}',lambda m=market,l=label,s=source,u=url,r=offset==0:downloader.get(s,u,lambda p,u,h:normalize_revenues(db,m,p,l,u,h),'csv',refresh_daily=r)))
    day=end
    while day>=start:
        if day.weekday()<5:
            for market,template in PRICE_URLS.items():
                url=template.format(compact=day.strftime('%Y%m%d'),slash=day.strftime('%Y/%m/%d'));source=market.lower()+'_history';label=day.isoformat()
                tasks.append((f'{source} {label}',lambda m=market,l=label,s=source,u=url:downloader.get(s,u,lambda p,u,h:normalize_prices(db,m,p,l,u,h),refresh_daily=l>=(end-timedelta(days=7)).isoformat(),force=l==end.isoformat())))
        day-=timedelta(days=1)
    result={'completed':0,'total':len(tasks),'normalized':0,'cached':0,'errors':[],'start':start.isoformat(),'end':end.isoformat(),'current':''}
    try:
        for name,action in tasks:
            result['current']=name
            if progress:progress({**result,'errors':list(result['errors'])})
            try:
                item=action();result['normalized']+=item.get('normalized',0);result['cached']+=item.get('status')=='CACHED'
            except Exception as exc:
                db.rollback();result['errors'].append({'task':name,'error':str(exc)})
                # A blocked host must not receive hundreds of retries.
                if isinstance(exc,PermissionError):break
            result['completed']+=1
            if progress:progress({**result,'errors':list(result['errors'])})
            if name in ['twse_master','tpex_master','twse_prices','tpex_prices']:time.sleep(2)
        result['derived_quarters']=derive_quarters(db)
        result['status']='PARTIAL' if result['errors'] else 'COMPLETED'
        if progress:progress(result)
        return result
    finally:downloader.close();fcntl.flock(lock,fcntl.LOCK_UN);lock.close()


from html.parser import HTMLParser

class IncomeTableParser(HTMLParser):
    """Read only official hasBorder tables; no script execution or positional column guesses."""
    def __init__(self):
        super().__init__(convert_charrefs=True);self.tables=[];self.table=None;self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='table' and 'hasBorder' in attrs.get('class',''):
            self.table=[]
        elif self.table is not None and tag=='tr':self.row=[]
        elif self.row is not None and tag in ['td','th']:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ['td','th'] and self.cell is not None:
            self.row.append(''.join(self.cell).strip().replace('\n',''));self.cell=None
        elif tag=='tr' and self.row is not None:
            self.table.append(self.row);self.row=None
        elif tag=='table' and self.table is not None:
            self.tables.append(self.table);self.table=None


def normalize_quarter_income(db,market,text,year,quarter,url,digest):
    if '截至該季止之累計金額' not in text or '單位：新台幣仟元' not in text:raise ValueError('SCHEMA_CHANGED: income basis / units not confirmed')
    expected=['第一季','第二季','第三季','第四季'][quarter-1]
    if expected not in text and not (quarter==4 and '年度' in text):raise ValueError('Quarter response mismatch')
    parser=IncomeTableParser();parser.feed(text);count=0;stamp=datetime.now(TZ).isoformat()
    required={'公司代號','營業收入','營業利益（損失）'}
    for table in parser.tables:
        if not table or not required.issubset(table[0]):continue
        for cells in table[1:]:
            if len(cells)!=len(table[0]):raise ValueError('SCHEMA_CHANGED: income row width')
            row=dict(zip(table[0],cells));sid=f"{market}:{row['公司代號']}"
            if not db.execute("SELECT 1 FROM securities WHERE id=? AND mode='live'",(sid,)).fetchone():continue
            op=number(row['營業利益（損失）']);revenue=number(row['營業收入'])
            if op is None or revenue is None:continue
            obj={'period':f'{year}-Q{quarter}','year':year,'quarter':quarter,'op':op*1000,'revenue':revenue*1000,'opm':op/revenue if revenue else None,'basis':'YTD','available_at':stamp,'source':market.lower()+'_income_history','source_url':url,'upstream_raw_sha256':digest,'quality_flags':['OFFICIAL_CUMULATIVE_INCOME','FIRST_SEEN_ONLY']}
            db.execute('INSERT OR REPLACE INTO income_snapshots VALUES (?,?,?)',(sid,obj['period'],json.dumps(obj,ensure_ascii=False)));count+=1
    if not count:raise ValueError('SCHEMA_CHANGED: no general-industry income rows')
    db.commit();return {'normalized':count,'status':'NORMALIZED'}


def derive_quarters(db):
    count=0
    for sec in db.execute("SELECT id FROM securities WHERE mode='live'").fetchall():
        records={r['period']:json.loads(r['payload']) for r in db.execute('SELECT period,payload FROM income_snapshots WHERE security_id=?',(sec[0],))}
        for period,ytd in sorted(records.items()):
            q=ytd['quarter'];previous=records.get(f"{ytd['year']}-Q{q-1}") if q>1 else None
            if q>1 and previous is None:continue
            op=ytd['op']-(previous['op'] if previous else 0);revenue=ytd['revenue']-(previous['revenue'] if previous else 0)
            if revenue<=0:continue
            obj={'period':period,'year':ytd['year'],'quarter':q,'op':op,'opm':op/revenue,'revenue':revenue,'cashflow':None,'available_at':max(ytd['available_at'],previous['available_at'] if previous else ''),'source':'OFFICIAL_YTD_DIFFERENCE','source_url':ytd['source_url'],'input_hashes':[ytd['upstream_raw_sha256']]+([previous['upstream_raw_sha256']] if previous else []),'quality_flags':['OFFICIAL_DERIVED_QUARTER','FIRST_SEEN_ONLY','CASHFLOW_MISSING']}
            old=db.execute("SELECT payload FROM financials WHERE security_id=? AND period=? AND mode='live'",(sec[0],period)).fetchone()
            if old:
                old=json.loads(old[0])
                if old.get('op')==op and old.get('revenue')==revenue and old.get('source')==obj['source']:continue
            put_json(db,'financials',['security_id','period','mode'],[sec[0],period,'live'],obj);count+=1
    db.commit();return count


def normalize_tpex_index(db,payload,month,url,digest):
    if not isinstance(payload,dict) or str(payload.get('stat','')).lower()!='ok':raise ValueError('SCHEMA_CHANGED: index response')
    if official_date(payload.get('date',''))[:7]!=month:raise ValueError('Index month mismatch')
    table=next((t for t in payload.get('tables',[]) if {'日期','收市'}.issubset(t.get('fields',[]))),None)
    if table is None:raise ValueError('SCHEMA_CHANGED: index table')
    count=0
    for values in table.get('data',[]):
        row=dict(zip(table['fields'],values));day=official_date(row['日期']);value=number(row['收市'])
        if day[:7]!=month or value is None or value<=0:raise ValueError('Invalid index date / close')
        db.execute('INSERT OR REPLACE INTO benchmarks VALUES (?,?,?,?)',('TPEX',day,value,'live'));count+=1
    if not count:raise ValueError('SCHEMA_CHANGED: empty historical index month')
    db.commit();return {'normalized':count,'status':'NORMALIZED'}
