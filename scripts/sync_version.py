#!/usr/bin/env python3
"""Single-source-of-truth version synchronizer & validator for KnowWeave.

Usage:
  python scripts/sync_version.py --check
  python scripts/sync_version.py --apply
  python scripts/sync_version.py --set 0.5.0 --android-code 5
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "version.json"

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.-]+)?$")


def _load_meta() -> dict:
    data = json.loads(VERSION_FILE.read_text(encoding="utf-8"))
    ver = str(data.get("version") or "").strip()
    if not SEMVER_RE.fullmatch(ver):
        raise SystemExit(f"[FAIL] Invalid version in version.json: {ver!r}")
    code = int(data.get("android_version_code") or 0)
    if code < 1:
        raise SystemExit(f"[FAIL] Invalid android_version_code in version.json: {code!r}")
    return data


def _four_part(ver: str) -> str:
    m = SEMVER_RE.fullmatch(ver)
    assert m is not None
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}.0"


def _specs(ver: str, android_code: int) -> list[tuple[Path, list[tuple[str, str]]]]:
    v4 = _four_part(ver)
    return [
        (
            ROOT / "backend" / "app" / "config.py",
            [(r'(APP_VERSION\s*=\s*")([^"]+)(")', rf'\g<1>{ver}\g<3>')],
        ),
        (
            ROOT / "backend" / "native" / "launcher.cs",
            [
                (r'(\[assembly:\s*AssemblyVersion\(")([^"]+)("\)\])', rf'\g<1>{v4}\g<3>'),
                (r'(\[assembly:\s*AssemblyFileVersion\(")([^"]+)("\)\])', rf'\g<1>{v4}\g<3>'),
                (r'(\[assembly:\s*AssemblyInformationalVersion\(")([^"]+)("\)\])', rf'\g<1>{ver}\g<3>'),
            ],
        ),
        (
            ROOT / "backend" / "native" / "installer.cs",
            [
                (r'(\[assembly:\s*AssemblyDescription\("知络 KnowWeave v)([^ ]+)( Windows 独立安装向导"\)\])', rf'\g<1>{ver}\g<3>'),
                (r'(\[assembly:\s*AssemblyVersion\(")([^"]+)("\)\])', rf'\g<1>{v4}\g<3>'),
                (r'(\[assembly:\s*AssemblyFileVersion\(")([^"]+)("\)\])', rf'\g<1>{v4}\g<3>'),
                (r'(\[assembly:\s*AssemblyInformationalVersion\(")([^"]+)("\)\])', rf'\g<1>{ver}\g<3>'),
                (r'(public const string AppVersion\s*=\s*")([^"]+)(")', rf'\g<1>{ver}\g<3>'),
            ],
        ),
        (
            ROOT / "mobile" / "android" / "app" / "build.gradle",
            [
                (r'(versionCode\s+)(\d+)', rf'\g<1>{android_code}'),
                (r'(versionName\s+")([^"]+)(")', rf'\g<1>{ver}\g<3>'),
            ],
        ),
        (
            ROOT / "mobile" / "package.json",
            [(r'("version"\s*:\s*")([^"]+)(")', rf'\g<1>{ver}\g<3>')],
        ),
        (
            ROOT / "frontend" / "js" / "updater.js",
            [(r"""(export\s+const\s+APP_VERSION\s*=\s*['"])([^'"]+)(['"])""", rf"\g<1>{ver}\g<3>")],
        ),
    ]


def check_or_apply(*, apply: bool) -> int:
    meta = _load_meta()
    ver = str(meta["version"]).strip()
    android_code = int(meta["android_version_code"])
    drifts: list[str] = []

    for path, rules in _specs(ver, android_code):
        if not path.is_file():
            drifts.append(f"missing:{path.relative_to(ROOT)}")
            continue
        raw = path.read_text(encoding="utf-8")
        updated = raw
        for pat, repl in rules:
            new_text, count = re.subn(pat, repl, updated)
            if count == 0:
                drifts.append(f"pattern_not_found:{path.relative_to(ROOT)}:{pat}")
            updated = new_text
        if updated != raw:
            if apply:
                path.write_text(updated, encoding="utf-8")
                print(f"[SYNC] Updated {path.relative_to(ROOT)} -> v{ver} (code {android_code})")
            else:
                drifts.append(f"drift:{path.relative_to(ROOT)}")

    if drifts:
        print("[FAIL] Version SSOT drift detected:\n  - " + "\n  - ".join(drifts), file=sys.stderr)
        return 1
    print(f"[OK] Version SSOT aligned across all targets: v{ver} (android versionCode={android_code})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify or synchronize KnowWeave version across targets.")
    ap.add_argument("--check", action="store_true", help="Verify all targets match version.json without writing")
    ap.add_argument("--apply", action="store_true", help="Synchronize all targets from version.json")
    ap.add_argument("--set", dest="set_version", default="", help="Set new semver version in version.json and apply")
    ap.add_argument("--android-code", type=int, default=0, help="Optional Android versionCode when using --set")
    args = ap.parse_args()

    if args.set_version:
        if not SEMVER_RE.fullmatch(args.set_version.strip()):
            raise SystemExit(f"[FAIL] Invalid semver: {args.set_version!r}")
        meta = _load_meta()
        meta["version"] = args.set_version.strip()
        if args.android_code > 0:
            meta["android_version_code"] = args.android_code
        VERSION_FILE.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return check_or_apply(apply=True)

    return check_or_apply(apply=bool(args.apply))


if __name__ == "__main__":
    raise SystemExit(main())
