"""Restrained, signed in-app update checker and safe package stager for KnowWeave.

Design principles (aligned with net_guard & local-first invariants):
- Zero outbound traffic when `airgapped_offline` is active.
- All remote manifest / package fetches go strictly through `net_guard.safe_request`.
- Ed25519 manifest signature verification when a public key is configured (fail-closed on bad sig).
- Read-only or git-checkout installs return `can_install=False` and resolve the matching GitHub Release page URL.
- Staging verifies exact SHA-256 and generates an apply-on-exit script that NEVER touches user data or vault directories.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import platform
import re
import sys
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import config, net_guard
from .errors import AppError

log = logging.getLogger("kw.updater")

DEFAULT_GITHUB_REPO = "Manuscript-chen/KnowWeave"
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
    allow_loopback = bool(
        (manifest_url_override.strip() or os.environ.get("KW_UPDATE_MANIFEST_URL", "").strip())
        and os.environ.get("KW_TESTING") == "1"
    )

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
    android_raw = platforms.get("android-apk")
    android_entry = android_raw if isinstance(android_raw, dict) else None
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
        "android_download_url": str((android_entry or {}).get("url") or "").strip(),
        "android_sha256": str((android_entry or {}).get("sha256") or "").lower(),
        "android_size_bytes": int((android_entry or {}).get("size") or 0),
        "verified": verified,
    }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


def _utc_iso_now() -> str:
    return config.utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


_UPDATE_STREAM_TIMEOUT = httpx.Timeout(connect=8.0, read=20.0, write=15.0, pool=8.0)
_UPDATE_STREAM_CHUNK_BYTES = 64 * 1024
_UPDATE_ACTIVE_STATUSES = frozenset({"queued", "downloading", "verifying", "preparing"})
_MAX_UPDATE_JOBS = 20


class _UpdateCancelledError(AppError, RuntimeError):
    """用户取消应用更新包下载时触发的内部协作中断异常。"""

    def __init__(self) -> None:
        super().__init__("ERR_UPDATE_CANCELLED", status_code=499, detail="ERR_UPDATE_CANCELLED")


def _infer_update_mirror_label(url: str, *, is_mirror: bool = False) -> str:
    host = (urlparse(str(url or "").strip()).hostname or "").lower()
    if is_mirror:
        return f"Mirror ({host})" if host else "Update Mirror"
    if "github.com" in host or "githubusercontent.com" in host:
        return "GitHub Releases"
    return host or "Direct Download"


def _candidate_update_urls(download_url: str) -> list[tuple[str, str]]:
    """根据可选 KW_UPDATE_MIRROR_PREFIXES 生成镜像优先 + 官方地址兜底的候选列表。"""
    raw = str(download_url or "").strip()
    if not raw:
        return []
    is_testing = os.environ.get("KW_TESTING") == "1"
    raw_prefixes = os.environ.get("KW_UPDATE_MIRROR_PREFIXES", "")
    cands: list[tuple[str, str]] = []
    seen: set[str] = set()

    for part in raw_prefixes.split(","):
        pref = part.strip()
        if not pref:
            continue
        low = pref.lower()
        ok_scheme = low.startswith("https://") or (
            is_testing and (low.startswith("http://127.0.0.1") or low.startswith("http://localhost"))
        )
        if not ok_scheme:
            continue
        if "{url}" in pref:
            mirrored = pref.replace("{url}", raw)
        else:
            mirrored = pref.rstrip("/") + "/" + raw.lstrip("/")
        if mirrored not in seen:
            seen.add(mirrored)
            cands.append((_infer_update_mirror_label(pref, is_mirror=True), mirrored))

    if raw not in seen:
        seen.add(raw)
        cands.append((_infer_update_mirror_label(raw, is_mirror=False), raw))
    return cands


def _parse_content_length(headers: Any) -> int:
    if headers is None or not hasattr(headers, "get"):
        return 0
    raw = str(headers.get("content-length") or "").strip()
    if raw.isdigit():
        return int(raw)
    return 0


class _UpdateJobTracker:
    """应用内更新包异步流式暂存任务的状态、字节、EWMA 网速与取消控制器。"""

    def __init__(self, version: str, expected_sha256: str, size_bytes: int, seq: int) -> None:
        now_iso = _utc_iso_now()
        self.seq = seq
        self.expected_sha256 = expected_sha256
        self.cancel_event = asyncio.Event()
        self.task: asyncio.Task[Any] | None = None
        self.tmp_zip: Path | None = None
        self._start_ts = time.monotonic()
        self._last_sample_ts = self._start_ts
        self._last_sample_bytes = 0
        self._ewma_bps = 0.0
        self.job: dict[str, Any] = {
            "job_id": f"upd_{uuid.uuid4().hex[:8]}",
            "version": version,
            "status": "queued",
            "phase": "queued",
            "pct": 0,
            "bytes_done": 0,
            "bytes_total": max(0, int(size_bytes or 0)),
            "speed_bps": 0,
            "eta_sec": 0,
            "mirror_label": "",
            "created_at": now_iso,
            "updated_at": now_iso,
            "error_code": "",
            "error_message": "",
            "result": None,
        }

    def snapshot(self) -> dict[str, Any]:
        return dict(self.job)

    def reset_attempt(self, mirror_label: str, bytes_total: int) -> None:
        if self.job["status"] not in _UPDATE_ACTIVE_STATUSES:
            return
        self._start_ts = time.monotonic()
        self._last_sample_ts = self._start_ts
        self._last_sample_bytes = 0
        self._ewma_bps = 0.0
        self.job.update({
            "status": "downloading",
            "phase": "downloading",
            "bytes_done": 0,
            "bytes_total": max(0, int(bytes_total or self.job["bytes_total"] or 0)),
            "speed_bps": 0,
            "eta_sec": 0,
            "mirror_label": mirror_label,
            "updated_at": _utc_iso_now(),
        })

    def update_download(self, bytes_done: int, bytes_total: int, mirror_label: str, *, force_speed: bool = False) -> None:
        if self.job["status"] not in _UPDATE_ACTIVE_STATUSES:
            return
        done = max(0, int(bytes_done))
        total = max(int(bytes_total or 0), int(self.job["bytes_total"] or 0))
        if total > 0:
            total = max(total, done)
        now_m = time.monotonic()
        dt = now_m - self._last_sample_ts
        if dt >= 0.15:
            delta_b = max(0, done - self._last_sample_bytes)
            inst_bps = delta_b / dt
            self._ewma_bps = inst_bps if self._ewma_bps <= 0.0 else (0.35 * inst_bps + 0.65 * self._ewma_bps)
            self._last_sample_ts = now_m
            self._last_sample_bytes = done
        elif force_speed and self._ewma_bps <= 0.0 and done > 0:
            total_dt = max(0.01, now_m - self._start_ts)
            self._ewma_bps = done / total_dt

        speed_bps = int(round(self._ewma_bps)) if self._ewma_bps > 0.0 else 0
        eta_sec = max(1, int(round((total - done) / speed_bps))) if (total > done and speed_bps > 0) else 0
        pct = min(92, int(round((done / total) * 92))) if total > 0 else min(85, int(self.job["pct"]))
        self.job.update({
            "status": "downloading",
            "phase": "downloading",
            "pct": max(int(self.job["pct"]), pct),
            "bytes_done": done,
            "bytes_total": total,
            "speed_bps": speed_bps,
            "eta_sec": eta_sec,
            "mirror_label": mirror_label or self.job["mirror_label"],
            "updated_at": _utc_iso_now(),
        })

    def set_phase(self, phase: str, pct: int) -> None:
        if self.job["status"] not in _UPDATE_ACTIVE_STATUSES:
            return
        self.job.update({
            "status": phase,
            "phase": phase,
            "pct": max(int(self.job["pct"]), min(99, int(pct))),
            "speed_bps": 0,
            "eta_sec": 0,
            "updated_at": _utc_iso_now(),
        })

    def mark_done(self, result: dict[str, Any]) -> None:
        if self.job["status"] == "cancelled":
            return
        total_b = int(result.get("bytes") or self.job["bytes_done"] or 0)
        self.job.update({
            "status": "done",
            "phase": "done",
            "pct": 100,
            "bytes_done": total_b,
            "bytes_total": max(total_b, int(self.job["bytes_total"] or 0)),
            "speed_bps": 0,
            "eta_sec": 0,
            "error_code": "",
            "error_message": "",
            "result": result,
            "updated_at": _utc_iso_now(),
        })

    def mark_cancelled(self) -> None:
        if self.job["status"] == "done":
            return
        self.job.update({
            "status": "cancelled",
            "phase": "cancelled",
            "speed_bps": 0,
            "eta_sec": 0,
            "error_code": "ERR_UPDATE_CANCELLED",
            "error_message": "ERR_UPDATE_CANCELLED",
            "updated_at": _utc_iso_now(),
        })

    def mark_error(self, error_code: str, error_message: str) -> None:
        if self.job["status"] in ("cancelled", "done"):
            return
        self.job.update({
            "status": "error",
            "phase": "error",
            "speed_bps": 0,
            "eta_sec": 0,
            "error_code": error_code or "ERR_UPDATE_FETCH_FAILED",
            "error_message": (error_message or error_code or "ERR_UPDATE_FETCH_FAILED")[:240],
            "updated_at": _utc_iso_now(),
        })


_UPDATE_JOBS: dict[str, _UpdateJobTracker] = {}
_UPDATE_BG_TASKS: set[asyncio.Task[Any]] = set()
_UPDATE_JOB_SEQ = 0


def _prune_update_jobs() -> None:
    if len(_UPDATE_JOBS) <= _MAX_UPDATE_JOBS:
        return
    finished = sorted(
        (tr for tr in _UPDATE_JOBS.values() if tr.job["status"] not in _UPDATE_ACTIVE_STATUSES),
        key=lambda tr: tr.seq,
    )
    for tr in finished:
        if len(_UPDATE_JOBS) <= _MAX_UPDATE_JOBS:
            break
        _UPDATE_JOBS.pop(tr.job["job_id"], None)


def _validate_stage_preconditions(expected_sha256: str, version: str, app_root: Path | None) -> tuple[Path, str, str]:
    if net_guard.get_privacy_flags()["airgapped"]:
        raise AppError("ERR_AIRGAPPED_OFFLINE", status_code=503)
    root = app_root or resolve_app_root()
    if not check_installation_writable(root) and os.environ.get("KW_TESTING") != "1":
        raise AppError("ERR_UPDATE_NOT_WRITABLE", status_code=400)
    clean_sha = str(expected_sha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", clean_sha):
        raise AppError("ERR_UPDATE_CHECKSUM_MISMATCH", status_code=400, detail="missing_sha256")
    safe_ver = re.sub(r"[^0-9A-Za-z._-]+", "_", str(version or "next"))[:40] or "next"
    return root, clean_sha, safe_ver


async def _download_and_stage_update(
    *,
    download_url: str,
    expected_sha256: str,
    version: str,
    app_root: Path | None = None,
    size_bytes: int = 0,
    tracker: _UpdateJobTracker | None = None,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """流式分块落盘 .tmp + 增量 SHA-256 校验 + 可选镜像回退 + Zip-Slip 扫描与安全升级脚本生成。"""
    root, clean_sha, safe_ver = _validate_stage_preconditions(expected_sha256, version, app_root)
    allow_loopback = os.environ.get("KW_TESTING") == "1"
    candidates = _candidate_update_urls(download_url)
    if not candidates:
        raise AppError("ERR_UPDATE_FETCH_FAILED", status_code=502, detail="empty_download_url")

    updates_dir = config.data_dir() / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    zip_path = updates_dir / f"knowweave-{safe_ver}.zip"
    tmp_zip = updates_dir / f".knowweave-{safe_ver}.tmp"
    if tracker is not None:
        tracker.tmp_zip = tmp_zip

    actual_sha = ""
    total_written = 0
    staged_ok = False
    last_err: Exception | None = None

    async with httpx.AsyncClient(timeout=_UPDATE_STREAM_TIMEOUT, follow_redirects=False) as client:
        for mirror_label, cand_url in candidates:
            if cancel_event is not None and cancel_event.is_set():
                tmp_zip.unlink(missing_ok=True)
                raise _UpdateCancelledError()

            tmp_zip.unlink(missing_ok=True)
            if tracker is not None:
                tracker.reset_attempt(mirror_label, size_bytes)

            try:
                async with net_guard.safe_stream(
                    client,
                    "GET",
                    cand_url,
                    allow_loopback=allow_loopback,
                    headers={"User-Agent": f"KnowWeave/{config.APP_VERSION}"},
                ) as resp:
                    if resp.status_code >= 400:
                        last_err = AppError(
                            "ERR_UPDATE_FETCH_FAILED",
                            status_code=502,
                            params={"status": resp.status_code},
                        )
                        continue

                    cl = _parse_content_length(getattr(resp, "headers", None))
                    eff_total = cl if cl > 0 else max(0, int(size_bytes or 0))
                    if tracker is not None:
                        tracker.update_download(0, eff_total, mirror_label)

                    hasher = hashlib.sha256()
                    written = 0
                    with open(tmp_zip, "wb") as fh:
                        if hasattr(resp, "aiter_bytes"):
                            async for chunk in resp.aiter_bytes(chunk_size=_UPDATE_STREAM_CHUNK_BYTES):
                                if cancel_event is not None and cancel_event.is_set():
                                    raise _UpdateCancelledError()
                                if not chunk:
                                    continue
                                fh.write(chunk)
                                hasher.update(chunk)
                                written += len(chunk)
                                if tracker is not None:
                                    tracker.update_download(written, eff_total, mirror_label)
                        else:
                            raw_all = bytes(getattr(resp, "content", b"") or b"")
                            if raw_all:
                                fh.write(raw_all)
                                hasher.update(raw_all)
                                written += len(raw_all)
                                if tracker is not None:
                                    tracker.update_download(written, eff_total or written, mirror_label)

                    if tracker is not None:
                        tracker.update_download(written, max(eff_total, written), mirror_label, force_speed=True)
                        tracker.set_phase("verifying", 94)

                    cand_sha = hasher.hexdigest().lower()
                    if cand_sha != clean_sha:
                        tmp_zip.unlink(missing_ok=True)
                        last_err = AppError("ERR_UPDATE_CHECKSUM_MISMATCH", status_code=400, detail="sha256_mismatch")
                        continue

                    if cancel_event is not None and cancel_event.is_set():
                        tmp_zip.unlink(missing_ok=True)
                        raise _UpdateCancelledError()

                    tmp_zip.replace(zip_path)
                    actual_sha = cand_sha
                    total_written = written
                    staged_ok = True
                    break
            except (_UpdateCancelledError, asyncio.CancelledError):
                tmp_zip.unlink(missing_ok=True)
                raise
            except net_guard.AirgappedBlockedError:
                tmp_zip.unlink(missing_ok=True)
                raise
            except AppError as exc:
                tmp_zip.unlink(missing_ok=True)
                last_err = exc
                continue
            except Exception as exc:  # noqa: BLE001
                tmp_zip.unlink(missing_ok=True)
                last_err = AppError("ERR_UPDATE_FETCH_FAILED", status_code=502, params={"reason": str(exc)[:160]})
                continue

    if not staged_ok:
        tmp_zip.unlink(missing_ok=True)
        if isinstance(last_err, AppError):
            raise last_err
        raise AppError("ERR_UPDATE_FETCH_FAILED", status_code=502, detail="all_mirrors_failed")

    if tracker is not None:
        tracker.set_phase("verifying", 96)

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

    if cancel_event is not None and cancel_event.is_set():
        zip_path.unlink(missing_ok=True)
        raise _UpdateCancelledError()

    if tracker is not None:
        tracker.set_phase("preparing", 98)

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
        "bytes": total_written,
    }


async def stage_update_package(
    *,
    download_url: str,
    expected_sha256: str,
    version: str,
    app_root: Path | None = None,
    size_bytes: int = 0,
) -> dict[str, Any]:
    """Download portable zip via net_guard.safe_stream, verify SHA-256, and prepare safe apply script (preserves data/vault)."""
    return await _download_and_stage_update(
        download_url=download_url,
        expected_sha256=expected_sha256,
        version=version,
        app_root=app_root,
        size_bytes=size_bytes,
    )


async def _run_update_stage_job(
    tracker: _UpdateJobTracker,
    *,
    download_url: str,
    expected_sha256: str,
    version: str,
    size_bytes: int,
    app_root: Path | None,
) -> None:
    try:
        res = await _download_and_stage_update(
            download_url=download_url,
            expected_sha256=expected_sha256,
            version=version,
            app_root=app_root,
            size_bytes=size_bytes,
            tracker=tracker,
            cancel_event=tracker.cancel_event,
        )
        tracker.mark_done(res)
    except (_UpdateCancelledError, asyncio.CancelledError):
        if tracker.tmp_zip is not None:
            try:
                tracker.tmp_zip.unlink(missing_ok=True)
            except OSError:
                log.debug("Deferred cleanup of cancelled update tmp file %s", tracker.tmp_zip)
        tracker.mark_cancelled()
    except AppError as exc:
        tracker.mark_error(exc.error_code, exc.detail or exc.error_code)
    except Exception as exc:  # noqa: BLE001
        log.warning("Update background stage job %s failed", tracker.job["job_id"], exc_info=True)
        tracker.mark_error("ERR_UPDATE_FETCH_FAILED", str(exc) or type(exc).__name__)


async def start_stage_update_job(
    *,
    download_url: str,
    expected_sha256: str,
    version: str,
    size_bytes: int = 0,
    app_root: Path | None = None,
) -> dict[str, Any]:
    """启动异步流式更新包暂存任务；同版本同校验码活跃任务自动去重复用。"""
    global _UPDATE_JOB_SEQ
    _root, clean_sha, safe_ver = _validate_stage_preconditions(expected_sha256, version, app_root)

    for tr in sorted(_UPDATE_JOBS.values(), key=lambda x: x.seq, reverse=True):
        if (
            tr.job["version"] == safe_ver
            and tr.expected_sha256 == clean_sha
            and tr.job["status"] in _UPDATE_ACTIVE_STATUSES
        ):
            return {"ok": True, "job": tr.snapshot()}

    _UPDATE_JOB_SEQ += 1
    tracker = _UpdateJobTracker(safe_ver, clean_sha, size_bytes, _UPDATE_JOB_SEQ)
    _UPDATE_JOBS[tracker.job["job_id"]] = tracker
    _prune_update_jobs()

    task = asyncio.create_task(
        _run_update_stage_job(
            tracker,
            download_url=download_url,
            expected_sha256=clean_sha,
            version=safe_ver,
            size_bytes=size_bytes,
            app_root=app_root,
        )
    )
    tracker.task = task
    _UPDATE_BG_TASKS.add(task)
    task.add_done_callback(_UPDATE_BG_TASKS.discard)
    return {"ok": True, "job": tracker.snapshot()}


def get_stage_update_job(job_id: str) -> dict[str, Any]:
    """查询指定更新包异步下载与校验任务的实时 DTO。"""
    tracker = _UPDATE_JOBS.get(str(job_id or "").strip())
    if tracker is None:
        raise AppError("ERR_UPDATE_JOB_NOT_FOUND", status_code=404, params={"job_id": job_id})
    return {"ok": True, "job": tracker.snapshot()}


def cancel_stage_update_job(job_id: str) -> dict[str, Any]:
    """取消进行中的更新包下载并立即中止流和删除未完成的 .tmp 临时文件。"""
    tracker = _UPDATE_JOBS.get(str(job_id or "").strip())
    if tracker is None:
        raise AppError("ERR_UPDATE_JOB_NOT_FOUND", status_code=404, params={"job_id": job_id})
    if tracker.job["status"] in _UPDATE_ACTIVE_STATUSES:
        tracker.cancel_event.set()
        tracker.mark_cancelled()
        if tracker.task is not None and not tracker.task.done():
            tracker.task.cancel()
        if tracker.tmp_zip is not None:
            try:
                tracker.tmp_zip.unlink(missing_ok=True)
            except OSError:
                log.debug("Waiting for streaming task to close and unlink %s", tracker.tmp_zip)
    return {"ok": True, "job": tracker.snapshot()}
