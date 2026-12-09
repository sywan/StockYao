"""Explainable EOD preparation and continuation, separate from A/B/C entry events.
Defaults are uncalibrated research heuristics, not probabilities or orders.
"""
import hashlib,json,math,statistics
from .core import sma,atr,high_before
VERSION='PV_LIFECYCLE_v1'
DEFAULT={'tracking_sessions':60,'ready_distance_pct':3.,'warming_rvol':1.3,'ready_sessions':3,'trail_atr':2.5,'warning_drawdown_atr':1.5,'trend_days':10,'weak_closes':2,'stagnation_sessions':5,'max_hold_sessions':20}
FIELDS=[('tracking_sessions','自動續勢回看發動期間',10,120,'交易日'),('ready_distance_pct','準備：距前高上限',.5,10,'%'),('warming_rvol','準備：量能升溫最低量比',1,3,'倍'),('ready_sessions','準備窗口最長等待',1,10,'交易日'),('trail_atr','保護線：最高收盤回撤ATR倍數',1,5,'倍ATR'),('warning_drawdown_atr','警戒：最高收盤回撤ATR倍數',.5,3,'倍ATR'),('trend_days','續勢觀察均線',5,30,'交易日'),('weak_closes','連續收低於均線的警戒日數',1,3,'交易日'),('stagnation_sessions','尚未推進1ATR的檢查日',3,10,'交易日'),('max_hold_sessions','短線觀察期限',5,60,'交易日')]
LABELS={'STRONG':'續強觀察','CONSOLIDATING':'拉回／整理觀察','WEAKENING':'轉弱警戒','RISK_BREACH':'風險線失守','TIME_REVIEW':'時間停滯／期限評估','NO_EVENT':'尚無近期發動依據','UNKNOWN':'資料不足','STALE':'行情待更新'}

def validate(values):
    if set(values)!=set(DEFAULT):raise ValueError('持續觀察設定欄位不完整或含未知欄位')
    out={}
    for k,label,lo,hi,unit in FIELDS:
        v=float(values[k])
        if not math.isfinite(v) or not lo<=v<=hi or unit=='交易日' and not v.is_integer():raise ValueError(f'{label}須介於{lo}與{hi}'+('且為整數' if unit=='交易日' else ''))
        out[k]=int(v) if unit=='交易日' else v
    if out['warning_drawdown_atr']>out['trail_atr']:raise ValueError('警戒回撤ATR不得大於保護線ATR倍數')
    if out['stagnation_sessions']>out['max_hold_sessions']:raise ValueError('停滯檢查日不得晚於短線觀察期限')
    return out

def settings(db):
    row=db.execute("SELECT payload FROM preferences WHERE key='lifecycle_settings'").fetchone();v=validate(json.loads(row[0])) if row else dict(DEFAULT)
    return {'version':VERSION,'values':v,'defaults':DEFAULT,'fields':[{'key':k,'label':label,'min':lo,'max':hi,'unit':u} for k,label,lo,hi,u in FIELDS],'hash':hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()[:12]}

def check(name,value,threshold,passed,unit=None,operator='>='):return {'name':name,'value':value,'threshold':threshold,'operator':'=' if isinstance(threshold,bool) else operator,'result':'NA' if value is None else 'PASS' if passed else 'FAIL','unit':unit}

