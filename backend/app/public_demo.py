"""Synthetic-only browser demo. Never connects to a production database or network.
Reuses selected real API function bodies and the exact analysis modules. This is an
in-process browser transport, not a FastAPI server or an alternative live API.
"""
import ast,copy,inspect,json,os,re,sys,types
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,unquote

BLOCKED='公開網頁只操作合成 DEMO；官方行情下載、新聞與盤中服務請安裝本機版。'

class HTTPException(Exception):
    def __init__(self,status_code,detail):self.status_code=status_code;self.detail=detail;super().__init__(detail)
class BaseModel:
    def __init__(self,**values):
        fields={}
        for cls in reversed(type(self).__mro__):fields.update(getattr(cls,'__annotations__',{}))
        for key in fields:
            if key in values:setattr(self,key,values[key])
            elif hasattr(type(self),key):setattr(self,key,copy.deepcopy(getattr(type(self),key)))
            else:raise HTTPException(422,'缺少欄位：'+key)
    def model_dump(self):return dict(vars(self))
class Parameter:
    def __init__(self,default=None,**kwargs):self.default=default;self.alias=kwargs.get('alias');self.ge=kwargs.get('ge');self.le=kwargs.get('le')
def Query(default=None,**kwargs):return Parameter(default,**kwargs)
class BackgroundTasks:
    def add_task(self,fn,*args):fn(*args)
class PlainTextResponse:
    def __init__(self,content,media_type='text/plain',headers=None):self.content=content;self.media_type=media_type;self.headers=headers or {}
class Router:
    def __init__(self):self.routes=[]
    def __getattr__(self,method):
        def decorate(path,**options):
            def register(fn):
                regex='^'+re.sub(r'\{(\w+)\}',r'(?P<\1>[^/]+)',re.escape(path).replace(r'\{','{').replace(r'\}','}'))+'$'
                self.routes.append((method.upper(),re.compile(regex),fn));return fn
            return register
        return decorate

def install_stubs():
    def unavailable(*a,**k):raise RuntimeError(BLOCKED)
    # These modules are imported by download adapters, which are never allowed.
    # Deny accidental network/locking calls rather than simulate successful fetches.
    if 'httpx' not in sys.modules:
        h=types.ModuleType('httpx');h.HTTPError=RuntimeError;h.Client=unavailable;h.get=unavailable;h.post=unavailable;sys.modules['httpx']=h
    try:import fcntl
    except ImportError:
        f=types.ModuleType('fcntl');f.flock=unavailable;f.LOCK_EX=1;f.LOCK_NB=2;f.LOCK_UN=4;sys.modules['fcntl']=f

ALLOWED={
 'securities','scan','signals','snapshot','bars','fundamentals','company_profile','institutional','announcements','evidence','reviews','get_review',
 'watchlists','add_watchlist','edit_watchlist','delete_watchlist','order_items','add_item','remove_item','update_watch_context','notes','add_note','edit_note','delete_note','decision',
 'preference','save_preference','job','backtests','get_backtest','latest_download','app_version','strategy_settings','save_strategy_settings',
 'latest_etf_download','watchlist_overview','latest_market_update','security_research','get_radar_settings','save_radar_settings',
 'latest_institution_history','research_journal','research_journal_detail','research_journal_rebuild','latest_journal_job',
 'lifecycle_settings','save_lifecycle_settings','holding_stock','create_holding','close_holding','execute_journal_rebuild',
}

def initialize():
    install_stubs()
    from .storage import connect,rows
    from .demo import seed
    from .public_seed import enrich
    from .service import envelope,security,material,latest_date,do_scan,chart_bars,export_signals,now
    from .core import r3_yoy
    from .release import APP_VERSION,RELEASE_DATE,CHANGES
    import uuid
    router=Router()
    namespace=dict(__name__='app.browser_api',__package__='app',json=json,uuid=uuid,HTTPException=HTTPException,BaseModel=BaseModel,Query=Query,BackgroundTasks=BackgroundTasks,PlainTextResponse=PlainTextResponse,app=router,connect=connect,rows=rows,envelope=envelope,security=security,material=material,latest_date=latest_date,do_scan=do_scan,chart_bars=chart_bars,export_signals=export_signals,now=now,r3_yoy=r3_yoy,APP_VERSION=APP_VERSION,RELEASE_DATE=RELEASE_DATE,CHANGES=CHANGES)
    tree=ast.parse(Path(__file__).with_name('main.py').read_text())
    tree.body=[node for node in tree.body if isinstance(node,ast.ClassDef) or isinstance(node,ast.FunctionDef) and node.name in ALLOWED]
    exec(compile(tree,'browser_api','exec'),namespace)
    db=connect();seed(db);enrich(db);db.close()
    return router,namespace

