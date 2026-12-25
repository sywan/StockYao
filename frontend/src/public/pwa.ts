import {BASE,PUBLIC_DEMO} from './env';
type InstallEvent=Event&{prompt:()=>Promise<void>;userChoice:Promise<{outcome:string}>};
let invitation:InstallEvent|null=null,registration:ServiceWorkerRegistration|undefined;
let state={canInstall:false,installed:false,offline:'尚未準備離線教材',update:false,error:''};
const listeners=new Set<()=>void>();
const emit=(patch:Partial<typeof state>)=>{state={...state,...patch};listeners.forEach(fn=>fn())};
export const pwaSnapshot=()=>state;
export const subscribePwa=(listener:()=>void)=>{listeners.add(listener);return()=>{listeners.delete(listener)}};
export async function installPwa(){
 if(!invitation)return false;
 const prompt=invitation;invitation=null;emit({canInstall:false});
 try{await prompt.prompt();const choice=await prompt.userChoice;return choice.outcome==='accepted'}catch{emit({error:'安裝視窗未開啟，請改用瀏覽器選單的「安裝／加入主畫面」。'});return false}
}
export function applyPwaUpdate(){
 if(!registration?.waiting)return;
 navigator.serviceWorker.addEventListener('controllerchange',()=>location.reload(),{once:true});
 registration.waiting.postMessage({type:'ACTIVATE_STOCKYAO_UPDATE'});
}
export function setupPwa(){
 if(!PUBLIC_DEMO)return;
 const display=matchMedia('(display-mode: standalone)');
 const check=()=>emit({installed:display.matches||!!(navigator as Navigator&{standalone?:boolean}).standalone});
 check();display.addEventListener?.('change',check);
 window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();invitation=event as InstallEvent;emit({canInstall:true})});
 window.addEventListener('appinstalled',()=>{invitation=null;emit({installed:true,canInstall:false})});
 if(!('serviceWorker'in navigator)){emit({offline:'此瀏覽器未提供離線安裝，仍可連線使用。'});return}
 emit({offline:'正在保存離線教材（約 20–30 MB），請先保持連線…'});
 void navigator.serviceWorker.register(BASE+'sw.js',{scope:BASE,updateViaCache:'none'}).then(reg=>{
  registration=reg;
  const refresh=()=>emit({update:!!reg.waiting,offline:reg.active?'離線教材已準備完成；可離線使用合成 DEMO。':'正在保存離線教材，請保持連線…'});
  const track=()=>{const worker=reg.installing;if(worker)worker.addEventListener('statechange',()=>{if(worker.state==='redundant'&&!reg.active)emit({offline:'離線保存未完成，仍可連線使用。請檢查網路或裝置空間後重新開啟。'});else refresh()})};
  reg.addEventListener('updatefound',track);track();refresh();
  navigator.serviceWorker.addEventListener('controllerchange',refresh);
  void reg.update().catch(()=>{});
 }).catch(()=>emit({offline:'離線保存尚未完成；請用 Safari／Chrome 開啟並保持連線。'}));
}
