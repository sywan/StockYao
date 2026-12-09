import {BASE,PUBLIC_DEMO} from './env';
const DB_NAME='StockYao-public-demo-v065';
function persistence(action:'read'|'write',bytes?:Uint8Array):Promise<any>{return new Promise((resolve,reject)=>{if(!('indexedDB'in window)){reject(Error('IndexedDB unavailable'));return}const open=indexedDB.open(DB_NAME,1);open.onupgradeneeded=()=>open.result.createObjectStore('state');open.onerror=()=>reject(open.error);open.onsuccess=()=>{const db=open.result,tx=db.transaction('state',action==='read'?'readonly':'readwrite'),store=tx.objectStore('state');const request=action==='read'?store.get('database'):store.put(bytes,'database');request.onsuccess=()=>{if(action==='read')resolve(request.result)};tx.oncomplete=()=>{db.close();if(action==='write')resolve(null)};tx.onerror=()=>{db.close();reject(tx.error)}}})}
export function installPublicTransport(){
 if(!PUBLIC_DEMO)return;
 const nativeFetch=window.fetch.bind(window),worker=new Worker(new URL('./public-worker.ts',import.meta.url),{type:'module'}),pending=new Map<number,{resolve:(x:any)=>void,reject:(e:any)=>void}>();let serial=0;
 let readyResolve:()=>void,readyReject:(e:any)=>void;const ready=new Promise<void>((resolve,reject)=>{readyResolve=resolve;readyReject=reject});ready.catch(()=>{});
 const status=(text:string,state='loading')=>window.dispatchEvent(new CustomEvent('stockyao-public-status',{detail:{text,state}}));
 worker.onmessage=event=>{const m=event.data;if(m.type==='ready'){readyResolve();status('瀏覽器 DEMO 已就緒；所有行情均為合成教材。','ready')}else if(m.type==='progress')status(m.message);else if(m.type==='failed'){readyReject(Error(m.error));status('DEMO 引擎無法載入；仍可至設定下載本機版。重新整理可重試。','error')}else if(m.type==='persist'){void persistence('write',m.database).catch(()=>status('DEMO 可繼續使用，但此瀏覽器無法保存紀錄；關閉後可能遺失。','warning'))}else{const p=pending.get(m.id);if(p){pending.delete(m.id);m.type==='error'?p.reject(Error(m.error)):p.resolve(m.result)}}};
 worker.onerror=()=>{const e=Error('瀏覽器分析引擎發生錯誤，請重新整理或下載本機版');readyReject(e);for(const p of pending.values())p.reject(e);pending.clear();status(e.message,'error')};
 const base=new URL(BASE,location.origin).href;
 void persistence('read').catch(()=>undefined).then(database=>worker.postMessage({type:'init',base,database}));
 window.fetch=async(input:RequestInfo|URL,init?:RequestInit)=>{
  const request=input instanceof Request?input:null,url=new URL(request?.url||String(input),location.href);
  if(url.origin!==location.origin||!url.pathname.startsWith('/api/'))return nativeFetch(input,init);
  if(init?.signal?.aborted)throw new DOMException('Aborted','AbortError');
  await ready;const id=++serial;let body:any=null;const raw=init?.body||(request?await request.text():null);if(typeof raw==='string'&&raw)body=JSON.parse(raw);
  const result:any=await new Promise((resolve,reject)=>{pending.set(id,{resolve,reject});worker.postMessage({type:'request',id,request:{method:(init?.method||request?.method||'GET').toUpperCase(),url:url.pathname+url.search,body}})});
  return new Response(result.text??JSON.stringify(result.data),{status:result.status,headers:{'Content-Type':result.mime||'application/json'}});
 };
}
