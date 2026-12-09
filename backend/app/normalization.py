"""Separate TWSE and TPEx current-snapshot contracts, tested against saved fixtures."""
from datetime import datetime
from decimal import Decimal
from .storage import put_json

INDUSTRIES={
  "01": "水泥",
  "02": "食品工業",
  "03": "塑膠工業",
  "04": "紡織纖維",
  "05": "電機機械",
  "06": "電器電纜",
  "08": "玻璃陶瓷",
  "09": "造紙工業",
  "10": "鋼鐵工業",
  "11": "橡膠工業",
  "12": "汽車工業",
  "14": "建材營造",
  "15": "航運",
  "16": "觀光餐旅",
  "17": "金融保險",
  "18": "貿易百貨",
  "19": "綜合",
  "20": "其他",
  "21": "化學工業",
  "22": "生技醫療",
  "23": "油電燃氣",
  "24": "半導體",
  "25": "電腦及週邊",
  "26": "光電",
  "27": "通信網路",
  "28": "電子零組件",
  "29": "電子通路",
  "30": "資訊服務",
  "31": "其他電子",
  "32": "文化創意",
  "33": "農業科技",
  "34": "電子商務",
  "35": "綠能環保",
  "36": "數位雲端",
  "37": "運動休閒",
  "38": "居家生活",
  "91": "存託憑證"
}


def number(value):
    text=str(value).strip().replace(",","")
    if text in ["","--","---","—","－","None","null"]:return None
    return float(Decimal(text))


def official_date(value):
    text=str(value).strip().replace("/","").replace("-","")
    if len(text)==7:text=str(int(text[:3])+1911)+text[3:]
    if len(text)!=8:raise ValueError(f"日期格式變動：{value}")
    return datetime.strptime(text,"%Y%m%d").date().isoformat()


def twse_master(row):
    required=["公司代號","公司簡稱","產業別","上市日期","出表日期"]
    if any(k not in row for k in required):raise ValueError("TWSE master SCHEMA_CHANGED")
    code=row["公司代號"].strip()
    kind="TDR" if code.startswith("91") else "COMMON" if len(code)==4 and code.isdigit() else "OTHER"
    return {"company_name":row.get("公司名稱"),"capital":number(row.get("實收資本額")),"website":row.get("網址"),"chairman":row.get("董事長"),"address":row.get("住址"),"id":f"TWSE:{code}","market":"TWSE","symbol":code,"name":row["公司簡稱"].strip(),"industry":INDUSTRIES.get(row["產業別"],f"產業 {row['產業別']}"),"instrument_type":kind,"listing_date":official_date(row["上市日期"]),"effective_from":official_date(row["出表日期"]),"registration":row.get("外國企業註冊地國"),"shares_outstanding":number(row.get("已發行普通股數或TDR原股發行股數"))}


def tpex_master(row):
    required=["SecuritiesCompanyCode","CompanyAbbreviation","SecuritiesIndustryCode","DateOfListing","Date"]
    if any(k not in row for k in required):raise ValueError("TPEx master SCHEMA_CHANGED")
    code=row["SecuritiesCompanyCode"].strip()
    return {"company_name":row.get("CompanyName"),"capital":number(row.get("Paidin.Capital.NTDollars")),"website":row.get("WebAddress"),"chairman":row.get("Chairman"),"address":row.get("Address"),"id":f"TPEX:{code}","market":"TPEX","symbol":code,"name":row["CompanyAbbreviation"].strip(),"industry":INDUSTRIES.get(row["SecuritiesIndustryCode"],f"產業 {row['SecuritiesIndustryCode']}"),"instrument_type":"COMMON" if len(code)==4 and code.isdigit() else "OTHER","listing_date":official_date(row["DateOfListing"]),"effective_from":official_date(row["Date"]),"registration":row.get("Registration"),"shares_outstanding":number(row.get("IssueShares"))}


def _price(row,market,code,date,fields):
    if any(k not in row for k in [code,date,*fields.values()]):raise ValueError(f"{market} prices SCHEMA_CHANGED")
    sid=f"{market}:{row[code].strip()}"
    obj={k:number(row[v]) for k,v in fields.items()}
    obj.update({"date":official_date(row[date]),"reference_price":None,"status":None,"quality_flags":["REFERENCE_PRICE_MISSING","TRADING_STATUS_UNVERIFIED"],"unit_original":"shares / TWD","volume":int(obj["volume"]) if obj["volume"] is not None else None})
    if obj["volume"] is None or obj["volume"]<0:raise ValueError("負數或缺成交量")
    if any(obj[k] is None for k in ["open","high","low","close"]):return sid,None
    if not (0<obj["low"]<=min(obj["open"],obj["close"])<=max(obj["open"],obj["close"])<=obj["high"]):raise ValueError("OHLC 異常")
    return sid,obj


