"""On-device API dispatcher. No HTTP listener, remote backend or synthetic LIVE data.
Reuse desktop endpoint bodies and download/analysis modules through a private bridge.
"""
import ast,inspect,json,os,re,threading,uuid
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,unquote
import httpx
from .public_demo import Router,BaseModel,Parameter,Query,HTTPException,PlainTextResponse
_runtime=None

class BackgroundTasks:
    def add_task(self,fn,*args):threading.Thread(target=fn,args=args,daemon=True,name='StockYao-download').start()

EXCLUDED={'lifespan','manual','guidebook','distribution_file'}

def configure(directory,config,version_code=0,source_commit="") :
    global _runtime
    os.environ['DATA_DIR']=str(Path(directory)/'data')
    os.environ['DATABASE_PATH']=str(Path(directory)/'data/stockyao.sqlite3')
    os.environ['STRATEGY_CONFIG']=str(config)
    os.environ['TZ']='Asia/Taipei'
    os.environ['ANDROID_VERSION_CODE']=str(version_code)
    os.environ['ANDROID_SOURCE_COMMIT']=str(source_commit)
    _runtime=None
    initialize()
    return 'READY'

def initialize():
    global _runtime
    if _runtime is not None:return _runtime
    from .storage import connect,rows
    from .demo import seed
    from .service import envelope,security,material,latest_date,do_scan,chart_bars,export_signals,now
    from .core import r3_yoy
    from .adapters import REGISTRY,fetch
    from .release import APP_VERSION,RELEASE_DATE,CHANGES
    router=Router()
    ns=dict(__name__='app.android_routes',__package__='app',app=router,json=json,uuid=uuid,httpx=httpx,BaseModel=BaseModel,Query=Query,HTTPException=HTTPException,PlainTextResponse=PlainTextResponse,BackgroundTasks=BackgroundTasks,connect=connect,rows=rows,seed=seed,envelope=envelope,security=security,material=material,latest_date=latest_date,do_scan=do_scan,chart_bars=chart_bars,export_signals=export_signals,now=now,r3_yoy=r3_yoy,REGISTRY=REGISTRY,fetch=fetch,APP_VERSION=APP_VERSION,RELEASE_DATE=RELEASE_DATE,CHANGES=CHANGES)
    tree=ast.parse(Path(__file__).with_name('main.py').read_text())
    tree.body=[n for n in tree.body if isinstance(n,ast.ClassDef) or isinstance(n,ast.FunctionDef) and n.name not in EXCLUDED]
    exec(compile(tree,'android_routes','exec'),ns)
    db=connect();seed(db)
    from .history import setup
    setup(db)
    db.execute("UPDATE jobs SET status='INTERRUPTED' WHERE status='RUNNING'")
    if not db.execute("SELECT 1 FROM preferences WHERE key='strategy_settings'").fetchone():
        from .criteria import validate,DEFAULT
        from .price_signal import DEFAULT as PRICE
        db.execute("INSERT INTO preferences VALUES ('strategy_settings',?)",(json.dumps(validate('default',DEFAULT,['A','B','C'],'price_first',PRICE)),))
    db.commit();db.close();_runtime=(router,ns);return _runtime


def _mobile_download(jid,days):
    from datetime import timedelta
    from .storage import connect
    from .adapters import fetch
    from .daily import eod_end
    from .history_range import run
    from .service import do_scan,now
    db=connect();progress={'completed':0,'total':4,'current':'下載官方證券名單與最新價量','errors':[],'days':days}
    def publish(value):
        nonlocal progress
        progress={**progress,**value};db.execute('UPDATE jobs SET status=?,payload=? WHERE id=?',(progress.get('status','RUNNING'),json.dumps(progress,ensure_ascii=False),jid));db.commit()
    errors=[]
    try:
        for index,source in enumerate(['twse_master','tpex_master','twse_prices','tpex_prices']):
            publish({'current':source,'completed':index})
            try:fetch(db,source)
            except Exception as exc:
                db.rollback();errors.append({'task':source,'error':str(exc)})
                if isinstance(exc,PermissionError):break
        if days and not any('403' in e['error'] for e in errors):
            end=eod_end();start=end-timedelta(days=days-1)
            def update(value):publish({**value,'errors':errors+value.get('errors',[]),'stage':'history','status':'RUNNING'})
            run(db,str(start),str(end),['prices'],update,only_missing=True)
            errors=progress.get('errors',errors)
        publish({'status':'RUNNING','current':'在手機內計算 ABC 與持續觀察訊號'})
        result=do_scan(db,'live','latest')
        publish({'scan_result':{k:v for k,v in result.items() if k!='items'},'scan_as_of':result['as_of'],'current':'已完成手機內分析','status':'PARTIAL' if errors else 'COMPLETED','errors':errors,'finished_at':now(),'completed':progress.get('total',4)})
    except Exception as exc:
        db.rollback();publish({'status':'BLOCKED','error':str(exc),'errors':errors,'finished_at':now()})
    finally:db.close()


