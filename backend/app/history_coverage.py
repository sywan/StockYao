"""Observed sessions and source-level gaps; weekdays are candidates, not an exchange calendar."""
from datetime import date,timedelta
from urllib.parse import urlparse,parse_qs


def daily_request_key(source,url):
    if source not in ['twse_history','tpex_history','twse_institutional_history','tpex_institutional_history']:return None
    value=parse_qs(urlparse(url).query).get('date',[''])[0].replace('/','').replace('-','')
    if len(value)!=8 or not value.isdigit():return None
    return (source.split('_')[0].upper(),'institutions' if 'institutional' in source else 'prices',f'{value[:4]}-{value[4:6]}-{value[6:]}')


def coverage(db,mode='live',start=None,end=None):
    bounds=db.execute('SELECT MIN(trade_date),MAX(trade_date),COUNT(DISTINCT trade_date),COUNT(*) FROM bars WHERE mode=?',(mode,)).fetchone()
    first,last=bounds[0],bounds[1]
    start=start or first;end=end or last
    if not start or not end:return {'from':first,'to':last,'saved_days':bounds[2],'bars':bounds[3],'days':[],'years':[]}
    try:a=date.fromisoformat(start);b=date.fromisoformat(end)
    except ValueError:raise ValueError('請輸入有效日期')
    if a>b or (b-a).days>36525:raise ValueError('請選擇順序正確、100年內的區間')
    quotes={(r[0],r[1]):r[2] for r in db.execute('SELECT s.market,b.trade_date,COUNT(*) FROM bars b JOIN securities s ON s.id=b.security_id WHERE b.mode=? AND b.trade_date BETWEEN ? AND ? GROUP BY s.market,b.trade_date',(mode,start,end))}
    flows={}
    if mode=='live' and db.execute("SELECT 1 FROM sqlite_master WHERE name='institutional'").fetchone():
        flows={(r[0],r[1]):r[2] for r in db.execute('SELECT s.market,i.trade_date,COUNT(*) FROM institutional i JOIN securities s ON s.id=i.security_id WHERE i.trade_date BETWEEN ? AND ? GROUP BY s.market,i.trade_date',(start,end))}
    requests={}
    if mode=='live' and db.execute("SELECT 1 FROM sqlite_master WHERE name='download_requests'").fetchone():
        for r in db.execute('SELECT source,url,status FROM download_requests'):
            key=daily_request_key(r[0],r[1])
            if key:requests[key]=r[2]
    days=[];years={};day=a
    while day<=b:
        text=day.isoformat();markets=[]
        for market in ['TWSE','TPEX']:
            item={'market':market}
            for kind,counts in [('prices',quotes),('institutions',flows)]:
                n=counts.get((market,text),0);source=requests.get((market,kind,text))
                state='SAVED' if n else 'SOURCE_EMPTY' if source=='NO_DATA' else 'MISSING_IMPORT' if source in ['NORMALIZED','NORMALIZED_YTD'] else 'ERROR' if source else 'UNREQUESTED'
                item[kind]={'rows':n,'state':state,'source_status':source}
            markets.append(item)
        if day.weekday()<5 or any(m['prices']['rows'] or m['institutions']['rows'] for m in markets):
            saved=any(m['prices']['rows'] for m in markets)
            days.append({'date':text,'saved':saved,'markets':markets})
            y=years.setdefault(text[:4],{'year':text[:4],'saved_days':0,'candidate_days':0,'price_rows':0,'markets':{m:{'saved_days':0,'unresolved_days':0,'source_empty_days':0,'institution_days':0} for m in ['TWSE','TPEX']}})
            y['candidate_days']+=1;y['saved_days']+=int(saved);y['price_rows']+=sum(m['prices']['rows'] for m in markets)
            for m in markets:
                v=y['markets'][m['market']];v['saved_days']+=int(m['prices']['rows']>0);v['institution_days']+=int(m['institutions']['rows']>0);v['source_empty_days']+=int(m['prices']['state']=='SOURCE_EMPTY');v['unresolved_days']+=int(m['prices']['state'] not in ['SAVED','SOURCE_EMPTY'])
        day+=timedelta(days=1)
    return {'from':first,'to':last,'saved_days':bounds[2],'bars':bounds[3],'selected_from':start,'selected_to':end,'years':list(years.values()),'days':days,'note':'交易日以實際保存行情辨識；未有行情的平日僅為候選日，非已核實交易日。官方無資料可能是假日或來源未提供。整市場有資料不表示逐檔完整；停牌、新上市、下市與個別缺漏須另查。'}
