"""Dated official valuations/disclosures and attributed news headlines.
Keep unavailable history explicit; no article bodies or invented missing values.
"""
import hashlib
import json
import xml.etree.ElementTree as ET
from datetime import datetime,timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode,urlparse
import httpx
from .normalization import official_date,number
from .service import now,TZ


def setup(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS valuations(security_id TEXT,trade_date TEXT,payload TEXT,PRIMARY KEY(security_id,trade_date));
    CREATE TABLE IF NOT EXISTS disclosures(id TEXT PRIMARY KEY,security_id TEXT,published_at TEXT,first_seen_at TEXT,payload TEXT);
    CREATE TABLE IF NOT EXISTS news_items(id TEXT PRIMARY KEY,security_id TEXT,published_at TEXT,first_seen_at TEXT,payload TEXT);
    CREATE TABLE IF NOT EXISTS news_fetches(security_id TEXT PRIMARY KEY,fetched_at TEXT);
    ''');db.commit()


def normalize(db,source,payload,url,digest):
    setup(db)
    if not isinstance(payload,list):raise ValueError('SCHEMA_CHANGED: expected official array')
    market=source.split('_')[0].upper();stamp=now();count=0
    for raw in payload:
        r={k.strip():v for k,v in raw.items()}
        code=r.get('Code') if source.endswith('valuation') and market=='TWSE' else r.get('公司代號',r.get('SecuritiesCompanyCode'))
        if code is None:raise ValueError('SCHEMA_CHANGED: missing security code')
        sid=f'{market}:{str(code).strip()}'
        if not db.execute("SELECT 1 FROM securities WHERE id=? AND mode='live'",(sid,)).fetchone():continue
        if source.endswith('valuation'):
            day=official_date(r['Date'])
            keys=('PEratio','PBratio','DividendYield') if market=='TWSE' else ('PriceEarningRatio','PriceBookRatio','YieldRatio')
            if not set(keys).issubset(r):raise ValueError('SCHEMA_CHANGED: valuation columns')
            def optional(value):
                if str(value).strip().upper() in ['N/A','NA','-']:return None
                return number(value)
            pe,pb,dy=[optional(r[k]) for k in keys]
            obj={'date':day,'pe':pe,'pb':pb,'dividend_yield':dy/100 if dy is not None else None,'dividend_per_share':optional(r.get('DividendPerShare')),'source_url':url,'fetched_at':stamp,'raw_sha256':digest}
            db.execute('INSERT OR REPLACE INTO valuations VALUES (?,?,?)',(sid,day,json.dumps(obj,ensure_ascii=False)))
        else:
            title=str(r['主旨']).strip();day=official_date(r['發言日期']);clock=str(r['發言時間']).strip().zfill(6)
            published=datetime.fromisoformat(f'{day}T{clock[:2]}:{clock[2:4]}:{clock[4:]}+08:00').isoformat()
            obj={'title':title,'published_at':published,'event_date':official_date(r['事實發生日']),'body':r['說明'],'source_url':url,'source':'公開資訊觀測站／'+market,'fetched_at':stamp,'raw_sha256':digest}
            identity=hashlib.sha256(f'{sid}|{published}|{title}'.encode()).hexdigest()
            db.execute('INSERT INTO disclosures VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(identity,sid,published,stamp,json.dumps(obj,ensure_ascii=False)))
        count+=1
    db.commit();return {'normalized':count,'status':'NORMALIZED'}


def read(db,sid,as_of=None):
    setup(db)
    cutoff=(as_of+'T20:30:00+08:00') if as_of else '9999'
    valuation=db.execute('SELECT payload FROM valuations WHERE security_id=? AND trade_date<=?'+(' AND json_extract(payload,\'$.fetched_at\')<=?' if as_of else '')+' ORDER BY trade_date DESC LIMIT 1',(sid,as_of,cutoff) if as_of else (sid,'9999')).fetchone()
    announcements=[json.loads(r[0]) for r in db.execute('SELECT payload FROM disclosures WHERE security_id=? AND published_at<=? AND first_seen_at<=? ORDER BY published_at DESC LIMIT 100',(sid,cutoff,cutoff))]
    news=[json.loads(r[0]) for r in db.execute('SELECT payload FROM news_items WHERE security_id=? AND published_at<=? AND first_seen_at<=? ORDER BY published_at DESC LIMIT 40',(sid,cutoff,cutoff))]
    fetched=db.execute('SELECT fetched_at FROM news_fetches WHERE security_id=?',(sid,)).fetchone()
    return {'valuation':json.loads(valuation[0]) if valuation else None,'announcements':announcements,'news':news,'news_fetched_at':fetched[0] if fetched and not as_of else None,'note':'重大訊息為官方最新清單並逐次累積；新聞為 Google News RSS 標題索引，可能含社群／推廣文章、同名、重複或漏收，請開啟原文核對。並非完整歷史新聞庫。回放只顯示當時已保存資料。'}


def parse_news(xml):
    root=ET.fromstring(xml);items=[]
    if root.tag!='rss':raise ValueError('新聞來源格式異常')
    for node in root.findall('./channel/item')[:40]:
        title=node.findtext('title','').strip();link=node.findtext('link','').strip()
        if not title or urlparse(link).scheme!='https' or urlparse(link).hostname!='news.google.com':continue
        try:published=parsedate_to_datetime(node.findtext('pubDate')).astimezone(TZ).isoformat()
        except (ValueError,TypeError,AttributeError):continue
        items.append({'title':title,'url':link,'published_at':published,'publisher':node.findtext('source',''),'source':'Google News RSS'})
    return items


def refresh_news(db,sec):
    setup(db);sid=sec['id'];stamp=now()
    previous=db.execute('SELECT fetched_at FROM news_fetches WHERE security_id=?',(sid,)).fetchone()
    if previous and datetime.fromisoformat(previous[0])>datetime.now(TZ)-timedelta(minutes=15):return read(db,sid)
    query=f'"{sec["name"]}" {sec["symbol"]} 股票'
    url='https://news.google.com/rss/search?'+urlencode({'q':query,'hl':'zh-TW','gl':'TW','ceid':'TW:zh-Hant'})
    response=httpx.get(url,timeout=20,follow_redirects=False);response.raise_for_status()
    if len(response.content)>2_000_000:raise ValueError('新聞回應超出預期大小')
    items=parse_news(response.content)
    for obj in items:
        identity=hashlib.sha256(f'{sid}|{obj["url"]}'.encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO news_items VALUES (?,?,?,?,?)',(identity,sid,obj['published_at'],stamp,json.dumps(obj,ensure_ascii=False)))
    db.execute('INSERT OR REPLACE INTO news_fetches VALUES (?,?)',(sid,stamp));db.commit()
    return read(db,sid)
