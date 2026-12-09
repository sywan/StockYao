import test from 'node:test';import assert from 'node:assert/strict';
import {alignInstitutional} from './institution-series.ts';
test('institutional chart joins dates, leaves missing distinct from zero and retains sign',()=>{
 const bars=['2026-10-20','2026-10-21','2026-10-22'].map(date=>({date}));
 const rows=[{date:'2026-10-22',foreign:{net:-900},total_net:0},{date:'2026-10-21',foreign:{net:500},total_net:200}];
 assert.deepEqual(alignInstitutional(bars,rows,'foreign').map(x=>x.value),[null,500,-900]);
 assert.deepEqual(alignInstitutional(bars,rows,'total').map(x=>x.value),[null,200,0]);
});
test('weekly and monthly joins use period rather than final price date',()=>{
 const bars=[{date:'2026-10-23',period:'2026-W43'},{date:'2026-10-30',period:'2026-W44'}];
 assert.deepEqual(alignInstitutional(bars,[{date:'2026-10-22',period:'2026-W43',total_net:112805}],'total').map(x=>x.value),[112805,null]);
 assert.equal(alignInstitutional([{date:'2026-10-30',period:'2026-10'}],[{date:'2026-10-22',period:'2026-10',total_net:0}],'total')[0].value,0);
});

test('multiple institutional selections preserve valid choices and migrate old single selection',async()=>{
 const {readInstitutionLayers,INSTITUTION_LAYERS}=await import('./institution-series.ts');
 assert.deepEqual(readInstitutionLayers(null,null),[]);
 assert.deepEqual(readInstitutionLayers(null,'foreign'),['foreign']);
 assert.deepEqual(readInstitutionLayers('["dealer","foreign","trust","total","foreign","unknown"]','off'),INSTITUTION_LAYERS.map(l=>l.key));
 assert.deepEqual(readInstitutionLayers('[]','foreign'),[]);
 assert.deepEqual(readInstitutionLayers('bad','foreign'),[]);
});
