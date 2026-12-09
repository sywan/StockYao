"""Vendor exact, checksummed Pyodide runtime; no app data is read."""
import hashlib,json,shutil,urllib.request
from pathlib import Path

def build_runtime(root,out):
    package=root/'frontend/node_modules/pyodide';out.mkdir(parents=True,exist_ok=True)
    version=json.loads((package/'package.json').read_text())['version']
    if version!='0.29.1':raise RuntimeError('Unexpected Pyodide version')
    for name in ['pyodide.mjs','pyodide.asm.js','pyodide.asm.wasm','python_stdlib.zip','pyodide-lock.json']:
        shutil.copy2(package/name,out/name)
    lock=json.loads((package/'pyodide-lock.json').read_text())
    cache=root/'build/public-runtime-cache';cache.mkdir(parents=True,exist_ok=True)
    for name in ['sqlite3','tzdata']:
        entry=lock['packages'][name];filename=entry['file_name'];local=cache/filename
        if not local.exists() or hashlib.sha256(local.read_bytes()).hexdigest()!=entry['sha256']:
            print('Downloading pinned runtime dependency:',filename,flush=True)
            with urllib.request.urlopen(f'https://cdn.jsdelivr.net/pyodide/v{version}/full/{filename}',timeout=90) as r:content=r.read()
            if hashlib.sha256(content).hexdigest()!=entry['sha256']:raise RuntimeError('Runtime checksum mismatch')
            local.write_bytes(content)
        shutil.copy2(local,out/filename)
    (out/'NOTICE.txt').write_text('Pyodide 0.29.1 (MPL-2.0), CPython and bundled standard-library components. Official package: https://github.com/pyodide/pyodide. Exact dependency wheel SHA256 values: pyodide-lock.json. Application code retains its own license.\n')
    return version
if __name__=='__main__':
    import sys
    root=Path(__file__).resolve().parents[2];build_runtime(root,Path(sys.argv[1] if len(sys.argv)>1 else root/'build/runtime'))
