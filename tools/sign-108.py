"""Sign the two 1-wave 1.0.8 APKs locally. Requires Python 3.9+, gh and Android SDK Build Tools.
Example on Windows: py sign-108.py --tools "C:\\Android\\build-tools\\37.0.0" --keystore "D:\\private\\wave.jks" --alias wave
The password is requested by apksigner on the local console. No key is uploaded.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPO = 'xskysharma/1-wave'
COMMIT = 'e4e660933e1ada97a7b491ebbe984b38e0fa814c'
RUN = '52091275877'
OLD = {'phone': ('Android', '93ed6db7bb32852ba900f81abf825ddd702551a1c7e5f398764739098398ca8a'),
       'tv': ('Android-TV', 'eb3123a1fa1e2679b2261c81ada939a6234765e52d615c7b62cc407a542cf3ef')}

def output(*args):
    return subprocess.check_output(args, text=True, encoding='utf-8', errors='replace')

def check(*args):
    subprocess.run(args, check=True)

def certificate(tool, path):
    report = output(tool, 'verify', '--print-certs', path)
    ids = re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([a-fA-F0-9]{64})$', report, re.M)
    if len(ids) != 1:
        raise ValueError('Expected one signing certificate')
    return ids[0].lower()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tools', type=Path, required=True)
    p.add_argument('--keystore', type=Path, required=True)
    p.add_argument('--alias', required=True)
    p.add_argument('--upload', action='store_true', help='Attach both verified APKs to the existing v1.0.8 GitHub release')
    a = p.parse_args()
    signer = a.tools.resolve() / ('apksigner.bat' if os.name == 'nt' else 'apksigner')
    info = json.loads(output('gh', 'api', f'repos/{REPO}/actions/runs/{RUN}'))
    if info['head_sha'] != COMMIT or info['conclusion'] != 'success' or info['event'] != 'push':
        raise ValueError('Unexpected Android build')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        check('gh', 'run', 'download', RUN, '-R', REPO, '-n', 'android-unsigned', '-D', root)
        results = []
        for device, (suffix, digest) in OLD.items():
            old = f'1-wave-1.0.7-{suffix}.apk'
            check('gh', 'release', 'download', 'v1.0.7', '-R', REPO, '-p', old, '-D', root)
            if hashlib.sha256((root / old).read_bytes()).hexdigest() != digest:
                raise ValueError(f'Unexpected file for {old}')
            expected = certificate(signer, root / old)
            new = root / f'1-wave-1.0.8-{suffix}.apk'
            check(signer, 'sign', '--ks', a.keystore.resolve(), '--ks-key-alias', a.alias,
                  '--out', new, root / f'{device}-unsigned.apk')
            if certificate(signer, new) != expected:
                raise ValueError(f'Wrong signing key for {device}. No files uploaded.')
            results.append(new)
        out = Path(tempfile.mkdtemp(prefix='signed-108-', dir=Path.cwd()))
        files = []
        for apk in results:
            dest = out / apk.name
            dest.write_bytes(apk.read_bytes())
            files.append(dest)
            print(hashlib.sha256(dest.read_bytes()).hexdigest(), dest)
        if a.upload:
            tag = json.loads(output('gh','api',f'repos/{REPO}/git/ref/tags/v1.0.8'))
            if tag['object']['sha'] != COMMIT:
                raise ValueError('Unexpected release tag')
            check('gh', 'release', 'upload', 'v1.0.8', '-R', REPO, *files)

if __name__ == '__main__':
    main()
