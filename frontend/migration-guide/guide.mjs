import {messages} from './i18n.mjs';
import {makeCommand,makeLauncher,makeExport,validateReady} from './commands.mjs';
const $=id=>document.getElementById(id);
const publicOnly=!!document.querySelector('meta[name="stockyao-public"]');
let language='zh';try{language=localStorage.getItem('stockyao.migration.language')==='en'?'en':'zh'}catch{}
const state=()=>({os:$('os').value,task:$('task').value,archive:$('archive').value.trim(),destination:$('destination').value.trim(),replace:$('replace').checked});
function render(){
 const t=messages[language];document.documentElement.lang=language==='zh'?'zh-Hant':'en';document.title=t.title;$('language').value=language;
 document.querySelectorAll('[data-i18n]').forEach(el=>el.textContent=t[el.dataset.i18n]);document.querySelectorAll('[data-i18n-aria]').forEach(el=>el.setAttribute('aria-label',t[el.dataset.i18nAria]));
 if(publicOnly){$('public-only').hidden=false;document.querySelector('[data-i18n="ready"]').textContent=t.publicOnly;for(const value of ['full','data']){const option=$('task').querySelector(`option[value="${value}"]`);option.hidden=true;option.disabled=true}}
 const s=state(),error=validateReady(s),command=makeCommand(s);$('task-hint').textContent=t[s.task+'Hint'];$('replace-row').hidden=s.task!=='data';$('destination-context').textContent=t[['full','fresh'].includes(s.task)?'newDest':'existingDest'];
 $('destination').placeholder=s.os==='windows'?'C:\\Apps\\StockYao':(s.os==='linux'?'/home/yourname/StockYao':'/Users/yourname/Applications/StockYao');$('source').placeholder=$('destination').placeholder;$('output').placeholder=s.os==='windows'?'D:\\StockYao-Packages':(s.os==='linux'?'/home/yourname/StockYao-Packages':'/Users/yourname/Desktop/StockYao-Packages');
 $('error').textContent=error&&(s.archive||s.destination)?t.errors[error]:'';$('command').textContent=command||t.runHint;$('copy').disabled=!command;$('download').disabled=!command;$('policy').hidden=s.os!=='windows';
 $('launcher-command').textContent=s.os==='windows'?'powershell -NoProfile -ExecutionPolicy Bypass -File .\\Run-StockYao.ps1':(s.os==='linux'?'bash ./Run-StockYao.sh':'bash ./Run-StockYao.command');
 const exported=makeExport({os:s.os,kind:$('kind').value,source:$('source').value.trim(),output:$('output').value.trim()});$('export-command').textContent=exported||t.exportBlank;$('export-copy').disabled=!exported;
 const prefix=s.os==='windows'?'powershell -NoProfile -ExecutionPolicy Bypass -File .\\stockyao.ps1':'bash ./stockyao.sh';$('resume-command').textContent=prefix+" resume - 'APP_FOLDER'"+(s.task==='data'?(s.os==='windows'?' -ReplaceData':' --replace-data'):'');$('rollback-command').textContent=prefix+" rollback-data 'data/backups/migration-TIME/previous-data' 'APP_FOLDER'"+(s.os==='windows'?' -ReplaceData':' --replace-data');
 if(location.protocol==='file:'){$('catalog-row').hidden=false;$('offline-tools').hidden=false;$('tools-link').href='StockYao_Migration_Tools.zip';$('tools-link').textContent=t.toolsLocal;}
}
async function copy(id){const t=messages[language];try{await navigator.clipboard.writeText($(id).textContent);$('status').textContent=t.copied}catch{const range=document.createRange();range.selectNodeContents($(id));const selection=getSelection();selection.removeAllRanges();selection.addRange(range);$('status').textContent=t.copyFallback}}
$('language').addEventListener('change',()=>{language=$('language').value;try{localStorage.setItem('stockyao.migration.language',language)}catch{}$('status').textContent='';render()});
for(const id of ['os','task','archive','destination','replace','kind','source','output'])$(id).addEventListener('input',()=>{$('status').textContent='';render()});
$('pick').addEventListener('change',()=>{const file=$('pick').files?.[0];if(file){$('archive').value=file.name;render()}});
$('copy').onclick=()=>copy('command');$('export-copy').onclick=()=>copy('export-command');
$('download').onclick=()=>{const s=state(),script=makeLauncher(s);if(!script)return;const blob=new Blob([script],{type:'text/plain;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=s.os==='windows'?'Run-StockYao.ps1':(s.os==='linux'?'Run-StockYao.sh':'Run-StockYao.command');a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);$('launcher-help').hidden=false;$('status').textContent=messages[language].downloaded};
$('print').onclick=()=>window.print();$('menu').onclick=()=>{const open=$('toc').classList.toggle('open');$('menu').setAttribute('aria-expanded',String(open))};document.querySelectorAll('#toc a').forEach(a=>a.onclick=()=>{$('toc').classList.remove('open');$('menu').setAttribute('aria-expanded','false');if(a.hash==='#export')$('export').open=true});document.addEventListener('keydown',e=>{if(e.key==='Escape'){$('toc').classList.remove('open');$('menu').setAttribute('aria-expanded','false')}});if(location.hash==='#export')$('export').open=true;render();
