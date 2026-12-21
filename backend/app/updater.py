"""Restrained, signed in-app update checker and safe package stager for KnowWeave.

Design principles (aligned with net_guard & local-first invariants):
- Zero outbound traffic when `airgapped_offline` is active.
- All remote manifest / package fetches go strictly through `net_guard.safe_request`.
- Ed25519 manifest signature verification when a public key is configured (fail-closed on bad sig).
- Read-only or git-checkout installs return `can_install=False` and resolve the matching GitHub Release page URL.
- Staging verifies exact SHA-256 and generates an apply-on-exit script that NEVER touches user data or vault directories.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import platform
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import config, net_guard
from .errors import AppError

log = logging.getLogger("kw.updater")

DEFAULT_GITHUB_REPO = "Manuscript-chen/1"
# Set KW_UPDATER_PUBLIC_KEY env or fill in release public key when Ed25519 signing secret is enabled in GitHub Actions.
EMBEDDED_UPDATER_PUBLIC_KEY = ""

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$")
_GH_DOWNLOAD_RE = re.compile(r"^https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/.+$")


def get_github_repo() -> str:
    env_repo = os.environ.get("KW_GITHUB_REPO", "").strip()
    if env_repo and "/" in env_repo:
        return env_repo
    vf = config.PROJECT_DIR / "version.json"
    if vf.is_file():
        try:
            data = json.loads(vf.read_text(encoding="utf-8"))
            repo = str(data.get("github_repo") or "").strip()
            if repo and "/" in repo:
                return repo
        except (OSError, ValueError):
            log.debug("Failed reading github_repo from version.json", exc_info=True)
    return DEFAULT_GITHUB_REPO


def get_updater_public_key() -> str:
    return (os.environ.get("KW_UPDATER_PUBLIC_KEY") or EMBEDDED_UPDATER_PUBLIC_KEY).strip()


def parse_semver(raw: str) -> tuple[int, int, int, int, tuple[tuple[int, int, str], ...]]:
    m = _SEMVER_RE.fullmatch(str(raw or "").strip())
    if not m:
        raise ValueError(f"invalid_semver:{raw!r}")
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    pre = m.group(4)
    if pre is None:
        return (major, minor, patch, 1, ())
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return (major, minor, patch, 0, parts)


def is_prerelease(version: str) -> bool:
    return "-" in str(version or "").strip()


def is_newer_version(candidate: str, current: str) -> bool:
    try:
        return parse_semver(candidate) > parse_semver(current)
    except ValueError:
        return False


def resolve_release_page_url(download_url: str, version: str = "", repo: str | None = None) -> str:
    """Map a direct GitHub release asset URL to its human-readable release tag page."""
    raw = str(download_url or "").strip()
    m = _GH_DOWNLOAD_RE.match(raw)
    if m:
        return f"https://github.com/{m.group(1)}/releases/tag/{m.group(2)}"
    if raw.startswith("https://") and "/releases/tag/" in raw:
        return raw
    clean_repo = repo or get_github_repo()
    clean_ver = str(version or "").strip().lstrip("v")
    if clean_ver:
        return f"https://github.com/{clean_repo}/releases/tag/v{clean_ver}"
    return f"https://github.com/{clean_repo}/releases"


def verify_manifest_signature(manifest_bytes: bytes, sig_b64: str, pubkey_b64: str) -> bool:
    """Verify Ed25519 signature over raw UTF-8 manifest bytes."""
    if not pubkey_b64 or not sig_b64:
        return False
    try:
        pub_raw = base64.b64decode(pubkey_b64.strip())
        sig_raw = base64.b64decode(sig_b64.strip())
        Ed25519PublicKey.from_public_bytes(pub_raw).verify(sig_raw, manifest_bytes)
        return True
    except Exception:
        log.warning("Update manifest Ed25519 signature verification failed")
        return False


def resolve_app_root() -> Path:
    env_root = os.environ.get("KW_APP_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    return config.PROJECT_DIR.resolve()


def is_dev_checkout(app_root: Path | None = None) -> bool:
    root = app_root or resolve_app_root()
    return (root / ".git").exists()


def check_installation_writable(app_root: Path | None = None) -> bool:
    """Return True only for non-git packaged installations whose root directory is writable."""
    root = app_root or resolve_app_root()
    if is_dev_checkout(root):
        return False
    if platform.system().lower() != "windows":
        return False
    probe = root / ".kw_update_write_probe"
    try:
        probe.write_text("ok", encoding="ascii")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def manifest_url_for_channel(channel: str = "stable", repo: str | None = None) -> str:
    override = os.environ.get("KW_UPDATE_MANIFEST_URL", "").strip()
    if override:
        return override
    r = repo or get_github_repo()
    if str(channel or "").strip().lower() == "preview":
        return f"https://github.com/{r}/releases/download/update-preview/latest.json"
    return f"https://github.com/{r}/releases/latest/download/latest.json"


def _select_platform_entry(platforms: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    sys_name = platform.system().lower()
    if sys_name == "windows":
        for key in ("windows-x86_64", "windows-setup"):
            if isinstance(platforms.get(key), dict):
                return key, platforms[key]
    for key, val in platforms.items():
        if isinstance(val, dict):
            return key, val
    return "", None


async def check_for_update(
    *,
    channel: str = "stable",
    force: bool = False,
    manifest_url_override: str = "",
    pubkey_override: str | None = None,
) -> dict[str, Any]:
    """Fetch & verify remote update manifest via net_guard, respecting airgapped_offline."""
    norm_channel = "preview" if str(channel or "").strip().lower() == "preview" else "stable"
    current_ver = config.APP_VERSION
    app_root = resolve_app_root()
    dev_mode = is_dev_checkout(app_root)
    can_install = check_installation_writable(app_root)
    python_mode = os.environ.get("KW_PYTHON_MODE", "dev" if dev_mode else "system")
    repo = get_github_repo()

    base_info = {
        "ok": True,
        "current_version": current_ver,
        "channel": norm_channel,
        "is_prerelease_current": is_prerelease(current_ver),
        "is_dev": dev_mode,
        "can_install": can_install,
        "install_block_reason": "" if can_install else ("dev_checkout" if dev_mode else "read_only_install"),
        "python_mode": python_mode,
        "platform": f"{platform.system()} {platform.machine()}",
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "release_url": f"https://github.com/{repo}/releases",
    }

    if net_guard.get_privacy_flags()["airgapped"]:
        return {
            **base_info,
            "status": "skipped",
            "reason": "airgapped_offline",
            "update_available": False,
        }

    if dev_mode and not force and not manifest_url_override:
        return {
            **base_info,
            "status": "skipped",
            "reason": "dev_checkout",
            "update_available": False,
        }

    manifest_url = manifest_url_override.strip() or manifest_url_for_channel(norm_channel, repo)
    sig_url = manifest_url + ".sig"
    allow_loopback = bool(manifest_url_override and os.environ.get("KW_TESTING") == "1")

    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=6.0), follow_redirects=False) as client:
        try:
            resp = await net_guard.safe_request(
                client,
                "GET",
                manifest_url,
                allow_loopback=allow_loopback,
                headers={"Accept": "application/json", "User-Agent": f"KnowWeave/{current_ver}"},
            )
        except AppError:
            raise
        except Exception as exc:
            raise AppError("ERR_UPDATE_FETCH_FAILED", status_code=502, params={"reason": str(exc)[:160]}) from exc

        if resp.status_code == 404:
            return {
                **base_info,
                "status": "up_to_date",
                "reason": "no_published_manifest",
                "update_available": False,
            }
        if resp.status_code >= 400:
            raise AppError(
                "ERR_UPDATE_FETCH_FAILED",
                status_code=502,
                params={"status": resp.status_code},
            )

        manifest_bytes = resp.content
        pubkey = get_updater_public_key() if pubkey_override is None else pubkey_override.strip()
        verified = False
        if pubkey:
            try:
                sig_resp = await net_guard.safe_request(
                    client,
                    "GET",
                    sig_url,
                    allow_loopback=allow_loopback,
                    headers={"User-Agent": f"KnowWeave/{current_ver}"},
                )
            except AppError:
                raise
            except Exception as exc:
                raise AppError("ERR_UPDATE_SIGNATURE_INVALID", status_code=400, detail="sig_fetch_failed") from exc
            if sig_resp.status_code != 200 or not verify_manifest_signature(manifest_bytes, sig_resp.text, pubkey):
                raise AppError("ERR_UPDATE_SIGNATURE_INVALID", status_code=400, detail="invalid_signature")
            verified = True

    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AppError("ERR_UPDATE_MANIFEST_INVALID", status_code=502, detail="invalid_manifest_json") from exc

    latest_ver = str(manifest.get("version") or "").strip().lstrip("v")
    if not latest_ver:
        raise AppError("ERR_UPDATE_MANIFEST_INVALID", status_code=502, detail="missing_version")

    platforms = manifest.get("platforms") if isinstance(manifest.get("platforms"), dict) else {}
    plat_key, plat_entry = _select_platform_entry(platforms)
    dl_url = str((plat_entry or {}).get("url") or "").strip()
    release_page = str(manifest.get("release_url") or "").strip() or resolve_release_page_url(dl_url, latest_ver, repo)
    newer = is_newer_version(latest_ver, current_ver)

    return {
        **base_info,
        "status": "available" if newer else "up_to_date",
        "update_available": newer,
        "latest_version": latest_ver,
        "pub_date": str(manifest.get("pub_date") or ""),
        "notes": str(manifest.get("notes") or ""),
        "release_url": release_page,
        "platform_key": plat_key,
        "download_url": dl_url,
        "sha256": str((plat_entry or {}).get("sha256") or "").lower(),
        "size_bytes": int((plat_entry or {}).get("size") or 0),
        "verified": verified,
    }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


async def stage_update_package(
    *,
    download_url: str,
    expected_sha256: str,
    version: str,
    app_root: Path | None = None,
) -> dict[str, Any]:
    """Download portable zip via net_guard, verify SHA-256, and prepare safe apply script (preserves data/vault)."""
    if net_guard.get_privacy_flags()["airgapped"]:
        raise AppError("ERR_AIRGAPPED_OFFLINE", status_code=503)
    root = app_root or resolve_app_root()
    if not check_installation_writable(root) and os.environ.get("KW_TESTING") != "1":
        raise AppError("ERR_UPDATE_NOT_WRITABLE", status_code=400)

    clean_sha = str(expected_sha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", clean_sha):
        raise AppError("ERR_UPDATE_CHECKSUM_MISMATCH", status_code=400, detail="missing_sha256")

    allow_loopback = os.environ.get("KW_TESTING") == "1"
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0), follow_redirects=False) as client:
        try:
            resp = await net_guard.safe_request(
                client,
                "GET",
                download_url,
                allow_loopback=allow_loopback,
                headers={"User-Agent": f"KnowWeave/{config.APP_VERSION}"},
            )
        except AppError:
            raise
        except Exception as exc:
            raise AppError("ERR_UPDATE_FETCH_FAILED", status_code=502, params={"reason": str(exc)[:160]}) from exc
        if resp.status_code >= 400:
            raise AppError("ERR_UPDATE_FETCH_FAILED", status_code=502, params={"status": resp.status_code})
        payload = resp.content

    actual_sha = _sha256_bytes(payload)
    if actual_sha != clean_sha:
        raise AppError("ERR_UPDATE_CHECKSUM_MISMATCH", status_code=400, detail="sha256_mismatch")

    updates_dir = config.data_dir() / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]+", "_", str(version or "next"))[:40]
    zip_path = updates_dir / f"knowweave-{safe_ver}.zip"
    tmp_zip = updates_dir / f".knowweave-{safe_ver}.tmp"
    tmp_zip.write_bytes(payload)
    tmp_zip.replace(zip_path)

    # Validate zip structure (reject zip-slip or corrupt archives before staging; close handle before unlink on Windows)
    unsafe_entry = False
    bad_archive = False
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                norm = name.replace("\\", "/")
                if norm.startswith("/") or ".." in norm.split("/"):
                    unsafe_entry = True
                    break
    except zipfile.BadZipFile:
        bad_archive = True
    if unsafe_entry or bad_archive:
        zip_path.unlink(missing_ok=True)
        raise AppError(
            "ERR_UPDATE_MANIFEST_INVALID",
            status_code=400,
            detail="unsafe_zip_entry" if unsafe_entry else "invalid_zip_archive",
        )

    apply_script = updates_dir / f"apply-update-{safe_ver}.ps1"
    script_body = f"""# KnowWeave Safe Update Applier (generated for v{safe_ver})
