type Item=Record<string,any>;
export const LIFE_FILTERS=['接近發動','續強／整理','轉弱／風險','準備逾期'];
export function lifeFilter(item:Item,filter:string){const p=item.lifecycle?.preparation?.state,c=item.lifecycle?.continuation?.state;if(filter==='接近發動')return ['WARMING','COMPRESSION','RETEST'].includes(p);if(filter==='續強／整理')return ['STRONG','CONSOLIDATING'].includes(c);if(filter==='轉弱／風險')return ['WEAKENING','RISK_BREACH','TIME_REVIEW'].includes(c);if(filter==='準備逾期')return p==='EXPIRED';return false}
