"""Deterministic daily-bar features and strategy rules. Missing inputs remain unknown."""
from __future__ import annotations

import hashlib
import json
import statistics
import os
from pathlib import Path

CONFIG = json.loads(Path(os.getenv("STRATEGY_CONFIG",str(Path(__file__).resolve().parents[2] / "config/strategies.yaml"))).read_text())
VERSION = CONFIG["version"]


def sma(values, n):
    return sum(values[-n:]) / n if len(values) >= n else None


def high_before(bars, n, offset=0):
    segment = bars[-n-1-offset:-1-offset]
    return max((b["high"] for b in segment), default=None) if len(segment) == n else None


def low_before(bars, n, offset=0):
    segment = bars[-n-1-offset:-1-offset]
    return min((b["low"] for b in segment), default=None) if len(segment) == n else None


def atr(bars, n=14):
    if len(bars) < n + 1:
        return None
    values = []
    for i in range(len(bars)-n, len(bars)):
        b, prev = bars[i], bars[i-1]
        values.append(max(b["high"]-b["low"], abs(b["high"]-prev["close"]), abs(b["low"]-prev["close"])))
    return sum(values)/n


def r3_yoy(months):
    if len(months) < 15:
        return None
    by_month = {m["month"]: m["revenue"] for m in months}
    recent = sorted(by_month)[-3:]
    indexes=[int(m[:4])*12+int(m[4:]) for m in recent]
    if indexes[1]-indexes[0]!=1 or indexes[2]-indexes[1]!=1:
        return None
    prior = [f"{int(m[:4])-1:04d}{m[4:]}" for m in recent]
    if not all(m in by_month for m in recent+prior):
        return None
    a, b = sum(by_month[m] for m in recent), sum(by_month[m] for m in prior)
    return a/b-1 if b > 0 else None


def _check(name, value, threshold, passed):
    return {"name": name, "value": value, "threshold": threshold, "result": "NA" if value is None else "PASS" if passed else "FAIL"}


