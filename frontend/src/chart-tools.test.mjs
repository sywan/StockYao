import test from 'node:test';import assert from 'node:assert/strict';
import {presetBarCount,readDrawings,drawingSegment} from './chart-tools.ts';
test('calendar presets use dates, including quarter boundaries and month ends, for any K period',()=>{
 const daily=['2026-08-31','2026-09-04','2026-11-04','2026-11-05','2026-12-04'].map(date=>({date}));
 assert.equal(presetBarCount(daily,'3m'),4);assert.equal(presetBarCount(daily,'1m'),3);
 const monthly=['2026-01-31','2026-02-28','2026-03-31','2026-04-30','2026-05-31'].map(date=>({date}));
 assert.equal(presetBarCount(monthly,'3m'),4); // May31 minus3months clamps toFeb28.
 assert.equal(presetBarCount(monthly,'all'),5);assert.equal(presetBarCount([],'6m'),0);
});
test('saved drawing validation rejects malformed levels, duplicate IDs and vertical trends',()=>{
 const good={id:'one',kind:'horizontal',a:{date:'2026-10-21',price:36.9}};
 const trend={id:'two',kind:'trend',a:{date:'2026-10-21',price:36},b:{date:'2026-10-22',price:39},extend:true};
 const raw=JSON.stringify({version:1,items:[good,good,trend,{...good,id:'bad',a:{date:'x',price:-1}},{...trend,id:'vertical',b:trend.a}]});
 assert.deepEqual(readDrawings(raw),[good,trend]);assert.deepEqual(readDrawings('broken'),[]);assert.deepEqual(readDrawings('{"version":99,"items":[]}'),[]);
});
test('date-price anchors survive panning and reversed trend endpoint order; extensions project correctly',()=>{
 const bars=['2026-10-20','2026-10-21','2026-10-22','2026-10-23'].map(date=>({date}));
 const trend={id:'a',kind:'trend',a:{date:'2026-10-21',price:30},b:{date:'2026-10-23',price:40}};
 assert.deepEqual(drawingSegment(trend,bars,1,100,300),{x1:50,x2:250,p1:30,p2:40});
 assert.deepEqual(drawingSegment(trend,bars,2,100,300),{x1:-50,x2:150,p1:30,p2:40});
 const extended=drawingSegment({...trend,a:trend.b,b:trend.a,extend:true},bars,1,100,300);
 assert.deepEqual(extended,{x1:50,x2:300,p1:30,p2:42.5});
 assert.deepEqual(drawingSegment({...trend,a:{...trend.a,price:40},b:{...trend.b,price:30},extend:true},bars,1,100,300),{x1:50,x2:300,p1:40,p2:27.5});
 assert.equal(drawingSegment(trend,bars.slice(0,2),0,100,200),null); // Future endpoint unavailable in replay.
 assert.deepEqual(drawingSegment({id:'h',kind:'horizontal',a:trend.a},bars,2,100,300),{x1:0,x2:300,p1:30,p2:30});
});
test('multi-year date windows include boundaries, skip missing dates and keep the full loaded series',async()=>{
 const {dateWindow}=await import('./chart-tools.ts');
 const bars=['2023-02-03','2023-12-29','2024-01-02','2025-12-31','2026-12-07'].map(date=>({date}));
 assert.deepEqual(dateWindow(bars,'2023-01-01','2023-12-31'),{count:2,offset:3});
 assert.deepEqual(dateWindow(bars,'2023-01-01','2026-12-31'),{count:5,offset:0});
 assert.equal(dateWindow(bars,'2022-01-01','2022-12-31'),null);
 assert.equal(dateWindow(bars,'2025-02-01','2024-01-01'),null);
});
test('automatic K-period windows reveal more time without selecting a year',()=>{
 const bars=Array.from({length:2000},(_,i)=>({date:String(i)}));
 assert.equal(presetBarCount(bars,'auto','1d'),130);
 assert.equal(presetBarCount(bars,'auto','1w'),130);
 assert.equal(presetBarCount(bars,'auto','1mo'),120);
 assert.equal(presetBarCount(bars,'auto','3mo'),80);
 assert.equal(presetBarCount(bars,'auto','1y'),40);
 assert.equal(presetBarCount(bars.slice(0,47),'auto','1mo'),47);
});
