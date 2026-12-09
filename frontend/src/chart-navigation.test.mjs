import test from 'node:test';import assert from 'node:assert/strict';
import {stepChartCursor} from './chart-navigation.ts';
const bars=['2026-11-26','2026-11-27','2026-11-30','2026-12-01','2026-12-02','2026-12-03','2026-12-04'].map(date=>({date}));
test('arrow keys step available sessions, skipping weekends and retaining window when possible',()=>{
 assert.deepEqual(stepChartCursor(bars,'2026-11-27',0,7,1),{date:'2026-11-30',offset:0});
 assert.deepEqual(stepChartCursor(bars,'2026-11-30',0,7,-1),{date:'2026-11-27',offset:0});
 assert.deepEqual(stepChartCursor(bars,null,0,7,-1),{date:'2026-12-03',offset:0});
});
test('cursor crosses zoomed edges by panning one bar and stops at series boundaries',()=>{
 assert.deepEqual(stepChartCursor(bars,'2026-12-02',0,3,-1),{date:'2026-12-01',offset:1});
 assert.deepEqual(stepChartCursor(bars,'2026-12-03',1,3,1),{date:'2026-12-04',offset:0});
 assert.deepEqual(stepChartCursor(bars,'2026-11-26',4,3,-1),{date:'2026-11-26',offset:4});
 assert.deepEqual(stepChartCursor(bars,'2026-12-04',0,3,1),{date:'2026-12-04',offset:0});
 assert.equal(stepChartCursor([],null,0,3,1),null);
});
test('panning spans the whole loaded history and zoom clamps the oldest boundary',async()=>{
 const {panChartWindow,zoomChartWindow}=await import('./chart-navigation.ts');
 assert.equal(panChartWindow(933,130,0,104),104);
 assert.equal(panChartWindow(933,130,800,500),803);
 assert.equal(panChartWindow(933,130,100,-500),0);
 assert.equal(panChartWindow(47,47,0,100),0);
 assert.deepEqual(zoomChartWindow(933,130,803,1.3),{count:169,offset:764});
 assert.deepEqual(zoomChartWindow(47,47,0,.75),{count:35,offset:0});
});
