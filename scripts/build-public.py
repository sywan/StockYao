#!/usr/bin/env python3
"""Build a synthetic-only static site and audited code-only downloads.
Never opens DATA_DIR, DATABASE_PATH, data/, or a user's running API.
"""
import argparse,hashlib,importlib.util,json,os,re,shutil,subprocess,sys,tarfile,tempfile,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DIRS=['android','backend/app','frontend/src','frontend/manual','frontend/guidebook','frontend/migration-guide','frontend/public','config']
FILES=['backend/Dockerfile','backend/requirements.lock','frontend/Dockerfile','frontend/.dockerignore','frontend/index.html','frontend/package.json','frontend/package-lock.json','frontend/tsconfig.json','frontend/vite.config.ts','compose.yaml','.env.example','.dockerignore','StockYao.command','run-local.sh']
SCRIPTS=['build-manual.mjs','build-signal-guide.mjs','build-guide-defaults.py','build-migration-guide.mjs','build-migration-kit.py','build-public.py','build-android-assets.py','export-imac.sh','restore-imac.sh','imac_migration.py','backup-local.sh']
MIGRATION=['.dockerignore','Dockerfile','transfer.py','stockyao.sh','stockyao.ps1','README.md','index.html','StockYao_Migration_Tools.zip']
README='''# Stock Yao Scout · 妖股雷達 V0.65\n\nPublic browser DEMO: https://sywan.github.io/StockYao/\n\nThe browser runs the same Python research rules on fictional examples using WebAssembly. It does not download official market data or expose anyone’s database. Browser research stays in that browser.\n\nSettings provides code-only downloads, checksum, Docker setup tools and bilingual Linux/macOS/Windows instructions. Mobile visitors can install the synthetic PWA from Settings (iOS/Android), read ./mobile.html, and use the cached examples offline after preparation; for actual on-phone market data install the standalone Android APK from https://sywan.github.io/StockYao/android.html, or install the full Docker app on a computer. Android downloads and analyses on-device without a remote backend.\n\nLocal startup: start Docker, copy `.env.example` to `.env`, then `docker compose up -d --build` in this folder. Open http://localhost:5173/. Persistent data stays on your own machine.\n\nBuild Pages: `npm ci --prefix frontend`, then `python3 scripts/build-public.py --output build/site`. GitHub Actions builds and deploys this artifact on pushes to main. No live data is included in the source or downloads.\n'''

def copy_tree(source,dest):
    for path in source.rglob('*'):
        if path.is_symlink() or any(part in {'__pycache__','node_modules','dist','dist-public','dist-android','build','.gradle','signing','local.properties','.git','.DS_Store'} for part in path.parts):continue
        if path.is_file() and path.suffix not in {'.pyc','.tsbuildinfo'}:
            target=dest/path.relative_to(source);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)

def mirror_source(dest,commit):
    dest.mkdir(parents=True,exist_ok=True)
    for name in DIRS:
        if (ROOT/name).exists():copy_tree(ROOT/name,dest/name)
    for name in FILES+['scripts/'+s for s in SCRIPTS]+['scripts/public/runtime.py','scripts/public/pwa.py','scripts/public/service-worker.js','scripts/android/publish-apk.py']+['migration/'+m for m in MIGRATION]+['docs/manual/Stock_Yao_Scout_使用教學手冊.html','docs/manual/Stock_Yao_Scout_使用教學手冊.docx','docs/guidebook/StockYao_Signal_Guide.html']:
        if (ROOT/name).is_file():
            target=dest/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,target)
    (dest/'docs/distribution').mkdir(parents=True,exist_ok=True)
    (dest/'docs/distribution/README.txt').write_text('Code-only downloads are built at release time. No database belongs here.\n')
    (dest/'README.md').write_text(README)
    (dest/'.gitignore').write_text('node_modules/\n__pycache__/\nfrontend/dist/\nfrontend/dist-public/\nbuild/\n.env\ndata/\nmigration/packages/\ndocs/distribution/\nfrontend/dist-android/\nandroid/.gradle/\nandroid/**/build/\nandroid/local.properties\n.android-signing/\n*.jks\n*.keystore\n')
    (dest/'SOURCE.json').write_text(json.dumps({'source_commit':commit,'version':'0.65','synthetic_demo_only':True},indent=2))
    workflow=dest/'.github/workflows/pages.yml';workflow.parent.mkdir(parents=True,exist_ok=True)
    workflow.write_text('''name: Build and publish StockYao\non:\n  push:\n    branches: [main]\n  workflow_dispatch:\npermissions:\n  contents: read\n  pages: write\n  id-token: write\nconcurrency:\n  group: pages\n  cancel-in-progress: true\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: actions/setup-node@v4\n        with:\n          node-version: '22'\n          cache: npm\n          cache-dependency-path: frontend/package-lock.json\n      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.11'\n      - run: npm ci --prefix frontend\n      - run: python scripts/build-public.py --output build/site\n      - uses: actions/configure-pages@v5\n      - uses: actions/upload-pages-artifact@v3\n        with:\n          path: build/site\n  deploy:\n    needs: build\n    runs-on: ubuntu-latest\n    environment:\n      name: github-pages\n      url: ${{ steps.deployment.outputs.page_url }}\n    steps:\n      - name: Deploy\n        id: deployment\n        uses: actions/deploy-pages@v4\n''')
    android_workflow=dest/'.github/workflows/android.yml'
    if (ROOT/'.github/workflows/android.yml').exists():shutil.copy2(ROOT/'.github/workflows/android.yml',android_workflow)
    audit_source(dest)

