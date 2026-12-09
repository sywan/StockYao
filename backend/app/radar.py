"""Independent EOD preparation and post-trigger context, not a forecast model.
Numeric A/B/C gates remain unchanged. Past triggers use only price prefixes.
"""
import hashlib,json,math,statistics
from .core import high_before,sma

VERSION='PV_RADAR_CONTEXT_v1'
DEFAULT={'setup_distance_pct':10.,'setup_volume_ratio':1.,'followup_sessions':10}
FIELDS=[('setup_distance_pct','先期準備：距突破位上限',1,20,'%'),('setup_volume_ratio','先期準備：近5日／此前20日均量上限',.2,2,'倍'),('followup_sessions','發動後追蹤期間',3,30,'交易日')]


def settings(db):
    row=db.execute("SELECT payload FROM preferences WHERE key='radar_settings'").fetchone()
    values=validate(json.loads(row[0])) if row else dict(DEFAULT)
    return {'version':VERSION,'values':values,'defaults':DEFAULT,'fields':[{'key':k,'label':label,'min':lo,'max':hi,'unit':unit} for k,label,lo,hi,unit in FIELDS],'hash':hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()[:12]}


def validate(values):
    if set(values)!=set(DEFAULT):raise ValueError('雷達階段欄位不完整或含未知欄位')
    out={}
    for key,label,lo,hi,unit in FIELDS:
        v=float(values[key])
        if not math.isfinite(v) or not lo<=v<=hi or (unit=='交易日' and not v.is_integer()):raise ValueError(f'{label} 必須介於 {lo} 與 {hi}'+('且為整數' if unit=='交易日' else ''))
        out[key]=int(v) if unit=='交易日' else v
    return out


def check(name,value,threshold,operator,unit=None,note=None):
    passed=None if value is None or threshold is None else {'>':lambda:value>threshold,'>=':lambda:value>=threshold,'<=':lambda:value<=threshold,'=':lambda:value==threshold}[operator]()
    return {'name':name,'value':value,'threshold':threshold,'operator':operator,'unit':unit,'result':'NA' if passed is None else 'PASS' if passed else 'FAIL','note':note}


def explain(result,bars,conf):
    p=conf['price_signal'];details=[]
    for c in result.get('conditions',[]):
        key=c.get('strategy');name=c['name'];days={'A':int(p['base_days']),'B':int(p['pause_days']),'C':int(p['recovery_breakout'])}.get(key)
        if name.startswith('首次突破') and days:
            previous=high_before(bars,days,1)
            for row in [check(f'今日收盤高於前{days}日最高價',c['value'],c['threshold'],'>','元'),check('前一日尚未先突破（首次發動限定）',bars[-2]['close'],previous,'<=','元','前日已突破時，今日即使續漲也不會再次列為首次發動。')]:details.append({**row,'strategy':key})
        elif name.startswith('突破延伸'):
            level=high_before(bars,days);distance=(bars[-1]['close']-level)/level if level else None
            applicable=distance is not None and distance>0
            for row in [check('突破延伸百分比',distance if applicable else None,c['threshold'][0],'<=','%',None if applicable else '尚未突破，延伸距離不適用。'),check('突破延伸 ATR 倍數',c['value'][1] if applicable else None,c['threshold'][1],'<=','倍ATR',None if applicable else '尚未突破，延伸距離不適用。')]:details.append({**row,'strategy':key})
        else:
            operator='>='
            if '區間' in name or '上影線' in name or '跌幅' in name:operator='<='
            if isinstance(c['value'],bool) or name=='可交易狀態':operator='='
            if '站上10日均線' in name:operator='>'
            unit=c.get('unit') or ('元' if '收盤價' in name or '成交額' in name or '均線' in name else None)
            details.append({**c,'operator':operator,'unit':unit})
    return details


