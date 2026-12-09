"""Company profile and official institutional trades, kept separate from signal inference."""
import json
from .normalization import number,official_date
from .storage import put_json
from .service import security

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS institutional (security_id TEXT,trade_date TEXT,payload TEXT,PRIMARY KEY(security_id,trade_date))');db.commit()

def normalize_institutional(db,market,payload,url,digest):
    setup(db)
    if market=='TWSE':
        if not isinstance(payload,dict) or payload.get('stat')!='OK':raise ValueError('TWSE 法人回應不是有效交易日資料')
        day=official_date(payload['date']);data=[dict(zip(payload['fields'],r)) for r in payload['data']]
    else:
        if not isinstance(payload,list) or not payload:raise ValueError('TPEx 法人資料格式或名單異常')
        data=payload
    count=0
    for raw in data:
        r={k.strip():v for k,v in raw.items()}
        code=str(r['證券代號'] if market=='TWSE' else r['SecuritiesCompanyCode']).strip();sid=f'{market}:{code}'
        if not db.execute("SELECT 1 FROM securities WHERE id=? AND mode='live' AND instrument_type='COMMON'",(sid,)).fetchone():continue
        if market=='TWSE':
            def n(k):return number(r[k])
            foreign={'buy':n('外陸資買進股數(不含外資自營商)')+n('外資自營商買進股數'),'sell':n('外陸資賣出股數(不含外資自營商)')+n('外資自營商賣出股數'),'net':n('外陸資買賣超股數(不含外資自營商)')+n('外資自營商買賣超股數')}
            trust={'buy':n('投信買進股數'),'sell':n('投信賣出股數'),'net':n('投信買賣超股數')}
            dealer={'buy':n('自營商買進股數(自行買賣)')+n('自營商買進股數(避險)'),'sell':n('自營商賣出股數(自行買賣)')+n('自營商賣出股數(避險)'),'net':n('自營商買賣超股數')};total=n('三大法人買賣超股數')
        else:
            day=official_date(r['Date'])
            foreign={k:number(r[v]) for k,v in [('buy','ForeignInvestorsIncludeMainlandAreaInvestors-TotalBuy'),('sell','ForeignInvestorsIncludeMainlandAreaInvestors-TotalSell'),('net','ForeignInvestorsInclude MainlandAreaInvestors-Difference')]}
            trust={k:number(r['SecuritiesInvestmentTrustCompanies-'+v]) for k,v in [('buy','TotalBuy'),('sell','TotalSell'),('net','Difference')]}
            dealer={k:number(r['Dealers-'+v]) for k,v in [('buy','TotalBuy'),('sell','TotalSell'),('net','Difference')]};total=number(r['TotalDifference'])
        groups={'foreign':foreign,'trust':trust,'dealer':dealer}
        if any(any(v is None for v in x.values()) or x['buy']<0 or x['sell']<0 or abs(x['buy']-x['sell']-x['net'])>.1 for x in groups.values()):raise ValueError('法人買賣股數缺漏或不平衡')
        if total is None or abs(sum(x['net'] for x in groups.values())-total)>.1:raise ValueError('三大法人合計與分項不平衡')
        obj={'date':day,**groups,'total_net':total,'unit':'shares','source_url':url,'raw_sha256':digest,'note':'外陸資含外資自營商；自營商含自行買賣與避險。這是法人類別淨額，不能辨識個別大戶委託。'}
        db.execute('INSERT OR REPLACE INTO institutional VALUES (?,?,?)',(sid,day,json.dumps(obj,ensure_ascii=False)));count+=1
    db.commit();return {'normalized':count,'status':'NORMALIZED'}

def profile(db,sid,mode,as_of=None):
    sec=security(db,sid,mode)
    if not sec:return None
    meta={}
    if mode=='live' and db.execute("SELECT 1 FROM sqlite_master WHERE name='security_history'").fetchone():
        record=db.execute('SELECT payload FROM security_history WHERE security_id=?'+(' AND effective_from<=?' if as_of else '')+' ORDER BY effective_from DESC LIMIT 1',(sid,as_of) if as_of else (sid,)).fetchone()
        if record:meta=json.loads(record[0])
    return {'security':sec,'company':meta,'basis':'OFFICIAL_MASTER' if meta else 'SYNTHETIC_DEMO' if mode=='demo' else 'MASTER_NOT_DOWNLOADED','as_of':meta.get('effective_from'),'missing':['本益比、股價淨值比與殖利率請看上方估值資料；EPS、每股淨值、完整股利歷史仍待補']}

def institutional(db,sid,mode,as_of=None,limit=1000,timeframe="1d"):
    setup(db)
    if mode!='live':return {'items':[],'status':'NOT_AVAILABLE','note':'DEMO 沒有合成法人資料；不以零填補。'}
    sql='SELECT payload FROM institutional WHERE security_id=?';args=[sid]
    if as_of:sql+=' AND trade_date<=?';args.append(as_of)
    values=[json.loads(r[0]) for r in db.execute(sql+' ORDER BY trade_date DESC'+(' LIMIT ?' if limit is not None else ''),[*args,*([limit] if limit is not None else [])])]
    expected=[r[0] for r in db.execute('SELECT trade_date FROM bars WHERE security_id=? AND mode=?'+(' AND trade_date<=?' if as_of else '')+' ORDER BY trade_date DESC'+(' LIMIT ?' if limit is not None else ''),[sid,mode,*([as_of] if as_of else []),*([limit] if limit is not None else [])])]
    actual={v['date'] for v in values};missing=[d for d in expected if d not in actual]
    if timeframe!='1d':
        from .service import period_key
        groups={}
        for v in reversed(values):
            key=period_key(v['date'],timeframe)
            if key not in groups:groups[key]={**v,'period':key,'sessions':0,**{k:{'buy':0,'sell':0,'net':0} for k in ['foreign','trust','dealer']},'total_net':0}
            g=groups[key];g['date']=v['date'];g['sessions']+=1;g['total_net']+=v['total_net']
            for k in ['foreign','trust','dealer']:
                for metric in ['buy','sell','net']:g[k][metric]+=v[k][metric]
        values=list(reversed(list(groups.values())))
    return {'items':values,'timeframe':timeframe,'missing_dates':missing,'saved_days':len(actual),'status':'AVAILABLE' if values else 'NOT_DOWNLOADED','latest_date':values[0]['date'] if values else None,'unit':'shares','note':'已保存的實際法人股數；缺日保留缺口，不當作零。週／月／季／年合計只加總已保存日，若有缺日不是完整期間合計。'}
