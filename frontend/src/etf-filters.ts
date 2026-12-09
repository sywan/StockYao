export type EtfFilters={minTurnover:string,maxVolatility:string,maxDrawdown:string,trend:string,special:string,breakout:boolean};
export type EtfPreset='all'|'default'|'strict'|'loose';
const base={trend:'ALL',special:'exclude',breakout:false};
export const ETF_PRESETS:Record<EtfPreset,{label:string,description:string,values:EtfFilters}>={
 all:{label:'不設條件（全部 ETF）',description:'不限制成交額、波動、回撤、均線或突破；包含槓桿／反向及指標不足的ETF。市場改為全部，搜尋字詞仍生效，可再逐項加上條件。',values:{trend:'ALL',special:'all',breakout:false,minTurnover:'',maxVolatility:'',maxDrawdown:''}},
 default:{label:'預設',description:'一般研究起點：先排除成交較稀疏及近期波動／回撤較大的產品，保留不同均線趨勢。',values:{...base,minTurnover:'10',maxVolatility:'35',maxDrawdown:'20'}},
 strict:{label:'較嚴格',description:'提高成交額下限，降低近期波動與回撤容許值，結果通常較少；不代表一定比較安全或有更好報酬。',values:{...base,minTurnover:'50',maxVolatility:'25',maxDrawdown:'10'}},
 loose:{label:'較寬鬆',description:'放寬成交額、波動及回撤條件，方便探索較多產品；仍需自行檢視流動性與產品機制。',values:{...base,minTurnover:'1',maxVolatility:'60',maxDrawdown:'35'}}
};
export const validEtfFilters=(x:EtfFilters)=>[x.minTurnover,x.maxVolatility,x.maxDrawdown].every(v=>v===''||(Number.isFinite(Number(v))&&Number(v)>=0))&&(x.maxDrawdown===''||Number(x.maxDrawdown)<=100);
export function etfFilterReasons(x:Record<string,any>,p:EtfFilters):string[]{
 if(!validEtfFilters(p))return ['目前門檻有無效數字'];
 const reasons:string[]=[],n=(v:number)=>v.toLocaleString('zh-TW',{maximumFractionDigits:2});
 if(p.special==='exclude'&&x.special)reasons.push('產品範圍排除槓桿／反向名稱標記');
 if(p.special==='only'&&!x.special)reasons.push('產品範圍只看槓桿／反向名稱標記');
 if(p.trend!=='ALL'&&x.trend!==p.trend)reasons.push(`均線趨勢為${x.trend||'缺資料'}，非${p.trend}`);
 if(p.breakout&&x.breakout20!==true)reasons.push(x.breakout20==null?'缺少20日突破資料':'尚未突破前20日最高價');
 if(p.minTurnover&&(x.turnover20==null||x.turnover20<Number(p.minTurnover)*1e6))reasons.push(x.turnover20==null?'缺少20日成交額資料':`成交額中位數 ${n(x.turnover20/1e6)} 百萬元 < 下限 ${p.minTurnover}`);
 if(p.maxVolatility&&(x.volatility20==null||x.volatility20>Number(p.maxVolatility)/100))reasons.push(x.volatility20==null?'缺少年化波動資料':`年化波動 ${n(x.volatility20*100)}% > 上限 ${p.maxVolatility}%`);
 if(p.maxDrawdown&&(x.drawdown60==null||-x.drawdown60>Number(p.maxDrawdown)/100))reasons.push(x.drawdown60==null?'缺少60日回撤資料':`60日回撤幅度 ${n(-x.drawdown60*100)}% > 上限 ${p.maxDrawdown}%`);
 return reasons;
}
export function matchesEtfFilters(x:Record<string,any>,p:EtfFilters){return etfFilterReasons(x,p).length===0}
export function restoreEtfFilters(raw:string|null):{profile:EtfPreset|'custom',values:EtfFilters}{
 try{const saved=JSON.parse(raw||'null'),v=saved?.values;if(saved?.version!==1||!v||!['minTurnover','maxVolatility','maxDrawdown'].every(k=>typeof v[k]==='string')||!['ALL','多頭排列','均線交錯','空頭排列','歷史不足'].includes(v.trend)||!['exclude','all','only'].includes(v.special)||typeof v.breakout!=='boolean'||!validEtfFilters(v))throw Error();
 const values:EtfFilters={minTurnover:v.minTurnover,maxVolatility:v.maxVolatility,maxDrawdown:v.maxDrawdown,trend:v.trend,special:v.special,breakout:v.breakout};
 const profile=Object.entries(ETF_PRESETS).find(([,p])=>Object.entries(p.values).every(([k,val])=>values[k as keyof EtfFilters]===val))?.[0] as EtfPreset|undefined;
 return {profile:profile||'custom',values};
 }catch{return {profile:'default',values:{...ETF_PRESETS.default.values}}}
}
