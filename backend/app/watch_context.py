"""Manual watch reasons and saved-scan context; never inferred investment intent."""
import json
from .service import now

TAGS={'未註記','訊號觀察','持倉追蹤','長線研究','其他'}

def read(db,sid):
    row=db.execute('SELECT * FROM watch_context WHERE security_id=?',(sid,)).fetchone()
    if not row:return {'added_at':None,'category':'未註記','reason':'','snapshot':None,'updated_at':None}
    result=dict(row);result['snapshot']=json.loads(result['snapshot']) if result['snapshot'] else None
    return result

def capture_add(db,sid,scan_id=None):
    if db.execute('SELECT 1 FROM watchlist_items WHERE security_id=? AND (list_id=1 OR list_id>3)',(sid,)).fetchone():return
    sec=db.execute('SELECT mode FROM securities WHERE id=?',(sid,)).fetchone()
    if not sec:return
    query='SELECT s.id,s.as_of,s.version,g.payload FROM scans s JOIN signals g ON g.scan_id=s.id WHERE g.security_id=? AND s.mode=?'
    args=[sid,sec['mode']]
    if scan_id:query+=' AND s.id=?';args.append(scan_id)
    row=db.execute(query+' ORDER BY s.created_at DESC LIMIT 1',args).fetchone()
    snap=None
    if row:
        item=json.loads(row['payload']);settings=db.execute('SELECT payload FROM scan_settings WHERE scan_id=?',(row['id'],)).fetchone()
        snap={'scan_id':row['id'],'as_of':row['as_of'],'rule_version':row['version'],'settings_hash':json.loads(settings[0]).get('hash') if settings else None,'state':item.get('research',{}).get('state',item.get('state')),'strategies':item.get('research',{}).get('strategies') or item.get('strategies',[]),'stage':item.get('radar',{}).get('label'),'basis':'SAVED_SCAN_CONTEXT_AT_ADD'}
    stamp=now()
    db.execute("INSERT INTO watch_context(security_id,added_at,category,reason,snapshot,updated_at) VALUES (?,?,'未註記','',?,?) ON CONFLICT(security_id) DO UPDATE SET added_at=excluded.added_at,snapshot=excluded.snapshot,updated_at=excluded.updated_at",(sid,stamp,json.dumps(snap,ensure_ascii=False) if snap else None,stamp))

def saved_triggers(db,ids,mode,as_of):
    result={sid:[] for sid in ids}
    if not ids or not as_of:return result
    marks=','.join('?' for _ in ids)
    records=db.execute(f'SELECT g.security_id,g.payload,s.as_of,s.version,s.created_at,ss.payload AS settings FROM signals g JOIN scans s ON s.id=g.scan_id LEFT JOIN scan_settings ss ON ss.scan_id=s.id WHERE g.security_id IN ({marks}) AND s.mode=? AND s.as_of<? ORDER BY s.as_of DESC,s.created_at DESC',[*ids,mode,as_of])
    seen=set()
    for row in records:
        sid=row['security_id'];key=(sid,row['as_of'])
        if key in seen or len(result[sid])>=5:continue
        seen.add(key);item=json.loads(row['payload']);research=item.get('research',{})
        triggered=research.get('state')=='TRIGGERED' or (not research and item.get('state') in ['TRIGGERED','REVIEW_PENDING','REVIEW_READY'] and item.get('strategies'))
        if not triggered:continue
        result[sid].append({'date':row['as_of'],'strategies':research.get('strategies') or item.get('strategies',[]),'settings_hash':json.loads(row['settings']).get('hash') if row['settings'] else None,'rule_version':row['version'],'basis':'SAVED_SCAN','captured_at':row['created_at']})
    return result
