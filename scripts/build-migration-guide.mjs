import {createRequire} from 'node:module';
import {readFile,writeFile} from 'node:fs/promises';
const require=createRequire(new URL('../frontend/package.json',import.meta.url));
const {build}=require('esbuild');
const result=await build({entryPoints:[new URL('../frontend/migration-guide/guide.mjs',import.meta.url).pathname],bundle:true,write:false,format:'iife',target:'es2020',minify:true,charset:'utf8'});
const script=result.outputFiles[0].text.replaceAll('</script','<\\/script');
const template=await readFile(new URL('../frontend/migration-guide/index.template.html',import.meta.url),'utf8');
await writeFile(new URL('../migration/index.html',import.meta.url),template.replace('/* GUIDE_SCRIPT */',script));
console.log('Built standalone bilingual migration guide (no external assets).');
