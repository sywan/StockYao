"""Separate ETF identities, raw-price research and resumable official downloads."""
import fcntl
import hashlib
import json
import math
import re
import statistics
from datetime import datetime,timedelta
from html.parser import HTMLParser
from pathlib import Path
from .storage import DATA_DIR,rows
from .normalization import official_date
from .history import Downloader,setup,normalize_prices,PRICE_URLS,month_shift,TZ

MASTER_URLS={m:f'https://isin.twse.com.tw/isin/C_public.jsp?strMode={n}' for m,n in [('TWSE',2),('TPEX',4)]}

class IsinParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.rows=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='tr':self.row=[]
        elif tag in ['td','th'] and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ['td','th'] and self.cell is not None:self.row.append(''.join(self.cell).strip());self.cell=None
        elif tag=='tr' and self.row is not None:self.rows.append(self.row);self.row=None

def parse_master(text,market):
    p=IsinParser();p.feed(text);category='';out=[]
    for row in p.rows:
        if len(row)==1:
            category=row[0];continue
        if len(row)<6 or 'ETF' not in category.upper() or 'ETN' in category.upper():continue
        identity=re.split(r'\s+',row[0],maxsplit=1)
        if len(identity)!=2 or not re.fullmatch(r'[0-9A-Z]{4,8}',identity[0]):continue
        code,name=identity
        if not re.fullmatch(r'TW[A-Z0-9]{10}',row[1]):raise ValueError('ETF ISIN 格式異常')
        out.append({'id':f'{market}:{code}','market':market,'symbol':code,'name':name,'industry':'ETF','instrument_type':'ETF','isin':row[1],'listing_date':official_date(row[2]),'category':category,'cfi':row[5]})
    if not out:raise ValueError('官方 ETF 分類表格式改變或名單為空；保留原主檔')
    return out

def normalize_master(db,market,text,url,digest):
    records=parse_master(text,market)
    db.execute('CREATE TABLE IF NOT EXISTS etf_metadata (security_id TEXT PRIMARY KEY,payload TEXT)')
    for x in records:
        existing=db.execute('SELECT instrument_type FROM securities WHERE id=?',(x['id'],)).fetchone()
        if existing and existing[0]=='COMMON':raise ValueError('ETF 與普通股身分衝突')
        db.execute('INSERT INTO securities VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,industry=excluded.industry,instrument_type=excluded.instrument_type',(x['id'],market,x['symbol'],x['name'],'ETF','ETF','live'))
        db.execute('INSERT OR REPLACE INTO etf_metadata VALUES (?,?)',(x['id'],json.dumps({**x,'source_url':url,'raw_sha256':digest,'retrieved_at':datetime.now(TZ).isoformat()},ensure_ascii=False)))
    db.commit();return {'normalized':len(records),'status':'NORMALIZED'}

def analyse(bars):
    result={'history_days':len(bars),'close':None,'trade_date':None,'sma20':None,'sma60':None,'return20':None,'return60':None,'volatility20':None,'drawdown60':None,'rvol':None,'turnover20':None,'breakout20':None,'trend':'歷史不足'}
    if not bars:return result
    closes=[x['close'] for x in bars];result.update(close=closes[-1],trade_date=bars[-1]['date'])
    if len(bars)>=20:
        result['sma20']=statistics.mean(closes[-20:]);result['turnover20']=statistics.median([x['turnover'] for x in bars[-20:]]) if all(x.get('turnover') is not None for x in bars[-20:]) else None
    if len(bars)>=21:
        result['return20']=closes[-1]/closes[-21]-1
        returns=[math.log(closes[i]/closes[i-1]) for i in range(len(closes)-20,len(closes))]
        result['volatility20']=statistics.stdev(returns)*math.sqrt(252)
        volume=statistics.mean(x['volume'] for x in bars[-21:-1]);result['rvol']=bars[-1]['volume']/volume if volume>0 else None
        result['breakout20']=closes[-1]>max(x['high'] for x in bars[-21:-1])
    if len(bars)>=60:
        result['sma60']=statistics.mean(closes[-60:]);peak=closes[-60];drawdown=0
        for close in closes[-60:]:peak=max(peak,close);drawdown=min(drawdown,close/peak-1)
        result['drawdown60']=drawdown
        result['trend']='多頭排列' if closes[-1]>result['sma20']>result['sma60'] else '空頭排列' if closes[-1]<result['sma20']<result['sma60'] else '均線交錯'
    if len(bars)>=61:result['return60']=closes[-1]/closes[-61]-1
    return result