# Preserves user data and vault directories unconditionally; replaces only program assets.
param([int]$WaitPid = 0)
$ErrorActionPreference = 'Stop'
if ($WaitPid -gt 0) {{
    Wait-Process -Id $WaitPid -Timeout 25 -ErrorAction SilentlyContinue
}}
$ZipPath = '{str(zip_path).replace("'", "''")}'
$AppRoot = '{str(root).replace("'", "''")}'
$Stage = Join-Path $env:TEMP ('kw_apply_' + [guid]::NewGuid().ToString('N').Substring(0,8))
Expand-Archive -Path $ZipPath -DestinationPath $Stage -Force
$Inner = Join-Path $Stage 'KnowWeave'
if (-not (Test-Path $Inner)) {{ $Inner = $Stage }}
$AllowDirs = @('frontend', 'backend\\app', 'backend\\native', 'knowweave-content-packs', 'runtime')
foreach ($rel in $AllowDirs) {{
    $src = Join-Path $Inner $rel
    $dst = Join-Path $AppRoot $rel
    if (Test-Path $src) {{
        if (Test-Path $dst) {{ Remove-Item -Recurse -Force $dst }}
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item -Recurse -Force $src $dst
    }}
}}
foreach ($f in @('知络 KnowWeave.exe', '知络 KnowWeave.exe.config', 'version.json', 'CHANGELOG.md', 'README.md')) {{
    $sf = Join-Path $Inner $f
    if (Test-Path $sf) {{ Copy-Item -Force $sf (Join-Path $AppRoot $f) }}
}}
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Stage
$exe = Join-Path $AppRoot '知络 KnowWeave.exe'
if (Test-Path $exe) {{ Start-Process -FilePath $exe -WorkingDirectory $AppRoot }}
"""
    apply_script.write_text(script_body, encoding="utf-8")

    return {
        "ok": True,
        "version": safe_ver,
        "staged_zip": str(zip_path),
        "apply_script": str(apply_script),
        "sha256": actual_sha,
        "bytes": len(payload),
    }
