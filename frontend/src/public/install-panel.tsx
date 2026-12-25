import {useEffect,useState} from 'react';
import {BASE,PUBLIC_DEMO,resourceUrl} from './env';
type Release={public_base?:string,version:string,code:string,code_sha256:string,tools:string,source_commit:string};
export function PublicNotice({onInstall}:{onInstall:()=>void}){
 const [status,setStatus]=useState('正在準備瀏覽器 DEMO…');useEffect(()=>{const listener=(event:Event)=>setStatus((event as CustomEvent).detail.text);window.addEventListener('stockyao-public-status',listener);return()=>window.removeEventListener('stockyao-public-status',listener)},[]);
 return <section className="public-notice" aria-label="公開 DEMO 模式"><div><b>公開網頁 DEMO · V0.65</b><p>Linux／macOS／Windows／手機皆可在瀏覽器試用。資料全為虛構，不是即時行情；觀察與研究紀錄僅保存在此瀏覽器。</p><small role="status">{status}</small></div><button className="primary" onClick={onInstall}>手機安裝／電腦下載</button></section>
}
export default function InstallPanel(){
 const [release,setRelease]=useState<Release|null>(null),[error,setError]=useState('');
 useEffect(()=>{fetch(PUBLIC_DEMO?BASE+'downloads/release.json':'/api/distribution').then(async r=>{if(!r.ok)throw Error('程式套件暫未就緒，請稍後重新整理');return (await r.json())}).then(async x=>{const result=PUBLIC_DEMO?x:x.data;if(result.manifest_url){const r=await fetch(result.manifest_url);if(!r.ok)throw Error('公開下載服務暫時無法連線');return {...await r.json(),public_base:'https://sywan.github.io/StockYao/downloads/'}}return result}).then(setRelease).catch(()=>setError('目前無法取得電腦版下載資訊；請連線後重新開啟。手機 DEMO 仍可使用。'))},[]);
 const mobile=/Android|iPhone|iPad|iPod/i.test(navigator.userAgent),system=/Win/i.test(navigator.userAgent)?'Windows':/Mac/i.test(navigator.userAgent)?'macOS':/Linux/i.test(navigator.userAgent)?'Linux':'電腦';
 const download=(file:string)=>PUBLIC_DEMO?BASE+'downloads/'+file:release?.public_base?release.public_base+(file==='code'?release.code:release.code_sha256):file==='code'?'/api/distribution/code':'/api/distribution/checksum';
 return <section className="panel settings-card install-panel"><h2>電腦版：安裝／更新完整後端</h2><p>{PUBLIC_DEMO?'喜歡網頁體驗？下載同版本的完整程式，在自己的電腦以 Docker 執行，之後自行下載行情與歷史資料。':'本機版與公開 DEMO 使用同一套程式與分析規則。可把純程式套件分享給其他人安裝，或更新另一台既有 App。'}</p><p><b>公開下載只有程式與工具，不含現成股票資料庫、自選、筆記或個人設定。</b></p>{mobile?<p className="note">您目前使用手機：可直接體驗本頁、閱讀中英文指南或取得下載連結。完整 Docker App 請在 Linux／Mac／Windows 電腦上安裝，手機不需要安裝 Docker。</p>:<p>這台裝置：{system}。指南可切換 Linux／macOS／Windows 及中文／English；同一份程式套件可跨平台使用。</p>}
 <ol className="install-steps"><li>下載「純程式套件」與「同名校驗檔」，再下載並解壓「安裝工具」。</li><li>在要安裝／更新的電腦開啟指南，選新安裝或更新、填安裝目錄，執行產生的一條指令。</li><li>啟動本機 App 後，在本機下載自己的資料。更新既有 App 則保留原資料。</li></ol>
 <div className="manual-links">{release&&<><a className="primary" download href={download(PUBLIC_DEMO?release.code:'code')}>下載純程式 V{release.version}</a><a className="outline" download href={download(PUBLIC_DEMO?release.code_sha256:'checksum')}>下載同名校驗檔</a></>}<a className="outline" download href={resourceUrl('/api/guides/tools')}>下載安裝工具 ZIP</a><a className="outline" target="_blank" rel="noreferrer" href={resourceUrl('/api/guides/migration')}>安裝／更新指南（中／英）</a></div>
 {error&&<p role="alert">{error}</p>}{release&&<p className="minor">程式版本 V{release.version} · 發布識別 {release.source_commit.slice(0,12)}。現成套件可直接安裝或更新，不必先打包。完整資料下載、盤中快照與新聞需要本機後端；公開網頁不提供這些服務。</p>}
 {!PUBLIC_DEMO&&<details><summary>本機進階：製作自己的完整包／資料包</summary><p>若要把您自己的最新資料帶到另一台，請依指南「製作新套件」在來源電腦執行。完整包與資料包只存在您自己的電腦，不會因同步公開 DEMO 而上傳。</p></details>}</section>
}
