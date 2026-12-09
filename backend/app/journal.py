"""Immutable scan snapshots, distinct from retrospective reconstruction.
Forward close changes are observations, not simulated fills or predictive accuracy.
"""
import hashlib,json,uuid,zlib
from datetime import date
from .service import now,do_scan


def decode(row):return json.loads(zlib.decompress(row['items']).decode())


def counts(items):
    context=any('radar' in x for x in items)
    return {**{k:sum(candidate(x,k) for x in items) for k in ['READY','CARRY','RISK','PREP_EXPIRED']},'scanned':len(items),'TRIGGERED':sum(x.get('research',{}).get('state')=='TRIGGERED' for x in items),'WATCH':sum(x.get('research',{}).get('state')=='WATCH' for x in items),**{k:sum(x.get('radar',{}).get('stage')==k for x in items) if context else None for k in ['SETUP','FOLLOW_UP','INVALIDATED']}}


def capture(db,result,mode,kind='CAPTURED',captured_at=None):
    raw=json.dumps(result['items'],ensure_ascii=False,sort_keys=True).encode()
    settings=result.get('criteria') or {};radar=result.get('radar_criteria') or settings.get('radar_criteria') or {}
    life=result.get('lifecycle_criteria') or settings.get('lifecycle_criteria') or {}
    if life:radar={**radar,'hash':hashlib.sha256((radar.get('hash','')+'|'+life.get('hash','')).encode()).hexdigest()[:12]}
    digest=hashlib.sha256(raw+json.dumps({'settings':settings.get('hash'),'radar':radar.get('hash'),'version':result.get('strategy_version')},sort_keys=True).encode()).hexdigest()
    header={k:v for k,v in result.items() if k!='items'};header['category_counts']=counts(result['items'])
    header['basis']='實際保存的掃描內容，請核對保存時間與行情日期' if kind=='CAPTURED' else '由既有保存表匯入；時間為舊表最後保存時間，並非原始首發時間' if kind=='LEGACY' else '目前規則歷史回算；不是當時已發出的提醒，非樣本外績效'
    rid=str(uuid.uuid4())
    db.execute('INSERT OR IGNORE INTO scan_journal VALUES (?,?,?,?,?,?,?,?,?,?,?)',(rid,result['scan_id'],mode,result['as_of'],captured_at or now(),kind,settings.get('hash','UNKNOWN'),radar.get('hash',''),json.dumps(header,ensure_ascii=False),zlib.compress(raw),digest))
    row=db.execute('SELECT id FROM scan_journal WHERE scan_id=? AND kind=? AND payload_hash=?',(result['scan_id'],kind,digest)).fetchone()
    return row[0]


def migrate_legacy(db):
    if db.execute("SELECT 1 FROM preferences WHERE key='journal_legacy_migrated_v1'").fetchone():return
    for scan in db.execute('SELECT * FROM scans ORDER BY created_at').fetchall():
        items=[json.loads(r[0]) for r in db.execute('SELECT payload FROM signals WHERE scan_id=? ORDER BY security_id',(scan['id'],))]
        stored=db.execute('SELECT payload FROM scan_settings WHERE scan_id=?',(scan['id'],)).fetchone();settings=json.loads(stored[0]) if stored else {}
        capture(db,{'scan_id':scan['id'],'as_of':scan['as_of'],'strategy_version':scan['version'],'manifest_hash':scan['manifest'],'criteria':settings,'radar_criteria':settings.get('radar_criteria'),'items':items},scan['mode'],'LEGACY',scan['created_at'])
    db.execute("INSERT OR REPLACE INTO preferences VALUES ('journal_legacy_migrated_v1','true')");db.commit()


def header(row):
    return {k:row[k] for k in ['id','scan_id','mode','as_of','captured_at','kind','settings_hash','radar_hash','payload_hash']}|{'summary':json.loads(row['summary'])}


def list_runs(db,mode,start=None,end=None,kind=None):
    clauses=['mode=?'];args=[mode]
    for clause,value in [('as_of>=?',start),('as_of<=?',end),('kind=?',kind)]:
        if value:clauses.append(clause);args.append(value)
    records=db.execute('SELECT id,scan_id,mode,as_of,captured_at,kind,settings_hash,radar_hash,payload_hash,summary FROM scan_journal WHERE '+' AND '.join(clauses)+' ORDER BY as_of DESC,captured_at DESC LIMIT 1000',args).fetchall()
    return {'items':[header(r) for r in records],'limit':1000,'note':'同一天可能有不同設定或資料版本的多份保存；完全相同內容不重複封存。回算與實際保存分開。'}


def candidate(item,category):
    state=item.get('research',{}).get('state');stage=item.get('radar',{}).get('stage')
    if category=='ALL':return True
    if category in ['TRIGGERED','WATCH']:return state==category
    life=item.get('lifecycle',{});prep=life.get('preparation',{}).get('state');hold=life.get('continuation',{}).get('state')
    if category=='READY':return prep in ['WARMING','COMPRESSION','RETEST']
    if category=='CARRY':return hold in ['STRONG','CONSOLIDATING']
    if category=='RISK':return hold in ['WEAKENING','RISK_BREACH','TIME_REVIEW']
    if category=='PREP_EXPIRED':return prep=='EXPIRED'
    if category=='CANDIDATES':return candidate(item,'READY') or candidate(item,'CARRY') or candidate(item,'RISK') or state in ['TRIGGERED','WATCH'] or stage in ['SETUP','FOLLOW_UP','INVALIDATED']
    return stage==category