def annotate(result,sec,bars,months,financials,benchmark,conf,evaluator):
    if sec.get('instrument_type')!='COMMON' or not bars:return result
    result['condition_details']=explain(result,bars,conf)
    values=conf.get('radar_settings',DEFAULT);horizon=int(values['followup_sessions']);p=conf['price_signal']
    previous=None;prior=None
    # Each evaluation receives a prefix ending on that actual trading session.
    # Only price-first numeric gates are reconstructed; no future fundamentals.
    for lag in range(1,min(horizon+1,len(bars))):
        old=evaluator(sec,bars[:-lag],[],[],[],conf)
        research=old.get('research',{})
        if lag==1:previous={'date':bars[-2]['date'],'state':research.get('state',old['state']),'strategies':research.get('strategies',[])}
        if research.get('state')=='TRIGGERED':
            prior={'date':bars[-lag-1]['date'],'sessions_ago':lag,'strategies':research['strategies'],'breakout':old['B'],'stop':old['S'],'atr':old['ATR14']};break
    setup_checks=[];close=bars[-1]['close'];setup_strategies=[];setup_level=None
    eligible=result.get('research') is not None
    if len(bars)>=max(25,int(p['base_days'])+1):
        level=high_before(bars,int(p['base_days']));mean_before=statistics.mean(x['volume'] for x in bars[-25:-5]);ratio=statistics.mean(x['volume'] for x in bars[-5:])/mean_before if mean_before>0 else None
        pause=bars[-5:];range5=max(x['high'] for x in pause)/min(x['low'] for x in pause)-1
        low_rising=min(x['low'] for x in pause)>=min(x['low'] for x in bars[-10:-5])
        gap=(level-close)/level if level else None
        base=bars[-int(p['base_days'])-1:-1];base_range=max(x['high'] for x in base)/min(x['low'] for x in base)-1
        setup_checks=[check('基本價格／流動性與分析資料符合',eligible,True,'='),check('尚未收盤突破整理高點',close,level,'<=','元'),check('距整理高點',gap if gap is not None and gap>=0 else None,values['setup_distance_pct']/100,'<=','%',None if gap is not None and gap>=0 else '已在高點上方或缺資料，不屬突破前距離。'),check('近5日區間',range5,p['pause_range']/100,'<=','%'),check('近5日均量／此前20日均量',ratio,values['setup_volume_ratio'],'<=','倍'),check('近5日低點未低於再前5日',low_rising,True,'='),check('收盤高於10日均線',close,sma([x['close'] for x in bars],10),'>','元'),check('前段整理區間',base_range,p['base_range']/100,'<=','%')]
        if eligible and all(x['result']=='PASS' for x in setup_checks):setup_strategies=['PREP'];setup_level=level
    research=result.get('research',{});state=research.get('state');tracking_status=None;notes=[]
    if prior:
        b=prior['breakout'];stop=prior['stop'];a=prior['atr']
        prior['extension_pct']=(close-b)/b if b else None
        prior['extension_atr']=(close-b)/a if b and a else None
        # A failed event does not silently become valid again after a rebound.
        # The next independent numeric trigger establishes a new reference.
        timeline=bars[-prior['sessions_ago']-1:]
        for index,bar in enumerate(timeline[1:],1):
            if stop is not None and bar['close']<stop:
                tracking_status='STOP_BREACH';prior['invalidated_at']=bar['date'];prior['invalidation_reason']=tracking_status;break
            if b is not None and bar['close']<b and timeline[index-1]['close']<b:
                tracking_status='BREAKOUT_LOST';prior['invalidated_at']=bar['date'];prior['invalidation_reason']=tracking_status;break
        if tracking_status is None:tracking_status='TESTING' if b is not None and close<b else 'HOLDING'
        if prior['extension_pct'] is not None and (prior['extension_pct']>conf['common']['max_extension_pct'] or prior['extension_atr'] is not None and prior['extension_atr']>conf['common']['max_extension_atr']):notes.append('相對先前突破位已延伸，追蹤不代表仍是合適的新進場位置。')
    stage='TRIGGERED' if state=='TRIGGERED' else 'INVALIDATED' if tracking_status in ['STOP_BREACH','BREAKOUT_LOST'] else 'FOLLOW_UP' if prior else 'SETUP' if setup_strategies else 'WATCH' if state=='WATCH' else 'NONE'
    labels={'TRIGGERED':'當日數值發動','FOLLOW_UP':'發動後追蹤','INVALIDATED':'先前結構轉弱','SETUP':'先期準備','WATCH':'背景觀察','NONE':'目前未列入雷達'}
    result['radar']={'version':VERSION,'stage':stage,'label':labels[stage],'as_of':bars[-1]['date'],'previous':previous,'prior_trigger':prior,'tracking_status':tracking_status,'setup_level':setup_level,'setup_checks':setup_checks,'notes':notes,'lookback_sessions':horizon,'basis':'CURRENT_RULE_PRICE_PREFIX_RECONSTRUCTION','caveat':'先期準備不預測明日必漲；近期發動依目前保存價量與規則回算，不代表當時已收到提醒或實際持倉。未還原除權息。'}
    from .lifecycle import examine
    result['lifecycle']=examine(result,sec,bars,conf,evaluator)
    return result
