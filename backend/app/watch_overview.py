"""EOD watchlist context; historical trend estimates are not forecasts or exit orders."""
import statistics
from .core import evaluate
from .criteria import effective
from .service import latest_date, material, now


def trends(bars):
    out=[]
    for key,label,days,lag in [('short','短線',5,3),('medium','中線',20,5),('long','長線',60,20)]:
        base={'key':key,'label':label,'days':days,'slope_sessions':lag}
        if len(bars)<days+lag:
            out.append({**base,'direction':'UNKNOWN','reason':f'至少需要{days+lag}根日K'});continue
        close=bars[-1]['close'];average=statistics.mean(b['close'] for b in bars[-days:]);prior=statistics.mean(b['close'] for b in bars[-days-lag:-lag])
        direction='UP' if close>average and average>prior else 'DOWN' if close<average and average<prior else 'MIXED'
        out.append({**base,'direction':direction,'close':close,'average':average,'previous_average':prior})
    return out


def snapshot(sec,bars,months,financials,benchmark,conf):
    result=evaluate(sec,bars,months,financials,benchmark,config=conf)
    research=result.get('research') or {}
    return result,research


def alert_for(bars,result,state,prior,stale):
    alert={'kind':'NONE','label':'目前未發動','detail':'未符合目前設定的完整發動條件。'}
    if stale:alert={'kind':'STALE','label':'行情待更新','detail':'不能用舊行情判斷今天是否失效。'}
    elif prior and prior.get('invalidated_at') and state!='TRIGGERED':
        alert={'kind':prior.get('invalidation_reason','BREAKOUT_LOST'),'label':'先前參考結構曾失效','detail':f"先前訊號於 {prior['invalidated_at']} 收盤失效；之後反彈不自動視為復活，需另看新訊號。"}
    elif prior and prior['stop'] is not None and bars[-1]['close']<prior['stop']:
        alert={'kind':'STOP_BREACH','label':'跌破先前參考失效位','detail':'優先核對持有理由與風險；這是先前訊號參考值，不是您的實際委託或個人停損設定。'}
    elif prior and prior['breakout'] is not None and len(bars)>1 and all(b['close']<prior['breakout'] for b in bars[-2:]):
        alert={'kind':'BREAKOUT_LOST','label':'連兩日收回先前突破位下方','detail':'突破結構轉弱，請核對；不自動賣出或移除觀察。'}
    elif state=='TRIGGERED':alert={'kind':'TRIGGERED','label':'該行情日價量發動','detail':'至少一套策略數值完整符合；仍需核對交易狀態與風險。'}
    elif prior and prior['breakout'] is not None and bars[-1]['close']<prior['breakout']:
        alert={'kind':'TESTING','label':'單日收回先前突破位下方','detail':'已出現突破回落，尚未達連兩日失守或跌破參考失效位的結構分類；這不表示必須等滿兩日才檢視風險，也不代表仍適合新進場。'}
    elif prior:alert={'kind':'NO_RETRIGGER','label':'近期曾發動，該行情日未再發動','detail':'沒有再次發動不等於立即退出；請同時看趨勢、突破位及參考失效位。'}
    elif state=='WATCH':alert={'kind':'WATCH','label':'背景觀察','detail':'近期動能與型態背景符合，尚未完整發動。'}
    elif result.get('state')=='INSUFFICIENT_DATA' and not result.get('research'):alert={'kind':'UNKNOWN','label':'分析資料不足','detail':'資料不足不能視為走勢轉弱或通過。'}
    return alert


def overview(db,mode='live'):
    settings=effective(db);conf={**settings['config']};date=latest_date(db,mode)
    if conf.get('signal_mode')=='price_first':
        from .radar import settings as radar_settings
        conf.update(include_radar=True,radar_settings=radar_settings(db)['values'])
    from .lifecycle import settings as life_settings
    conf['lifecycle_settings']=life_settings(db)['values']
    from .holding import active
    plans={p['security_id']:p for p in active(db,mode)}
    ids=[r[0] for r in db.execute('SELECT DISTINCT security_id FROM watchlist_items WHERE list_id=1 OR list_id>3')]
    from .watch_context import saved_triggers
    history=saved_triggers(db,ids,mode,date)
    items=[]
    for sid in ids:
        if not date:continue
        sec,bars,months,financials,bench=material(db,sid,mode,date,current=True)
        if not sec or sec['instrument_type']!='COMMON' or not bars:continue
        result,research=snapshot(sec,bars,months,financials,bench,conf)
        state=research.get('state') or result.get('state');prior=None
        if result.get('radar'):
            prior=result['radar']['prior_trigger']
        else:
            # Original-mode review still uses data available on each historical day.
            for index in range(len(bars)-2,max(-1,len(bars)-12),-1):
                past=bars[index]['date']
                ps,pb,pm,pf,pbench=material(db,sid,mode,past)
                old,old_research=snapshot(ps,pb,pm,pf,pbench,conf)
                if old_research.get('state')=='TRIGGERED' or old.get('strategies'):
                    prior={'date':past,'strategies':old_research.get('strategies') or old['strategies'],'breakout':old.get('B'),'stop':old.get('S')};break
        stale=bars[-1]['date']!=date
        alert=alert_for(bars,result,state,prior,stale)
        previous=result.get('radar',{}).get('previous') or {}
        retriggered=bool(state=='TRIGGERED' and prior and previous.get('state') and previous['state']!='TRIGGERED')
        if retriggered and alert['kind']=='TRIGGERED':alert={**alert,'kind':'RETRIGGERED','label':'再次發動 · 近期待追蹤事件後的新訊號'}
        items.append({'security_id':sid,'symbol':sec['symbol'],'name':sec['name'],'as_of':bars[-1]['date'],'stale':stale,'close':bars[-1]['close'],'holding_plan':plans.get(sid),'lifecycle':result.get('lifecycle'),'saved_triggers':history.get(sid,[]),'retriggered':retriggered,'radar_stage':result.get('radar',{}).get('label'),'criteria_hash':settings['hash'],'trends':trends(bars),'signal_state':state,'strategies':research.get('strategies') or result.get('strategies',[]),'alert':alert,'prior_trigger':prior,'missing':result.get('missing',[]),'lookback_sessions':int(conf.get('radar_settings',{}).get('followup_sessions',10)),'failed_conditions':[c['name'] for c in result.get('conditions',[]) if c['result']=='FAIL']})
    return {'items':items,'as_of':date,'updated_at':now(),'criteria_hash':settings['hash'],'criteria_label':settings['label'],'rule_version':conf['version'],'lookback_sessions':int(conf.get('radar_settings',{}).get('followup_sessions',10)),'basis':'UNADJUSTED_EOD_CURRENT_RULE_RECONSTRUCTION','note':'趨勢依歷史均線與斜率估計，不預測未來價格。近期訊號依目前設定回算前10交易日，不代表加入自選當時的設定或實際持倉。盤後資料非即時通知；未還原除權息與分割。'}
