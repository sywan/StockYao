"""Add install metadata and a versioned, project-scoped synthetic-only offline shell."""
import hashlib,json
from pathlib import Path

def build_pwa(root,out):
    index=out/'index.html'
    html=index.read_text().replace('<head>','<head><link rel="manifest" href="./manifest.webmanifest"><link rel="apple-touch-icon" href="./icons/apple-touch-icon.png"><meta name="theme-color" content="#123044"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="妖股雷達"><meta name="apple-mobile-web-app-status-bar-style" content="default">',1)
    index.write_text(html)
    names=['./','index.html','mobile.html','android.html','manifest.webmanifest','manual.html','signals.html','migration.html','engine.zip']
    for folder in ['assets','runtime','icons']:
        names.extend(str(p.relative_to(out)) for p in sorted((out/folder).rglob('*')) if p.is_file())
    names+=['brand/stock-yao-scout-icon.svg','brand/stock-yao-scout-wordmark.svg']
    template=(root/'scripts/public/service-worker.js').read_text()
    digest=hashlib.sha256(template.encode())
    for name in names:
        digest.update(name.encode());digest.update((index if name=='./' else out/name).read_bytes())
    config={'revision':digest.hexdigest()[:16],'files':names}
    script=template.replace('__STOCKYAO_PWA_CONFIG__',json.dumps(config,separators=(',',':')))
    (out/'sw.js').write_text(script)
    return config
