"""Source registry is explicit about unverified mapping and history support."""
import hashlib
import json
import os
import time
from pathlib import Path
import httpx
from .storage import DATA_DIR
from .service import now

REGISTRY={
 "twse_master":{"url":"https://openapi.twse.com.tw/v1/opendata/t187ap03_L","history":False,"mapping":"UNVERIFIED","license":"官方開放資料；再利用條款待核對"},
 "twse_prices":{"url":"https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL","history":False,"mapping":"UNVERIFIED","license":"最新快照；非歷史回補"},
 "twse_revenue":{"url":"https://openapi.twse.com.tw/v1/opendata/t187ap05_L","history":False,"mapping":"UNVERIFIED","license":"最新快照；非歷史回補"},
 "twse_income":{"url":"https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci","history":False,"mapping":"UNVERIFIED","license":"欄位單位待契約測試"},
 "twse_balance":{"url":"https://openapi.twse.com.tw/v1/opendata/t187ap07_L_ci","history":False,"mapping":"UNVERIFIED","license":"欄位單位待契約測試"},
 "twse_announcements":{"url":"https://openapi.twse.com.tw/v1/opendata/t187ap04_L","history":False,"mapping":"UNVERIFIED","license":"最新公告非完整歷史"},
 "twse_institutional":{"url":"https://www.twse.com.tw/rwd/zh/fund/T86?selectType=ALLBUT0999&response=json","history":None,"mapping":"UNVERIFIED","license":"參數和單位待實測"},
 "tpex_master":{"url":"https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O","history":False,"mapping":"UNVERIFIED","license":"官方開放資料；再利用條款待核對"},
 "tpex_prices":{"url":"https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes","history":False,"mapping":"UNVERIFIED","license":"最新快照；非歷史回補"},
 "tpex_revenue":{"url":"https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O","history":False,"mapping":"UNVERIFIED","license":"最新快照；非歷史回補"},
 "tpex_income":{"url":"https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap06_O_ci","history":False,"mapping":"UNVERIFIED","license":"欄位單位待契約測試"},
 "tpex_balance":{"url":"https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap07_O_ci","history":False,"mapping":"UNVERIFIED","license":"欄位單位待契約測試"},
 "tpex_announcements":{"url":"https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O","history":False,"mapping":"UNVERIFIED","license":"最新公告非完整歷史"},
 "tpex_institutional":{"url":"https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading","history":False,"mapping":"UNVERIFIED","license":"單位及合計欄待驗證"},
}

for _name in ["twse_master","twse_prices","tpex_master","tpex_prices"]:
    REGISTRY[_name].update({"mapping":"FIXTURE_VERIFIED_SNAPSHOT","timestamp_quality":"DATE_ONLY","unit":"shares / TWD" if _name.endswith("prices") else "master","tested_at":"2026-10-21","history":False})

for _name in ['twse_income','tpex_income','twse_revenue','tpex_revenue']:
    REGISTRY[_name].update(mapping='FIXTURE_VERIFIED_SNAPSHOT',timestamp_quality='FIRST_SEEN_ONLY',unit='TWD thousands → TWD',tested_at='2026-10-22')


def fetch(db, source):
    if source not in REGISTRY: raise ValueError("未知來源")
    entry=REGISTRY[source]
    interval=float(os.getenv("FETCH_INTERVAL_SECONDS","2"))
    last=None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=20,follow_redirects=False,headers={"User-Agent":"StockYaoScout/0.1 research"}) as client:
                response=client.get(entry["url"])
            if response.status_code==403: raise PermissionError("403 BLOCKED；不繞過來源限制")
            if response.status_code==429:
                retry=response.headers.get("Retry-After")
                try:delay=float(retry) if retry else interval*(2**attempt)
                except ValueError:
                    from email.utils import parsedate_to_datetime
                    from datetime import datetime,timezone
                    delay=max(0,(parsedate_to_datetime(retry)-datetime.now(timezone.utc)).total_seconds())
                time.sleep(delay); continue
            response.raise_for_status()
            if "json" not in response.headers.get("content-type","").lower(): raise ValueError("SCHEMA_CHANGED：回傳非 JSON")
            payload=response.json()
            if not isinstance(payload,(dict,list)): raise ValueError("SCHEMA_CHANGED：JSON 根節點非物件或陣列")
            raw=response.content; digest=hashlib.sha256(raw).hexdigest()
            path=DATA_DIR/"raw"/f"{source}_{digest}.json"
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists(): path.write_bytes(raw)
            db.execute("INSERT OR IGNORE INTO source_records VALUES (?,?,?,?,?,?,?)",(digest,source,source.split("_",1)[1],now(),str(path),digest,"RAW_ONLY"))
            db.commit()
            from .normalization import normalize_snapshot
            result=normalize_snapshot(db,source,payload,entry["url"],digest)
            db.execute("UPDATE source_records SET status=? WHERE id=?",(result["status"],digest));db.commit()
            return {"source":source,"records":len(payload),"hash":digest,"path":str(path),**result}
        except (httpx.HTTPError, ValueError) as exc:
            last=str(exc)
            time.sleep(interval*(2**attempt))
    raise RuntimeError(last or "來源限流")

for _name in ['twse_institutional','tpex_institutional']:
    REGISTRY[_name].update(mapping='FIXTURE_VERIFIED_SNAPSHOT',unit='shares',timestamp_quality='DATE_ONLY',tested_at='2026-10-22')

for _market,_url in [('twse','https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL'),('tpex','https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis')]:
    REGISTRY[_market+'_valuation']={'url':_url,'history':False,'mapping':'FIXTURE_VERIFIED_SNAPSHOT','unit':'PE / PB ratio; yield percent → fraction','tested_at':'2026-10-22'}
for _name in ['twse_announcements','tpex_announcements']:
    REGISTRY[_name].update(mapping='FIXTURE_VERIFIED_SNAPSHOT',unit='text / published timestamp',tested_at='2026-10-22')
