type Item=Record<string,any>;
export const analysisMissing=(x:Item)=>x.state==='INSUFFICIENT_DATA'&&!x.research;
export const quoteStale=(x:Item)=>x.research?.state==='STALE'||x.radar?.stage==='STALE';
export const triggerNeedsReview=(x:Item)=>x.state==='REVIEW_PENDING'||(x.research?.state==='TRIGGERED'&&x.state!=='REVIEW_READY');
export const tradingStatusMissing=(x:Item)=>x.missing?.includes('交易狀態')===true;
