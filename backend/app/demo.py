"""Stable synthetic scenarios. Symbols are fictional and prices are never live quotes."""
from datetime import date, timedelta
from .storage import put_json

CASES = [
    ("DEMO:A001","曜動科技","電子","A 通過"),
    ("DEMO:B002","凌峰材料","其他","B 通過"),
    ("DEMO:C003","旭日工業","電機","C 復原"),
    ("DEMO:D004","星河資訊","電子","缺公告時間"),
    ("DEMO:E005","長風精密","電子","假突破失效"),
    ("DEMO:F006","遠灣製造","其他","低流動性排除"),
    ("DEMO:G007","合成金控","金融保險","金融業排除"),
]


def seed(db):
    if db.execute("SELECT 1 FROM securities WHERE mode='demo' LIMIT 1").fetchone():
        return
    days=[]
    d=date(2026,2,2)
    while len(days)<181:
        if d.weekday()<5: days.append(d.isoformat())
        d+=timedelta(days=1)
    for day_index, day in enumerate(days):
        db.execute("INSERT INTO benchmarks VALUES (?,?,?,?)",("DEMO",day,100+day_index*.05,"demo"))
    for idx,(sid,name,industry,scenario) in enumerate(CASES):
        symbol=sid.split(":")[1]
        db.execute("INSERT INTO securities VALUES (?,?,?,?,?,?,?)",(sid,"DEMO",symbol,name,industry,"COMMON","demo"))
        for i, day in enumerate(days):
            if idx==0: # long range, tight final consolidation, breakout
                close=45+2.8*(i%19)/19 if i<140 else 49+.15*((i%7)-3)
                if i==180: close=50.4
            elif idx==1: # prior leg, compression
                close=28+i*.04 if i<100 else 32+(i-100)*.34 if i<155 else 50+.12*((i%7)-3)
                if i==180: close=51.3
            elif idx==2: # drawdown then flat recovery
                close=69-i*.08 if i<80 else 62.6-(i-80)*.39 if i<120 else 47+.10*((i%9)-4)
                if i==180: close=48.1
            elif idx==4:
                close=45+2.8*(i%19)/19 if i<140 else 49+.15*((i%7)-3)
                if i==177: close=50.4
                if i==178: close=48.8
                if i==179: close=48.7
                if i==180: close=48.4
            else: close=25+i*.055+.3*((i%8)-4)
            volume=100000 if idx==5 else (1800000 if i==180 or idx==4 and i==177 else 600000+10000*(i%6))
            bar={"date":day,"open":round(close-.18,2),"high":round(close+.32,2),"low":round(close-.36,2),"close":round(close,2),"volume":volume,"turnover":round(close*volume),"reference_price":round(close-.25,2),"status":"NORMAL","source":"SYNTHETIC_DEMO"}
            put_json(db,"bars",["security_id","trade_date","mode"],[sid,day,"demo"],bar)
        for m in range(1,22):
            year=2025+(m-1)//12; month=(m-1)%12+1
            rev=80_000_000+(m-1)*2_500_000
            if idx in (0,2): rev=80_000_000+(m-1)*4_200_000
            if idx==2 and m>=19: rev+=20_000_000
            if idx==3 and m>16: rev=None
            pub_year=year+int(month==12); pub_month=month%12+1
            obj={"month":f"{year:04d}{month:02d}","revenue":rev,"source":"SYNTHETIC_DEMO","published_at":None if idx==3 else f"{pub_year:04d}-{pub_month:02d}-10T23:59:59+08:00"}
            if rev is not None: put_json(db,"months",["security_id","month","mode"],[sid,obj["month"],"demo"],obj)
        fs=[(2025,2,-2_000_000,-.02),(2025,3,4_000_000,.04),(2025,4,5_000_000,.05),(2026,1,7_000_000,.06),(2026,2,13_000_000,.10)]
        if idx==2: fs=[(2025,2,-3_000_000,-.04),(2025,3,-2_000_000,-.03),(2025,4,-1_000_000,-.02),(2026,1,1_000_000,.01),(2026,2,4_000_000,.05)]
        for year,q,op,opm in fs:
            pub={1:f"{year}-05-15",2:f"{year}-08-15",3:f"{year}-11-15",4:f"{year+1}-03-31"}[q]
            obj={"period":f"{year}-Q{q}","year":year,"quarter":q,"op":op,"opm":opm,"cashflow":5_000_000 if idx!=3 else None,"source":"SYNTHETIC_DEMO","available_at":pub+"T23:59:59+08:00"}
            put_json(db,"financials",["security_id","period","mode"],[sid,obj["period"],"demo"],obj)
    for pos,name in enumerate(["我的觀察","訊號候選","人工排除"]):
        db.execute("INSERT INTO watchlists(name,position) VALUES (?,?)",(name,pos))
    db.execute("INSERT INTO watchlist_items VALUES (1,?,0)",(CASES[0][0],))
    db.commit()
