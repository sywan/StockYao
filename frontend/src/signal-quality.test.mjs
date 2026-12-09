import test from 'node:test';import assert from 'node:assert/strict';
import {analysisMissing,quoteStale,triggerNeedsReview,tradingStatusMissing} from './signal-quality.ts';
test('missing trading status is distinct from unavailable numeric analysis and review',()=>{
 const item={state:'INSUFFICIENT_DATA',missing:['交易狀態'],research:{state:'WATCH'}};
 assert.equal(tradingStatusMissing(item),true);assert.equal(analysisMissing(item),false);assert.equal(triggerNeedsReview(item),false);
 assert.equal(triggerNeedsReview({...item,research:{state:'TRIGGERED'}}),true);
 assert.equal(analysisMissing({state:'INSUFFICIENT_DATA',missing:['日價量']}),true);
 assert.equal(quoteStale({...item,research:{state:'STALE'}}),true);
 assert.equal(triggerNeedsReview({state:'REVIEW_READY',research:{state:'TRIGGERED'}}),false);
});
