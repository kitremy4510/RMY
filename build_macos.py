#!/usr/bin/env python3
"""Build Rmy as a macOS one-file executable and Finder .app bundle."""

from __future__ import annotations

import argparse
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
APP = DIST / "Rmy.app"
PLIST = APP / "Contents" / "Info.plist"
BUNDLE_ID = "com.rmy-language.rmy"


def run(command: list[str]) -> None:
    print("+", " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True)


def update_info_plist() -> None:
    with PLIST.open("rb") as stream:
        info = plistlib.load(stream)
    info.update(
        {
            "CFBundleDisplayName": "Rmy",
            "CFBundleName": "Rmy",
            "CFBundleShortVersionString": "0.22",
            "CFBundleVersion": "22",
            "NSHighResolutionCapable": True,
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "Rmy Source File",
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Owner",
                    "LSItemContentTypes": ["com.rmy-language.source", "com.rmy-language.rs-source"],
                    "CFBundleTypeExtensions": ["rmy", "rs"],
                }
            ],
            "UTExportedTypeDeclarations": [
                {
                    "UTTypeIdentifier": "com.rmy-language.source",
                    "UTTypeDescription": "Rmy Source File",
                    "UTTypeConformsTo": ["public.source-code", "public.plain-text"],
                    "UTTypeTagSpecification": {
                        "public.filename-extension": ["rmy"],
                        "public.mime-type": "text/x-rmy",
                    },
                },
                {
                    "UTTypeIdentifier": "com.rmy-language.rs-source",
                    "UTTypeDescription": "Rmy Site Source File",
                    "UTTypeConformsTo": ["public.source-code", "public.plain-text"],
                    "UTTypeTagSpecification": {
                        "public.filename-extension": ["rs"],
                        "public.mime-type": "text/x-rmy-site",
                    },
                },
            ],
        }
    )
    with PLIST.open("wb") as stream:
        plistlib.dump(info, stream, sort_keys=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codesign-identity", help="Apple Developer ID; omission uses ad-hoc signing")
    parser.add_argument("--skip-zip", action="store_true", help="Do not create Rmy-macOS.app.zip")
    args = parser.parse_args()

    if sys.platform != "darwin":
        parser.error("macOS builds must be made on macOS; copy this project to a Mac and run this script there")
    if shutil.which("codesign") is None or shutil.which("ditto") is None:
        parser.error("the macOS codesign and ditto tools are required")

    command = [
        sys.executable,
        str(ROOT / "compile.py"),
        str(ROOT / "rmy.pyw"),
        "--name",
        "Rmy",
        "--bundle-id",
        BUNDLE_ID,
    ]
    if args.codesign_identity:
        command.extend(["--codesign-identity", args.codesign_identity])
    run(command)

    if not APP.is_dir() or not PLIST.is_file():
        raise RuntimeError("PyInstaller did not create dist/Rmy.app")
    update_info_plist()

    identity = args.codesign_identity or "-"
    run(["codesign", "--force", "--deep", "--sign", identity, str(APP)])
    run(["codesign", "--verify", "--deep", "--strict", str(APP)])

    if not args.skip_zip:
        archive = DIST / "Rmy-macOS.app.zip"
        if archive.exists():
            archive.unlink()
        run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(APP), str(archive)])

    print(f"One-file executable: {DIST / 'Rmy'}")
    print(f"Finder application: {APP}")
    if not args.skip_zip:
        print(f"Shareable app archive: {DIST / 'Rmy-macOS.app.zip'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
