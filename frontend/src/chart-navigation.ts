type Bar={date:string};
// Move by available K bars, not calendar days. Pan only when the target leaves the window.
export function stepChartCursor(bars:Bar[],date:string|null,offset:number,count:number,step:number){
 if(!bars.length)return null;
 const size=Math.max(1,Math.min(bars.length,count)),end=Math.max(1,bars.length-offset),start=Math.max(0,end-size);
 const found=bars.findIndex(b=>b.date===date),index=found>=start&&found<end?found:end-1;
 const next=Math.max(0,Math.min(bars.length-1,index+step));
 const nextOffset=next<start?bars.length-next-size:next>=end?bars.length-next-1:offset;
 return {date:bars[next].date,offset:Math.max(0,Math.min(bars.length-size,nextOffset))};
}

// Offset is measured backwards from the newest bar; positive delta reveals older data.
export function panChartWindow(total:number,count:number,offset:number,delta:number){
 return Math.max(0,Math.min(Math.max(0,total-count),Math.round(offset+delta)));
}
export function zoomChartWindow(total:number,count:number,offset:number,factor:number){
 const size=Math.max(1,Math.min(total,factor<1?Math.floor(count*factor):Math.ceil(count*factor)));
 return {count:size,offset:panChartWindow(total,size,offset,0)};
}
