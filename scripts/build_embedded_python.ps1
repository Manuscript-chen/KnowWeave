param(
    [string]$OutDir = "",
    [string]$CacheDir = "",
    [string]$PythonVersion = "3.13.3",
    [string]$StandaloneRelease = "20250409",
    [string]$PythonArchiveUrl = "",
    [string]$PythonArchiveSha256 = "",
    [string]$LocalArchive = "",
    [string]$PipIndexUrl = "",
    [switch]$KeepPip,
    [switch]$ForceRebuild
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = (Resolve-Path (Join-Path $ScriptDir "..")).Path
if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path $RootDir "runtime\python"
}
if ([string]::IsNullOrWhiteSpace($CacheDir)) {
    $CacheDir = if ($env:KW_PYTHON_CACHE_DIR) { $env:KW_PYTHON_CACHE_DIR } else { Join-Path $RootDir ".cache\embedded-python" }
}

$ReqFile = Join-Path $RootDir "backend\requirements-runtime.txt"
if (-not (Test-Path $ReqFile)) {
    throw "Missing runtime requirements file: $ReqFile"
}

$ArchiveName = "cpython-$PythonVersion+$StandaloneRelease-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
if ([string]::IsNullOrWhiteSpace($PythonArchiveUrl)) {
    $EscTag = [uri]::EscapeDataString($StandaloneRelease)
    $EscName = [uri]::EscapeDataString($ArchiveName)
    $PythonArchiveUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/$EscTag/$EscName"
}

New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null
$ArchivePath = if (-not [string]::IsNullOrWhiteSpace($LocalArchive)) { $LocalArchive } else { Join-Path $CacheDir $ArchiveName }

if (-not (Test-Path $ArchivePath)) {
    Write-Host "[1/4] Downloading python-build-standalone $PythonVersion ($StandaloneRelease)..."
    Write-Host "      URL: $PythonArchiveUrl"
    Invoke-WebRequest -Uri $PythonArchiveUrl -OutFile $ArchivePath -UseBasicParsing
} else {
    Write-Host "[1/4] Reusing cached standalone Python archive: $ArchivePath"
}

if (-not [string]::IsNullOrWhiteSpace($PythonArchiveSha256)) {
    $actualHash = (Get-FileHash -Algorithm SHA256 -Path $ArchivePath).Hash.ToLowerInvariant()
    $expectedHash = $PythonArchiveSha256.Trim().ToLowerInvariant()
    if ($actualHash -ne $expectedHash) {
        Remove-Item -Force -ErrorAction SilentlyContinue $ArchivePath
        throw "SHA-256 mismatch for $ArchivePath (expected $expectedHash, got $actualHash)"
    }
    Write-Host "      SHA-256 verified: $actualHash"
}

$OutPyExe = Join-Path $OutDir "python.exe"
$MarkerFile = Join-Path $OutDir ".kw-runtime-stamp.json"
$ReqHash = (Get-FileHash -Algorithm SHA256 -Path $ReqFile).Hash.ToLowerInvariant()

if ((-not $ForceRebuild) -and (Test-Path $OutPyExe) -and (Test-Path $MarkerFile)) {
    try {
        $stamp = Get-Content -Raw -Path $MarkerFile | ConvertFrom-Json
        if ($stamp.python_version -eq $PythonVersion -and $stamp.req_sha256 -eq $ReqHash) {
            Write-Host "[OK] Reusing up-to-date embedded Python runtime at $OutDir"
            exit 0
        }
    } catch {}
}

$StageRoot = Join-Path $env:TEMP ("kw_py_stage_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $StageRoot | Out-Null

try {
    Write-Host "[2/4] Extracting standalone CPython $PythonVersion..."
    & tar -xzf $ArchivePath -C $StageRoot
    if ($LASTEXITCODE -ne 0) { throw "tar extraction failed with exit code $LASTEXITCODE" }

    $ExtractedPyDir = Join-Path $StageRoot "python"
    $StagePyExe = Join-Path $ExtractedPyDir "python.exe"
    if (-not (Test-Path $StagePyExe)) {
        throw "Expected python.exe inside extracted archive at $StagePyExe"
    }

    Write-Host "[3/4] Installing KnowWeave runtime dependencies (backend/requirements-runtime.txt)..."
    $env:PYTHONUTF8 = "1"
    $env:PYTHONNOUSERSITE = "1"
    $pipArgs = @("-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "-r", $ReqFile)
    if (-not [string]::IsNullOrWhiteSpace($PipIndexUrl)) {
        $pipArgs += @("-i", $PipIndexUrl)
    }
    & $StagePyExe @pipArgs
    if ($LASTEXITCODE -ne 0) {
        if ([string]::IsNullOrWhiteSpace($PipIndexUrl)) {
            Write-Host "      Primary PyPI install failed; retrying with Tsinghua mirror..."
            $mirrorArgs = @("-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", "-r", $ReqFile)
            & $StagePyExe @mirrorArgs
            if ($LASTEXITCODE -ne 0) { throw "pip install failed with exit code $LASTEXITCODE" }
        } else {
            throw "pip install failed with exit code $LASTEXITCODE"
        }
    }

    Write-Host "[4/4] Pruning caches, test suites, GUI stdlib, and debug symbols..."
    $pruneDirs = @(
        "Lib\test",
        "Lib\tkinter",
        "Lib\idlelib",
        "Lib\turtledemo",
        "Lib\ensurepip",
        "tcl",
        "Doc",
        "include",
        "libs"
    )
    if (-not $KeepPip) {
        $pruneDirs += @("Lib\site-packages\pip", "Lib\site-packages\setuptools", "Lib\site-packages\wheel")
    }
    foreach ($rel in $pruneDirs) {
        $p = Join-Path $ExtractedPyDir $rel
        if (Test-Path $p) { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $p }
    }
    Get-ChildItem -Path $ExtractedPyDir -Recurse -Directory -Force -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -in @("__pycache__", "tests", "test", "testing") -and $_.FullName -match "site-packages"
    } | ForEach-Object {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $_.FullName
    }
    Get-ChildItem -Path $ExtractedPyDir -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object {
        $_.Extension -in @(".pyc", ".pyo", ".pdb", ".lib", ".a")
    } | ForEach-Object {
        Remove-Item -Force -ErrorAction SilentlyContinue $_.FullName
    }

    # Quick import smoke test on the pruned runtime
    & $StagePyExe -I -c "import fastapi, uvicorn, pydantic, httpx, numpy, sympy, cryptography, yaml; print('runtime-ok')"
    if ($LASTEXITCODE -ne 0) { throw "Pruned embedded Python smoke test failed!" }

    $StampPayload = @{
        python_version = $PythonVersion
        standalone_release = $StandaloneRelease
        req_sha256 = $ReqHash
        built_at = (Get-Date).ToUniversalTime().ToString("o")
    } | ConvertTo-Json -Depth 3
    Set-Content -Path (Join-Path $ExtractedPyDir ".kw-runtime-stamp.json") -Value $StampPayload -Encoding UTF8

    if (Test-Path $OutDir) { Remove-Item -Recurse -Force $OutDir }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $OutDir) | Out-Null
    Move-Item -Path $ExtractedPyDir -Destination $OutDir

    $totalBytes = (Get-ChildItem -Path $OutDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
    $totalMb = [math]::Round($totalBytes / 1MB, 2)
    Write-Host "[OK] Built embedded Python $PythonVersion runtime -> $OutDir ($totalMb MB uncompressed)"
}
finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $StageRoot
}
