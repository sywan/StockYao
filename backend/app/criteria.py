"""Validated user research thresholds; the official defaults remain immutable."""
import copy,hashlib,json,math
from .core import CONFIG

FIELDS=[
 ('min_price','最低收盤價',['universe','min_price'],1,.1,10000,'元'),
 ('min_turnover','20日成交額中位數下限',['universe','min_median_turnover_20'],1000000,0,10000,'百萬元'),
 ('min_rvol','發動最低量比',['common','min_rvol'],1,.1,20,'倍'),
 ('extension_pct','突破位最大延伸',['common','max_extension_pct'],.01,.1,50,'%'),
 ('extension_atr','突破位最大 ATR 延伸',['common','max_extension_atr'],1,.1,10,'倍'),
 ('risk_pct','最大失效距離',['common','max_risk_pct'],.01,.1,30,'%'),
 ('a_growth','A 最低近三月營收與單季營益年增',['A','min_r3_yoy'],.01,-50,500,'%'),
 ('a_range','A 60日整理區間上限',['A','max_range_60'],.01,1,300,'%'),
 ('a_contraction','A 20日區間占60日區間上限',['A','contraction_ratio'],.01,5,150,'%'),
 ('b_gain','B 前段漲幅下限',['B','min_prior_gain'],.01,0,1000,'%'),
 ('b_range','B 20日整理區間上限',['B','max_range_20'],.01,1,300,'%'),
 ('b_contraction','B 20日區間占前20日區間上限',['B','contraction_ratio'],.01,5,150,'%'),
 ('c_drawdown','C 前段跌幅下限',['C','min_drawdown'],-.01,1,90,'%'),
]
DEFAULT={key:CONFIG[path[0]][path[1]]/scale for key,_,path,scale,_,_,_ in FIELDS}
PRESETS={
 'default':{'label':'規格預設','values':DEFAULT},
 'strict':{'label':'較嚴格','values':{**DEFAULT,'min_price':20,'min_turnover':50,'min_rvol':2,'a_growth':50,'a_range':25,'a_contraction':60,'b_gain':40,'b_range':12,'b_contraction':65,'c_drawdown':35,'extension_pct':3,'extension_atr':.75}},
 'loose':{'label':'較寬鬆','values':{**DEFAULT,'min_price':5,'min_turnover':5,'min_rvol':1.2,'a_growth':15,'a_range':60,'a_contraction':100,'b_gain':15,'b_range':30,'b_contraction':100,'c_drawdown':20,'extension_pct':10,'extension_atr':1.5}},
}


def validate(profile,values,enabled,signal_mode="original",price_values=None):
    if profile not in [*PRESETS,'custom']:raise ValueError('未知條件範本')
    if set(values)!=set(DEFAULT):raise ValueError('條件欄位不完整或含未支援欄位')
    if not enabled or len(enabled)!=len(set(enabled)) or any(k not in ['A','B','C'] for k in enabled):raise ValueError('至少啟用一個 A/B/C 策略，且不得重複')
    clean={}
    for key,label,_,_,minimum,maximum,_ in FIELDS:
        value=float(values[key])
        if not math.isfinite(value) or not minimum<=value<=maximum:raise ValueError(f'{label} 必須介於 {minimum} 與 {maximum}')
        clean[key]=value
    if profile!='custom' and clean!=PRESETS[profile]['values']:profile='custom'
    if signal_mode not in ['original','price_first']:raise ValueError('未知訊號模式')
    from .price_signal import validate as validate_price,PRESETS as price_presets
    price_clean=validate_price(price_values)
    if signal_mode=='price_first' and profile!='custom' and price_clean!=price_presets[profile]:profile='custom'
    return {'profile':profile,'values':clean,'enabled':sorted(enabled),'signal_mode':signal_mode,'price_values':price_clean}


def effective(db):
    r=db.execute("SELECT payload FROM preferences WHERE key='strategy_settings'").fetchone()
    stored=json.loads(r[0]) if r else {'profile':'default','values':DEFAULT,'enabled':['A','B','C']}
    chosen=validate(stored['profile'],stored['values'],stored['enabled'],stored.get('signal_mode','original'),stored.get('price_values'))
    config=copy.deepcopy(CONFIG)
    for key,_,path,scale,_,_,_ in FIELDS:config[path[0]][path[1]]=chosen['values'][key]*scale
    config['enabled']=chosen['enabled']
    if chosen['signal_mode']=='price_first':
        config.update(signal_mode='price_first',price_signal=chosen['price_values'],version='PV_SHORT_v1')
    digest=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()[:12]
    return {**chosen,'label':PRESETS.get(chosen['profile'],{'label':'自訂條件'})['label'],'config':config,'hash':digest}


def schema(db):
    from .price_signal import schema as price_schema,DEFAULT as price_default,PRESETS as price_presets
    return {**effective(db),'price_presets':price_presets,'price_fields':price_schema(),'price_default':price_default,'presets':PRESETS,'fields':[{'key':key,'label':label,'min':lo,'max':hi,'unit':unit} for key,label,_,_,lo,hi,unit in FIELDS]}
