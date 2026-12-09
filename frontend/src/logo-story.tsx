import {resourceUrl} from './public/env';
import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
export default function LogoStory(){
 const [open,setOpen]=useState(false),[pinned,setPinned]=useState(false),[position,setPosition]=useState({left:12,top:70,width:340});
 const trigger=useRef<HTMLButtonElement>(null),card=useRef<HTMLElement>(null),timer=useRef<ReturnType<typeof setTimeout>|null>(null);
 const cancel=()=>{if(timer.current)clearTimeout(timer.current)};
 const show=()=>{cancel();const r=trigger.current?.getBoundingClientRect();if(r)setPosition({left:Math.max(12,Math.min(r.left,innerWidth-Math.min(360,innerWidth-24)-12)),top:Math.min(r.bottom+12,Math.max(12,innerHeight-260)),width:Math.min(360,innerWidth-24)});setOpen(true)};
 const close=()=>{cancel();setPinned(false);setOpen(false)};
 const leave=()=>{if(!pinned){cancel();timer.current=setTimeout(()=>setOpen(false),180)}};
 useEffect(()=>{if(!open)return;const outside=(e:PointerEvent)=>{if(!trigger.current?.contains(e.target as Node)&&!card.current?.contains(e.target as Node))close()};const keys=(e:KeyboardEvent)=>{if(e.key==='Escape'){trigger.current?.focus();close()}};document.addEventListener('pointerdown',outside);document.addEventListener('keydown',keys);return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',keys)}},[open]);
 useEffect(()=>()=>cancel(),[]);
 return <><button ref={trigger} className="brand-mark logo-story-trigger" aria-label="妖股雷達 Logo：設計彩蛋" aria-expanded={open} aria-controls="logo-story-card" onPointerEnter={e=>{if(e.pointerType==='mouse')show()}} onPointerLeave={leave} onFocus={show} onBlur={leave} onClick={()=>{if(pinned)close();else{setPinned(true);show()}}}><img src={resourceUrl('/brand/stock-yao-scout-icon.svg')} alt=""/></button>{open&&createPortal(<aside ref={card} id="logo-story-card" className="logo-story-card" role="region" aria-label="Logo 設計彩蛋" style={{...position,maxHeight:`calc(100dvh - ${position.top+12}px)`}} onPointerEnter={cancel} onPointerLeave={leave} onFocus={cancel}><header><h2>藏在 Logo 裡的研究流程</h2><button aria-label="關閉 Logo 說明" onClick={()=>{trigger.current?.focus();close()}}>×</button></header><p>雷達與價格折線，組成 Stock Yao Scout 的圖形語言。</p><ul><li><b>同心圓與掃描線</b>：從市場掃描，再縮小觀察範圍。</li><li><b>白色曲折向上箭頭</b>：做多研究，也看見回檔與整理；走勢不是一直線上漲。</li><li><b>橘色亮點</b>：值得注意的異動目標，是研究起點。</li><li><b>圓心與深藍底</b>：以可核對的依據為中心，用紀律承接波動。</li></ul><p className="logo-easter-egg">彩蛋讀法：掃描 → 整理 → 突破 → 回到紀律。品牌配色與 K 線的紅漲綠跌各有用途。</p><small>桌機滑過／鍵盤聚焦可看；點按可固定，再點或按 Esc 關閉。</small></aside>,document.body)}</>;
}