_runtime=None

def handle(method,url,body=None):
    global _runtime
    if _runtime is None:_runtime=initialize()
    router,ns=_runtime;url=urlsplit(url);path=unquote(url.path);query={k:v[-1] for k,v in parse_qs(url.query).items()};body=copy.deepcopy(body or {})
    method=method.upper()
    # Only fictional securities and browser-local state exist. LIVE is never enabled.
    query['mode']='demo'
    if 'mode' in body:body['mode']='demo'
    try:
        if path=='/api/data-health':
            db=ns['connect']();day=ns['latest_date'](db,'demo');stats=db.execute("SELECT COUNT(*),MIN(trade_date),MAX(trade_date) FROM bars WHERE mode='demo'").fetchone();total=db.execute("SELECT COUNT(*) FROM securities WHERE mode='demo' AND instrument_type='COMMON'").fetchone()[0];db.close()
            return {'status':200,'data':ns['envelope']({'last_complete_trade_date':day,'latest_available_trade_date':day,'securities':total,'with_price':total,'coverage':1,'history':{'bars':stats[0],'from':stats[1],'to':stats[2]},'gaps':[],'sources':{},'markets':[],'source_name':'SYNTHETIC_DEMO'},'demo',day)}
        if path=='/api/etfs' and method=='GET':
            from .etf import research
            db=ns['connect']();result=research(db,mode='demo');db.close();result.update(basis='SYNTHETIC_DEMO',limitations=['全部 ETF 名稱及行情均為合成教材，不是任何實際基金或官方資料。'])
            return {'status':200,'data':ns['envelope'](result,'demo',result['as_of'])}
        if path.startswith('/api/exports/'):
            sid=path.rsplit('/',1)[-1].removesuffix('.csv');db=ns['connect']();items=[json.loads(r[0]) for r in db.execute('SELECT payload FROM signals WHERE scan_id=?',(sid,))];db.close()
            return {'status':200,'text':ns['export_signals'](items),'mime':'text/csv;charset=utf-8'}
        for verb,regex,fn in router.routes:
            match=regex.match(path)
            if verb!=method or not match:continue
            args={};parts=match.groupdict()
            for name,param in inspect.signature(fn).parameters.items():
                if name=='body':
                    cls=param.annotation
                    if 'mode' in getattr(cls,'__annotations__',{}):body['mode']='demo'
                    args[name]=cls(**body)
                elif name=='background_tasks':args[name]=BackgroundTasks()
                else:
                    default=param.default;alias=default.alias or name if isinstance(default,Parameter) else name
                    value=parts.get(name,query.get(alias,default.default if isinstance(default,Parameter) else default))
                    if value is inspect.Parameter.empty:raise HTTPException(422,'缺少參數：'+name)
                    annotation=param.annotation;types_=getattr(annotation,'__args__',(annotation,))
                    if value is not None and int in types_:value=int(value)
                    if value is not None and float in types_:value=float(value)
                    if value is not None and bool in types_:value=str(value).lower() in ['true','1']
                    if isinstance(default,Parameter) and value is not None and (default.ge is not None and value<default.ge or default.le is not None and value>default.le):raise HTTPException(422,'參數超出範圍')
                    args[name]=value
            result=fn(**args)
            if isinstance(result,dict) and 'data_mode' in result:result['data_mode']='DEMO'
            return {'status':200,'data':result}
        return {'status':409,'data':{'detail':BLOCKED}}
    except HTTPException as exc:return {'status':exc.status_code,'data':{'detail':exc.detail}}
    except (ValueError,TypeError,KeyError) as exc:return {'status':422,'data':{'detail':str(exc)}}


def request_json(raw):
    value=json.loads(raw)
    return json.dumps(handle(value['method'],value['url'],value.get('body')),ensure_ascii=False)
