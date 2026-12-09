import {useState} from 'react';
import {createRoot} from 'react-dom/client';
import {signalChapters} from './content';
import {SignalGuideContent} from '../src/signal-guide';
function Guide(){const [open,setOpen]=useState(false);return <><header><button aria-label="開啟章節目錄" aria-expanded={open} onClick={()=>setOpen(!open)}>☰</button><b>妖股雷達 V0.65 · 訊號判讀指南</b><button onClick={()=>window.print()}>列印／另存PDF</button></header><aside className={open?'open':''}><h2>判斷依據目錄</h2>{signalChapters.map(c=><a key={c.id} href={'#guide-'+c.id} onClick={()=>setOpen(false)}>{c.title}</a>)}<a href="#guide-defaults" onClick={()=>setOpen(false)}>完整預設門檻表</a><p>2026-12-09 · PV_SHORT_v1 / PV_LIFECYCLE_v1</p><p>本檔可離線閱讀。預設不是您的自訂值；App設定內可查看已儲存門檻。</p></aside><main><h1>先準備，再看發動，最後持續追蹤</h1><p>一份能長期查閱的規則說明。所有數字預設都須驗證，並非機率、保證或自動買賣指令。</p><SignalGuideContent/></main></>}
createRoot(document.getElementById('root')!).render(<Guide/>);
