"""Automated tests for Phase 1–4 KnowWeave enhancements:
- Version SSOT (version.json / scripts/sync_version.py) & CHANGELOG extractor
- Ed25519 manifest signing (scripts/sign_update_manifest.py)
- Signed updater backend (airgapped guard, SemVer, Ed25519 verify, SHA-256 + zip-slip staging)
- System About API & Notes image asset upload/serve API
- Pure-JS OKLCH contrast & GPU reorder math invariants
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

WT_ROOT = Path(__file__).resolve().parents[2]
TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2c0AAAAASUVORK5CYII="
)


def _generate_ed25519_pair() -> tuple[Ed25519PrivateKey, str, str]:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
    ).decode("ascii")
    pub_b64 = base64.b64encode(
        priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    ).decode("ascii")
    return priv, priv_b64, pub_b64


def _start_mock_server(routes: dict[str, tuple[int, bytes, str]]):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            entry = routes.get(self.path)
            if not entry:
                self.send_response(404)
                self.end_headers()
                return
            status, body, ctype = entry
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, port


def test_version_ssot_and_changelog_extract():
    res = subprocess.run(
        [sys.executable, str(WT_ROOT / "scripts" / "sync_version.py"), "--check"],
        cwd=WT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res.returncode == 0, f"sync_version --check failed: {res.stdout}\n{res.stderr}"

    cl_res = subprocess.run(
        [sys.executable, str(WT_ROOT / "scripts" / "extract_changelog.py"), "0.4.0"],
        cwd=WT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert cl_res.returncode == 0
    assert "###" in cl_res.stdout and "Python 3.13" in cl_res.stdout

    missing_res = subprocess.run(
        [sys.executable, str(WT_ROOT / "scripts" / "extract_changelog.py"), "99.99.99"],
        cwd=WT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert missing_res.returncode == 0
    assert missing_res.stdout.strip() == ""


def test_ed25519_manifest_signing_cli_and_tamper_rejection(tmp_path):
    script = WT_ROOT / "scripts" / "sign_update_manifest.py"
    keygen = subprocess.run(
        [sys.executable, str(script), "--keygen"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    keys = {}
    for line in keygen.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    assert "KW_UPDATER_PRIVATE_KEY" in keys and "KW_UPDATER_PUBLIC_KEY" in keys

    sample_zip = tmp_path / "KnowWeave-0.5.0-windows-x86_64-portable.zip"
    sample_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    notes_file = tmp_path / "notes.md"
    notes_file.write_text("### Added\n- Signed update check", encoding="utf-8")
    out_dir = tmp_path / "dist"

    sign_res = subprocess.run(
        [
            sys.executable,
            str(script),
            "--version",
            "0.5.0",
            "--repo",
            "Manuscript-chen/KnowWeave",
            "--tag",
            "v0.5.0",
            "--notes",
            str(notes_file),
            "--out",
            str(out_dir),
            "--platform",
            f"windows-x86_64={sample_zip}",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**dict(__import__("os").environ), "KW_UPDATER_PRIVATE_KEY": keys["KW_UPDATER_PRIVATE_KEY"]},
        check=False,
    )
    assert sign_res.returncode == 0, sign_res.stderr
    manifest = out_dir / "latest.json"
    sig = out_dir / "latest.json.sig"
    assert manifest.is_file() and sig.is_file()

    verify_ok = subprocess.run(
        [
            sys.executable,
            str(script),
            "--verify",
            str(manifest),
            "--sig",
            str(sig),
            "--pubkey",
            keys["KW_UPDATER_PUBLIC_KEY"],
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert verify_ok.returncode == 0

    # Tamper 1 byte -> verification must fail closed
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("0.5.0", "0.5.1"), encoding="utf-8")
    verify_bad = subprocess.run(
        [
            sys.executable,
            str(script),
            "--verify",
            str(manifest),
            "--sig",
            str(sig),
            "--pubkey",
            keys["KW_UPDATER_PUBLIC_KEY"],
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert verify_bad.returncode != 0


def test_updater_semver_and_release_url_resolution():
    from app import updater

    assert updater.is_newer_version("0.4.1", "0.4.0") is True
    assert updater.is_newer_version("0.4.0", "0.4.0-rc.1") is True
    assert updater.is_newer_version("0.4.0-rc.2", "0.4.0-rc.1") is True
    assert updater.is_newer_version("0.4.0-rc.1", "0.4.0") is False
    assert updater.is_newer_version("0.3.9", "0.4.0") is False

    url = updater.resolve_release_page_url(
        "https://github.com/Manuscript-chen/KnowWeave/releases/download/v0.5.0-rc.1/KnowWeave.zip",
        version="0.5.0-rc.1",
    )
    assert url == "https://github.com/Manuscript-chen/KnowWeave/releases/tag/v0.5.0-rc.1"

    fallback = updater.resolve_release_page_url("", version="0.5.0", repo="Manuscript-chen/KnowWeave")
    assert fallback == "https://github.com/Manuscript-chen/KnowWeave/releases/tag/v0.5.0"


def test_updater_airgapped_offline_skips_with_zero_http(monkeypatch):
    from app import net_guard, updater

    monkeypatch.setattr(net_guard, "get_privacy_flags", lambda: {"airgapped": True, "local_only": True})

    def _boom(*args, **kwargs):
        raise AssertionError("Outbound HTTP must never be invoked in airgapped_offline mode")

    monkeypatch.setattr(net_guard, "safe_request", _boom)
    res = asyncio.run(updater.check_for_update(channel="stable", force=True))
    assert res["status"] == "skipped"
    assert res["reason"] == "airgapped_offline"
    assert res["update_available"] is False


def test_updater_signed_manifest_check_and_tamper_rejection():
    from app import updater
    from app.errors import AppError

    priv, _, pub_b64 = _generate_ed25519_pair()
    manifest_bytes = json.dumps(
        {
            "version": "9.9.9",
            "pub_date": "2026-12-20T00:00:00Z",
            "notes": "### Added\n- Signed release verification test",
            "platforms": {
                "windows-x86_64": {
                    "url": "https://github.com/Manuscript-chen/KnowWeave/releases/download/v9.9.9/KnowWeave-9.9.9-windows-x86_64-portable.zip",
                    "sha256": "a" * 64,
                    "size": 12345,
                }
            },
        }
    ).encode("utf-8")
    good_sig = base64.b64encode(priv.sign(manifest_bytes)).decode("ascii").encode("ascii")
    bad_sig = base64.b64encode(b"0" * 64).decode("ascii").encode("ascii")

    srv, port = _start_mock_server(
        {
            "/good/latest.json": (200, manifest_bytes, "application/json"),
            "/good/latest.json.sig": (200, good_sig, "text/plain"),
            "/bad/latest.json": (200, manifest_bytes, "application/json"),
            "/bad/latest.json.sig": (200, bad_sig, "text/plain"),
        }
    )
    try:
        ok_res = asyncio.run(
            updater.check_for_update(
                channel="stable",
                force=True,
                manifest_url_override=f"http://127.0.0.1:{port}/good/latest.json",
                pubkey_override=pub_b64,
            )
        )
        assert ok_res["status"] == "available"
        assert ok_res["update_available"] is True
        assert ok_res["verified"] is True
        assert ok_res["latest_version"] == "9.9.9"
        assert ok_res["release_url"].endswith("/releases/tag/v9.9.9")

        with pytest.raises(AppError) as exc_info:
            asyncio.run(
                updater.check_for_update(
                    channel="stable",
                    force=True,
                    manifest_url_override=f"http://127.0.0.1:{port}/bad/latest.json",
                    pubkey_override=pub_b64,
                )
            )
        assert exc_info.value.error_code == "ERR_UPDATE_SIGNATURE_INVALID"
    finally:
        srv.shutdown()
        srv.server_close()


def test_updater_stage_package_sha256_and_zipslip(tmp_path):
    from app import updater
    from app.errors import AppError

    good_buf = io.BytesIO()
    with zipfile.ZipFile(good_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("frontend/index.html", "<html>ok</html>")
    good_bytes = good_buf.getvalue()
    good_sha = hashlib.sha256(good_bytes).hexdigest()

    slip_buf = io.BytesIO()
    with zipfile.ZipFile(slip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../escape.txt", "nope")
    slip_bytes = slip_buf.getvalue()
    slip_sha = hashlib.sha256(slip_bytes).hexdigest()

    srv, port = _start_mock_server(
        {
            "/good.zip": (200, good_bytes, "application/zip"),
            "/slip.zip": (200, slip_bytes, "application/zip"),
        }
    )
    try:
        fake_root = tmp_path / "app_install"
        fake_root.mkdir()
        staged = asyncio.run(
            updater.stage_update_package(
                download_url=f"http://127.0.0.1:{port}/good.zip",
                expected_sha256=good_sha,
                version="9.9.9",
                app_root=fake_root,
            )
        )
        assert staged["ok"] is True
        assert staged["sha256"] == good_sha
        apply_script = Path(staged["apply_script"])
        assert apply_script.is_file()
        assert "Expand-Archive" in apply_script.read_text(encoding="utf-8")

        with pytest.raises(AppError) as bad_hash:
            asyncio.run(
                updater.stage_update_package(
                    download_url=f"http://127.0.0.1:{port}/good.zip",
                    expected_sha256="f" * 64,
                    version="9.9.9",
                    app_root=fake_root,
                )
            )
        assert bad_hash.value.error_code == "ERR_UPDATE_CHECKSUM_MISMATCH"

        with pytest.raises(AppError) as bad_zip:
            asyncio.run(
                updater.stage_update_package(
                    download_url=f"http://127.0.0.1:{port}/slip.zip",
                    expected_sha256=slip_sha,
                    version="9.9.9",
                    app_root=fake_root,
                )
            )
        assert bad_zip.value.error_code == "ERR_UPDATE_MANIFEST_INVALID"
    finally:
        srv.shutdown()
        srv.server_close()


def test_system_about_and_notes_assets_api(client):
    from app import config

    about = client.get("/api/system/about")
    assert about.status_code == 200
    data = about.json()
    assert data["ok"] is True
    assert data["version"] == config.APP_VERSION
    assert "python_version" in data

    # Valid PNG upload + retrieval
    data_url = "data:image/png;base64," + base64.b64encode(TINY_PNG_BYTES).decode("ascii")
    up = client.post("/api/notes/assets", json={"filename": "diagram 1.png", "data_url": data_url})
    assert up.status_code == 200, up.text
    meta = up.json()
    assert meta["ok"] is True
    assert meta["url"].startswith("/api/notes/assets/")
    assert meta["markdown"].startswith("![diagram-1](/api/notes/assets/")

    fetched = client.get(meta["url"])
    assert fetched.status_code == 200
    assert fetched.content == TINY_PNG_BYTES

    # Reject non-image MIME
    bad_mime = client.post("/api/notes/assets", json={"filename": "x.svg", "data_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="})
    assert bad_mime.status_code == 400

    # Reject invalid filename / traversal attempt
    bad_get = client.get("/api/notes/assets/..%2Fsecret.txt")
    assert bad_get.status_code in (400, 404)


def test_frontend_oklch_and_reorder_math_invariants():
    oklch_url = (WT_ROOT / "frontend" / "js" / "oklch.js").as_uri()
    reorder_url = (WT_ROOT / "frontend" / "js" / "reorder.js").as_uri()
    js_code = f"""
