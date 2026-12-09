export {};
/// <reference lib="webworker" />
let py:any;let queue=Promise.resolve();
const reply=(value:any)=>self.postMessage(value);
self.onmessage=(event)=>{const message=event.data;queue=queue.then(async()=>{
 try{
  if(message.type==='init'){
   reply({type:'progress',message:'載入瀏覽器分析引擎（首次需下載約 20 MB）…'});
   const {loadPyodide}=await import(/* @vite-ignore */ message.base+'runtime/pyodide.mjs');
   py=await loadPyodide({indexURL:message.base+'runtime/'});await py.loadPackage(['sqlite3','tzdata']);
   const engine=await fetch(message.base+'engine.zip').then(r=>{if(!r.ok)throw Error('分析引擎檔案讀取失敗');return r.arrayBuffer()});
   py.unpackArchive(engine,'zip',{extractDir:'/public'});py.FS.mkdirTree('/public/data');
   if(message.database)py.FS.writeFile('/public/data/stockyao.sqlite3',new Uint8Array(message.database));
   await py.runPythonAsync("import os,sys\nos.environ['DATA_DIR']='/public/data'\nos.environ['DATABASE_PATH']='/public/data/stockyao.sqlite3'\nos.environ['STRATEGY_CONFIG']='/public/config/strategies.yaml'\nsys.path.insert(0,'/public')\nfrom app.public_demo import request_json\nrequest_json('{\"method\":\"GET\",\"url\":\"/api/version\"}')");
   reply({type:'ready'});return;
  }
  py.globals.set('_request',JSON.stringify(message.request));
  const result=JSON.parse(await py.runPythonAsync('request_json(_request)'));reply({type:'response',id:message.id,result});
  if(message.request.method!=='GET'&&result.status<400){
   py.runPython("from app.storage import connect\n_persist_db=connect()\n_persist_db.execute('PRAGMA wal_checkpoint(TRUNCATE)')\n_persist_db.close()");
   const bytes=py.FS.readFile('/public/data/stockyao.sqlite3');reply({type:'persist',database:bytes});
  }
 }catch(error:any){reply({type:message.type==='init'?'failed':'error',id:message.id,error:error?.message||String(error)})}
}).catch((error:any)=>reply({type:'failed',error:String(error)}))};