def audit_source(root):
    forbidden=[]
    for p in root.rglob('*'):
        if not p.is_file():continue
        rel=p.relative_to(root)
        if p.name in {'.env','local.properties'} or p.suffix.lower() in {'.sqlite3','.sqlite','.db','.pem','.key','.jks','.keystore','.p12','.pfx','.apk','.aab'}:forbidden.append(str(rel))
        if p.suffix.lower() in {'.heic','.jpeg','.png'} and rel.parts[0]!='frontend':forbidden.append(str(rel))
        if any(x in rel.parts for x in ['data','raw','packages','backups','node_modules','.git','.gradle','.android-signing','build']):forbidden.append(str(rel))
        if p.stat().st_size>20*1024*1024:forbidden.append(str(rel))
    if forbidden:raise RuntimeError('Public source audit refused files: '+str(forbidden))
    example=(root/'.env.example').read_text()
    for line in example.splitlines():
        if re.match(r'\s*(?:LLM_API_KEY|MARKET_DATA_API_KEY)\s*=\s*\S+',line):raise RuntimeError('Nonempty key in public env example')

def build(output,source_output=None,local_distribution=False):
    output=Path(output).resolve()
    if output==ROOT or ROOT in output.parents and not ROOT/'build' in output.parents:raise ValueError('Use build/ or an external temporary output folder')
    for command in [['python3','scripts/build-guide-defaults.py'],['node','scripts/build-manual.mjs'],['node','scripts/build-signal-guide.mjs'],['node','scripts/build-migration-guide.mjs'],['python3','scripts/build-migration-kit.py']]:subprocess.run(command,cwd=ROOT,check=True)
    subprocess.run(['npm','run','build:public','--prefix','frontend'],cwd=ROOT,check=True)
    if output.exists():shutil.rmtree(output)
    shutil.copytree(ROOT/'frontend/dist-public',output)
    sys.path.insert(0,str(ROOT/'scripts/public'));from runtime import build_runtime
    runtime=build_runtime(ROOT,output/'runtime')
    with zipfile.ZipFile(output/'engine.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in (ROOT/'backend/app').glob('*.py'):z.write(p,'app/'+p.name)
        z.write(ROOT/'config/strategies.yaml','config/strategies.yaml')
    from pwa import build_pwa
    documents={'manual.html':'docs/manual/Stock_Yao_Scout_使用教學手冊.html','signals.html':'docs/guidebook/StockYao_Signal_Guide.html','migration.html':'migration/index.html'}
    replacements={'/api/guides/tools':'./downloads/StockYao_Migration_Tools.zip','/api/guides/migration':'./migration.html','/api/guides/signals':'./signals.html','/api/manuals/html':'./manual.html','/api/manuals/docx':'./downloads/Stock_Yao_Scout_Original_Spec.docx'}
    for name,source in documents.items():
        html=(ROOT/source).read_text()
        for old,new in replacements.items():html=html.replace(old,new)
        html=html.replace('<head>','<head><meta name="stockyao-public" content="true">',1)
        if name=='manual.html':html=html.replace("location.origin+\"/\"","location.origin+\"/StockYao/\"").replace("location.origin+'/'","location.origin+'/StockYao/'")
        (output/name).write_text(html)
    build_pwa(ROOT,output)
    downloads=output/'downloads';downloads.mkdir()
    shutil.copy2(ROOT/'migration/StockYao_Migration_Tools.zip',downloads/'StockYao_Migration_Tools.zip')
    shutil.copy2(ROOT/'docs/manual/Stock_Yao_Scout_使用教學手冊.docx',downloads/'Stock_Yao_Scout_Original_Spec.docx')
    try:commit=json.loads((ROOT/'SOURCE.json').read_text())['source_commit']
    except FileNotFoundError:commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    with tempfile.TemporaryDirectory(prefix='stockyao-public-source-') as temp:
        source=Path(temp)/'source';mirror_source(source,commit)
        spec=importlib.util.spec_from_file_location('portable',ROOT/'migration/transfer.py');portable=importlib.util.module_from_spec(spec);spec.loader.exec_module(portable)
        package=portable.export(source,downloads,'NOT_USED_FOR_CODE','code')
        shutil.rmtree(source/'data',ignore_errors=True)
        audit_source(source)
        # Release manifest is stable even though dated package filenames vary.
        release={'version':'0.65','code':package.name,'code_sha256':package.name+'.sha256','tools':'StockYao_Migration_Tools.zip','source_commit':commit,'runtime':runtime,'synthetic_demo_only':True,'program_only':True}
        (downloads/'release.json').write_text(json.dumps(release,ensure_ascii=False,indent=2))
        if source_output:
            dest=Path(source_output).resolve()
            if dest.exists():shutil.rmtree(dest)
            shutil.copytree(source,dest)
    if local_distribution:
        local=ROOT/'docs/distribution';local.mkdir(parents=True,exist_ok=True)
        for p in local.iterdir():
            if p.is_file():p.unlink()
        for name in [package.name,package.name+'.sha256','release.json']:shutil.copy2(downloads/name,local/name)
    # Public artifact contains no full/data archive or database; all dynamic data is synthetic and generated in-browser.
    for p in output.rglob('*'):
        if p.is_file() and (p.suffix in {'.sqlite3','.sqlite','.db'} or p.name.startswith(('StockYao-full-','StockYao-data-'))):raise RuntimeError('Private data in public artifact')
    (output/'.nojekyll').write_text('')
    (output/'public-build.json').write_text(json.dumps({'version':'0.65','source_commit':commit,'runtime':runtime,'base':'/StockYao/','synthetic_only':True},indent=2))
    print('Public build audited:',output,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',default='build/site');p.add_argument('--source-output');p.add_argument('--local-distribution',action='store_true');a=p.parse_args();build(a.output,a.source_output,a.local_distribution)
