import React,{Children,createContext,useContext,useEffect,useRef,useState} from 'react';
import {PanelRightClose,PanelRightOpen,ShieldCheck,PencilRuler,Layers} from 'lucide-react';
type Tab='evidence'|'drawing'|'layers';
const DockContext=createContext<{drawing:HTMLDivElement|null,layers:HTMLDivElement|null,open:(tab:Tab)=>void}|null>(null);
export const useChartDock=()=>useContext(DockContext);
export default function WorkbenchLayout({children}:{children:React.ReactNode}){
 const parts=Children.toArray(children),root=useRef<HTMLDivElement>(null);
 const [width,setWidth]=useState(()=>{const n=Number(localStorage.getItem('stockyao.workbench.width'));return Number.isFinite(n)&&n>=240&&n<=560?n:320});
 const [collapsed,setCollapsed]=useState(()=>{const saved=localStorage.getItem('stockyao.workbench.collapsed');return saved===null?window.innerWidth<=1100:saved==='true'});
 const [tab,setTab]=useState<Tab>(()=>{const saved=localStorage.getItem('stockyao.workbench.tab');return saved==='drawing'||saved==='layers'?saved:'evidence'}),[drawing,setDrawing]=useState<HTMLDivElement|null>(null),[layers,setLayers]=useState<HTMLDivElement|null>(null);
 const [dragging,setDragging]=useState(false);
 useEffect(()=>{localStorage.setItem('stockyao.workbench.width',String(width));localStorage.setItem('stockyao.workbench.collapsed',String(collapsed));localStorage.setItem('stockyao.workbench.tab',tab)},[width,collapsed,tab]);
 const resize=(value:number)=>setWidth(Math.round(Math.max(240,Math.min(560,(root.current?.clientWidth||1000)-370,value))));
 const open=(next:Tab)=>{setTab(next);setCollapsed(false)};
 const tabs=[['evidence','訊號證據',ShieldCheck],['drawing','畫線工具',PencilRuler],['layers','副圖顯示',Layers]] as const;
 return <DockContext.Provider value={{drawing,layers,open}}><div ref={root} className={`work-grid workbench-layout ${collapsed?'dock-collapsed':''} ${dragging?'dock-dragging':''}`} style={{'--work-dock-width':`${width}px`} as React.CSSProperties}>
 {parts[0]}
 <div className="workbench-splitter" role="separator" aria-label="調整右側工具欄寬度" aria-orientation="vertical" aria-valuemin={240} aria-valuemax={560} aria-valuenow={width} tabIndex={collapsed?-1:0}
 onPointerDown={e=>{if(e.button!==0)return;e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);setDragging(true)}}
 onPointerMove={e=>{if(dragging&&root.current)resize(root.current.getBoundingClientRect().right-e.clientX)}}
 onPointerUp={()=>setDragging(false)} onPointerCancel={()=>setDragging(false)}
 onKeyDown={e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();resize(width+(e.key==='ArrowLeft'?20:-20))}else if(e.key==='Home'){e.preventDefault();resize(240)}else if(e.key==='End'){e.preventDefault();resize(560)}}}/>
 <aside className="workbench-dock" aria-label="看盤工具欄"><div className="workbench-dock-inner">
 <div className="dock-header"><strong hidden={collapsed}>看盤工具欄</strong><button className="text-button" aria-label={collapsed?'展開看盤工具欄':'收合看盤工具欄'} aria-expanded={!collapsed} onClick={()=>setCollapsed(x=>!x)}>{collapsed?<PanelRightOpen size={20}/>:<PanelRightClose size={20}/>}</button></div>
 <div className="dock-tabs" role="tablist" aria-label="看盤工具分頁">{tabs.map(([id,title,Icon])=><button key={id} role="tab" id={`dock-tab-${id}`} aria-label={title} title={title} aria-selected={tab===id&&!collapsed} aria-controls={`dock-panel-${id}`} onClick={()=>open(id)}><Icon size={19}/><span>{title}</span></button>)}</div>
 <div className="dock-panels" hidden={collapsed}>
 <section role="tabpanel" id="dock-panel-evidence" aria-labelledby="dock-tab-evidence" hidden={tab!=='evidence'}>{parts[1]}</section>
 <section role="tabpanel" id="dock-panel-drawing" aria-labelledby="dock-tab-drawing" hidden={tab!=='drawing'}><div ref={setDrawing}/></section>
 <section role="tabpanel" id="dock-panel-layers" aria-labelledby="dock-tab-layers" hidden={tab!=='layers'}><h3>副圖與均線</h3><p className="minor">勾選後立即套用到左側圖表；法人可同時開啟多組。</p><div ref={setLayers}/></section>
 </div></div></aside></div></DockContext.Provider>
}
