"""Conservative daily OHLC simulation. Research output, never a verified execution."""
from __future__ import annotations
import math
import statistics
from .core import CONFIG, VERSION, evaluate
from .service import material, latest_date, manifest_hash
from .storage import rows


def simulate_event(bars, index, signal, equity=1_000_000, cash=None, slippage_bps=10,config=None):
    conf=config if config is not None else CONFIG
    costs=conf["backtest"]
    cash=equity if cash is None else cash
    event={"security_id":signal["security_id"],"strategies":signal["strategies"],"signal_date":bars[index]["date"],"status":"UNFILLED","reason":None,"execution_uncertain":True,"horizons":{}}
    if index+1>=len(bars):
        return {**event,"reason":"尚無下一交易日"}
    entry=bars[index+1]
    stop=signal.get("S")
    raw_price=entry["open"]
    if entry.get("status")!="NORMAL" or entry["volume"]<=0:
        return {**event,"reason":"停牌、受限或無成交"}
    if stop is None or raw_price<=stop or raw_price>bars[index]["close"]*1.03 or (raw_price-stop)/raw_price>conf["common"]["max_risk_pct"]:
        return {**event,"reason":"隔日追價或風險距離限制"}
    if entry["low"]==entry["high"] and raw_price>bars[index]["close"]:
        return {**event,"reason":"一價上漲，無法確認買進機會"}
    slip=slippage_bps/10000
    price=raw_price*(1+slip)
    risk=price-stop
    capacity=statistics.mean(b.get("turnover",b["close"]*b["volume"]) for b in bars[max(0,index-19):index+1])*.01
    fee=costs["buy_fee_rate"]
    shares=math.floor(min(equity*.005/(risk+price*(fee+costs["sell_fee_rate"]+costs["sell_tax_rate"]+2*slip)),equity*.10/price,cash/(price*(1+fee)),capacity/price))
    if shares<1: return {**event,"reason":"資金或成交容量不足"}
    debit=shares*price*(1+fee)
    target=price+2*risk
    exit_at=None; exit_price=None; reason=None; pending_exit=None
    max_high=price; min_low=price
    last_index=min(len(bars)-1,index+40)
    for j in range(index+1,last_index+1):
        b=bars[j]
        max_high=max(max_high,b["high"]);min_low=min(min_low,b["low"])
        if b.get("status")!="NORMAL" or b["volume"]<=0: continue
        # A one-price down day may have no sell queue capacity.
        if b["high"]==b["low"] and b["close"]<bars[j-1]["close"]:continue
        sell_capacity=statistics.mean(x.get("turnover",x["close"]*x["volume"]) for x in bars[max(0,j-20):j])*.01
        if shares*b["open"]>sell_capacity: continue
        if pending_exit:
            exit_price=b["open"]*(1-slip);reason=pending_exit;exit_at=j;break
        if b["open"]<=stop or b["low"]<=stop:
            exit_price=min(b["open"],stop)*(1-slip);reason="STOP";exit_at=j;break
        if b["high"]>=target:
            exit_price=target*(1-slip);reason="TARGET_2R";exit_at=j;break
        if j-(index+1)==9 and max_high<price+risk: pending_exit="TIME_10D"
        if j-(index+1)==38:pending_exit="MAX_40D"
    horizons={}
    for weeks,days in [(2,10),(4,20),(6,30),(8,40)]:
        j=index+days
        horizons[str(weeks)]=bars[j]["close"]/price-1 if j<len(bars) else None
    event.update({"status":"CLOSED" if exit_at is not None else "OPEN","entry_date":entry["date"],"entry_index":index+1,"entry_price":price,"shares":shares,"debit":debit,"S":stop,"target":target,"risk_per_share":risk,"exit_date":bars[exit_at]["date"] if exit_at is not None else None,"exit_price":exit_price,"reason":reason or "期末仍持有","credit":shares*exit_price*(1-costs["sell_fee_rate"]-costs["sell_tax_rate"]) if exit_price else None,"net_return":(shares*exit_price*(1-costs["sell_fee_rate"]-costs["sell_tax_rate"])/debit-1) if exit_price else None,"MFE":max_high/price-1,"MAE":min_low/price-1,"horizons":horizons,"holding_days":exit_at-index if exit_at is not None else len(bars)-index-1,"success":reason=="TARGET_2R" if exit_at is not None else None})
    return event


def wilson(successes,n):
    if not n:return None
    z=1.959964;p=successes/n;den=1+z*z/n
    center=(p+z*z/(2*n))/den
    width=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [max(0,center-width),min(1,center+width)]


