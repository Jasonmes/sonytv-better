#!/usr/bin/env python3
"""Build/test/sign the local Apache-2.0 OpenTVPlayer fork; signing keys stay local."""
from pathlib import Path
from signing import signing_directory
import argparse, hashlib, os, re, subprocess, zipfile
ROOT=Path(__file__).resolve().parents[1]

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--proxy-port',type=int,help='Optional LOCAL build dependency proxy, not used by the TV APK')
    parser.add_argument('--sign-only',action='store_true')
    args=parser.parse_args()
    env = os.environ.copy()
    sdk = Path(env["ANDROID_HOME"])
    def run(*cmd):subprocess.run([str(x) for x in cmd],env=env,check=True,cwd=ROOT/'global-tv')
    if not args.sign_only:
        command=[ROOT/'global-tv/gradlew','--no-daemon','--max-workers=2']
        if args.proxy_port:
            for protocol in ('http','https'):command += [f'-D{protocol}.proxyHost=127.0.0.1',f'-D{protocol}.proxyPort={args.proxy_port}']
        run(*command,':app:testDebugUnitTest',':app:assembleRelease')
    keys = signing_directory("global-tv")
    if not (keys/'global-tv.pk8').exists():
        run('openssl','req','-new','-x509','-newkey','rsa:3072','-nodes','-days','3650','-subj','/CN=Global TV Local/','-keyout',keys/'global-tv.pem','-out',keys/'global-tv.crt')
        run('openssl','pkcs8','-topk8','-nocrypt','-in',keys/'global-tv.pem','-outform','DER','-out',keys/'global-tv.pk8')
    with zipfile.ZipFile(ROOT/'global-tv/app/build/outputs/apk/release/app-release-unsigned.apk') as package:
        for name in ('iptv-seed.bin','iptv-metadata.bin'):
            assert package.read('assets/'+name).startswith(b'\x1f\x8b'), 'Offline seed missing or transformed'
    bt=sdk/'build-tools/34.0.0'
    dest=ROOT/'artifacts/global-tv';dest.mkdir(parents=True,exist_ok=True)
    run(bt/'zipalign','-f','4',ROOT/'global-tv/app/build/outputs/apk/release/app-release-unsigned.apk',dest/'aligned.apk')
    version=re.search(r'versionName = "([^"]+)"', (ROOT/'global-tv/app/build.gradle.kts').read_text()).group(1)
    apk=dest/f'global-tv-{version}.apk'
    run(bt/'apksigner','sign','--key',keys/'global-tv.pk8','--cert',keys/'global-tv.crt','--out',apk,dest/'aligned.apk')
    run(bt/'apksigner','verify','--min-sdk-version','29','--verbose','--print-certs',apk)
    digest=hashlib.sha256(apk.read_bytes()).hexdigest();(dest/'SHA256SUMS').write_text(f'{digest}  {apk.name}\n')
    print('APK:',apk,'SHA256:',digest)
if __name__=='__main__':main()
