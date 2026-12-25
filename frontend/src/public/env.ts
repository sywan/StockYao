export const PUBLIC_DEMO=import.meta.env.VITE_PUBLIC_DEMO==='1';
export const BASE=import.meta.env.BASE_URL||'/';
export function resourceUrl(path:string){
 if(!PUBLIC_DEMO&&import.meta.env.VITE_ANDROID_NATIVE!=='1')return path;
 const [route,query]=path.split('?');
 const files:Record<string,string>={'/android.html':'android.html','/mobile.html':'mobile.html','/api/manuals/html':'manual.html','/api/manuals/docx':'downloads/Stock_Yao_Scout_Original_Spec.docx','/api/guides/signals':'signals.html','/api/guides/migration':'migration.html','/api/guides/tools':'downloads/StockYao_Migration_Tools.zip'};
 return files[route]?BASE+files[route]+(query?'?'+query:''):path.startsWith('/brand/')?BASE+path.slice(1):path;
}
