export const tasks={full:{action:'install',kind:'full'},fresh:{action:'install',kind:'code'},update:{action:'update',kind:'code'},data:{action:'import-data',kind:'data'}};
export const quote=(s,os)=>os==='windows'?"'"+s.replaceAll("'","''")+"'":"'"+s.replaceAll("'","'\\''")+"'";
export function validateReady({os,task,archive,destination,replace}){
 if(!tasks[task])return 'task';
 if(!archive.trim()||!destination.trim())return 'missing';
 if(/[\x00-\x1f\x7f]/.test(archive+destination))return 'control';
 if(/[\\/:]/.test(archive)||!archive.endsWith('.tar.gz'))return 'filename';
 if(archive.startsWith('StockYao-transfer-'))return 'legacy';
 const kind=archive.match(/^StockYao-(full|code|data)-/i)?.[1]?.toLowerCase();
 if(kind&&kind!==tasks[task].kind)return 'kind';
 if(os==='windows'?!/^[a-z]:[\\/].+/i.test(destination)||/^[a-z]:[\\/]+$/i.test(destination):!destination.startsWith('/')||/^\/+$/g.test(destination))return 'destination';
 if(task==='data'&&!replace)return 'replace';
 return null;
}
export function makeCommand(s){
 if(validateReady(s))return null;
 const t=tasks[s.task],prefix=s.os==='windows'?'powershell -NoProfile -ExecutionPolicy Bypass -File .\\stockyao.ps1':'bash ./stockyao.sh';
 return `${prefix} ${t.action} ${quote(s.archive,s.os)} ${quote(s.destination,s.os)}${s.task==='data'?(s.os==='windows'?' -ReplaceData':' --replace-data'):''}`;
}
export function makeLauncher(s){
 if(validateReady(s))return null;
 const t=tasks[s.task];
 if(s.os==='windows')return '\uFEFF'+`# Keep this file beside stockyao.ps1, transfer.py, Dockerfile and the package.\r\n$ErrorActionPreference='Stop'\r\nPush-Location -LiteralPath $PSScriptRoot\r\ntry {\r\n  & (Join-Path $PSScriptRoot 'stockyao.ps1') ${t.action} ${quote(s.archive,s.os)} ${quote(s.destination,s.os)}${s.task==='data'?' -ReplaceData':''}\r\n} finally { Pop-Location }\r\n`;
 return `#!/bin/bash\nset -euo pipefail\nTASK_DIR="$(cd -- "$(dirname -- "\${BASH_SOURCE[0]}")" && pwd)"\ncd "$TASK_DIR"\nbash ./stockyao.sh ${t.action} ${quote(s.archive,s.os)} ${quote(s.destination,s.os)}${s.task==='data'?' --replace-data':''}\n`;
}
export function makeExport({os,kind,source,output}){
 if(!['full','code','data'].includes(kind)||!source||!output||/[\x00-\x1f\x7f]/.test(source+output))return null;
 if(os==='windows'?[source,output].some(p=>!/^[a-z]:[\\/].+/i.test(p)):[source,output].some(p=>!p.startsWith('/')))return null;
 return os==='windows'?`powershell -NoProfile -ExecutionPolicy Bypass -File .\\stockyao.ps1 export ${kind} ${quote(output,os)} -Source ${quote(source,os)}`:`bash ./stockyao.sh export ${kind} ${quote(output,os)} ${quote(source,os)}`;
}
