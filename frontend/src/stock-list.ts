export type SortKey='symbol'|'name'|'industry'|'close'|'rvol'|'r3_yoy'|'rs20'|'turnover20'|'trade_date';
export type SortDirection='asc'|'desc';
export const SORT_OPTIONS:{key:SortKey,label:string,numeric:boolean}[]=[
  {key:'symbol',label:'股票代號',numeric:false},{key:'name',label:'股票名稱',numeric:false},
  {key:'industry',label:'產業分類',numeric:false},{key:'close',label:'收盤價',numeric:true},
  {key:'rvol',label:'量比',numeric:true},{key:'r3_yoy',label:'近三月營收同比',numeric:true},
  {key:'rs20',label:'20日相對強弱',numeric:true},{key:'turnover20',label:'20日成交額中位數',numeric:true},
  {key:'trade_date',label:'行情日期',numeric:false},
];
const names=new Intl.Collator('zh-Hant-TW-u-co-stroke',{numeric:true,sensitivity:'base'});
export function sortStocks(items:Record<string,any>[],key:SortKey,direction:SortDirection){
  const numeric=SORT_OPTIONS.find(o=>o.key===key)?.numeric;
  const value=(s:Record<string,any>)=>key==='turnover20'?s.conditions?.find((c:Record<string,any>)=>c.name==='流動性：20日成交額中位數')?.value:s[key];
  const missing=(v:any)=>v==null||v===''||(numeric&&!Number.isFinite(Number(v)));
  return [...items].sort((a,b)=>{
    const x=value(a),y=value(b),mx=missing(x),my=missing(y);
    if(mx!==my)return mx?1:-1; // Missing inputs stay last in BOTH directions.
    const n=mx?0:numeric?Number(x)-Number(y):names.compare(String(x),String(y));
    return (direction==='asc'?n:-n)||names.compare(String(a.symbol),String(b.symbol))||String(a.security_id).localeCompare(String(b.security_id));
  });
}