def observations(db,mode,as_of,items):
    calendars={}
    for market in {x.get('market') for x in items}:
        calendars[market]=[r[0] for r in db.execute("SELECT DISTINCT b.trade_date FROM bars b JOIN securities s ON s.id=b.security_id WHERE b.mode=? AND s.market=? AND b.trade_date>? ORDER BY b.trade_date LIMIT 10",(mode,market,as_of))]
    if not items:return
    placeholders=','.join('?' for _ in items);last=max([d for days in calendars.values() for d in days],default=as_of)
    quotes={(r[0],r[1]):r[2] for r in db.execute(f'SELECT security_id,trade_date,json_extract(payload,\'$.close\') FROM bars WHERE mode=? AND security_id IN ({placeholders}) AND trade_date>? AND trade_date<=?',[mode,*[x['security_id'] for x in items],as_of,last])}
    for item in items:
        changes={};calendar=calendars.get(item.get('market'),[]);base=item.get('close')
        for lag in [1,3,5,10]:
            target=calendar[lag-1] if len(calendar)>=lag else None;close=quotes.get((item['security_id'],target)) if target else None
            reason='尚無該未來市場交易日' if not target else '該市場交易日本股缺行情' if close is None else None
            if item.get('trade_date')!=as_of:close=None;reason='基準日個股行情落後，不計算後續變化'
            changes[str(lag)]={'date':target,'close':close,'change':close/base-1 if close is not None and base else None,'reason':reason}
        item['observations']=changes


def detail(db,rid,category='CANDIDATES',q='',offset=0,limit=100):
    row=db.execute('SELECT * FROM scan_journal WHERE id=?',(rid,)).fetchone()
    if not row:return None
    all_items=decode(row)
    previous=db.execute('SELECT * FROM scan_journal WHERE mode=? AND kind=? AND settings_hash=? AND radar_hash=? AND as_of<? ORDER BY as_of DESC,captured_at DESC LIMIT 1',(row['mode'],row['kind'],row['settings_hash'],row['radar_hash'],row['as_of'])).fetchone() if row['settings_hash']!='UNKNOWN' else None
    before={i['security_id']:i for i in decode(previous)} if previous else {}
    old_ids={sid for sid,i in before.items() if candidate(i,'CANDIDATES')};new_ids={i['security_id'] for i in all_items if candidate(i,'CANDIDATES')}
    query=q.casefold().strip()
    filtered=[dict(i) for i in all_items if candidate(i,category) and (not query or query in (i.get('symbol','')+' '+i.get('name','')).casefold())]
    filtered.sort(key=lambda x:x.get('symbol',''))
    page=filtered[offset:offset+limit]
    for i in page:
        old=before.get(i['security_id']);i['previous']={'research':old.get('research'),'radar_stage':old.get('radar',{}).get('stage'),'date':previous['as_of']} if old else None
    observations(db,row['mode'],row['as_of'],page)
    return {**header(row),'items':page,'total':len(filtered),'offset':offset,'limit':limit,'compared_to':header(previous) if previous else None,'entered':sorted(new_ids-old_ids) if previous else [],'left':[{'security_id':sid,'symbol':before[sid].get('symbol'),'name':before[sid].get('name'),'previous_research':before[sid].get('research'),'previous_stage':before[sid].get('radar',{}).get('stage'),'current_research':next((x.get('research') for x in all_items if x['security_id']==sid),None)} for sid in sorted(old_ids-new_ids)] if previous else [],'outcome_note':'後1／3／5／10個市場交易日收盤相對基準日收盤的未還原變化；缺日不補零。不是下一日開盤可成交報酬，未扣費稅，非策略勝率。'}


def rebuild(db,mode,start,end,progress=None):
    start=date.fromisoformat(start);end=date.fromisoformat(end)
    if not 0<=(end-start).days<=30:raise ValueError('每次歷史回算最多31個日曆日')
    from .criteria import effective
    from .radar import settings as radar_settings
    settings=effective(db);radar=radar_settings(db)
    from .lifecycle import settings as lifecycle_settings
    life=lifecycle_settings(db)
    days=[r[0] for r in db.execute("SELECT DISTINCT b.trade_date FROM bars b JOIN securities s ON s.id=b.security_id WHERE b.mode=? AND s.instrument_type='COMMON' AND b.trade_date BETWEEN ? AND ? ORDER BY b.trade_date",(mode,str(start),str(end)))]
    result={'completed':0,'total':len(days),'current':'準備回算','settings_hash':settings['hash'],'radar_hash':radar['hash'],'errors':[],'run_ids':[]}
    for day in days:
        result['current']=day
        if progress:progress(result)
        try:
            scan=do_scan(db,mode,day,persist=False,settings_override=settings,radar_override=radar,lifecycle_override=life)
            result['run_ids'].append(capture(db,scan,mode,'RECONSTRUCTED'));db.commit()
        except Exception as exc:db.rollback();result['errors'].append({'task':day,'error':str(exc)})
        result['completed']+=1
        if progress:progress(result)
    result['status']='PARTIAL' if result['errors'] else 'COMPLETED'
    if progress:progress(result)
    return result
