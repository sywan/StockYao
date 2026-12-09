"""Search official identities, with clearly labelled suggestions for incomplete input."""
ALIASES={'TWSE:9103':{'美德一','美德医','美德医疗','美德醫'},'TPEX:5228':{'玉凱','玉鎧','鈺凱','钰铠','钰凯','玉凯'}}


def search_securities(db,query,mode,instrument_type=None):
    q=''.join(query.split()).casefold();ranked=[]
    for row in db.execute('SELECT * FROM securities WHERE mode=?',(mode,)):
        item=dict(row)
        if instrument_type and item['instrument_type']!=instrument_type:continue
        symbol=item['symbol'].casefold();name=item['name'].casefold();note=None
        if not q:rank=5
        elif q==symbol or q==name or q==item['id'].casefold():rank=0
        elif symbol.startswith(q):rank=1
        elif q in name or q in symbol:rank=2
        elif q in ALIASES.get(item['id'],set()):
            rank=3;note=f"名稱近似提示：正式名稱是 {item['name']}（{item['symbol']}）"
        elif q.isdigit() and len(q)==3 and len(symbol)==4 and any(symbol[:i]+symbol[i+1:]==q for i in range(4)):
            rank=4;note=f"代碼可能少一碼：是否要找 {item['symbol']} {item['name']}？"
        else:continue
        item['search_note']=note;ranked.append((rank,item))
    ranked.sort(key=lambda pair:(pair[0],pair[1]['symbol']))
    result=[]
    for _,item in ranked[:100]:
        sid=item['id'];bars=db.execute('SELECT COUNT(*),MAX(trade_date) FROM bars WHERE security_id=? AND mode=?',(sid,mode)).fetchone()
        item.update(bar_days=bars[0],last_price_date=bars[1],revenue_months=db.execute('SELECT COUNT(*) FROM months WHERE security_id=? AND mode=?',(sid,mode)).fetchone()[0],financial_quarters=db.execute('SELECT COUNT(*) FROM financials WHERE security_id=? AND mode=?',(sid,mode)).fetchone()[0],in_scan_universe=item['instrument_type']=='COMMON')
        result.append(item)
    return result
