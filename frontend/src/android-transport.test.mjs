import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {randomUUID} from 'node:crypto';
import ts from 'typescript';

test('late native responses from a previous page cannot resolve new page requests',async()=>{
 const calls=[];const window={fetch:async()=>{throw Error('unexpected network')},StockYaoAndroid:{request:(id,body)=>calls.push({id,body})}};
 const context=vm.createContext({window,crypto:{randomUUID},document:{addEventListener(){}},location:{href:'https://appassets.androidplatform.net/assets/ui/index.html',origin:'https://appassets.androidplatform.net'},Request,Response,URL,DOMException,console});
 let source=readFileSync(new URL('./android/transport.ts',import.meta.url),'utf8').replace("import.meta.env.VITE_ANDROID_NATIVE==='1'",'true');
 source=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText.replace(/export /g,'');
 const install=()=>vm.runInContext(`(()=>{${source};installAndroidTransport()})()`,context);
 install();window.fetch('/api/old');const old=calls.at(-1).id;
 install();let resolved=false;const current=window.fetch('/api/new').then(r=>r.json()).then(value=>{resolved=true;return value});const fresh=calls.at(-1).id;
 assert.notEqual(old,fresh);
 const java=readFileSync(new URL('../../android/app/src/main/java/io/github/sywan/stockyao/MainActivity.java',import.meta.url),'utf8');
 const accepted=new RegExp('^'+java.match(/id\.matches\("([^"]+)"\)/)[1]+'$');
 assert.match(old,accepted);assert.match(fresh,accepted);
 window.stockyaoAndroidResponse(old,JSON.stringify({status:200,data:{wrong:true}}));
 window.stockyaoAndroidChunk(old,'bad previous page chunk',true);
 await Promise.resolve();assert.equal(resolved,false);
 window.stockyaoAndroidChunk(fresh,JSON.stringify({status:200,data:{items:[]}}),true);
 assert.deepEqual(await current,{items:[]});
});
