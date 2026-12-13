param(
    [string]$Version = "0.4.0",
    [switch]$SkipDesktopBuild
)

$ErrorActionPreference = "Stop"

$NativeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = (Resolve-Path (Join-Path $NativeDir "..\..")).Path
$DistDir = Join-Path $RootDir "dist"
$StageDir = Join-Path $env:TEMP ("kw_installer_stage_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$PayloadZip = Join-Path $env:TEMP ("kw_payload_" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".zip")

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

try {
    # 1) 先确保桌面主程序与悬浮窗已使用最新图标和版本号重新编译（可通过 -SkipDesktopBuild 跳过）
    if (-not $SkipDesktopBuild) {
        Write-Host "[1/4] Building latest desktop executables..."
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $NativeDir "build_desktop.ps1")
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[1/4] Reusing already-built v$Version desktop executables..."
    }

    # 2) 组装纯净应用分发目录（排除用户私有 backend\data、.venv、__pycache__、测试与缓存）
    Write-Host "[2/4] Staging clean KnowWeave v$Version distribution payload..."
    $rootFiles = @(
        "知络 KnowWeave.exe",
        "知络 KnowWeave.exe.config",
        "start.bat",
        "start_lan.bat",
        "README.md"
    )
    foreach ($f in $rootFiles) {
        $src = Join-Path $RootDir $f
        if (Test-Path $src) {
            Copy-Item -Path $src -Destination (Join-Path $StageDir $f) -Force
        }
    }

    function Copy-FilteredTree($srcDir, $dstDir) {
        if (-not (Test-Path $srcDir)) { return }
        New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
        Get-ChildItem -Path $srcDir -Force | ForEach-Object {
            $name = $_.Name
            $low = $name.ToLowerInvariant()
            if ($name -in @("__pycache__", ".pytest_cache", ".pytest_tmp", ".git", ".scratch", "node_modules", ".venv", "data", "vault", "tests")) {
                return
            }
            if (
                $low -eq ".env" -or $low.StartsWith(".env.") -or $low -eq "secrets.json" -or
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

    Copy-FilteredTree (Join-Path $RootDir "frontend") (Join-Path $StageDir "frontend")
    Copy-FilteredTree (Join-Path $RootDir "backend\app") (Join-Path $StageDir "backend\app")
    Copy-FilteredTree (Join-Path $RootDir "backend\native") (Join-Path $StageDir "backend\native")
    Copy-FilteredTree (Join-Path $RootDir "knowweave-content-packs") (Join-Path $StageDir "knowweave-content-packs")
    if (Test-Path (Join-Path $RootDir "backend\requirements.txt")) {
        Copy-Item (Join-Path $RootDir "backend\requirements.txt") (Join-Path $StageDir "backend\requirements.txt") -Force
    }

    # 3) 打包压缩载荷 ZIP
    Write-Host "[3/4] Compressing installer payload..."
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path $PayloadZip) { Remove-Item -Force $PayloadZip }
    [System.IO.Compression.ZipFile]::CreateFromDirectory($StageDir, $PayloadZip, [System.IO.Compression.CompressionLevel]::Optimal, $false)
    $zipMb = [math]::Round((Get-Item $PayloadZip).Length / 1MB, 2)
    Write-Host "      Payload ZIP size: $zipMb MB"

    # 4) 编译单文件 Windows 安装向导 EXE（内嵌 knowweave.ico、0.4.0.0 版本信息与 payload.zip）
    $csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    if (-not (Test-Path $csc)) { throw "Missing .NET Framework csc.exe at $csc" }

    $instSrc = Join-Path $NativeDir "installer.cs"
    $ico = Join-Path $NativeDir "knowweave.ico"
    $outSetup = Join-Path $DistDir ("KnowWeave-Setup-$Version-win64.exe")

    Write-Host "[4/4] Compiling standalone Windows Setup installer -> $outSetup ..."
    $cscArgs = @(
        "/nologo",
        "/utf8output",
        "/target:winexe",
        "/platform:x64",
        "/optimize+",
        "/win32icon:$ico",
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

    $fi = Get-Item $outSetup
    Write-Host ("[OK] Built Windows Installer: {0} (v{1}, {2} MB)" -f $fi.FullName, $fi.VersionInfo.FileVersion, [math]::Round($fi.Length / 1MB, 2))
}
finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $StageDir
    Remove-Item -Force -ErrorAction SilentlyContinue $PayloadZip
}
