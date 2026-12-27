"""Sign the official Android and TV packages locally. Python 3.9+, gh, Java and Android SDK Build Tools required.
Use --publish only after testing both APKs. Never upload your keystore."""
import argparse, hashlib, json, os, re, subprocess, tempfile, zipfile
from pathlib import Path

REPO = 'xskysharma/1-wave'
API = 'repos/' + REPO
TAG = 'v1.0.8'
COMMIT = 'e4e660933e1ada97a7b491ebbe984b38e0fa814c'
SIGNER = 'ffa386eedfb46e2431ec1b3be727c57a66ee3ecbf636c5b4039051adb5edb5ba'
ARCHIVE = 'e21bd4d459181936e97cb98375526d41d667528e608b32c649031c6795c38789'
RELEASE = 499412169
APKS = {'phone': ('1-wave-1.0.8-Android.apk', 'app.bbmplay.player'),
        'tv': ('1-wave-1.0.8-Android-TV.apk', 'app.bbmplay.tv')}

def output(*args):
    return subprocess.check_output(args, text=True, encoding='utf-8', errors='replace')

def api(path):
    return json.loads(output('gh','api',API + '/' + path))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def validate(tools, apk, package):
    signer = tools / ('apksigner.bat' if os.name == 'nt' else 'apksigner')
    report = output(signer,'verify','--verbose','--print-certs',apk)
    ids = re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([a-fA-F0-9]{64})$', report, re.M)
    if [v.lower() for v in ids] != [SIGNER] or 'Verified using v2 scheme (APK Signature Scheme v2): true' not in report:
        raise ValueError('Expected the original v1.0.7 signing certificate and v2 signature')
    info = output(tools / ('aapt2.exe' if os.name == 'nt' else 'aapt2'),'dump','badging',apk)
    if f"package: name='{package}' versionCode='108' versionName='1.0.8'" not in info:
        raise ValueError('Unexpected app ID or version')
    with zipfile.ZipFile(apk) as z:
        for abi in ('armeabi-v7a','arm64-v8a'):
            if z.getinfo('lib/' + abi + '/libffmpeg.so').file_size == 0:
                raise ValueError('Missing native audio')

def sign(args):
    if not args.keystore or not args.keystore.is_file():
        raise ValueError('Choose the original local Android keystore')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        archive = root / 'original.zip'
        with archive.open('wb') as stream:
            subprocess.run(['gh','api',API+'/actions/artifacts/17969595763/zip'],stdout=stream,check=True)
        if digest(archive) != ARCHIVE:
            raise ValueError('Unexpected build archive')
        signer = args.tools / ('apksigner.bat' if os.name == 'nt' else 'apksigner')
        alias = ['--ks-key-alias', args.alias] if args.alias else []
        with zipfile.ZipFile(archive) as z:
            for device,(name,package) in APKS.items():
                src = z.extract(device+'-unsigned.apk',root)
                dest = root / name
                subprocess.run([signer,'sign','--ks',args.keystore.resolve(),*alias,'--v4-signing-enabled','false','--out',dest,src],check=True)
                validate(args.tools,dest,package)
        args.out.mkdir(parents=True,exist_ok=False)
        for name,_ in APKS.values():
            (args.out/name).write_bytes((root/name).read_bytes())
        print('Both APKs verified. Test installation over 1.0.7 before publishing.',args.out.resolve())

def release():
    live = api('releases/tags/' + TAG)
    if live['id'] != RELEASE or live['draft'] or live['prerelease'] or api('git/ref/tags/'+TAG)['object']['sha'] != COMMIT:
        raise ValueError('Release changed. Stopping.')
    return live

def publish(args):
    live = release()
    current = {x['name']:x['digest'] for x in live['assets']}
    files = []
    hashes = {}
    for name, package in APKS.values():
        path = args.out / name
        validate(args.tools,path,package)
        hashes[name] = 'sha256:' + digest(path)
        if name in current and current[name] != hashes[name]:
            raise ValueError('Existing asset differs. No overwrite allowed.')
        if name not in current:
            files.append(path)
    manifest = args.out / 'Android-SHA256SUMS.txt'
    manifest.write_bytes(''.join(f'{v[7:]}  {k}\n' for k,v in hashes.items()).encode())
    hashes[manifest.name] = 'sha256:' + digest(manifest)
    if manifest.name not in current:
        files.append(manifest)
    elif current[manifest.name] != hashes[manifest.name]:
        raise ValueError('Existing checksums differ')
    if files:
        subprocess.run(['gh','release','upload',TAG,'-R',REPO,*files],check=True)
    after = release()
    assets = {x['name']:x['digest'] for x in after['assets']}
    if any(assets.get(k)!=v for k,v in hashes.items()):
        raise ValueError('Could not verify both uploaded APKs and checksums')
    if after['body'] != live['body']:
        raise ValueError('Release notes changed during upload')
    old = next((s for s in live['body'].splitlines() if s.startswith('Windows and Linux downloads are available below.')),None)
    if old:
        links = 'Available for [Android phones and tablets](https://github.com/xskysharma/1-wave/releases/download/v1.0.8/1-wave-1.0.8-Android.apk), [Android TV](https://github.com/xskysharma/1-wave/releases/download/v1.0.8/1-wave-1.0.8-Android-TV.apk), Windows and Linux. On TV, press Back to reach the mini-player and Up to return to browsing.'
        subprocess.run(['gh','api','-X','PATCH',API+'/releases/'+str(RELEASE),'--input','-','--silent'],input=json.dumps({'body':live['body'].replace(old,links)}).encode(),check=True)
    print('Verified both Android downloads on',after['html_url'])

if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tools',type=Path,required=True,help='Android SDK build-tools version folder')
    parser.add_argument('--keystore',type=Path)
    parser.add_argument('--alias')
    parser.add_argument('--out',type=Path,default=Path('signed-108'))
    parser.add_argument('--publish',action='store_true',help='Upload the two already tested APKs from --out')
    args=parser.parse_args()
    (publish if args.publish else sign)(args)
