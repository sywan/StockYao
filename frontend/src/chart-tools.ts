export type ChartPoint={date:string,price:number};
export type ChartDrawing={id:string,kind:'horizontal'|'trend',a:ChartPoint,b?:ChartPoint,extend?:boolean};
export const CHART_RANGES=[{key:'auto',label:'依週期',months:0},{key:'1m',label:'近1月',months:1},{key:'3m',label:'近1季',months:3},{key:'6m',label:'近半年',months:6},{key:'1y',label:'近1年',months:12},{key:'3y',label:'近3年',months:36},{key:'all',label:'全部',months:0}];
export function presetBarCount(bars:{date:string}[],range:string,timeframe='1d'){
 if(range==='auto')return Math.min(bars.length,({'1d':130,'1w':130,'1mo':120,'3mo':80,'1y':40} as Record<string,number>)[timeframe]||130);
 const months=CHART_RANGES.find(r=>r.key===range)?.months;
 if(!bars.length)return 0;if(!months)return bars.length;
 const end=new Date(bars[bars.length-1].date+'T12:00:00Z'),day=end.getUTCDate();
 end.setUTCDate(1);end.setUTCMonth(end.getUTCMonth()-months);
 const lastDay=new Date(Date.UTC(end.getUTCFullYear(),end.getUTCMonth()+1,0)).getUTCDate();end.setUTCDate(Math.min(day,lastDay));
 const cutoff=end.toISOString().slice(0,10);return Math.max(1,bars.filter(b=>b.date>=cutoff).length);
}
const validPoint=(p:any):p is ChartPoint=>!!p&&typeof p.date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(p.date)&&Number.isFinite(p.price)&&p.price>0;
export function readDrawings(raw:string|null):ChartDrawing[]{
 try{const value=JSON.parse(raw||'null');if(value?.version!==1||!Array.isArray(value.items))return [];
 const ids=new Set<string>();return value.items.slice(0,200).filter((d:any)=>{if(!d||typeof d.id!=='string'||ids.has(d.id)||!validPoint(d.a)||!['horizontal','trend'].includes(d.kind)||d.kind==='trend'&&(!validPoint(d.b)||d.a.date===d.b.date))return false;ids.add(d.id);return true});}catch{return []}
}
export function drawingSegment(d:ChartDrawing,bars:{date:string}[],start:number,barWidth:number,width:number){
 if(d.kind==='horizontal')return {x1:0,x2:width,p1:d.a.price,p2:d.a.price};
 const ai=bars.findIndex(b=>b.date===d.a.date),bi=bars.findIndex(b=>b.date===d.b?.date);
 if(ai<0||bi<0||ai===bi||!d.b)return null;
 const ax=(ai-start+.5)*barWidth,bx=(bi-start+.5)*barWidth;
 if(!d.extend)return {x1:ax,x2:bx,p1:d.a.price,p2:d.b.price};
 const x1=Math.min(ax,bx),slope=(d.b.price-d.a.price)/(bx-ax);
 return {x1,x2:width,p1:ax<bx?d.a.price:d.b.price,p2:d.a.price+(width-ax)*slope};
}
// Select stored bars by dates; never synthesize bars for missing sessions.
export function dateWindow(bars:{date:string}[],from:string,to:string){
 if(!from||!to||from>to)return null;
 const first=bars.findIndex(b=>b.date>=from);let last=bars.length-1;while(last>=0&&bars[last].date>to)last--;
 if(first<0||last<first)return null;
 return {count:last-first+1,offset:bars.length-last-1};
}
