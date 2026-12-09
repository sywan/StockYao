"""Short horizon EOD price/volume research. These are explicit heuristics, not validated forecasts."""
import statistics
from .core import sma,atr,high_before,low_before,r3_yoy,_check

VERSION='PV_SHORT_v1'
FIELDS=[
 ('base_days','A 整理及突破回看',20,5,60,'交易日'),
 ('base_range','A 整理區間上限',25,2,100,'%'),
 ('impulse_days','B 前段上漲期間',10,3,30,'交易日'),
 ('pause_days','B／C 最近整理期間',5,3,15,'交易日'),
 ('impulse_gain','B 前段漲幅下限',12,1,100,'%'),
 ('pause_range','B 最近整理區間上限',12,2,50,'%'),
 ('recovery_days','C 前段下跌期間',20,5,60,'交易日'),
 ('prior_drop','C 前段跌幅下限',12,1,80,'%'),
 ('recovery_breakout','C 復原突破回看',10,3,30,'交易日'),
 ('recent_days','近期動能檢查期間',5,2,10,'交易日'),
 ('recent_gain','近期累積漲幅下限',8,0,100,'%'),
 ('day_gain','當日漲幅下限',3,0,20,'%'),
 ('rvol','當日量比下限',2,.5,20,'倍'),
 ('close_location','收盤位置下限',70,50,100,'%'),
 ('upper_wick','上影線占當日振幅上限',25,0,70,'%'),
]
DEFAULT={k:default for k,_,default,_,_,_ in FIELDS}
PRESETS={'default':dict(DEFAULT),'strict':{**DEFAULT,'base_range':18,'pause_range':8,'impulse_gain':18,'recent_gain':12,'day_gain':5,'rvol':3,'close_location':80,'upper_wick':15},'loose':{**DEFAULT,'base_range':35,'pause_range':18,'impulse_gain':8,'recent_gain':5,'day_gain':2,'rvol':1.5,'close_location':60,'upper_wick':35}}
DAY_KEYS={k for k,_,_,_,_,unit in FIELDS if unit=='交易日'}

def validate(values):
    import math
    if values is None:return dict(DEFAULT)
    if set(values)!=set(DEFAULT):raise ValueError('短線價量欄位不完整或含未知欄位')
    out={}
    for key,label,_,lo,hi,_ in FIELDS:
        v=float(values[key])
        if not math.isfinite(v) or not lo<=v<=hi or (key in DAY_KEYS and not v.is_integer()):raise ValueError(f'{label} 必須介於 {lo} 與 {hi}'+('，且為整數交易日' if key in DAY_KEYS else ''))
        out[key]=int(v) if key in DAY_KEYS else v
    return out

def schema():return [{'key':k,'label':label,'default':default,'min':lo,'max':hi,'unit':unit,'step':1 if k in DAY_KEYS else 'any'} for k,label,default,lo,hi,unit in FIELDS]

