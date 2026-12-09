"""Dated official institutional trades; shares, never inferred from price volume."""
import fcntl
from datetime import date,datetime,timedelta
from .history import Downloader,setup as download_setup
from .company import normalize_institutional
from .normalization import official_date,number
from .storage import DATA_DIR
from .daily import eod_end

URLS={'TWSE':'https://www.twse.com.tw/rwd/zh/fund/T86?date={compact}&selectType=ALLBUT0999&response=json','TPEX':'https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?date={slash}&type=Daily&response=json'}


def normalize(db,market,payload,requested,url,digest):
    if not isinstance(payload,dict):raise ValueError('SCHEMA_CHANGED: institutional report must be object')
    status=str(payload.get('stat','')).lower()
    if '沒有' in status or 'no data' in status:return {'status':'NO_DATA','normalized':0}
    if status!='ok':raise ValueError('官方法人報表未回傳有效狀態：'+status[:120])
    if official_date(payload.get('date',''))!=requested:raise ValueError('法人請求日與回傳日不一致')
    if market=='TWSE':return normalize_institutional(db,market,payload,url,digest)
    # TPEx repeats the same three labels in seven ordered official categories.
    # Contract checked against its same-day OpenAPI: foreign incl dealers is
    # group 3, trust group 4, dealer own/hedge/total groups 5/6/7, in shares.
    expected=['代號','名稱']+['買進股數','賣出股數','買賣超股數']*7+['三大法人買賣超股數合計']
    table=next((t for t in payload.get('tables',[]) if t.get('fields')==expected),None)
    if table is None:raise ValueError('SCHEMA_CHANGED: TPEx 法人欄位順序改變')
    converted=[]
    for r in table.get('data',[]):
        if len(r)!=len(expected):raise ValueError('SCHEMA_CHANGED: TPEx 法人欄數改變')
        values=[number(v) for v in r[2:]]
        if any(v is None for v in values):raise ValueError('法人股數缺漏')
        if any(abs(values[i]+values[i+3]-values[i+6])>.1 for i in range(3)) or any(abs(values[i+12]+values[i+15]-values[i+18])>.1 for i in range(3)):raise ValueError('法人外資或自營商分項不平衡')
        obj={'Date':requested,'SecuritiesCompanyCode':r[0]}
        for prefix,offset,suffixes in [('ForeignInvestorsIncludeMainlandAreaInvestors-',8,['TotalBuy','TotalSell',None]),('SecuritiesInvestmentTrustCompanies-',11,['TotalBuy','TotalSell','Difference']),('Dealers-',20,['TotalBuy','TotalSell','Difference'])]:
            for i,suffix in enumerate(suffixes):obj[prefix+suffix if suffix else 'ForeignInvestorsInclude MainlandAreaInvestors-Difference']=r[offset+i]
        obj['TotalDifference']=r[23];converted.append(obj)
    if not converted:return {'status':'NO_DATA','normalized':0}
    return normalize_institutional(db,market,converted,url,digest)


def run(db,start,end,progress=None):
    start=date.fromisoformat(start);end=date.fromisoformat(end)
    if not 0<=(end-start).days<=366 or end>eod_end():raise ValueError('法人歷史每次最多367個日曆日，結束日不得超過可請求盤後日期')
    download_setup(db)
    lock=(DATA_DIR/'download.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:lock.close();raise ValueError('已有官方資料下載中，請稍後補齊法人歷史')
    downloader=Downloader(db);tasks=[];day=end
    while day>=start:
        if day.weekday()<5:
            for market,template in URLS.items():tasks.append((market,day.isoformat(),template.format(compact=day.strftime('%Y%m%d'),slash=day.strftime('%Y/%m/%d'))))
        day-=timedelta(days=1)
    result={'start':str(start),'end':str(end),'completed':0,'total':len(tasks),'errors':[],'normalized':0,'current':''}
    def report():
        if progress:progress({**result,'errors':list(result['errors'])})
    try:
        for market,day,url in tasks:
            result['current']=f'{market} 法人 {day}';report()
            try:result['normalized']+=downloader.get(market.lower()+'_institutional_history',url,lambda p,u,h,m=market,d=day:normalize(db,m,p,d,u,h),force=day==str(end)).get('normalized',0)
            except Exception as exc:
                db.rollback();result['errors'].append({'task':result['current'],'error':str(exc)})
                if isinstance(exc,PermissionError):break
            result['completed']+=1;report()
        result['status']='PARTIAL' if result['errors'] else 'COMPLETED';report();return result
    finally:downloader.close();fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
