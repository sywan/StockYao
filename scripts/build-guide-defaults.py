"""Capture real defaults for the offline rulebook; no user database is opened."""
import json,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'backend'))
from app.criteria import FIELDS as ABC,DEFAULT as ABC_DEFAULT
from app.price_signal import FIELDS as PRICE
from app.radar import FIELDS as RADAR,DEFAULT as RADAR_DEFAULT
from app.lifecycle import FIELDS as LIFE,DEFAULT as LIFE_DEFAULT
blocks=[{'title':'價格／流動性與原規格門檻','rows':[{'label':label+('（共用）' if key in {'min_price','min_turnover','extension_pct','extension_atr','risk_pct'} else '（原規格）'),'value':ABC_DEFAULT[key],'unit':unit} for key,label,_,_,_,_,unit in ABC]},
{'title':'短線 A／B／C 門檻','rows':[{'label':label,'value':default,'unit':unit} for key,label,default,_,_,unit in PRICE]},
{'title':'原有先期準備／近期追蹤','rows':[{'label':label,'value':RADAR_DEFAULT[key],'unit':unit} for key,label,_,_,unit in RADAR]},
{'title':'新增準備／續勢','rows':[{'label':label,'value':LIFE_DEFAULT[key],'unit':unit} for key,label,_,_,unit in LIFE]}]
(root/'frontend/guidebook/defaults.json').write_text(json.dumps(blocks,ensure_ascii=False,indent=2)+'\n')
