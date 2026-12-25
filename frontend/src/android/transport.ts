export const ANDROID_NATIVE=import.meta.env.VITE_ANDROID_NATIVE==='1';
type Bridge={request:(id:string,request:string)=>void;saveFile:(name:string,mime:string,base64:string)=>void;exportDatabase:()=>void;openUrl:(url:string)=>void};
declare global {interface Window {StockYaoAndroid?:Bridge;stockyaoAndroidResponse?:(id:string,result:string)=>void;stockyaoAndroidChunk?:(id:string,part:string,last:boolean)=>void}}
export function installAndroidTransport(){
 if(!ANDROID_NATIVE)return;
 const session=crypto.randomUUID();
 const bridge=window.StockYaoAndroid,nativeFetch=window.fetch.bind(window),waiting=new Map<string,{resolve:(result:any)=>void,reject:(error:Error)=>void}>(),chunks=new Map<string,string[]>();let serial=0;
 window.stockyaoAndroidResponse=(id,raw)=>{const job=waiting.get(id);if(!job)return;waiting.delete(id);try{job.resolve(JSON.parse(raw))}catch{job.reject(Error('手機分析回應格式錯誤'))}};
 window.stockyaoAndroidChunk=(id,part,last)=>{if(!waiting.has(id))return;const pieces=chunks.get(id)||[];pieces.push(part);if(last){chunks.delete(id);window.stockyaoAndroidResponse!(id,pieces.join(''))}else chunks.set(id,pieces)};
 window.fetch=async(input:RequestInfo|URL,init?:RequestInit)=>{
  const request=input instanceof Request?input:null,url=new URL(request?.url||String(input),location.href);
  if(url.origin!==location.origin||!url.pathname.startsWith('/api/'))return nativeFetch(input,init);
  if(!bridge)throw Error('這個版本必須從 Android APK 開啟，不能當作一般網頁執行。');
  if(init?.signal?.aborted)throw new DOMException('Aborted','AbortError');
  const raw=init?.body||(request?await request.text():null);const body=typeof raw==='string'&&raw?JSON.parse(raw):null,id=session+':'+String(++serial);
  const result:any=await new Promise((resolve,reject)=>{waiting.set(id,{resolve,reject});bridge.request(id,JSON.stringify({method:(init?.method||request?.method||'GET').toUpperCase(),url:url.pathname+url.search,body}))});
  return new Response(result.text??JSON.stringify(result.data),{status:result.status,headers:{'Content-Type':result.mime||'application/json'}});
 };
 document.addEventListener('click',event=>{
  const a=(event.target as Element).closest?.('a');if(!a||!bridge)return;
  const url=new URL(a.href,location.href);
  if(url.origin!==location.origin&&url.protocol==='https:'){event.preventDefault();bridge.openUrl(url.href);return}
  if(a.hasAttribute('download')&&(url.origin===location.origin||url.protocol==='blob:')){
   event.preventDefault();void nativeFetch(url.href).then(r=>{if(!r.ok)throw Error('檔案無法讀取');return r.blob()}).then(blob=>new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(reader.error);reader.readAsDataURL(blob)}).then(base64=>bridge.saveFile(a.download||url.pathname.split('/').pop()||'StockYao-export',blob.type||'application/octet-stream',base64))).catch(()=>alert('檔案無法匯出；請重新開啟後再試。'));
  }else if(a.target==='_blank'&&url.origin===location.origin){event.preventDefault();location.assign(url.href)}
 },true);
}