import {{ readableAccentColor, contrastRatio, deriveHeatmapRamp }} from {json.dumps(oklch_url)};
import {{ computeDropDeltaY, computeReleaseVelocity }} from {json.dumps(reorder_url)};

const lightFg = readableAccentColor('#F5C542', '#FFFFFF', 4.5);
const lightRatio = contrastRatio(lightFg, '#FFFFFF');
if (lightRatio < 4.5) throw new Error('light contrast too low: ' + lightRatio);

const darkFg = readableAccentColor('#2B3A67', '#111216', 4.5);
const darkRatio = contrastRatio(darkFg, '#111216');
if (darkRatio < 4.5) throw new Error('dark contrast too low: ' + darkRatio);

const ramp = deriveHeatmapRamp('#3B6EA8', false);
if (ramp.length !== 4) throw new Error('expected 4 heatmap stops');

const slots = [{{ top: 0, height: 40 }}, {{ top: 48, height: 40 }}, {{ top: 96, height: 40 }}];
const dy = computeDropDeltaY(slots, 0, 2, 100);
if (dy !== 4) throw new Error('expected drop delta 4, got ' + dy);

const vel = computeReleaseVelocity([{{ y: 0, t: 0 }}, {{ y: 100, t: 40 }}], 40);
if (vel <= 0 || vel > 2400) throw new Error('unexpected velocity ' + vel);
console.log(JSON.stringify({{ ok: true, lightRatio: Number(lightRatio.toFixed(2)), darkRatio: Number(darkRatio.toFixed(2)), dy, vel }}));
"""
    res = subprocess.run(
        ["node", "--input-type=module", "-e", js_code],
        cwd=WT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res.returncode == 0, f"Node math check failed: {res.stdout}\n{res.stderr}"
    parsed = json.loads(res.stdout.strip())
    assert parsed["ok"] is True