def twse_price(row):
    return _price(row,"TWSE","Code","Date",{"open":"OpeningPrice","high":"HighestPrice","low":"LowestPrice","close":"ClosingPrice","volume":"TradeVolume","turnover":"TradeValue"})


def tpex_price(row):
    # NextReferencePrice belongs to the NEXT session; it is deliberately not today's reference.
    return _price(row,"TPEX","SecuritiesCompanyCode","Date",{"open":"Open","high":"High","low":"Low","close":"Close","volume":"TradingShares","turnover":"TransactionAmount"})


def normalize_snapshot(db,source,payload,source_url,raw_hash):
    if source.endswith('_valuation') or source.endswith('_announcements'):
        from .research_data import normalize
        return normalize(db,source,payload,source_url,raw_hash)
    if source in ['twse_institutional','tpex_institutional']:
        from .company import normalize_institutional
        return normalize_institutional(db,source.split('_')[0].upper(),payload,source_url,raw_hash)
    if source in ['twse_income','tpex_income']:
        from .history import setup,normalize_income
        setup(db)
        return normalize_income(db,source.split('_')[0].upper(),payload,source_url,raw_hash)
    if source in ['twse_revenue','tpex_revenue']:
        from .history import normalize_revenues
        period=str(payload[0]['資料年月']);month=f'{int(period[:3])+1911:04d}{int(period[3:]):02d}'
        return normalize_revenues(db,source.split('_')[0].upper(),payload,month,source_url,raw_hash)
    maps={"twse_master":twse_master,"tpex_master":tpex_master,"twse_prices":twse_price,"tpex_prices":tpex_price}
    if source not in maps:return {"normalized":0,"status":"RAW_ONLY","gaps":["欄位及單位契約未完成"]}
    if not isinstance(payload,list) or not payload:raise ValueError("SCHEMA_CHANGED：應為非空陣列")
    converted=[];quarantined=0
    for row in payload:
        try:converted.append(maps[source](row))
        except (ValueError,TypeError):quarantined+=1
    if quarantined/len(payload)>.02:raise ValueError(f"SCHEMA_CHANGED：{quarantined}/{len(payload)} 筆欄位或數字異常")
    count=0
    if source.endswith("master"):
        for obj in converted:
            db.execute("INSERT INTO securities VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,industry=excluded.industry,instrument_type=excluded.instrument_type",(obj["id"],obj["market"],obj["symbol"],obj["name"],obj["industry"],obj["instrument_type"],"live"))
            db.execute("CREATE TABLE IF NOT EXISTS security_history (security_id TEXT, effective_from TEXT, payload TEXT, PRIMARY KEY(security_id,effective_from))")
            import json
            db.execute("INSERT OR REPLACE INTO security_history VALUES (?,?,?)",(obj["id"],obj["effective_from"],json.dumps({**obj,"source_url":source_url,"raw_sha256":raw_hash},ensure_ascii=False)))
            count+=1
    else:
        for sid,obj in converted:
            # Master intersection excludes warrants/ETFs and prevents code guessing.
            master=db.execute("SELECT instrument_type FROM securities WHERE id=? AND mode='live'",(sid,)).fetchone()
            if not master or master[0]!="COMMON":continue
            if obj is None:quarantined+=1;continue
            obj.update({"source":source,"source_url":source_url,"upstream_raw_sha256":raw_hash})
            put_json(db,"bars",["security_id","trade_date","mode"],[sid,obj["date"],"live"],obj);count+=1
    db.commit()
    return {"normalized":count,"quarantined":quarantined,"status":"SNAPSHOT_ONLY","gaps":["僅最新快照，無完整歷史；交易狀態與當日參考價仍待來源補足"]}


def refresh_industry_labels(db):
    """Refresh display names from already downloaded official master records, no network."""
    import json
    exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='security_history'").fetchone()
    if not exists:return
    latest={}
    for row in db.execute('SELECT security_id,payload FROM security_history ORDER BY effective_from'):
        latest[row[0]]=json.loads(row[1])
    for sid,record in latest.items():
        old=record.get('industry','')
        # Older master payloads retain an explicit code in their unknown labels.
        code=old.removeprefix('產業 ').strip() if old.startswith('產業 ') else None
        if code and code in INDUSTRIES:
            db.execute("UPDATE securities SET industry=? WHERE id=? AND mode='live'",(INDUSTRIES[code],sid))
    db.commit()