def handle(method,url,body=None):
    router,ns=initialize();parts=urlsplit(url);path=unquote(parts.path);query={k:v[-1] for k,v in parse_qs(parts.query).items()};body=body or {};method=method.upper()
    try:
        if path=='/api/android/status':
            db=ns['connect']();count=db.execute("SELECT COUNT(*) FROM bars WHERE mode='live'").fetchone()[0];day=ns['latest_date'](db,'live');db.close()
            database=Path(os.environ['DATABASE_PATH'])
            return {'status':200,'data':ns['envelope']({'platform':'ANDROID_NATIVE','backend':'ON_DEVICE_PYTHON','database_bytes':database.stat().st_size if database.exists() else 0,'live_bars':count,'as_of':day,'version':ns['APP_VERSION'],'build_code':int(os.getenv('ANDROID_VERSION_CODE','0')),'source_commit':os.getenv('ANDROID_SOURCE_COMMIT','')},'live',day)}
        if path=='/api/android/downloads' and method=='POST':
            days=body.get('days',240)
            if not isinstance(days,int) or days not in [0,30,120,240,365]:raise HTTPException(422,'請選當日試連、30、120、240或365個日曆日')
            db=ns['connect']()
            if db.execute("SELECT 1 FROM jobs WHERE status='RUNNING' AND kind IN ('android_download','download','etf_download','daily_update','institution_history','company_refresh')").fetchone():db.close();raise HTTPException(409,'已有資料下載中，請先完成目前工作')
            jid=str(uuid.uuid4());db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'android_download','RUNNING',json.dumps({'current':'準備手機下載','days':days}),ns['now']()));db.commit();db.close()
            BackgroundTasks().add_task(_mobile_download,jid,days)
            return {'status':200,'data':ns['envelope']({'job_id':jid},'live')}
        if path=='/api/android/downloads/latest':
            db=ns['connect']();row=db.execute("SELECT * FROM jobs WHERE kind='android_download' ORDER BY created_at DESC LIMIT 1").fetchone();db.close()
            return {'status':200,'data':ns['envelope']({**dict(row),'payload':json.loads(row['payload'])} if row else None,'live')}
        if path=='/api/distribution':return {'status':200,'data':ns['envelope']({'manifest_url':'https://sywan.github.io/StockYao/downloads/release.json'},'live')}
        if method=='POST' and path in ['/api/downloads','/api/downloads/range','/api/etfs/downloads','/api/market-updates','/api/company-data/refresh','/api/institutional-history/downloads','/api/ingestion/jobs']:
            db=ns['connect']();busy=db.execute("SELECT 1 FROM jobs WHERE kind='android_download' AND status='RUNNING'").fetchone();db.close()
            if busy:raise HTTPException(409,'手機歷史下載中，請先完成目前工作')
        for verb,regex,fn in router.routes:
            match=regex.match(path)
            if verb!=method or not match:continue
            args={}
            for name,param in inspect.signature(fn).parameters.items():
                if name=='body':args[name]=param.annotation(**body)
                elif name=='background_tasks':args[name]=BackgroundTasks()
                else:
                    default=param.default;alias=(default.alias or name) if isinstance(default,Parameter) else name
                    value=match.groupdict().get(name,query.get(alias,default.default if isinstance(default,Parameter) else default))
                    if value is inspect.Parameter.empty:raise HTTPException(422,'缺少參數：'+name)
                    types=getattr(param.annotation,'__args__',(param.annotation,))
                    if value is not None and int in types:value=int(value)
                    if value is not None and float in types:value=float(value)
                    if value is not None and bool in types:value=str(value).lower() in ['true','1']
                    if isinstance(default,Parameter) and value is not None and (default.ge is not None and value<default.ge or default.le is not None and value>default.le):raise HTTPException(422,'參數超出範圍')
                    args[name]=value
            response=fn(**args)
            if isinstance(response,PlainTextResponse):return {'status':200,'text':response.content,'mime':response.media_type}
            return {'status':200,'data':response}
        return {'status':404,'data':{'detail':'手機版沒有這個介面'}}
    except HTTPException as exc:return {'status':exc.status_code,'data':{'detail':exc.detail}}
    except (ValueError,TypeError,KeyError) as exc:return {'status':422,'data':{'detail':str(exc)}}
    except Exception as exc:return {'status':500,'data':{'detail':'手機內操作失敗：'+str(exc)}}


def request_json(raw):
    value=json.loads(raw)
    return json.dumps(handle(value['method'],value['url'],value.get('body')),ensure_ascii=False)

def export_database(destination):
    import sqlite3
    from .storage import connect
    source=connect();target=sqlite3.connect(destination)
    try:source.backup(target)
    finally:target.close();source.close()
    return str(destination)
