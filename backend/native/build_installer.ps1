param(
    [string]$Version = "",
    [switch]$SkipDesktopBuild,
    [switch]$BundlePython,
    [string]$RuntimePythonDir = "",
    [switch]$UseLegacyCSharpInstaller,
    [switch]$SkipPortableZip
)

$ErrorActionPreference = "Stop"

$NativeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = (Resolve-Path (Join-Path $NativeDir "..\..")).Path
$DistDir = Join-Path $RootDir "dist"

if ([string]::IsNullOrWhiteSpace($Version)) {
    $verJsonPath = Join-Path $RootDir "version.json"
    if (Test-Path $verJsonPath) {
        $Version = [string]((Get-Content -Raw -Path $verJsonPath | ConvertFrom-Json).version)
    } else {
        $Version = "0.4.0"
    }
}

$StageRoot = Join-Path $env:TEMP ("kw_installer_stage_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$StageAppDir = Join-Path $StageRoot "KnowWeave"
$PayloadZip = Join-Path $env:TEMP ("kw_payload_" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".zip")

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
New-Item -ItemType Directory -Force -Path $StageAppDir | Out-Null

function Find-InnoSetupCompiler {
    $cmd = Get-Command "iscc.exe" -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    foreach ($c in $candidates) {
        if (-not [string]::IsNullOrWhiteSpace($c) -and (Test-Path $c)) { return $c }
    }
    return $null
}

try {
    # 1) 编译最新桌面壳
    if (-not $SkipDesktopBuild) {
        Write-Host "[1/5] Building latest desktop executables (v$Version)..."
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $NativeDir "build_desktop.ps1")
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[1/5] Reusing already-built v$Version desktop executables..."
    }

    # 2) 按需准备独立嵌入式 Python 3.13 运行时
    $ResolvedRuntimeDir = ""
    if (-not [string]::IsNullOrWhiteSpace($RuntimePythonDir)) {
        if (-not (Test-Path (Join-Path $RuntimePythonDir "python.exe"))) {
            throw "RuntimePythonDir does not contain python.exe: $RuntimePythonDir"
        }
        $ResolvedRuntimeDir = (Resolve-Path $RuntimePythonDir).Path
    } elseif ($BundlePython) {
        $DefaultRt = Join-Path $RootDir "runtime\python"
        Write-Host "[2/5] Preparing bundled standalone Python 3.13 runtime -> $DefaultRt ..."
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RootDir "scripts\build_embedded_python.ps1") -OutDir $DefaultRt
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        $ResolvedRuntimeDir = $DefaultRt
    } else {
        Write-Host "[2/5] Skipping embedded Python runtime (pass -BundlePython or -RuntimePythonDir to bundle zero-dependency Python 3.13)"
    }

    # 3) 组装纯净应用分发目录（排除用户私有 data/vault、.venv、构建源码脚本与缓存）
    Write-Host "[3/5] Staging clean KnowWeave v$Version distribution payload..."
    $rootFiles = @(
        "知络 KnowWeave.exe",
        "知络 KnowWeave.exe.config",
        "start.bat",
        "start_lan.bat",
        "README.md",
        "CHANGELOG.md",
        "version.json"
    )
    foreach ($f in $rootFiles) {
        $src = Join-Path $RootDir $f
        if (Test-Path $src) {
            Copy-Item -Path $src -Destination (Join-Path $StageAppDir $f) -Force
        }
    }

    $PrivateBackendData = [System.IO.Path]::GetFullPath((Join-Path $RootDir "backend\data"))
    $PrivateBackendVault = [System.IO.Path]::GetFullPath((Join-Path $RootDir "backend\vault"))

    function Copy-FilteredTree($srcDir, $dstDir) {
        if (-not (Test-Path $srcDir)) { return }
        New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
        Get-ChildItem -Path $srcDir -Force | ForEach-Object {
            $name = $_.Name
            $low = $name.ToLowerInvariant()
            $fullResolved = [System.IO.Path]::GetFullPath($_.FullName)
            if ($fullResolved -eq $PrivateBackendData -or $fullResolved -eq $PrivateBackendVault) {
                return
            }
            if ($name -in @("__pycache__", ".pytest_cache", ".pytest_tmp", ".git", ".scratch", "node_modules", ".venv", "tests", ".cache")) {
                return
            }
            if (
                $low -eq ".env" -or $low.StartsWith(".env.") -or $low -eq "secrets.json" -or $low -eq "secrets.dpapi" -or
                $low.EndsWith(".pyc") -or $low.EndsWith(".pyo") -or
                $low.Contains(".sqlite") -or $low.EndsWith(".db") -or
                $low.EndsWith(".pem") -or $low.EndsWith(".key") -or
                $low.EndsWith(".jks") -or $low.EndsWith(".keystore")
            ) {
                return
            }
            $target = Join-Path $dstDir $name
            if ($_.PSIsContainer) {
                Copy-FilteredTree $_.FullName $target
            } else {
                Copy-Item -Path $_.FullName -Destination $target -Force
            }
        }
    }

    Copy-FilteredTree (Join-Path $RootDir "frontend") (Join-Path $StageAppDir "frontend")
    Copy-FilteredTree (Join-Path $RootDir "backend\app") (Join-Path $StageAppDir "backend\app")
    Copy-FilteredTree (Join-Path $RootDir "knowweave-content-packs") (Join-Path $StageAppDir "knowweave-content-packs")

    foreach ($reqRel in @("frontend\index.html", "backend\app\main.py", "backend\app\vault\store.py", "backend\app\vault\importer.py", "backend\app\vault\curator_ops.py")) {
        if (-not (Test-Path (Join-Path $StageAppDir $reqRel))) {
            throw "Release payload sanity check failed: missing required file $reqRel"
        }
    }

    # 仅保留运行必需的 native 二进制与图标（不把 .cs/.ps1/.cpp/.bat/webview2 开发源码打进发布包）
    $StageNativeDir = Join-Path $StageAppDir "backend\native"
    New-Item -ItemType Directory -Force -Path $StageNativeDir | Out-Null
    foreach ($nf in @("kw_accel.dll", "knowweave.ico")) {
        $srcN = Join-Path $NativeDir $nf
        if (Test-Path $srcN) {
            Copy-Item -Path $srcN -Destination (Join-Path $StageNativeDir $nf) -Force
        }
    }

    foreach ($rf in @("requirements-runtime.txt", "requirements.txt")) {
        $srcR = Join-Path $RootDir ("backend\" + $rf)
        if (Test-Path $srcR) {
            Copy-Item -Path $srcR -Destination (Join-Path $StageAppDir ("backend\" + $rf)) -Force
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($ResolvedRuntimeDir)) {
        Write-Host "      Copying bundled Python runtime into payload -> runtime\python..."
        Copy-FilteredTree $ResolvedRuntimeDir (Join-Path $StageAppDir "runtime\python")
    }

    # 4) 产出绿色免安装便携包 (.zip)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $PortableZip = Join-Path $DistDir ("KnowWeave-$Version-windows-x86_64-portable.zip")
    if (-not $SkipPortableZip) {
        Write-Host "[4/5] Building portable archive -> $PortableZip ..."
        if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }
        [System.IO.Compression.ZipFile]::CreateFromDirectory($StageRoot, $PortableZip, [System.IO.Compression.CompressionLevel]::Optimal, $false)
    } else {
        Write-Host "[4/5] Skipping portable archive (-SkipPortableZip)"
    }

    # 5) 产出 Windows 免 UAC 安装器 (.exe)：优先 Inno Setup 6 (LZMA2/ultra64)，无 ISCC 时自动回退 C# 安装器
    $outSetup = Join-Path $DistDir ("KnowWeave-Setup-$Version-win64.exe")
    $issPath = Join-Path $RootDir "packaging\windows\installer.iss"
    $iscc = if (-not $UseLegacyCSharpInstaller) { Find-InnoSetupCompiler } else { $null }

    if ($iscc -and (Test-Path $issPath)) {
        Write-Host "[5/5] Building Inno Setup 6 installer (LZMA2/ultra64, per-user) -> $outSetup ..."
        & $iscc "/DMyAppVersion=$Version" "/DSourceDir=$StageAppDir" "/DOutDir=$DistDir" $issPath
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[5/5] Building standalone C# Windows Setup installer -> $outSetup ..."
        if (Test-Path $PayloadZip) { Remove-Item -Force $PayloadZip }
        [System.IO.Compression.ZipFile]::CreateFromDirectory($StageAppDir, $PayloadZip, [System.IO.Compression.CompressionLevel]::Optimal, $false)
        $csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
        if (-not (Test-Path $csc)) { throw "Missing .NET Framework csc.exe at $csc" }
        $instSrc = Join-Path $NativeDir "installer.cs"
        $ico = Join-Path $NativeDir "knowweave.ico"
        $manifest = Join-Path $NativeDir "app.manifest"
        $cscArgs = @(
            "/nologo",
            "/utf8output",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            "/win32icon:$ico",
            "/win32manifest:$manifest",
            "/out:$outSetup",
            "/r:System.dll",
            "/r:System.Core.dll",
            "/r:System.Drawing.dll",
            "/r:System.Windows.Forms.dll",
            "/r:System.IO.Compression.dll",
            "/r:System.IO.Compression.FileSystem.dll",
            "/r:Microsoft.CSharp.dll",
            "/resource:$PayloadZip,kw.payload.zip",
            $instSrc
        )
        & $csc @cscArgs
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }

    # 6) 生成 SHA256SUMS 校验清单并打印产物大小汇总表
    $sumFile = Join-Path $DistDir ("SHA256SUMS-$Version.txt")
    $artifacts = Get-ChildItem -Path $DistDir -File | Where-Object {
        $_.Name -notlike "SHA256SUMS*" -and $_.Extension -in @(".exe", ".zip", ".apk", ".json", ".sig")
    } | Sort-Object Name
    $sumLines = @()
    Write-Host ""
    Write-Host "=== Release Artifact Summary (v$Version) ==="
    foreach ($a in $artifacts) {
        $h = (Get-FileHash -Algorithm SHA256 -Path $a.FullName).Hash.ToLowerInvariant()
        $sumLines += "$h  $($a.Name)"
        $mb = [math]::Round($a.Length / 1MB, 2)
        Write-Host ("  {0,-48} {1,8} MB  sha256:{2}..." -f $a.Name, $mb, $h.Substring(0, 12))
    }
    Set-Content -Path $sumFile -Value ($sumLines -join "`n") -Encoding ASCII
    Write-Host ("[OK] SHA256SUMS written -> {0}" -f $sumFile)
}
finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $StageRoot
    Remove-Item -Force -ErrorAction SilentlyContinue $PayloadZip
}
