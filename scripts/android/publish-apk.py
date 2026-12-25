#!/usr/bin/env python3
"""Sign a verified CI build locally, publish APK, then write public download metadata.
The signing key stays in .android-signing (ignored), never in GitHub or the APK.
"""
import argparse,hashlib,json,os,secrets,subprocess,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
PUBLIC='sywan/StockYao';IMAGE='eclipse-temurin:17-jdk'
def run(args,**kwargs):return subprocess.run(args,check=True,text=True,**kwargs)
def capture(args):return subprocess.check_output(args,text=True).strip()
def publish(repo,run_id):
    info=json.loads(capture(['gh','run','view',str(run_id),'--repo',repo,'--json','status,conclusion,headSha,workflowName']))
    if info['status']!='completed' or info['conclusion']!='success' or info['workflowName']!='Build and verify standalone Android':raise SystemExit('Only a successful Android emulator-verified build can be published.')
    folder=ROOT/'build/android-release'/str(run_id);folder.mkdir(parents=True,exist_ok=True)
    if not all((folder/name).is_file() for name in ['app-release-unsigned.apk','apksigner.jar','output-metadata.json']):
        run(['gh','run','download',str(run_id),'--repo',repo,'--name','android-verified-unsigned','--dir',str(folder)])
    apk=folder/'app-release-unsigned.apk'
    with zipfile.ZipFile(apk) as z:
        if any(n.endswith(('.sqlite3','.db','.jks','.keystore')) for n in z.namelist()):raise SystemExit('Unexpected database or signing material in APK')
    metadata=json.loads((folder/'output-metadata.json').read_text());element=metadata['elements'][0];code=element['versionCode']
    if metadata['applicationId']!='io.github.sywan.stockyao':raise SystemExit('Unexpected package ID')
    keys=ROOT/'.android-signing';keys.mkdir(mode=0o700,exist_ok=True);os.chmod(keys,0o700)
    password=keys/'password.txt';key=keys/'release.jks'
    if key.exists() and not password.exists():raise SystemExit('Signing password file is missing; do not replace the existing signing key.')
    if not password.exists():password.write_text(secrets.token_urlsafe(40));os.chmod(password,0o600)
    docker=['docker','run','--rm','-v',str(keys)+':/keys','-v',str(folder)+':/artifacts',IMAGE]
    if not key.exists():
        if (ROOT/'frontend/public/android-release.json').exists():raise SystemExit('An APK was published but its key is missing. Restore .android-signing from backup rather than creating another identity.')
        run(docker+['keytool','-genkeypair','-keystore','/keys/release.jks','-storepass:file','/keys/password.txt','-keypass:file','/keys/password.txt','-alias','stockyao','-keyalg','RSA','-keysize','3072','-validity','36500','-dname','CN=StockYao, O=sywan'])
        os.chmod(key,0o600)
    filename=f'StockYao-Android-V0.65-b{code}.apk';signed=folder/filename
    run(docker+['java','-jar','/artifacts/apksigner.jar','sign','--ks','/keys/release.jks','--ks-key-alias','stockyao','--ks-pass','file:/keys/password.txt','--v4-signing-enabled','false','--out','/artifacts/'+filename,'/artifacts/app-release-unsigned.apk'])
    run(docker+['java','-jar','/artifacts/apksigner.jar','verify','--verbose','--print-certs','/artifacts/'+filename])
    digest=hashlib.sha256(signed.read_bytes()).hexdigest();checksum=folder/(filename+'.sha256');checksum.write_text(digest+'  '+filename+'\n')
    tag=f'android-v0.65-b{code}';url=f'https://github.com/{PUBLIC}/releases/download/{tag}/{filename}'
    public={'version':'0.65','version_code':code,'apk':url,'sha256':digest,'bytes':signed.stat().st_size,'source_commit':info['headSha'],'min_android':'7.0','architecture':'arm64-v8a / x86_64','native_live':True,'requires_backend':False,'guide':'https://sywan.github.io/StockYao/android.html'}
    notes=folder/'notes.txt';notes.write_text('Android standalone release: Python analysis and SQLite run on the phone. Download actual market data directly from official sources; no Docker or separate backend. Requires Android 7+, 64-bit ARM or x86_64 and a current Android System WebView. Install this APK over the existing version to retain local data. SHA256: '+digest+'\nNative build source: '+info['headSha']+'\nGuide: '+public['guide'])
    run(['gh','release','create',tag,str(signed),str(checksum),'--repo',PUBLIC,'--target','main','--title','StockYao V0.65 Android 獨立版','--notes-file',str(notes)])
    (ROOT/'frontend/public/android-release.json').write_text(json.dumps(public,ensure_ascii=False,indent=2)+'\n')
    print('Published APK:',url)
    print('Keep .android-signing private and back it up securely. Losing it prevents compatible APK updates.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run_id');p.add_argument('--source-repo',default='sywan/stock-yao-scout');a=p.parse_args();publish(a.source_repo,a.run_id)
