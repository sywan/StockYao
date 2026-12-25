import {useEffect,useState} from 'react';
import {BASE,resourceUrl} from '../public/env';
import {ANDROID_NATIVE} from './transport';
type Release={version:string,version_code:number,apk:string,sha256:string,bytes:number};
export default function AndroidDownload(){
 const [release,setRelease]=useState<Release|null>(null);
 useEffect(()=>{if(ANDROID_NATIVE)return;let active=true;fetch(BASE+'android-release.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(r=>{if(active&&/^https:\/\/github\.com\/sywan\/StockYao\/releases\/download\/.+\.apk$/.test(r.apk))setRelease(r)}).catch(()=>{});return()=>{active=false}},[]);
 if(ANDROID_NATIVE)return null;
 return <section className="panel settings-card android-panel"><div className="eyebrow muted">ANDROID STANDALONE · LIVE</div><h2>Android 獨立版：手機直接下載真實行情</h2><p>安裝 APK 後，下載、SQLite 資料庫、ABC 分析與看盤都在 Android 手機內運作。不需要另開電腦、Docker 或後端伺服器；更新行情仍需要網路。</p>{release?<><p>V{release.version} · build {release.version_code} · {(release.bytes/1024/1024).toFixed(1)} MB</p><div className="manual-links"><a className="primary" href={release.apk}>下載 Android 獨立版 APK</a><a className="outline" href={release.apk+'.sha256'}>下載 APK 校驗檔</a></div><details><summary>檔案 SHA256</summary><code style={{overflowWrap:'anywhere'}}>{release.sha256}</code></details></>:<p>APK 發布資訊尚未載入，請連線並開啟下方指南查看。</p>}<div className="manual-links"><a className="outline" href={resourceUrl('/android.html')} target="_blank" rel="noreferrer">Android 安裝、更新與使用指南（中／英）</a><a className="outline" href={resourceUrl('/android.html')} download>下載 Android 單頁指南</a></div><p className="minor">需要 Android 7.0+、64位元 ARM／x86_64 與新版 WebView。iPhone 請使用下方 DEMO 網頁安裝教學；不能安裝此 APK。更新 APK 請直接覆蓋原 App，保留資料，不要先解除安裝。</p></section>
}
