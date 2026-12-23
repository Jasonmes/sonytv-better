#!/usr/bin/env python3
"""Build a tiny native Android TV APK using Android SDK 34 and JDK 17."""
from __future__ import annotations
import os
from pathlib import Path
from signing import signing_directory
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    os.umask(0o077)
    sdk = Path(os.environ["ANDROID_HOME"])
    bt = sdk / "build-tools/34.0.0"
    platform = sdk / "platforms/android-34/android.jar"
    java_home = Path(os.environ["JAVA_HOME"])
    env = dict(os.environ, JAVA_HOME=str(java_home))
    build = ROOT / "artifacts/launcher"
    build.mkdir(parents=True, exist_ok=True)
    classes = build / "classes"
    classes.mkdir(exist_ok=True)

    def run(*args: object) -> None:
        subprocess.run([str(x) for x in args], env=env, check=True)

    sources = sorted((ROOT / "launcher/src").rglob("*.java"))
    run(java_home / "bin/javac", "-encoding", "UTF-8", "-source", "8", "-target", "8",
        "-bootclasspath", str(platform) + os.pathsep + str(bt / "core-lambda-stubs.jar"), "-d", classes, *sources)
    run(bt / "d8", "--lib", platform, "--min-api", "29", "--output", build, *sorted(classes.rglob("*.class")))
    run(bt / "aapt2", "link", "--manifest", ROOT / "launcher/AndroidManifest.xml", "-I", platform,
        "-o", build / "unsigned.apk")
    with zipfile.ZipFile(build / "unsigned.apk", "a", compression=zipfile.ZIP_DEFLATED) as apk:
        apk.write(build / "classes.dex", "classes.dex")
    run(bt / "zipalign", "-f", "4", build / "unsigned.apk", build / "aligned.apk")
    keys = signing_directory("launcher")
    if not (keys / "launcher.pk8").exists():
        run("openssl", "req", "-new", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "3650",
            "-subj", "/CN=Sony Minimal Home Local/", "-keyout", keys / "launcher.pem", "-out", keys / "launcher.crt")
        run("openssl", "pkcs8", "-topk8", "-nocrypt", "-in", keys / "launcher.pem", "-outform", "DER", "-out", keys / "launcher.pk8")
    run(bt / "apksigner", "sign", "--key", keys / "launcher.pk8", "--cert", keys / "launcher.crt",
        "--out", build / "sony-minimal-home.apk", build / "aligned.apk")
    run(bt / "apksigner", "verify", "--verbose", "--print-certs", build / "sony-minimal-home.apk")
    print("Built", build / "sony-minimal-home.apk")


if __name__ == "__main__":
    main()