def run_backtest(db,mode="demo",start=None,end=None,slippage_bps=10):
    from .criteria import effective
    settings=effective(db);conf=settings["config"]
    end=end or latest_date(db,mode)
    if not end: raise ValueError("沒有價量歷史")
    securities=[dict(r) for r in db.execute("SELECT * FROM securities WHERE mode=? AND instrument_type='COMMON' ORDER BY id",(mode,))]
    signals=[]; bar_map={}; input_manifest=[]
    for sec in securities:
        sid=sec["id"]; history=rows(db,"bars",sid,mode,end);bar_map[sid]=history
        last_level=None; below_days=0
        for i in range(20 if conf.get("signal_mode")=="price_first" else 120,len(history)):
            b=history[i]
            if last_level is not None:
                below_days=below_days+1 if b["close"]<last_level else 0
                if below_days>=5:last_level=None
            if start and b["date"]<start:continue
            _,p,m,f,bench=material(db,sid,mode,b["date"])
            sig=evaluate(sec,p,m,f,bench,config=conf)
            if sig["state"]=="TRIGGERED" and last_level is None:
                sig.update({"security_id":sid,"industry":sec["industry"],"signal_date":b["date"],"index":i})
                signals.append(sig);last_level=sig["B"];below_days=0
        input_manifest.append([sid,history,rows(db,"months",sid,mode),rows(db,"financials",sid,mode)])
    signals.sort(key=lambda x:(x["signal_date"],x["extension"],-(x["rs20"] or 0),x["security_id"]))
    events=[];cash=1_000_000;positions=[];last_entry_date={}
    for sig in signals:
        sid=sig["security_id"];bars=bar_map[sid];idx=sig["index"]
        entry_date=bars[idx+1]["date"] if idx+1<len(bars) else None
        if entry_date:
            for pos in list(positions):
                if pos["exit_date"] and pos["exit_date"]<entry_date:
                    cash+=pos["credit"];positions.remove(pos)
        equity=cash+sum(p["debit"] for p in positions)
        if any(p["security_id"]==sid for p in positions):
            events.append({"security_id":sid,"strategies":sig["strategies"],"signal_date":sig["signal_date"],"status":"UNFILLED","reason":"同股已持倉","horizons":{}});continue
        if len(positions)>=5 or sum(p["debit"] for p in positions if p["industry"]==sig["industry"])>=equity*.25:
            events.append({"security_id":sid,"strategies":sig["strategies"],"signal_date":sig["signal_date"],"status":"UNFILLED","reason":"投組曝險上限","horizons":{}});continue
        event=simulate_event(bars,idx,sig,equity,cash,slippage_bps,config=conf)
        event["industry"]=sig["industry"]
        events.append(event)
        if event["status"]!="UNFILLED":cash-=event["debit"];positions.append(event)
        last_entry_date[sid]=entry_date
    filled=[x for x in events if x["status"]!="UNFILLED"]
    closed=[x for x in filled if x["status"]=="CLOSED"]
    dates=sorted({b["date"] for bars in bar_map.values() for b in bars if not start or b["date"]>=start})
    price_map={sid:{b["date"]:b["close"] for b in bars} for sid,bars in bar_map.items()}
    curve=[];peak=1_000_000;maxdd=0
    for day in dates:
        balance=1_000_000;exposure=0
        for ev in filled:
            if ev["entry_date"]<=day:
                balance-=ev["debit"]
                if ev["exit_date"] and ev["exit_date"]<=day:balance+=ev["credit"]
                else:
                    v=ev["shares"]*price_map[ev["security_id"]].get(day,ev["entry_price"]);balance+=v;exposure+=v
        peak=max(peak,balance);maxdd=min(maxdd,balance/peak-1)
        curve.append({"date":day,"equity":balance,"exposure":exposure/balance if balance else 0})
    n=len(closed);wins=sum(x["success"] for x in closed)
    def metrics(group):
        c=[x for x in group if x["status"]=="CLOSED"];v=[x["net_return"] for x in c]
        return {"signals":len(group),"filled":sum(x["status"]!="UNFILLED" for x in group),"closed":len(c),"event_success_rate":sum(x["success"] for x in c)/len(c) if c else None,"wilson_95":wilson(sum(x["success"] for x in c),len(c)),"mean_net_return":statistics.mean(v) if v else None,"median_net_return":statistics.median(v) if v else None}
    return {"status":"EXPLORATORY","mode":mode,"as_of":end,"strategy_version":conf["version"],"criteria":settings,"manifest_hash":manifest_hash(input_manifest,conf),"events":events,"metrics":{**metrics(events),"max_drawdown":maxdd,"ending_equity":curve[-1]["equity"] if curve else 1_000_000,"portfolio_return":curve[-1]["equity"]/1_000_000-1 if curve else 0,"successes":wins,"completed_sample":n},"by_strategy":{s:metrics([x for x in events if s in x["strategies"]]) for s in "ABC"},"portfolio_daily":curve,"limitations":["合成資料與短期間僅作工程驗收，尚無五年歷史與封存樣本外驗證。" if mode=="demo" else "匯入歷史尚未通過完整市場與公告時間驗證。", "日線無法確認盤中順序與排隊；同日停損及目標採停損優先，每筆成交均 execution_uncertain。", "未實作完整公司行動、日期區塊 bootstrap 及市場基準超額；不得解讀為策略有效性。", "第二層公告與財報風險仍缺資料；此研究模擬使用第一層觸發，不能視為 REVIEW_READY 成交。"],"cost_assumption":{**CONFIG["backtest"],"slippage_bps":slippage_bps,"label":"離線研究假設；真實費率未核對"},"sensitivity":{}}
