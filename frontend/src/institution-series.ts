type Row=Record<string,any>;
export function alignInstitutional(bars:Row[],records:Row[],key:string){
 const map=new Map(records.map(r=>[r.period||r.date,r]));
 return bars.map(bar=>{const row=map.get(bar.period||bar.date);const v=key==='total'?row?.total_net:row?.[key]?.net;return {date:bar.date,value:typeof v==='number'&&Number.isFinite(v)?v:null}});
}

export const INSTITUTION_LAYERS=[{key:'total',title:'三大法人合計'},{key:'foreign',title:'外陸資'},{key:'trust',title:'投信'},{key:'dealer',title:'自營商'}];
export function readInstitutionLayers(saved:string|null,legacy:string|null):string[]{
 const allowed=INSTITUTION_LAYERS.map(l=>l.key);
 if(saved!==null){try{const value=JSON.parse(saved);return Array.isArray(value)?allowed.filter(k=>value.includes(k)):[]}catch{return []}}
 return legacy&&allowed.includes(legacy)?[legacy]:[];
}