def research(db,mode='live'):
    metadata={}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='etf_metadata'").fetchone():metadata={r[0]:json.loads(r[1]) for r in db.execute('SELECT * FROM etf_metadata')}
    items=[]
    for sec in db.execute("SELECT * FROM securities WHERE mode=? AND instrument_type='ETF' ORDER BY symbol",(mode,)):
        x=dict(sec);meta=metadata.get(x['id'],{});x.update(analyse(rows(db,'bars',x['id'],mode)))
        # Name marker is a product risk hint, not an inferred official fund classification.
        x.update(category=meta.get('category','ETF'),special=bool(re.search('正2|反1|反向|槓桿',x['name'])),metadata=meta)
        items.append(x)
    latest=max((x['trade_date'] for x in items if x['trade_date']),default=None)
    for x in items:x['stale']=x['trade_date']!=latest
    return {'items':items,'as_of':latest,'total':len(items),'with_price':sum(x['close'] is not None for x in items),'ready':sum(x['history_days']>=61 for x in items),'basis':'OFFICIAL_UNADJUSTED_PRICE','rules_version':'ETF_PRICE_v1','limitations':['報酬、波動與回撤依未還原市價計算；除息與分割會影響數值，不代表含息總報酬。','未取得可核對的淨值、配息及追蹤指數序列，因此不計算折溢價、殖利率或追蹤誤差。','槓桿／反向以基金名稱標記提示；預設排除，可自行選擇顯示。']}

def reuse_quotes(db,market,day,url,downloader):
    cached=db.execute('SELECT * FROM download_requests WHERE url=?',(url,)).fetchone()
    if cached and cached['status'] in ['NORMALIZED','NO_DATA']:
        path=Path(cached['path'])
        if not path.exists():path=DATA_DIR/'raw'/path.name
        if path.exists():
            raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=cached['sha256']:raise ValueError('原始行情快取雜湊不符')
            result=normalize_prices(db,market,json.loads(raw),day,url,cached['sha256'],instrument_type='ETF')
            return {**result,'cached':True}
    # A missing raw file must be fetched again, never reported as a successful cache hit.
    return downloader.get(market.lower()+'_history',url,lambda p,u,h:normalize_prices(db,market,p,day,u,h,instrument_type='ALL'),force=True)


def run_download(db,price_months=8,progress=None):
    setup(db);lock=(DATA_DIR/'download.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:lock.close();raise ValueError('已有官方資料下載中，請等待完成')
    downloader=Downloader(db);end=datetime.now(TZ).date()-timedelta(days=1);start=month_shift(end,-price_months)
    tasks=[]
    for market,url in MASTER_URLS.items():
        def master(m=market,u=url):
            return downloader.get('etf_'+m.lower()+'_master',u,lambda text,u,h:normalize_master(db,m,text,u,h),fmt='html-big5',refresh_daily=True)
        tasks.append((f'{market} ETF 官方名單',master))
    day=end
    while day>=start:
        if day.weekday()<5:
            for market,template in PRICE_URLS.items():
                label=day.isoformat();url=template.format(compact=day.strftime('%Y%m%d'),slash=day.strftime('%Y/%m/%d'))
                def quotes(m=market,l=label,u=url):
                    # Old stock downloads already contain ETF rows; reparse the preserved raw response.
                    return reuse_quotes(db,m,l,u,downloader)
                tasks.append((f'{market} ETF {label}',quotes))
        day-=timedelta(days=1)
    result={'completed':0,'total':len(tasks),'normalized':0,'cached':0,'errors':[],'current':'準備 ETF 下載'}
    try:
        for name,action in tasks:
            result['current']=name
            if progress:progress(result)
            try:
                got=action();result['normalized']+=got.get('normalized',0);result['cached']+=bool(got.get('cached'))
            except Exception as exc:
                db.rollback();result['errors'].append({'task':name,'error':str(exc)})
                if '官方名單' in name:break
            result['completed']+=1
            if progress:progress(result)
        result['status']='PARTIAL' if result['errors'] else 'COMPLETED'
        if progress:progress(result)
        return result
    finally:downloader.close();fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
