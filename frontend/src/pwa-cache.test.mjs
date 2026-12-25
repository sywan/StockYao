import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const template=readFileSync(new URL('../../scripts/public/service-worker.js',import.meta.url),'utf8');
const scope='https://sywan.github.io/StockYao/';
function worker(fail=false){
 const handlers={},stores=new Map(),calls={claimed:0,activated:0,network:0};
 const prefix='stockyao-pwa-StockYao-';
 stores.set('another-app',new Map());stores.set(prefix+'old',new Map());
 const storage={keys:async()=>[...stores.keys()],delete:async key=>stores.delete(key),open:async key=>{
  if(!stores.has(key))stores.set(key,new Map());const values=stores.get(key);
  return {addAll:async requests=>{for(const r of requests){if(fail&&r.url.endsWith('engine.zip'))throw Error('network interrupted');values.set(r.url,new Response('cached '+new URL(r.url).pathname))}},match:async key=>values.get(typeof key==='string'?key:key.url)?.clone()};
 }};
 const self={registration:{scope},clients:{claim:async()=>{calls.claimed++}},skipWaiting:()=>{calls.activated++},addEventListener:(name,fn)=>handlers[name]=fn};
 vm.runInNewContext(template.replace('__STOCKYAO_PWA_CONFIG__',JSON.stringify({revision:'test',files:['./','index.html','assets/app.js','engine.zip','mobile.html']})),{self,caches:storage,URL,Request,fetch:()=>{calls.network++;throw Error('offline')}});
 return {handlers,stores,calls,prefix};
}
async function lifecycle(w,name){let promise;w.handlers[name]({waitUntil:p=>promise=p});await promise}
async function fetchEvent(w,path,method='GET'){let result;w.handlers.fetch({request:new Request(new URL(path,scope),{method}),respondWith:p=>result=p});return result?await (await result).text():null}
test('a completed install serves the synthetic shell offline including deep-link query strings',async()=>{
 const w=worker();await lifecycle(w,'install');await lifecycle(w,'activate');
 assert.match(await fetchEvent(w,'?stock=DEMO:A001'),/cached \/StockYao\//);
 assert.match(await fetchEvent(w,'assets/app.js'),/app.js/);
 assert.match(await fetchEvent(w,'mobile.html'),/mobile.html/);
 assert.equal(w.calls.network,0);assert.equal(w.calls.claimed,1);
});
test('the worker leaves APIs, downloads, other project paths and non-GET traffic alone',async()=>{
 const w=worker();await lifecycle(w,'install');
 for(const path of ['/api/scans','downloads/release.json','downloads/code.tar.gz','https://example.com/StockYao/','/OtherApp/'])assert.equal(await fetchEvent(w,path),null);
 assert.equal(await fetchEvent(w,'assets/app.js','POST'),null);
});
test('a failed precache never leaves a partial new cache or removes the previous version',async()=>{
 const w=worker(true);await assert.rejects(lifecycle(w,'install'),/interrupted/);
 assert.equal(w.stores.has(w.prefix+'test'),false);assert.equal(w.stores.has(w.prefix+'old'),true);
});
test('updates wait for explicit activation and delete only StockYao caches',async()=>{
 const w=worker();await lifecycle(w,'install');assert.equal(w.calls.activated,0);
 w.handlers.message({data:{type:'unrelated'}});assert.equal(w.calls.activated,0);
 w.handlers.message({data:{type:'ACTIVATE_STOCKYAO_UPDATE'}});assert.equal(w.calls.activated,1);
 await lifecycle(w,'activate');assert.equal(w.stores.has('another-app'),true);assert.equal(w.stores.has(w.prefix+'old'),false);
});