def health(bars,anchor,values):
    """Ratchet risk line by prefix; a historical breach stays latched for this anchor."""
    index=next((i for i,b in enumerate(bars) if b['date']==anchor['date']),None)
    if index is None or index<14 or len(bars)<int(values['trend_days'])+3:return {'state':'UNKNOWN','label':LABELS['UNKNOWN'],'reason':'追蹤起點或ATR歷史不足','checks':[]}
    stop=anchor.get('stop');close=bars[-1]['close'];cost=anchor.get('entry_price') or bars[index]['close']
    if stop is None or stop<=0 or cost<=0:return {'state':'UNKNOWN','label':LABELS['UNKNOWN'],'reason':'缺少有效成本／初始風險線','checks':[]}
    peak=bars[index]['close'];line=stop;breach=None;points=[]
    for i in range(index,len(bars)):
        bar=bars[i];a=atr(bars[max(0,i-14):i+1]);peak=max(peak,bar['close'])
        # Initial line applies from the anchor; trailing ratchets only after it.
        if i>index and a:line=max(line,peak-values['trail_atr']*a)
        if i>index and bar['close']<line and breach is None:breach={'date':bar['date'],'close':bar['close'],'risk_line':line}
        points.append({'date':bar['date'],'risk_line':line,'peak_close':peak})
    a=atr(bars[-15:]);n=int(values['trend_days']);aver=sma([b['close'] for b in bars],n);old=sma([b['close'] for b in bars[:-3]],n)
    age=len(bars)-index-1;drawdown=(peak-close)/a if a else None;gain=(close-cost)/cost
    recent=int(values['weak_closes']);below=all(bars[-lag-1]['close']<sma([b['close'] for b in bars[:len(bars)-lag]],n) for lag in range(recent)) if len(bars)>=n+recent else False
    volmean=statistics.mean(b['volume'] for b in bars[-21:-1]) if len(bars)>=21 else None;rv=bars[-1]['volume']/volmean if volmean else None
    heavy_selling=bool(rv is not None and rv>=1.5 and len(bars)>1 and close<bars[-2]['close'] and (close-bars[-1]['low'])/max(.0001,bars[-1]['high']-bars[-1]['low'])<.35)
    origin_close=bars[index]['close'];initial_atr=atr(bars[index-14:index+1])
    no_progress=age>=values['stagnation_sessions'] and initial_atr and peak-origin_close<initial_atr
    checks=[check('收盤未失守上移風險線',close,line,close>=line,'元'),check(f'收盤站上{n}日均線',close,aver,aver is not None and close>=aver,'元'),check(f'{n}日均線較3日前未下降',aver,old,aver is not None and old is not None and aver>=old,'元'),check('自最高收盤回撤未達警戒',drawdown,values['warning_drawdown_atr'],drawdown is not None and drawdown<values['warning_drawdown_atr'],'倍ATR',operator='<'),check('未出現放量弱收下跌',not heavy_selling,True,not heavy_selling)]
    if breach:state='RISK_BREACH';reason=f"此追蹤起點曾於{breach['date']}收盤失守風險線；反彈不自動復活，需人工重新評估。"
    elif below or heavy_selling or drawdown is not None and drawdown>=values['warning_drawdown_atr']:state='WEAKENING';reason='均線失守、回撤或放量弱收已觸及警戒；不必等到再次出現A/B/C才檢查風險。'
    elif age>=values['max_hold_sessions'] or no_progress:state='TIME_REVIEW';reason='短線觀察期限已到，或指定檢查日仍未推進1ATR；重新檢視留倉理由，不無限延長等待。'
    elif all(c['result']=='PASS' for c in checks):state='STRONG';reason='均線方向、收盤與回撤仍維持；不要求每天重複爆量或再次發動A/B/C。'
    else:state='CONSOLIDATING';reason='暫未失守風險線，部分趨勢條件減速；整理可以觀察，但不是必然再漲。'
    return {'state':state,'label':LABELS[state],'reason':reason,'anchor':anchor,'as_of':bars[-1]['date'],'sessions':age,'close':close,'cost':cost,'unrealized_return':gain,'initial_stop':stop,'risk_line':line,'distance_to_line_pct':(close-line)/close,'peak_close':peak,'initial_atr':initial_atr,'progress_atr':(peak-origin_close)/initial_atr if initial_atr else None,'drawdown_atr':drawdown,'atr':a,'ma':aver,'breach':breach,'checks':checks,'risk_history':points,'basis':'EOD_UNADJUSTED_PREFIX_RATCHET','note':'風險線=max(起始線、歷日最高收盤−當時ATR×倍數)，只上移不下移。ATR採14日真實波幅的簡單平均。收盤判斷、非盤中停損或保證成交價；未還原除權息／分割，異常跳空應先核對公司行動。'}

def latest_event(result,sec,bars,conf,evaluator,values):
    if result.get('research',{}).get('state')=='TRIGGERED':return {'date':bars[-1]['date'],'sessions_ago':0,'strategies':result['research']['strategies'],'breakout':result.get('B'),'stop':result.get('S'),'atr':result.get('ATR14')}
    prior=result.get('radar',{}).get('prior_trigger')
    if prior:return dict(prior)
    # Limit each numeric input to the exact trailing history its rules need.
    p=conf['price_signal'];needed=max(25,int(p['base_days'])+2,int(p['impulse_days'])+int(p['pause_days'])+1,int(p['recovery_days'])+int(p['pause_days'])+1,2*int(p['pause_days'])+1,int(p['recovery_breakout'])+2)
    for lag in range(1,min(int(values['tracking_sessions']),len(bars)-needed)+1):
        end=len(bars)-lag;old=evaluator(sec,bars[max(0,end-needed):end],[],[],[],conf)
        if old.get('research',{}).get('state')=='TRIGGERED':return {'date':bars[end-1]['date'],'sessions_ago':lag,'strategies':old['research']['strategies'],'breakout':old.get('B'),'stop':old.get('S'),'atr':old.get('ATR14')}
    return None

