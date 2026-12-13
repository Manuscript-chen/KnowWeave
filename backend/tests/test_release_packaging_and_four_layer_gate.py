"""Ticket 26: Android minSdk 23+ security, Windows launcher/installer hardening, and 4-layer release gate TDD tests."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

WT_ROOT = Path(__file__).resolve().parents[2]
MOBILE_DIR = WT_ROOT / "mobile"
ANDROID_DIR = MOBILE_DIR / "android"
APP_DIR = ANDROID_DIR / "app"
MAIN_SRC_DIR = APP_DIR / "src" / "main"
JAVA_DIR = MAIN_SRC_DIR / "java" / "ai" / "knowweave" / "app"


def test_slice1_android_minsdk23_keystore_network_and_signing_contract():
    """Seam A1: Android minSdkVersion >= 23, zero b64: plaintext fallback, domain-scoped network_security_config, and fail-closed release signing config."""
    # 1) minSdkVersion >= 23 in mobile/android/variables.gradle
    vars_text = (ANDROID_DIR / "variables.gradle").read_text(encoding="utf-8")
    m_min = re.search(r"minSdkVersion\s*=\s*(\d+)", vars_text)
    assert m_min is not None, "minSdkVersion not found in mobile/android/variables.gradle"
    assert int(m_min.group(1)) >= 23, f"Expected minSdkVersion >= 23, got {m_min.group(1)}"

    # 2) Zero b64: plaintext fallback anywhere under mobile/android/app/src/main/java or kotlin
    native_src_files = list((MAIN_SRC_DIR / "java").rglob("*.java")) + list((MAIN_SRC_DIR / "java").rglob("*.kt"))
    assert native_src_files, "Expected Android Java/Kotlin sources under mobile/android/app/src/main/java"
    for src_file in native_src_files:
        txt = src_file.read_text(encoding="utf-8")
        assert "b64:" not in txt, f"Plaintext b64: fallback still present in {src_file}"
    main_act = (JAVA_DIR / "MainActivity.java").read_text(encoding="utf-8")
    assert '"gcm:"' in main_act or "SecretVaultCodec" in main_act, "Expected AES-GCM KeyStore encryption contract"

    # 3) AndroidManifest.xml removes global usesCleartextTraffic="true" and points to @xml/network_security_config
    manifest_text = (MAIN_SRC_DIR / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'usesCleartextTraffic="true"' not in manifest_text, "Global usesCleartextTraffic=\"true\" must be removed"
    assert 'android:networkSecurityConfig="@xml/network_security_config"' in manifest_text, (
        "AndroidManifest.xml must declare android:networkSecurityConfig=\"@xml/network_security_config\""
    )

    # 4) Capacitor config must NOT re-inject usesCleartextTraffic="true" or hardcode production webContentsDebuggingEnabled=true
    cap_cfg = json.loads((MOBILE_DIR / "capacitor.config.json").read_text(encoding="utf-8"))
    assert cap_cfg.get("server", {}).get("cleartext") is not True, (
        "capacitor.config.json server.cleartext=true causes npx cap sync to inject global usesCleartextTraffic=true"
    )
    assert cap_cfg.get("android", {}).get("webContentsDebuggingEnabled") is not True, (
        "capacitor.config.json must not hardcode webContentsDebuggingEnabled=true for release builds"
    )

    # 5) network_security_config.xml enforces base-config cleartextTrafficPermitted="false" with scoped loopback/LAN domains
    nsc_path = MAIN_SRC_DIR / "res" / "xml" / "network_security_config.xml"
    assert nsc_path.is_file(), f"Missing {nsc_path}"
    root = ET.fromstring(nsc_path.read_text(encoding="utf-8"))
    assert root.tag == "network-security-config"
    base_cfgs = root.findall("base-config")
    assert len(base_cfgs) == 1, "Expected exactly one <base-config>"
    assert base_cfgs[0].attrib.get("cleartextTrafficPermitted") == "false", (
        "<base-config> must forbid cleartext traffic by default"
    )
    domain_cfgs = root.findall("domain-config")
    assert domain_cfgs, "Expected domain-scoped <domain-config> for loopback/LAN"
    permitted_domains: set[str] = set()
    for dc in domain_cfgs:
        if dc.attrib.get("cleartextTrafficPermitted") == "true":
            for dom in dc.findall("domain"):
                if dom.text:
                    permitted_domains.add(dom.text.strip().lower())
    assert {"localhost", "127.0.0.1"}.issubset(permitted_domains), (
        f"Scoped cleartext must cover localhost & 127.0.0.1, got {permitted_domains}"
    )
    # Never allow public wildcards or public domains in cleartext
    for dom in permitted_domains:
        assert "*" not in dom and not dom.endswith(".com") and not dom.endswith(".org"), (
            f"Overly broad cleartext domain forbidden: {dom}"
        )

    # 6) Release signing config driven by keystore.properties + fail-closed task guard + tracked example template
    build_gradle = (APP_DIR / "build.gradle").read_text(encoding="utf-8")
    assert "signingConfigs" in build_gradle and "keystore.properties" in build_gradle, (
        "app/build.gradle must configure keystore.properties-driven signingConfigs.release"
    )
    assert "GradleException" in build_gradle, (
        "app/build.gradle must fail closed with GradleException when release build lacks keystore.properties"
    )
    example_path = ANDROID_DIR / "keystore.properties.example"
    assert example_path.is_file(), "Missing tracked non-secret mobile/android/keystore.properties.example"
    example_txt = example_path.read_text(encoding="utf-8")
    for req_key in ("storeFile=", "storePassword=", "keyAlias=", "keyPassword="):
        assert req_key in example_txt, f"Missing {req_key} in keystore.properties.example"

    # 7) Gitignore covers keystore.properties, *.jks, *.keystore
    gitignore = (WT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "keystore.properties" in gitignore, ".gitignore must ignore keystore.properties"
    assert "*.jks" in gitignore and "*.keystore" in gitignore


def _find_webview2_dir() -> Path | None:
    """Locate cached Microsoft.Web.WebView2 DLLs (read-only) in worktree or common git root."""
    cand = WT_ROOT / "backend" / "native" / "webview2"
    if (cand / "Microsoft.Web.WebView2.Core.dll").is_file():
        return cand
    import subprocess

    r = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        cwd=WT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode == 0 and r.stdout.strip():
        common = Path(r.stdout.strip())
        if not common.is_absolute():
            common = (WT_ROOT / common).resolve()
        alt = common.parent / "backend" / "native" / "webview2"
        if (alt / "Microsoft.Web.WebView2.Core.dll").is_file():
            return alt
    return None


def test_slice2_windows_launcher_and_installer_python_stub_and_lock_detection(tmp_path):
    """Seam W1: launcher.cs and installer.cs compile cleanly with csc.exe, filter WindowsApps/store-stub Python paths at runtime, report locking PIDs/files, and uninstall cleanly."""
    import os
    import subprocess
    import sys
    import zipfile

    csc = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
    assert csc.is_file(), f"Missing .NET Framework compiler: {csc}"
    native_dir = WT_ROOT / "backend" / "native"
    wv2_dir = _find_webview2_dir()
    assert wv2_dir is not None, "Missing cached backend/native/webview2 DLLs for launcher compilation"

    # 1) Compile launcher.cs cleanly into tmp_path
    launcher_exe = tmp_path / "launcher_test.exe"
    core_dll = wv2_dir / "Microsoft.Web.WebView2.Core.dll"
    wf_dll = wv2_dir / "Microsoft.Web.WebView2.WinForms.dll"
    loader_dll = wv2_dir / "WebView2Loader.dll"
    res_l = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/utf8output",
            "/target:winexe",
            "/platform:x64",
            f"/out:{launcher_exe}",
            "/r:System.dll",
            "/r:System.Core.dll",
            "/r:System.Drawing.dll",
            "/r:System.Windows.Forms.dll",
            "/r:System.Web.Extensions.dll",
            f"/r:{core_dll}",
            f"/r:{wf_dll}",
            f"/resource:{core_dll},kw.Microsoft.Web.WebView2.Core.dll",
            f"/resource:{wf_dll},kw.Microsoft.Web.WebView2.WinForms.dll",
            f"/resource:{loader_dll},kw.WebView2Loader.dll",
            str(native_dir / "launcher.cs"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_l.returncode == 0, f"launcher.cs compile failed:\n{res_l.stdout}\n{res_l.stderr}"
    assert launcher_exe.is_file()

    # 2) Compile installer.cs cleanly with a minimal payload zip into tmp_path
    payload_zip = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload_zip, "w") as zf:
        zf.writestr("README.md", "KnowWeave test payload\n")
    installer_exe = tmp_path / "installer_test.exe"
    res_i = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/utf8output",
            "/target:winexe",
            "/platform:x64",
            f"/out:{installer_exe}",
            "/r:System.dll",
            "/r:System.Core.dll",
            "/r:System.Drawing.dll",
            "/r:System.Windows.Forms.dll",
            "/r:System.IO.Compression.dll",
            "/r:System.IO.Compression.FileSystem.dll",
            "/r:Microsoft.CSharp.dll",
            f"/resource:{payload_zip},kw.payload.zip",
            str(native_dir / "installer.cs"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_i.returncode == 0, f"installer.cs compile failed:\n{res_i.stdout}\n{res_i.stderr}"
    assert installer_exe.is_file()

    # 3) Build synthetic WindowsApps 0-byte stub + Microsoft Store redirect stub exe
    winapps_dir = tmp_path / "AppData" / "Local" / "Microsoft" / "WindowsApps"
    winapps_dir.mkdir(parents=True)
    (winapps_dir / "python.exe").write_bytes(b"")

    store_stub_dir = tmp_path / "FakeStoreStub"
    store_stub_dir.mkdir(parents=True)
    stub_cs = tmp_path / "fake_store_python.cs"
    stub_cs.write_text(
        'using System;\n'
        'class P { static int Main() {\n'
        '  Console.Error.WriteLine("Python was not found; run without arguments to install from the Microsoft Store.");\n'
        '  return 9009;\n'
        '} }\n',
        encoding="utf-8",
    )
    store_stub_exe = store_stub_dir / "python.exe"
    res_s = subprocess.run(
        [str(csc), "/nologo", "/target:exe", f"/out:{store_stub_exe}", str(stub_cs)],
        capture_output=True,
        text=True,
    )
    assert res_s.returncode == 0, res_s.stdout + res_s.stderr

    # 3a) PATH with WindowsApps + Store stub BEFORE real Python -> both tools skip stubs and pick real Python
    real_py = Path(sys.executable).resolve()
    empty_localapp = tmp_path / "EmptyLocalAppData"
    empty_localapp.mkdir()
    env_with_real = {
        **os.environ,
        "PATH": f"{winapps_dir};{store_stub_dir};{real_py.parent}",
        "LOCALAPPDATA": str(empty_localapp),
    }
    p_l = subprocess.run(
        [str(launcher_exe), "--check-python"],
        env=env_with_real,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert p_l.returncode == 0, f"launcher --check-python failed: rc={p_l.returncode} out={p_l.stdout} err={p_l.stderr}"
    l_data = json.loads(p_l.stdout)
    assert Path(l_data["python"]).resolve() == real_py, l_data
    assert "windowsapps" not in l_data["python"].lower(), l_data
    assert any("windowsapps" in s.lower() for s in l_data.get("skipped", [])), l_data

    p_i = subprocess.run(
        [str(installer_exe), "/CHECKPYTHON"],
        env=env_with_real,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert p_i.returncode == 0, f"installer /CHECKPYTHON failed: rc={p_i.returncode} out={p_i.stdout} err={p_i.stderr}"
    i_data = json.loads(p_i.stdout)
    assert Path(i_data["python"]).resolve() == real_py, i_data
    assert any("windowsapps" in s.lower() for s in i_data.get("skipped", [])), i_data

    # 3b) PATH with ONLY WindowsApps + Store stub (and empty LOCALAPPDATA, /PATHONLY) -> both reject stubs cleanly!
    env_only_stubs = {
        **os.environ,
        "PATH": f"{winapps_dir};{store_stub_dir}",
        "LOCALAPPDATA": str(empty_localapp),
    }
    p_l_bad = subprocess.run(
        [str(launcher_exe), "--check-python", "--path-only"],
        env=env_only_stubs,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert p_l_bad.returncode != 0, f"launcher should reject stub-only PATH: {p_l_bad.stdout}"
    l_bad_data = json.loads(p_l_bad.stdout)
    assert l_bad_data.get("python") in (None, ""), l_bad_data

    p_i_bad = subprocess.run(
        [str(installer_exe), "/CHECKPYTHON", "/PATHONLY"],
        env=env_only_stubs,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert p_i_bad.returncode != 0, f"installer should reject stub-only PATH: {p_i_bad.stdout}"
    i_bad_data = json.loads(p_i_bad.stdout)
    assert i_bad_data.get("python") in (None, ""), i_bad_data

    # 4) Active process & file-lock detection (/CHECKLOCKS) + clean uninstall
    install_dir = tmp_path / "mock_install"
    (install_dir / "frontend").mkdir(parents=True)
    (install_dir / "backend" / "app").mkdir(parents=True)
    (install_dir / "backend" / ".venv").mkdir(parents=True)
    target_exe_file = install_dir / "知络 KnowWeave.exe"
    target_exe_file.write_bytes(b"MZ_MOCK_APP_FILE")
    (install_dir / "frontend" / "index.html").write_text("<html></html>", encoding="utf-8")
    (install_dir / "backend" / "app" / "main.py").write_text("# mock\n", encoding="utf-8")
    (install_dir / "backend" / ".venv" / "pyvenv.cfg").write_text("home = mock\n", encoding="utf-8")
    (install_dir / "Uninstall.exe").write_bytes(b"MZ_MOCK_UNINST")

    # 4a) Unlocked directory reports 0 locks (rc == 0)
    chk_free = subprocess.run(
        [str(installer_exe), "/CHECKLOCKS", f"/DIR={install_dir}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert chk_free.returncode == 0, f"Expected 0 locks on free dir: {chk_free.stdout} {chk_free.stderr}"
    assert json.loads(chk_free.stdout)["locks"] == []

    # 4b) Hold an exclusive lock on 知络 KnowWeave.exe from a real child Python process
    ready_file = tmp_path / "lock_ready.txt"
    locker_code = (
        "import msvcrt, os, pathlib, sys, time\n"
        "f = open(sys.argv[1], 'r+b')\n"
        "msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)\n"
        "pathlib.Path(sys.argv[2]).write_text(str(os.getpid()), encoding='utf-8')\n"
        "time.sleep(30)\n"
    )
    locker = subprocess.Popen(
        [str(real_py), "-c", locker_code, str(target_exe_file), str(ready_file)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        import time

        deadline = time.monotonic() + 10.0
        while not ready_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready_file.exists(), "Lock holder child did not signal ready"
        actual_locker_pid = int(ready_file.read_text(encoding="utf-8").strip())

        chk_locked = subprocess.run(
            [str(installer_exe), "/CHECKLOCKS", f"/DIR={install_dir}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert chk_locked.returncode != 0, f"Expected non-zero when file is locked: {chk_locked.stdout}"
        lock_report = json.loads(chk_locked.stdout)
        locks = lock_report.get("locks", [])
        assert locks, f"Expected non-empty locks list, got {lock_report}"
        assert any("KnowWeave.exe" in str(item.get("path", "")) for item in locks), lock_report
        assert any(int(item.get("pid", 0)) == actual_locker_pid for item in locks), (
            f"Restart Manager / process lock detector should identify exact locking PID {actual_locker_pid}: {locks}"
        )

        # Locked install & locked uninstall MUST fail closed before mutating files!
        locked_uninst = subprocess.run(
            [str(installer_exe), "/UNINSTALL", "/VERYSILENT", "/NOREGISTRY", "/NOSHORTCUTS", f"/DIR={install_dir}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert locked_uninst.returncode != 0, "Locked /UNINSTALL must abort instead of partially removing files"
        assert (install_dir / "frontend" / "index.html").is_file(), "Locked /UNINSTALL must not remove files before lock check"

        locked_inst = subprocess.run(
            [str(installer_exe), "/VERYSILENT", "/NOREGISTRY", "/NOSHORTCUTS", "/NOVENV", "/NOLAUNCH", f"/DIR={install_dir}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert locked_inst.returncode != 0, "Locked install must abort cleanly before overwriting files"
        assert not (install_dir / "README.md").exists(), "Locked install must not extract payload into locked directory"
    finally:
        subprocess.run(["taskkill", "/PID", str(locker.pid), "/T", "/F"], capture_output=True, check=False)
        locker.wait(timeout=5)

    # 4c) Clean uninstall preserves user data when present, and removes all app files
    (install_dir / "backend" / "data").mkdir(parents=True)
    (install_dir / "backend" / "vault").mkdir(parents=True)
    (install_dir / "backend" / "data" / "kw.sqlite").write_bytes(b"SQLITE_USER_DATA")
    (install_dir / "backend" / "vault" / "my_note.md").write_text("# My Note\n", encoding="utf-8")

    un_keep = subprocess.run(
        [str(installer_exe), "/UNINSTALL", "/VERYSILENT", "/NOREGISTRY", "/NOSHORTCUTS", f"/DIR={install_dir}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert un_keep.returncode == 0, f"Uninstall (with user data) failed: {un_keep.stdout} {un_keep.stderr}"
    assert not target_exe_file.exists()
    assert not (install_dir / "frontend").exists()
    assert not (install_dir / "backend" / ".venv").exists()
    assert (install_dir / "backend" / "data" / "kw.sqlite").is_file(), "User DB must be preserved on uninstall"
    assert (install_dir / "backend" / "vault" / "my_note.md").is_file(), "User vault notes must be preserved on uninstall"

    # 4d) Clean zero-residue uninstall when no user data remains (including self-invoked Uninstall.exe with CWD=install_dir!)
    import shutil
    import time

    shutil.rmtree(install_dir / "backend" / "data")
    shutil.rmtree(install_dir / "backend" / "vault")
    target_exe_file.write_bytes(b"MZ_MOCK_APP_FILE")
    self_uninst = install_dir / "Uninstall.exe"
    shutil.copy2(installer_exe, self_uninst)
    un_self = subprocess.run(
        [str(self_uninst), "/UNINSTALL", "/VERYSILENT", "/NOREGISTRY", "/NOSHORTCUTS", f"/DIR={install_dir}"],
        cwd=str(install_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert un_self.returncode == 0, f"Self-uninstall failed: {un_self.stdout} {un_self.stderr}"
    deadline = time.monotonic() + 8.0
    while install_dir.exists() and time.monotonic() < deadline:
        time.sleep(0.15)
    assert not install_dir.exists(), f"Zero-residue self-uninstall left directory behind: {list(install_dir.rglob('*'))}"


def _load_preflight_module():
    import importlib.util

    pf_path = WT_ROOT / "scripts" / "preflight.py"
    spec = importlib.util.spec_from_file_location("kw_preflight_under_test", pf_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_slice3_preflight_layer1_db_quick_check_and_layer2_eval_suite():
    """Seam G1: scripts/preflight.py Layer 1 verifies isolated SQLite PRAGMA quick_check=='ok' & warning-free pytest; Layer 2 verifies eval_suite >= 28 cases at 100% pass rate."""
    pf = _load_preflight_module()

    db_res = pf.check_layer1_db_quick_check()
    assert isinstance(db_res, dict), db_res
    assert db_res.get("quick_check") == "ok", db_res
    assert int(db_res.get("user_version", 0)) >= 1, db_res
    assert db_res.get("isolated") is True, db_res

    eval_res = pf.check_layer2_eval_suite()
    assert isinstance(eval_res, dict), eval_res
    assert eval_res.get("ok") is True, eval_res
    assert int(eval_res.get("total", 0)) >= 28, eval_res
    assert int(eval_res.get("passed", 0)) == int(eval_res.get("total", 0)), eval_res
    assert float(eval_res.get("pass_rate", 0.0)) == 1.0, eval_res

    py_res = pf.check_layer1_pytest(test_target=str(WT_ROOT / "backend" / "tests" / "test_error_codes_base.py"))
    assert isinstance(py_res, dict), py_res
    assert py_res.get("ok") is True and py_res.get("returncode") == 0, py_res


def test_slice4_preflight_layer3_static_contracts_and_negative_probes(tmp_path):
    """Seam G2: scripts/preflight.py Layer 3 enforces OpenAPI<->FE contract, 0 active blur, 0 business !important (exact 7 a11y), 0 color Emoji, 100% bilingual ERR_* parity, and rejects negative fixtures."""
    import pytest

    pf = _load_preflight_module()

    # 1) Positive checks on real repo
    oa_res = pf.check_layer3_openapi_frontend_contract()
    assert oa_res["ok"] is True, oa_res
    assert oa_res["openapi_paths"] >= 200, oa_res
    assert oa_res["checked_calls"] >= 400, oa_res
    assert oa_res["mismatches"] == [], oa_res

    css_res = pf.check_layer3_css_contracts()
    assert css_res["ok"] is True, css_res
    assert css_res["active_blur"] == 0, css_res
    assert css_res["business_important"] == 0, css_res
    assert css_res["allowed_reduced_motion"] == 7, css_res

    err_res = pf.check_layer3_error_code_bilingual_parity()
    assert err_res["ok"] is True, err_res
    assert err_res["backend_codes"] >= 100, err_res
    assert err_res["phrases_frozen"] is True, err_res

    # 2) Negative probe A: OpenAPI gate must fail when frontend calls a nonexistent endpoint or wrong HTTP verb
    bad_js_dir = tmp_path / "bad_js"
    bad_js_dir.mkdir()
    (bad_js_dir / "bad_call.js").write_text("export async function f(){ return api.get('/api/does-not-exist/t26'); }\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        pf.check_layer3_openapi_frontend_contract(js_dir=bad_js_dir)

    bad_verb_dir = tmp_path / "bad_verb_js"
    bad_verb_dir.mkdir()
    (bad_verb_dir / "bad_verb.js").write_text("export async function f(){ return api.del('/api/health'); }\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        pf.check_layer3_openapi_frontend_contract(js_dir=bad_verb_dir)

    # 3) Negative probe B: CSS gate must fail on active backdrop-filter AND on business !important
    bad_blur_dir = tmp_path / "bad_blur_css"
    bad_blur_dir.mkdir()
    for name in ("tokens.css", "app.css", "spiro.css", "skins.css"):
        (bad_blur_dir / name).write_text((WT_ROOT / "frontend" / "css" / name).read_text(encoding="utf-8"), encoding="utf-8")
    with (bad_blur_dir / "app.css").open("a", encoding="utf-8") as fh:
        fh.write("\n@layer components { .bad-glass { backdrop-filter: blur(12px); } }\n")
    with pytest.raises(SystemExit):
        pf.check_layer3_css_contracts(css_dir=bad_blur_dir)

    bad_imp_dir = tmp_path / "bad_imp_css"
    bad_imp_dir.mkdir()
    for name in ("tokens.css", "app.css", "spiro.css", "skins.css"):
        (bad_imp_dir / name).write_text((WT_ROOT / "frontend" / "css" / name).read_text(encoding="utf-8"), encoding="utf-8")
    with (bad_imp_dir / "app.css").open("a", encoding="utf-8") as fh:
        fh.write("\n@layer components { .bad-imp { color: red !important; } }\n")
    with pytest.raises(SystemExit):
        pf.check_layer3_css_contracts(css_dir=bad_imp_dir)

    # 4) Negative probe C: Error code parity gate must fail when a backend ERR_* code lacks bilingual mapping
    with pytest.raises(SystemExit):
        pf.check_layer3_error_code_bilingual_parity(extra_backend_codes={"ERR_FAKE_UNMAPPED_T26"})


def test_slice5_preflight_layer4_dual_viewport_seven_destinations_and_cli():
    """Seam G3: scripts/preflight.py Layer 4 drives headless Chromium across all 7 primary destinations on Desktop (1280x800) & Mobile (360x780) on an ephemeral port, cleanly shuts down, and CLI --fast exits 0."""
    import os
    import subprocess
    import sys
    import pytest

    if os.environ.get("KW_INSIDE_PREFLIGHT") == "1":
        pytest.skip("Skipped redundant Layer 4 + --fast self-subprocess inside preflight.py")

    pf = _load_preflight_module()

    smoke = pf.check_layer4_dual_viewport_smoke()
    assert isinstance(smoke, dict), smoke
    assert smoke["ok"] is True, smoke
    assert int(smoke["port"]) >= 18765 and int(smoke["port"]) not in (8765, 8767), smoke
    assert smoke["server_stopped"] is True, smoke

    expected_dests = ["daily", "chat", "notes", "graph", "learn", "media", "studio"]
    for vp_key in ("1280x800", "360x780"):
        assert vp_key in smoke["viewports"], f"Missing viewport {vp_key} in {smoke}"
        vp = smoke["viewports"][vp_key]
        assert vp["destinations"] == expected_dests, vp
        assert vp["console_errors"] == 0, vp
        assert vp["page_errors"] == 0, vp
        assert vp["http_errors"] == 0, vp
        assert vp["max_overflow_x"] == 0, vp

    # CLI fast-mode check (Layer 1A DB quick_check + Layer 2 eval_suite + all Layer 3 static contracts, read-only --check-only)
    r_fast = subprocess.run(
        [sys.executable, str(WT_ROOT / "scripts" / "preflight.py"), "--fast", "--check-only"],
        cwd=WT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
    )
    assert r_fast.returncode == 0, f"preflight --fast failed:\n{r_fast.stdout}\n{r_fast.stderr}"
    assert "PRAGMA quick_check=ok" in r_fast.stdout, r_fast.stdout
    assert "OpenAPI" in r_fast.stdout, r_fast.stdout
    assert "[PREFLIGHT OK]" in r_fast.stdout, r_fast.stdout




