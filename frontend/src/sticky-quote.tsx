import {useLayoutEffect,useRef} from 'react';
type Any=Record<string,any>;
const number=(x:any)=>x==null?'—':Number(x).toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2});
export default function StickyQuote({snapshot,sid,mode,replay}:{snapshot:Any|null,sid:string,mode:string,replay:string}){
 const ref=useRef<HTMLElement>(null);
 useLayoutEffect(()=>{const el=ref.current,parent=el?.parentElement;if(!el||!parent)return;const update=()=>parent.style.setProperty('--stock-strip-height',`${el.getBoundingClientRect().height+8}px`);update();const observer=new ResizeObserver(update);observer.observe(el);return()=>{observer.disconnect();parent.style.removeProperty('--stock-strip-height')}},[]);
 const data=snapshot?.security?.id===sid?snapshot:null,sec=data?.security;
 const previous=data?.previous_close,rawComparison=data?.change==null&&previous>0&&data?.bar?.close!=null;
 const change=rawComparison?data.bar.close-previous:data?.change,changePct=rawComparison?data.bar.close/previous-1:data?.change_pct;
 return <section ref={ref} className="sticky-stock-summary" aria-label="固定個股行情摘要"><div className="sticky-stock-identity"><strong>{sec?.name||'載入個股'}（{sec?.symbol||sid.split(':').slice(-1)[0]||'—'}）</strong><small>{sec?.market||'—'} · {mode.toUpperCase()}{replay?' · 歷史回放':''}</small></div><div className="sticky-stock-price"><b>{number(data?.bar?.close)}</b><span className={change>0?'up':change<0?'down':''}>{change==null?'漲跌資料待補':`${change>0?'↑ +':change<0?'↓ ':''}${number(change)}${changePct==null?'':`（${changePct>0?'+':''}${number(changePct*100)}%）`}`}</span></div><small className="sticky-stock-date">盤後行情 {data?.market_timestamp||'讀取中'}<span>圖表游標日期另列於下方</span></small>{rawComparison&&<small className="sticky-stock-basis">較前筆日線 {data.previous_close_date} 收盤比較 · 未還原，非官方參考價漲跌幅</small>}</section>
}
