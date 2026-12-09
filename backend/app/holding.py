"""User-entered monitoring plans, independent of broker holdings and scan horizons."""
import json,uuid,math
from datetime import date
from .lifecycle import health,settings,validate
from .service import security,material,latest_date,now
from .core import atr


def setup(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS holding_plans(id TEXT PRIMARY KEY,security_id TEXT,mode TEXT,status TEXT,payload TEXT,created_at TEXT,updated_at TEXT);
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_holding ON holding_plans(security_id,mode) WHERE status='ACTIVE';''');db.commit()


def create(db,sid,mode,entry_date,entry_price,initial_stop,kind='SCENARIO',note=''):
    setup(db)
    if mode not in ['live','demo'] or kind not in ['SCENARIO','RECORDED']:raise ValueError('不支援模式或計畫種類')
    sec=security(db,sid,mode)
    if not sec or sec['instrument_type']!='COMMON':raise ValueError('目前僅支援本模式的普通股持倉／情境追蹤')
    day=latest_date(db,mode);_,bars,*_=material(db,sid,mode,day or '9999-12-31',current=True)
    if not bars or len(bars)<15 or bars[-1]['date']!=day:raise ValueError('請先補齊本股最新日線與ATR歷史')
    try:date.fromisoformat(entry_date)
    except ValueError:raise ValueError('請輸入有效成本日期')
    if entry_date>day or not any(b['date']==entry_date for b in bars):raise ValueError('成本日期須為本股已保存、且不晚於最新行情的日期')
    if not all(math.isfinite(v) and v>0 for v in [entry_price,initial_stop]) or initial_stop>=bars[-1]['close']:raise ValueError('成本須為正數；起始風險線須低於目前收盤且大於零')
    if len(note)>500:raise ValueError('觀察理由最多500字')
    if db.execute("SELECT 1 FROM holding_plans WHERE security_id=? AND mode=? AND status='ACTIVE'",(sid,mode)).fetchone():raise ValueError('此股已有追蹤計畫；請先結束舊計畫，保留原紀錄')
    from .criteria import effective
    value={'anchor_date':day,'entry_date':entry_date,'entry_price':entry_price,'initial_stop':initial_stop,'kind':kind,'note':note,'settings':settings(db),'criteria_hash':effective(db)['hash'],'basis':'USER_RECORDED_FROM_CREATION_EOD'}
    identifier=str(uuid.uuid4());stamp=now();db.execute('INSERT INTO holding_plans VALUES (?,?,?,?,?,?,?)',(identifier,sid,mode,'ACTIVE',json.dumps(value,ensure_ascii=False),stamp,stamp));db.commit();return identifier


def describe(db,row,as_of=None,market_day=None):
    item=dict(row);p=json.loads(item.pop('payload'));day=as_of or market_day or latest_date(db,item['mode'])
    if not day or p['anchor_date']>day:return None
    _,bars,*_=material(db,item['security_id'],item['mode'],day,current=as_of is None)
    values=validate(p['settings']['values']);anchor={'date':p['anchor_date'],'entry_price':p['entry_price'],'stop':p['initial_stop'],'strategies':[]}
    analysis=health(bars,anchor,values)
    if not bars or bars[-1]['date']!=day:analysis={**analysis,'underlying_state':analysis['state'],'state':'STALE','label':'行情待更新','reason':'本股最新行情落後；舊資料不能判斷今天是否仍可留倉。'}
    return {**item,**p,'analysis':analysis}


def active(db,mode='live',sid=None,as_of=None):
    setup(db);sql="SELECT * FROM holding_plans WHERE mode=? AND status='ACTIVE'";args=[mode]
    if sid:sql+=' AND security_id=?';args.append(sid)
    day=as_of or latest_date(db,mode)
    return [v for row in db.execute(sql,args) if (v:=describe(db,row,as_of,day)) is not None]


def stock(db,sid,mode='live',as_of=None):
    sec=security(db,sid,mode)
    if not sec:return None
    day=as_of or latest_date(db,mode);_,bars,*_=material(db,sid,mode,day or '9999-12-31',current=as_of is None)
    a=atr(bars[-15:]) if bars else None;close=bars[-1]['close'] if bars else None
    plans=active(db,mode,sid,as_of)
    closed=[]
    if not as_of:
        for row in db.execute("SELECT id,payload,updated_at FROM holding_plans WHERE security_id=? AND mode=? AND status='CLOSED' ORDER BY updated_at DESC LIMIT 10",(sid,mode)):
            p=json.loads(row['payload']);closed.append({'id':row['id'],'anchor_date':p['anchor_date'],'closed_at':p.get('closed_at'),'close_note':p.get('close_note'),'kind':p['kind']})
    return {'items':plans,'closed_records':closed,'as_of':bars[-1]['date'] if bars else None,'supported':sec['instrument_type']=='COMMON','defaults':{'entry_date':bars[-1]['date'] if bars else '', 'entry_price':close,'initial_stop':max(.01,close-2*a) if close and a else None},'note':'自行記錄持倉或研究情境，不連接券商、不代表實際成交。風險追蹤從建立時最新行情日開始，不把今天才訂的風險線倒套到過去成本日。設定凍結於建立時，之後全域設定不會默默改變既有計畫。'}


def close(db,identifier,note):
    setup(db);row=db.execute("SELECT * FROM holding_plans WHERE id=? AND status='ACTIVE'",(identifier,)).fetchone()
    if not row:raise ValueError('找不到有效追蹤計畫')
    if not note.strip() or len(note)>500:raise ValueError('請填寫結束追蹤原因（最多500字）')
    p=json.loads(row['payload']);p.update(closed_at=now(),close_note=note.strip())
    db.execute("UPDATE holding_plans SET status='CLOSED',payload=?,updated_at=? WHERE id=?",(json.dumps(p,ensure_ascii=False),now(),identifier));db.commit()