def preparation_features(bars,conf,v,eligible):
    if len(bars)<31:return {'kind':'NONE','checks':[]}
    t=bars[-1];close=t['close'];level=high_before(bars,int(conf['price_signal']['base_days']))
    if not level:return {'kind':'NONE','checks':[]}
    gap=(level-close)/level;mean=statistics.mean(b['volume'] for b in bars[-21:-1]);rv=t['volume']/mean if mean else None
    ratio=statistics.mean(b['volume'] for b in bars[-5:])/statistics.mean(b['volume'] for b in bars[-25:-5]) if sum(b['volume'] for b in bars[-25:-5])>0 else None
    spread=t['high']-t['low'];location=(close-t['low'])/spread if spread>0 else None;wick=(t['high']-max(t['open'],close))/spread if spread>0 else None
    range5=max(b['high'] for b in bars[-5:])/min(b['low'] for b in bars[-5:])-1;low_holds=min(b['low'] for b in bars[-5:])>=min(b['low'] for b in bars[-10:-5]);ma=sma([b['close'] for b in bars],10)
    eligible=close>=conf['universe']['min_price'] and all(b.get('turnover') is not None for b in bars[-20:]) and statistics.median(b['turnover'] for b in bars[-20:])>=conf['universe']['min_median_turnover_20'] and t.get('status') in [None,'NORMAL']
    common=[check('價格與流動性可分析',eligible,True,eligible),check('尚未收盤越過前高',close,level,close<=level,'元',operator='<='),check('距前高上限',gap if gap>=0 else None,v['ready_distance_pct']/100,0<=gap<=v['ready_distance_pct']/100,'%',operator='<='),check('站上10日均線',close,ma,ma is not None and close>=ma,'元'),check('低點未持續下降',low_holds,True,low_holds),check('上影線未超過30%',wick,.3,wick is not None and wick<=.3,'%',operator='<=')]
    quiet=[check('近5日區間不超過8%',range5,.08,range5<=.08,'%',operator='<='),check('近5日均量不超過此前20日',ratio,1.,ratio is not None and ratio<=1.,'倍',operator='<=')]
    warm=[check('當日量比已升溫',rv,v['warming_rvol'],rv is not None and rv>=v['warming_rvol'],'倍'),check('當日收漲',close,bars[-2]['close'],close>bars[-2]['close'],'元',operator='>'),check('收盤在當日振幅上方60%',location,.6,location is not None and location>=.6,'%')]
    kind='WARMING' if all(c['result']=='PASS' for c in common+warm) else 'COMPRESSION' if all(c['result']=='PASS' for c in common+quiet) else 'NONE'
    return {'kind':kind,'checks':common+(warm if kind=='WARMING' else quiet),'level':level,'distance_pct':gap,'rvol':rv,'quiet_volume_ratio':ratio}

def examine(result,sec,bars,conf,evaluator):
    v=conf.get('lifecycle_settings',DEFAULT);eligible=result.get('research') is not None
    event=latest_event(result,sec,bars,conf,evaluator,v) if len(bars)>=31 else None
    continuation=health(bars,{**event,'entry_price':next((b['close'] for b in bars if b['date']==event['date']),None)},v) if event else {'state':'NO_EVENT','label':LABELS['NO_EVENT'],'checks':[]}
    prep=preparation_features(bars,conf,v,eligible);state=prep['kind'];age=1;start=bars[-1]['date']
    if state!='NONE':
        # Bounded consecutive run; expiration never rolls forward one day at a time.
        for lag in range(1,min(int(v['ready_sessions'])+1,len(bars)-30)):
            if preparation_features(bars[:-lag],conf,v,eligible)['kind']=='NONE':break
            age+=1;start=bars[-lag-1]['date']
        if age>v['ready_sessions']:state='EXPIRED'
    elif event and event['sessions_ago']<=v['max_hold_sessions'] and continuation['state'] not in ['RISK_BREACH','UNKNOWN','TIME_REVIEW'] and bars[-1]['close']>=continuation['risk_line'] and continuation['peak_close']>bars[-1]['close'] and prep.get('quiet_volume_ratio') is not None and prep['quiet_volume_ratio']<=1 and bars[-1]['close']>=bars[-2]['close'] and continuation.get('ma') and bars[-1]['close']>=continuation['ma']:
        state='RETEST';prep['checks']=[check('先前事件未失守風險線',True,True,True),check('拉回量縮',prep['quiet_volume_ratio'],1.,True,'倍',operator='<='),check('重新站穩趨勢均線',bars[-1]['close'],continuation['ma'],True,'元')]
    if result.get('research',{}).get('state')=='TRIGGERED':state='TRIGGERED'
    labels={'WARMING':'接近發動：量能升溫','COMPRESSION':'接近發動：壓縮蓄勢','RETEST':'回測待再攻','EXPIRED':'準備窗口逾期','TRIGGERED':'本日已數值發動','NONE':'尚無短期準備組合'}
    prep.update(state=state,label=labels[state],as_of=bars[-1]['date'],qualified_since=start if prep['kind']!='NONE' else None,qualified_sessions=age if prep['kind']!='NONE' else 0,valid_sessions=v['ready_sessions'],note='價量準備線索，不證實大戶買單、不是買進指令或幾日內上漲的機率。窗口到期須重新評估；回測待再攻不保證必有下一波，也不是原策略C的同義詞。')
    return {'version':VERSION,'preparation':prep,'continuation':continuation,'settings':v,'tracking_sessions':v['tracking_sessions'],'basis':'CURRENT_RULE_PRICE_PREFIX_RECONSTRUCTION'}
