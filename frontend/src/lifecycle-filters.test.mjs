import test from 'node:test';import assert from 'node:assert/strict';
import {lifeFilter} from './lifecycle-filters.ts';
test('preparation and continuation filters stay independent of daily A/B/C events',()=>{
 const x={research:{state:'NO_MATCH'},lifecycle:{preparation:{state:'COMPRESSION'},continuation:{state:'STRONG'}}};
 assert.equal(lifeFilter(x,'接近發動'),true);assert.equal(lifeFilter(x,'續強／整理'),true);assert.equal(lifeFilter(x,'轉弱／風險'),false);
 x.lifecycle.preparation.state='EXPIRED';x.lifecycle.continuation.state='RISK_BREACH';
 assert.equal(lifeFilter(x,'接近發動'),false);assert.equal(lifeFilter(x,'準備逾期'),true);assert.equal(lifeFilter(x,'轉弱／風險'),true);
 assert.equal(lifeFilter({},'接近發動'),false);
});