def evaluate_numeric(sec,bars,months,financials,benchmark,conf):
    if sec.get('instrument_type')!='COMMON':return {'state':'EXCLUDED','strategies':[],'conditions':[],'missing':[],'reason':'非普通股'}
    p=conf['price_signal'];base=int(p['base_days']);imp=int(p['impulse_days']);pause=int(p['pause_days']);recovery=int(p['recovery_days']);cb=int(p['recovery_breakout']);recent=int(p['recent_days'])
    required=max(21,base+2,imp+pause+1,recovery+pause+1,cb+2,recent+1,2*pause+1)
    if len(bars)<required:return {'state':'INSUFFICIENT_DATA','strategies':[],'conditions':[],'missing':[f'短線至少 {required} 日價量'],'reason':'短線價量歷史不足'}
    t=bars[-1];close=t['close'];closes=[b['close'] for b in bars];at=atr(bars)
    turnover=statistics.median(b['turnover'] for b in bars[-20:]) if all(b.get('turnover') is not None for b in bars[-20:]) else None
    previous_volume=statistics.mean(b['volume'] for b in bars[-21:-1]);rv=t['volume']/previous_volume if previous_volume>0 else None
    daily=close/closes[-2]-1;recent_return=close/closes[-recent-1]-1
    span=t['high']-t['low'];location=(close-t['low'])/span if span>0 else None;wick=(t['high']-max(t['open'],close))/span if span>0 else None
    base_segment=bars[-base-1:-1];base_range=max(b['high'] for b in base_segment)/min(b['low'] for b in base_segment)-1
    pause_segment=bars[-pause-1:-1];pause_range=max(b['high'] for b in pause_segment)/min(b['low'] for b in pause_segment)-1
    impulse_return=closes[-pause-1]/closes[-pause-imp-1]-1
    recovery_return=closes[-pause-1]/closes[-pause-recovery-1]-1
    low_rising=min(b['low'] for b in bars[-pause-1:-1])>=min(b['low'] for b in bars[-2*pause-1:-pause-1])
    common=[_check('流動性：20日成交額中位數',turnover,conf['universe']['min_median_turnover_20'],turnover is not None and turnover>=conf['universe']['min_median_turnover_20']),_check('收盤價',close,conf['universe']['min_price'],close>=conf['universe']['min_price'])]
    if t.get('status') and t['status']!='NORMAL':common.append(_check('可交易狀態',t['status'],'NORMAL',False))
    if any(c['result']=='NA' for c in common):return {'state':'INSUFFICIENT_DATA','strategies':[],'conditions':common,'missing':['20日成交額'],'reason':'流動性資料不足'}
    if any(c['result']=='FAIL' for c in common):return {'state':'EXCLUDED','strategies':[],'conditions':common,'missing':[],'reason':'流動性、價格或交易狀態不符','rvol':rv,'r3_yoy':r3_yoy(months)}
    shape={'A':base_range<=p['base_range']/100,'B':impulse_return>=p['impulse_gain']/100 and pause_range<=p['pause_range']/100,'C':recovery_return<=-p['prior_drop']/100 and low_rising and close>sma(closes,10)}
    periods={
      'A':{'整理與突破':{'from':base_segment[0]['date'],'to':base_segment[-1]['date'],'sessions':base}},
      'B':{'前段上漲':{'from':bars[-pause-imp-1]['date'],'to':bars[-pause-1]['date'],'intervals':imp},'最近整理':{'from':pause_segment[0]['date'],'to':pause_segment[-1]['date'],'sessions':pause}},
      'C':{'前段下跌':{'from':bars[-pause-recovery-1]['date'],'to':bars[-pause-1]['date'],'intervals':recovery},'復原突破':{'from':bars[-cb-1]['date'],'to':bars[-2]['date'],'sessions':cb}}
    }
    fire_checks=[_check(f'當日漲幅（對前一交易日收盤）',daily,p['day_gain']/100,daily>=p['day_gain']/100),_check(f'最近 {recent} 交易日累積漲幅',recent_return,p['recent_gain']/100,recent_return>=p['recent_gain']/100),_check('當日量比（分母為前20日均量）',rv,p['rvol'],rv is not None and rv>=p['rvol']),_check('收盤位置（低點0，高點100%）',location,p['close_location']/100,location is not None and location>=p['close_location']/100),_check('上影線占當日振幅',wick,p['upper_wick']/100,wick is not None and wick<=p['upper_wick']/100)]
    for check in fire_checks:check['unit']='倍' if '量比' in check['name'] else '%'
    common_fire=all(x['result']=='PASS' for x in fire_checks)
    checks={'A':[_check(f'前 {base} 日整理區間',base_range,p['base_range']/100,shape['A'])], 'B':[_check(f'前段 {imp} 日漲幅（截至整理前）',impulse_return,p['impulse_gain']/100,impulse_return>=p['impulse_gain']/100),_check(f'最近 {pause} 日整理區間',pause_range,p['pause_range']/100,pause_range<=p['pause_range']/100)], 'C':[_check(f'前段 {recovery} 日跌幅（截至整理前）',recovery_return,-p['prior_drop']/100,recovery_return<=-p['prior_drop']/100),_check(f'最近 {pause} 日低點與前 {pause} 日比較',low_rising,True,low_rising),_check('收盤站上10日均線',close,sma(closes,10),close>sma(closes,10))]}
    for key,indexes in [('A',[0]),('B',[0,1]),('C',[0])]:
        for i in indexes:checks[key][i]['unit']='%'
    active=[];background=[];levels={};enabled=conf.get('enabled',['A','B','C'])
    # A quiet old winner is not a current watch candidate: it needs recent upward movement and volume now.
    early=recent_return>=p['recent_gain']/200 and daily>0 and rv is not None and rv>=min(1.2,p['rvol']) and location is not None and location>=p['close_location']/100 and wick is not None and wick<=p['upper_wick']/100
    for key,days in [('A',base),('B',pause),('C',cb)]:
        level=high_before(bars,days);previous=high_before(bars,days,1);levels[key]=level
        cross=close>level and closes[-2]<=previous
        extension=bool(at and (close-level)/level<=conf['common']['max_extension_pct'] and (close-level)/at<=conf['common']['max_extension_atr'])
        checks[key]+=[_check(f'首次突破前 {days} 日最高價',close,level,cross),_check('突破延伸（百分比與ATR均須符合）',[(close-level)/level,(close-level)/at if at else None],[conf['common']['max_extension_pct'],conf['common']['max_extension_atr']],bool(extension))]
        if key not in enabled:continue
        if shape[key] and common_fire and cross and extension:active.append(key)
        elif shape[key] and early:background.append(key)
    level=min((levels[x] for x in active),default=None);stop=max(low_before(bars,min(10,pause)),level-1.5*at) if level else None
    rs=close/closes[-21]-benchmark[-1]/benchmark[-21] if benchmark and len(benchmark)>=21 and benchmark[-21]>0 else None
    missing=[] if t.get('status')=='NORMAL' else ['交易狀態']
    verified=list(active) if not missing else []
    state='TRIGGERED' if verified else 'WATCH' if background and not missing else 'INSUFFICIENT_DATA' if missing else 'EXCLUDED'
    if verified and stop is not None and (stop>=close or (close-stop)/close>conf['common']['max_risk_pct']):state='REVIEW_PENDING'
    latest=financials[-1] if financials else None
    return {'state':state,'strategies':verified,'research':{'state':'TRIGGERED' if active else 'WATCH' if background else 'NO_MATCH','strategies':active or background,'verified':False,'basis':'SHORT_PRICE_VOLUME_ONLY'},'conditions':common+fire_checks+[{**c,'strategy':key} for key,values in checks.items() if key in enabled for c in values],'missing':missing,'B':level,'S':stop,'ATR14':at,'rvol':rv,'r3_yoy':r3_yoy(months),'rs20':rs,'extension':(close-level)/level if level else None,'signal_mode':'price_first','price_metrics':{'daily_gain':daily,'recent_gain':recent_return,'close_location':location,'upper_wick':wick,'prior_gain':impulse_return,'prior_drop':recovery_return},'periods':periods,'fundamental_review':{'role':'SECOND_STAGE_ONLY','latest_op':latest.get('op') if latest else None,'latest_opm':latest.get('opm') if latest else None,'revenue_growth':r3_yoy(months),'note':'不作短線價量第一層否決條件；公司體質、產業與公告另行核對。'},'reason':'價量符合，基本面與風險待後續核對' if active else '近期動能觀察' if background else '未符合近期價量條件'}


def evaluate(sec,bars,months,financials,benchmark,conf):
    result=evaluate_numeric(sec,bars,months,financials,benchmark,conf)
    if not conf.get('include_radar'):return result
    from .radar import annotate
    return annotate(result,sec,bars,months,financials,benchmark,conf,evaluate_numeric)
