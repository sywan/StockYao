import test from 'node:test';import assert from 'node:assert/strict';
import {placePriceLabel} from './chart-label.ts';
const bounds={x:0,y:0,width:900,height:245},size={width:90,height:24};
const overlap=(a,b)=>a.x<b.x+b.width&&a.x+a.width>b.x&&a.y<b.y+b.height&&a.y+a.height>b.y;
test('price label follows a middle cursor and avoids selected and neighboring wicks',()=>{
 const candles=[{x:442,y:65,width:16,height:140},{x:465,y:80,width:55,height:90}];
 const box=placePriceLabel({x:450,y:100},size,bounds,candles);
 assert.ok(box);assert.ok(Math.abs(box.x+45-450)<160);assert.ok(box.x<700);
 assert.ok(candles.every(c=>!overlap(box,c)));
});
test('recent and boundary cursor labels stay inside the panel without covering candles',()=>{
 for(const cursor of [{x:895,y:2},{x:895,y:240},{x:4,y:2},{x:4,y:240}]){
  const candles=[{x:cursor.x-3,y:0,width:6,height:245}];
  const box=placePriceLabel(cursor,size,bounds,candles);
  assert.ok(box);assert.ok(box.x>=0&&box.x+box.width<=900&&box.y>=0&&box.y+24<=245);
  assert.ok(!overlap(box,candles[0]));
 }
});
test('dense or too narrow panels defer to the existing external price readout',()=>{
 assert.equal(placePriceLabel({x:450,y:100},size,bounds,[bounds]),null);
 assert.equal(placePriceLabel({x:20,y:20},size,{x:0,y:0,width:60,height:245},[]),null);
});
