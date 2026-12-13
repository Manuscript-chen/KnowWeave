param(
    [switch]$NativeArch,
    [switch]$SkipVerify
)

$ErrorActionPreference = "Stop"

$NativeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = (Resolve-Path (Join-Path $NativeDir "..\..")).Path
$SrcCpp = Join-Path $NativeDir "kw_accel.cpp"
$OutDll = Join-Path $NativeDir "kw_accel.dll"
$TmpDll = Join-Path $NativeDir "kw_accel.new.dll"

# 1) 自动定位 g++ 编译器
$gpp = $null
$cmd = Get-Command g++ -ErrorAction SilentlyContinue
if ($cmd) {
    $gpp = $cmd.Source
} else {
    foreach ($cand in @(
        "D:\mingw64\bin\g++.exe",
        "C:\mingw64\bin\g++.exe",
        "C:\msys64\mingw64\bin\g++.exe",
        "C:\msys64\ucrt64\bin\g++.exe"
    )) {
        if (Test-Path $cand) { $gpp = $cand; break }
    }
}
if (-not $gpp) {
    throw "未找到 MinGW g++ 编译器，请将 g++ 加入 PATH 或安装 MinGW-w64。"
}

# 2) 使用便携 x86-64 SSE4.2 + IEEE-754 数值安全参数编译（避免 -march=native 在旧 CPU 触发 SIGILL）
$archFlags = if ($NativeArch) { @("-march=native") } else { @("-march=x86-64", "-msse4.2") }
$flags = @(
    "-O3",
    "-ftree-vectorize",
    "-fno-math-errno",
    "-shared",
    "-std=c++17",
    "-Wall",
    "-Wextra",
    "-static",
    "-static-libgcc",
    "-static-libstdc++"
) + $archFlags + @("-o", $TmpDll, $SrcCpp)

Write-Host "[1/2] Compiling $SrcCpp via $gpp ($($archFlags -join ' ')) ..."
& $gpp @flags
if ($LASTEXITCODE -ne 0) {
    Remove-Item -Force -ErrorAction SilentlyContinue $TmpDll
    exit $LASTEXITCODE
}

Move-Item -Force $TmpDll $OutDll
$fi = Get-Item $OutDll
Write-Host ("[OK] Built C++ Accel DLL: {0} ({1} bytes, {2})" -f $fi.FullName, $fi.Length, $fi.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss zzz"))

# 3) 自动通过项目虚拟环境验证 ctypes 加载、ABI 版本与数值精度
if (-not $SkipVerify) {
    $py = Join-Path $RootDir "backend\.venv\Scripts\python.exe"
    if (Test-Path $py) {
        Write-Host "[2/2] Verifying kw_accel.dll via Python ctypes & benchmark..."
        $env:PYTHONPATH = Join-Path $RootDir "backend"
        & $py -c "import numpy as np; from app import accel; assert accel.is_native_loaded(), accel._load_error; assert accel.native_abi_version() >= 2; b = accel.benchmark(1000, 128); print('ABI=' + str(b['abi_version']), 'cos_ms=' + str(b['kernel_ms']), 'speedup=' + str(b['speedup_vs_py']) + 'x', 'tok_ms=' + str(b['token_scan_ms']), 'tok_speedup=' + str(b['token_speedup_vs_py']) + 'x')"
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[2/2] Skipped Python verification (.venv not found at $py)"
    }
}
