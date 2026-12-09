export type LabelRect={x:number,y:number,width:number,height:number};
const overlaps=(a:LabelRect,b:LabelRect)=>a.x<b.x+b.width&&a.x+a.width>b.x&&a.y<b.y+b.height&&a.y+a.height>b.y;
/** Nearest clear candidate within the price panel. Never paint over a candle to force a label. */
export function placePriceLabel(cursor:{x:number,y:number},size:{width:number,height:number},bounds:LabelRect,candles:LabelRect[],gapX=10,gapY=8):LabelRect|null{
 if(size.width>bounds.width||size.height>bounds.height)return null;
 const clampX=(x:number)=>Math.max(bounds.x,Math.min(bounds.x+bounds.width-size.width,x));
 const clampY=(y:number)=>Math.max(bounds.y,Math.min(bounds.y+bounds.height-size.height,y));
 const xs=[cursor.x+gapX,cursor.x-size.width-gapX,cursor.x-size.width/2];
 // Include nearby columns and the edges, but distance scoring keeps the label near the cursor.
 for(let x=cursor.x-size.width*2;x<=cursor.x+size.width*2;x+=Math.max(gapX*2,size.width/2))xs.push(x);
 xs.push(bounds.x,bounds.x+bounds.width-size.width);
 const ys=[cursor.y-size.height-gapY,cursor.y+gapY,cursor.y-size.height/2];
 for(let y=bounds.y;y<=bounds.y+bounds.height-size.height;y+=Math.max(4,gapY))ys.push(y);
 ys.push(bounds.y+bounds.height-size.height);
 let best:LabelRect|null=null,bestScore=Infinity;
 for(const x of new Set(xs.map(clampX)))for(const y of new Set(ys.map(clampY))){
  const box={x,y,...size};
  if(candles.some(c=>overlaps(box,c)))continue;
  if(overlaps(box,{x:cursor.x-gapX/2,y:cursor.y-gapY/2,width:gapX,height:gapY}))continue;
  const dx=(x+size.width/2-cursor.x)/gapX,dy=(y+size.height/2-cursor.y)/gapY;
  const score=dx*dx+dy*dy;
  if(score<bestScore){best=box;bestScore=score}
 }
 return best;
}
