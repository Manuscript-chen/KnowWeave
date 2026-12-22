#!/usr/bin/env python3
"""Generate and Ed25519-sign KnowWeave update manifests (latest.json + latest.json.sig).

Usage:
  python scripts/sign_update_manifest.py --keygen
  python scripts/sign_update_manifest.py --version 0.4.0 --repo Manuscript-chen/KnowWeave --tag v0.4.0 \
      --notes release-notes.md --out dist --key-env KW_UPDATER_PRIVATE_KEY \
      --platform windows-x86_64=dist/KnowWeave-0.4.0-windows-x86_64-portable.zip \
      --platform android-apk=dist/KnowWeave-0.4.0-android.apk
  python scripts/sign_update_manifest.py --verify dist/latest.json --sig dist/latest.json.sig --pubkey <b64>
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_keypair_b64() -> tuple[str, str]:
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_raw = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(priv_raw).decode("ascii"), base64.b64encode(pub_raw).decode("ascii")


def sign_bytes_ed25519(data: bytes, priv_b64: str) -> str:
    priv_raw = base64.b64decode(priv_b64.strip())
    if len(priv_raw) == 32:
        priv = Ed25519PrivateKey.from_private_bytes(priv_raw)
    else:
        priv = serialization.load_pem_private_key(priv_raw, password=None)
        if not isinstance(priv, Ed25519PrivateKey):
            raise ValueError("Not an Ed25519 private key")
    sig = priv.sign(data)
    return base64.b64encode(sig).decode("ascii")


def verify_bytes_ed25519(data: bytes, sig_b64: str, pub_b64: str) -> bool:
    try:
        pub_raw = base64.b64decode(pub_b64.strip())
        pub = Ed25519PublicKey.from_public_bytes(pub_raw)
        sig = base64.b64decode(sig_b64.strip())
        pub.verify(sig, data)
        return True
    except Exception:
        return False


def build_manifest(
    *,
    version: str,
    repo: str,
    tag: str,
    notes: str,
    platform_files: dict[str, Path],
) -> dict:
    clean_ver = version.lstrip("v")
    base_dl = f"https://github.com/{repo}/releases/download/{tag}"
    platforms: dict[str, dict] = {}
    for plat_key, fpath in sorted(platform_files.items()):
        if not fpath.is_file():
            continue
        platforms[plat_key] = {
            "url": f"{base_dl}/{fpath.name}",
            "filename": fpath.name,
            "sha256": sha256_file(fpath),
            "size": fpath.stat().st_size,
        }
    return {
        "schema_version": 1,
        "version": clean_ver,
        "tag": tag,
        "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "release_url": f"https://github.com/{repo}/releases/tag/{tag}",
        "notes": notes.strip(),
        "platforms": platforms,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build & sign KnowWeave update manifest.")
    ap.add_argument("--keygen", action="store_true", help="Print a new Ed25519 keypair (base64)")
    ap.add_argument("--verify", default="", help="Verify manifest file path")
    ap.add_argument("--sig", default="", help="Signature file path for --verify")
    ap.add_argument("--pubkey", default="", help="Base64 raw Ed25519 public key for --verify")
    ap.add_argument("--version", default="")
    ap.add_argument("--repo", default="Manuscript-chen/KnowWeave")
    ap.add_argument("--tag", default="")
    ap.add_argument("--notes", default="")
    ap.add_argument("--out", default="dist")
    ap.add_argument("--key-env", default="KW_UPDATER_PRIVATE_KEY")
    ap.add_argument("--platform", action="append", default=[], help="Mapping key=filepath")
    args = ap.parse_args()

    if args.keygen:
        priv_b64, pub_b64 = generate_keypair_b64()
        print(f"KW_UPDATER_PRIVATE_KEY={priv_b64}")
        print(f"KW_UPDATER_PUBLIC_KEY={pub_b64}")
        return 0

    if args.verify:
        m_bytes = Path(args.verify).read_bytes()
        s_text = Path(args.sig).read_text(encoding="utf-8").strip()
        ok = verify_bytes_ed25519(m_bytes, s_text, args.pubkey)
        print("[OK] Signature valid" if ok else "[FAIL] Invalid signature")
        return 0 if ok else 1

    if not args.version:
        raise SystemExit("[FAIL] --version is required")
    tag = args.tag or f"v{args.version.lstrip('v')}"
    notes_text = Path(args.notes).read_text(encoding="utf-8") if (args.notes and Path(args.notes).is_file()) else ""
    plat_files: dict[str, Path] = {}
    for entry in args.platform:
        if "=" not in entry:
            continue
        k, p = entry.split("=", 1)
        plat_files[k.strip()] = Path(p.strip())

    manifest = build_manifest(
        version=args.version,
        repo=args.repo,
        tag=tag,
        notes=notes_text,
        platform_files=plat_files,
    )
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    manifest_path = out_dir / "latest.json"
    manifest_path.write_bytes(manifest_bytes)
    print(f"[OK] Wrote {manifest_path} ({len(manifest['platforms'])} platform entries)")

    priv_b64 = os.environ.get(args.key_env, "").strip()
    if priv_b64:
        sig_b64 = sign_bytes_ed25519(manifest_bytes, priv_b64)
        sig_path = out_dir / "latest.json.sig"
        sig_path.write_text(sig_b64 + "\n", encoding="ascii")
        print(f"[OK] Signed manifest -> {sig_path}")
    else:
        print(f"[NOTICE] {args.key_env} not set; skipping latest.json.sig generation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