def evaluate(security, bars, months, financials, benchmark=None, config=None):
    """Return every condition, including NA; never convert missing to zero."""
    conf = config if config is not None else CONFIG
    if conf.get("signal_mode")=="price_first":
        from .price_signal import evaluate as evaluate_price
        return evaluate_price(security,bars,months,financials,benchmark,conf)
    if security.get("instrument_type")!="COMMON":
        return {"state":"EXCLUDED","strategies":[],"conditions":[],"missing":[],"reason":"非普通股，排除本版研究範圍"}
    if security.get("industry") == "金融保險":
        return {"state":"EXCLUDED", "strategies":[], "conditions":[], "missing":[], "reason":"一般業策略不適用金融保險業"}
    if len(bars) < 121:
        return {"state": "INSUFFICIENT_DATA", "strategies": [], "conditions": [], "missing": ["至少 121 日價量"]}
    t = bars[-1]
    close = t["close"]
    closes = [b["close"] for b in bars]
    b20, b60 = high_before(bars, 20), high_before(bars, 60)
    l20, l60 = low_before(bars, 20), low_before(bars, 60)
    b20_prev, b60_prev = high_before(bars, 20, 1), high_before(bars, 60, 1)
    prev20 = bars[-41:-21]
    prev_range = max(b["high"] for b in prev20)/min(b["low"] for b in prev20)-1
    range20, range60 = b20/l20-1, b60/l60-1
    rv = t["volume"] / (sum(b["volume"] for b in bars[-21:-1])/20) if all(b["volume"] > 0 for b in bars[-21:-1]) else None
    at = atr(bars)
    rs = None
    if benchmark and len(benchmark) >= 21 and benchmark[-21] > 0 and closes[-21] > 0:
        rs = close/closes[-21]-benchmark[-1]/benchmark[-21]
    growth = r3_yoy(months)
    latest = financials[-1] if financials else None
    prior_year = next((f for f in financials[:-1] if latest and f["quarter"] == latest["quarter"] and f["year"] == latest["year"]-1), None)
    prior_quarter = financials[-2] if len(financials) > 1 else None
    common = [
        _check("流動性：20日成交額中位數", statistics.median(b.get("turnover",b["close"]*b["volume"]) for b in bars[-20:]), conf["universe"]["min_median_turnover_20"], statistics.median(b.get("turnover",b["close"]*b["volume"]) for b in bars[-20:]) >= conf["universe"]["min_median_turnover_20"]),
        _check("收盤價", close, conf["universe"]["min_price"], close >= conf["universe"]["min_price"]),
        _check("可交易狀態", t.get("status"), "NORMAL", t.get("status") == "NORMAL") if t.get("status") else _check("可交易狀態", None, "NORMAL", False),
    ]
    if any(c["result"] == "FAIL" for c in common):
        return {"state":"EXCLUDED", "strategies":[], "conditions":common, "missing":[], "reason":"流動性、價格或交易狀態不符"}
    trading_status_missing=any(c["result"] == "NA" for c in common)
    def breakout(level, previous):
        return close > level and bars[-2]["close"] <= previous
    def extension(level):
        return (close-level)/level <= conf["common"]["max_extension_pct"] and at and (close-level)/at <= conf["common"]["max_extension_atr"]
    a_bg = growth is not None and growth >= conf["A"]["min_r3_yoy"] and latest and prior_year and latest["op"] > 0 and (prior_year["op"] <= 0 or (latest["op"] / prior_year["op"] - 1 >= conf["A"]["min_r3_yoy"]))
    a_shape = range60 <= conf["A"]["max_range_60"] and range20 <= conf["A"]["contraction_ratio"]*range60
    a_fire = breakout(b60,b60_prev) and rv is not None and rv >= conf["common"]["min_rvol"] and rs is not None and rs > 0 and extension(b60)
    b_bg = close > sma(closes,60) and sma(closes,60) > sum(closes[-70:-10])/60 and rs is not None and rs > 0 and closes[-21]/closes[-81]-1 >= conf["B"]["min_prior_gain"]
    b_shape = range20 <= conf["B"]["max_range_20"] and range20 <= conf["B"]["contraction_ratio"]*prev_range and latest and latest["op"] > 0 and growth is not None and growth >= 0
    b_fire = breakout(b20,b20_prev) and rv is not None and rv >= conf["common"]["min_rvol"] and extension(b20)
    dd = min(closes[-61:-1])/max(closes[-121:-1])-1
    prior_growth = r3_yoy(months[:-3]) if len(months) >= 18 else None
    c_bg = latest and prior_quarter and prior_growth is not None and growth is not None and dd <= conf["C"]["min_drawdown"] and latest["opm"] > prior_quarter["opm"] and growth > prior_growth
    c_fire = close > sma(closes,20) and breakout(b20,b20_prev) and rv is not None and rv >= conf["common"]["min_rvol"] and rs is not None and rs > 0 and min(b["low"] for b in bars[-11:-1]) >= min(b["low"] for b in bars[-21:-11]) and extension(b20)
    checks = {
        "A": [ _check("近三月營收同比",growth,conf["A"]["min_r3_yoy"],growth is not None and growth>=conf["A"]["min_r3_yoy"]), _check("單季營業利益與去年同期", None if not latest or not prior_year else [latest["op"],prior_year["op"]], f"轉盈或年增{conf['A']['min_r3_yoy']*100:g}%", bool(a_bg)), _check("60日整理與20日收斂",[range60,range20],f"≤{conf['A']['max_range_60']*100:g}%; ≤{conf['A']['contraction_ratio']*100:g}%",a_shape), _check("首次突破、量比、相對強弱與延伸",None if rv is None or rs is None else [close,b60,rv,rs,at],"全部通過",bool(a_fire)) ],
        "B": [ _check("趨勢、相對強弱與前段漲幅",None if rs is None else [close,sma(closes,60),rs,closes[-21]/closes[-81]-1],"全部通過",bool(b_bg)), _check("20日整理與營運",None if growth is None or not latest else [range20,prev_range,growth,latest["op"]],"全部通過",bool(b_shape)), _check("首次突破、量比與延伸",None if rv is None else [close,b20,rv,at],"全部通過",bool(b_fire)) ],
        "C": [ _check("跌幅與營運復原",None if not c_bg and (not latest or not prior_quarter or prior_growth is None or growth is None) else [dd,latest["opm"],prior_quarter["opm"],growth,prior_growth],"全部通過",bool(c_bg)), _check("首次突破、量比、相對強弱、低點與延伸",None if rv is None or rs is None else [close,b20,rv,rs,at],"全部通過",bool(c_fire)) ]
    }
    c_cashflow = len(financials)>=4 and all(f.get("cashflow") is not None for f in financials[-4:]) and sum(f["cashflow"] for f in financials[-4:])>0
    c_ready = latest and latest["opm"]>0 and c_cashflow
    active = [key for key, pair in {"A":(a_bg and a_shape,a_fire),"B":(b_bg and b_shape,b_fire),"C":(c_bg and c_ready,c_fire)}.items() if key in conf.get("enabled",["A","B","C"]) and pair[0] and pair[1]]
    watch = any([a_bg and a_shape,b_bg and b_shape,c_bg])
    # Preserve numerical research findings separately from the verified signal gate.
    background=[key for key,passed in {'A':a_bg and a_shape,'B':b_bg and b_shape,'C':c_bg}.items() if key in conf.get('enabled',['A','B','C']) and passed]
    watch=bool(background)
    research={"state":"TRIGGERED" if active else "WATCH" if watch else "NO_MATCH","strategies":list(active) if active else background,"verified":False,"basis":"NUMERIC_RULES_ONLY"}
    missing = []
    if trading_status_missing:
        missing.append("交易狀態")
        active=[]
        watch=False
    if growth is None: missing.append("連續營收月份與去年同期")
    if not latest: missing.append("最新季財報")
    if rs is None: missing.append("同市場指數20日資料")
    state = "TRIGGERED" if active else "WATCH" if watch else "INSUFFICIENT_DATA" if missing else "EXCLUDED"
    level = min((b60 if s == "A" else b20 for s in active), default=None)
    stop = max(low_before(bars,10),level-1.5*at) if level is not None else None
    if active and (stop >= close or (close-stop)/close > conf["common"]["max_risk_pct"]):
        state = "REVIEW_PENDING"
    return {"state":state,"strategies":active,"research":research,"conditions":common+[{"strategy":k,**c} for k,v in checks.items() if k in conf.get("enabled",["A","B","C"]) for c in v],"missing":missing,"B":level,"ATR14":at,"S":stop,"rvol":rv,"r3_yoy":growth,"rs20":rs,"extension":(close-level)/level if level else None,"reason":"待補："+'、'.join(missing) if missing else "；".join(active) if active else "未滿足完整發動條件"}


def manifest_hash(*parts):
    return hashlib.sha256(json.dumps(parts,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
