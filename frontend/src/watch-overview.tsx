import {useEffect,useState} from 'react';
import {Continuation,LifecycleSummary} from './lifecycle';
type Any=Record<string,any>;
export function useWatchOverview(mode:string,lists:Any[],enabled:boolean,revision=0){
 const [data,setData]=useState<Any|null>(null),[error,setError]=useState('');
 const ids=lists.filter(w=>w.id===1||w.id>3).flatMap(w=>w.items.map((x:Any)=>x.id)).sort().join('|');
 useEffect(()=>{if(!enabled){setData(null);return}let active=true;setData(null);const refresh=async()=>{try{const r=await fetch(`/api/watchlists/overview?mode=${mode}`);if(!r.ok)throw Error('觀察狀態更新失敗，請稍後再試');const j=await r.json();if(active){setData(j.data);setError('')}}catch(e:any){if(active)setError(e.message)}};void refresh();const timer=setInterval(refresh,60000);const focus=()=>void refresh();window.addEventListener('focus',focus);return()=>{active=false;clearInterval(timer);window.removeEventListener('focus',focus)}},[mode,ids,enabled,revision]);
 return {data,error};
}
const money=(n:any)=>n==null?'—':Number(n).toLocaleString('zh-TW',{maximumFractionDigits:2});
export function WatchOverview({item,loading}:{item?:Any,loading:boolean}){
 if(!item)return <div className="watch-overview"><small>{loading?'趨勢與訊號載入中…':'此資料模式尚無可分析行情'}</small></div>;
 const arrows:Record<string,string>={UP:'↑',DOWN:'↓',MIXED:'↔',UNKNOWN:'?'};
 const history=item.saved_triggers||[],last=history[0],prior=item.prior_trigger;
 return <div className="watch-overview"><div className="watch-trends" aria-label={`${item.name}短中長線趨勢`}>{item.trends.map((t:Any)=><span key={t.key} className={'watch-trend trend-'+t.direction.toLowerCase()} title={t.direction==='UNKNOWN'?t.reason:`收盤 ${money(t.close)}；SMA${t.days} ${money(t.average)}；${t.slope_sessions}交易日前均線 ${money(t.previous_average)}`}><b>{arrows[t.direction]}</b> {t.label}<small>{t.days}日均線 · {t.direction==='UP'?'偏上':t.direction==='DOWN'?'偏下':t.direction==='MIXED'?'方向不一':'不足'}</small></span>)}</div>
 {item.holding_plan&&<div className="watch-plan"><small>{item.holding_plan.kind==='RECORDED'?'自行記錄持倉':'研究情境'} · 成本 {money(item.holding_plan.entry_price)} · {item.holding_plan.anchor_date}起追蹤</small><Continuation data={item.holding_plan.analysis} compact/></div>}
 <LifecycleSummary data={item.lifecycle} compact/>
 <p className={'watch-signal alert-'+item.alert.kind.toLowerCase()}><strong>A/B/C當日：{item.alert.kind==='NONE'?'本日未符合發動':item.alert.label}{item.strategies.length&&['TRIGGERED','WATCH'].includes(item.signal_state)?` · ${item.strategies.join('/')}`:''}</strong></p>
 <small>{item.radar_stage&&`近期雷達：${item.radar_stage} · `}本次：{({TRIGGERED:'價量發動',WATCH:'背景觀察',NO_MATCH:'未符合完整價量條件',EXCLUDED:'基本條件未通過',INSUFFICIENT_DATA:'資料不足',STALE:'行情待更新'} as Record<string,string>)[item.signal_state]||item.signal_state}</small>
 {last?<p className="watch-history-head"><b>最近保存發動：{last.date} · {last.strategies.join('/')}</b>{last.settings_hash!==item.criteria_hash&&<small>與目前設定不同／未知，請分開比較</small>}</p>:<p className="watch-history-head">已保存掃描中未見較早發動紀錄；不代表從未發動。</p>}
 {prior&&<p className="watch-reference">近{item.lookback_sessions||10}日目前設定回算：{prior.date} · {prior.strategies.join('/')}<br/>突破 {money(prior.breakout)} · 參考失效 {money(prior.stop)}</p>}
 <details className="watch-history-details"><summary>發動紀錄與目前未通過原因</summary><p className="watch-explanation">{item.alert.detail}</p>{history.length>0&&<><b>較早保存的發動日（最多5筆）</b><ul>{history.map((x:Any)=><li key={x.date}>{x.date} · {x.strategies.join('/')} · 設定 {x.settings_hash||'未知'}</li>)}</ul><small>依已保存掃描，不是完整逐日歷史，也不是當時收到提醒的證明。</small></>}{item.failed_conditions?.length>0&&<><b>本次未通過條件</b><ul>{item.failed_conditions.slice(0,8).map((x:string,i:number)=><li key={i}>{x}</li>)}</ul>{item.failed_conditions.length>8&&<small>另有{item.failed_conditions.length-8}項，完整數字見工作台。</small>}</>}</details>
 {item.missing.length>0&&<small className="watch-quality">待核對：{item.missing.join('、')}{item.missing.length===1&&item.missing[0]==='交易狀態'?'（未確認停復牌等交易資格，不表示價量不存在）':''}</small>}</div>
}
