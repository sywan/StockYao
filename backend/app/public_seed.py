"""Fictional OHLCV examples for public trial only; no user or market DB access."""
import json,math
from .storage import put_json

def enrich(db):
    if db.execute("SELECT 1 FROM preferences WHERE key='public_seed_v065'").fetchone():return
    from .criteria import DEFAULT,validate
    from .price_signal import DEFAULT as PRICE
    settings=validate('default',DEFAULT,['A','B','C'],'price_first',PRICE)
    db.execute("INSERT OR REPLACE INTO preferences VALUES ('strategy_settings',?)",(json.dumps(settings),))
    base=[json.loads(r[0]) for r in db.execute("SELECT payload FROM bars WHERE security_id='DEMO:A001' ORDER BY trade_date")]
    for sid,name,kind in [('DEMO:A001','曜動科技（合成）','A'),('DEMO:B002','凌峰材料（合成）','B'),('DEMO:C003','旭日工業（合成）','C'),('DEMO:D004','蓄勢資訊（合成）','READY'),('DEMO:E005','回撤製造（合成）','RISK'),('DEMO:H008','續強動能（合成）','CARRY')]:
        db.execute("INSERT OR REPLACE INTO securities VALUES (?,?,?,?,?,?,?)",(sid,'DEMO',sid.split(':')[1],name,'合成教材','COMMON','demo'))
        db.execute("DELETE FROM fact_versions WHERE dataset='bars' AND security_id=? AND mode='demo'",(sid,))
        values=[]
        for i,b in enumerate(base):
            close=49+.15*math.sin(i);spread=2 if kind in ['CARRY','RISK'] else 1.5;volume=600000
            if kind=='B' and i>=len(base)-16:close=40+(i-(len(base)-16))*.78 if i<len(base)-6 else 47.5+.12*(i-(len(base)-6));spread=1.2
            if kind=='C' and i>=len(base)-26:close=66-(i-(len(base)-26))*.9 if i<len(base)-11 else 47.5+.16*(i-(len(base)-11));spread=1.5
            if kind=='READY' and i>=len(base)-5:close=48.6+.25*(i-(len(base)-5));volume=350000;spread=.7
            if kind in ['A','B','C'] and i==len(base)-6:close=47.5 if kind!='C' else 48
            if kind in ['A','B','C'] and i==len(base)-2:close=49.3 if kind!='B' else 48.2
            if kind in ['CARRY','RISK'] and i>=len(base)-5:
                spread=2;close=[53.5,54,54.5,55,55.5][i-(len(base)-5)] if kind=='CARRY' else [53.5,54,50,46,44][i-(len(base)-5)];volume=2000000 if i==len(base)-5 else 650000
            if i==len(base)-1 and kind in ['A','B','C']:close={'A':52.8,'B':51.5,'C':52}[kind];volume=2000000
            opening=close-.2;low=close-spread;high=close+(.15 if kind=='READY' else spread)
            if (kind in ['A','B','C'] and i==len(base)-1) or kind in ['CARRY','RISK'] and i==len(base)-5:opening=close-2.5;low=opening-.2;high=close+.15
            obj={**b,'open':round(opening,2),'low':round(low,2),'high':round(high,2),'close':round(close,2),'volume':volume,'turnover':round(volume*close),'source':'SYNTHETIC_PUBLIC_DEMO','status':'NORMAL'}
            obj['reference_price']=values[-1]['close'] if values else close
            values.append(obj);put_json(db,'bars',['security_id','trade_date','mode'],[sid,obj['date'],'demo'],obj)
    for n in range(1,4):
        sid=f'DEMO:ETF{n:02d}';db.execute('INSERT OR REPLACE INTO securities VALUES (?,?,?,?,?,?,?)',(sid,'DEMO',f'ETF{n:02d}',f'示範基金{n}（合成）','合成教材','ETF','demo'))
        for i,b in enumerate(base):
            close=20+n*5+i*.03+math.sin(i/9)*n*.2;obj={**b,'open':close-.1,'high':close+.2,'low':close-.2,'close':round(close,2),'volume':3000000,'turnover':3000000*close,'source':'SYNTHETIC_PUBLIC_DEMO'}
            put_json(db,'bars',['security_id','trade_date','mode'],[sid,b['date'],'demo'],obj)
    db.execute("INSERT INTO preferences VALUES ('public_seed_v065',?)",(json.dumps({'synthetic':True}),));db.commit()
