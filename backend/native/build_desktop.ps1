param(
    [string]$WebView2Version = "1.0.2903.40",
    [switch]$DebugBuild,
    [switch]$DownloadOnly
)

$ErrorActionPreference = "Stop"

$NativeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = (Resolve-Path (Join-Path $NativeDir "..\..")).Path
$Wv2Dir = Join-Path $NativeDir "webview2"
$CoreDll = Join-Path $Wv2Dir "Microsoft.Web.WebView2.Core.dll"
$WinFormsDll = Join-Path $Wv2Dir "Microsoft.Web.WebView2.WinForms.dll"
$LoaderDll = Join-Path $Wv2Dir "WebView2Loader.dll"

# 1) 自动准备官方 Microsoft.Web.WebView2 精简依赖（约 808 KB，仅需首次联网拉取）
if (-not ((Test-Path $CoreDll) -and (Test-Path $WinFormsDll) -and (Test-Path $LoaderDll))) {
    New-Item -ItemType Directory -Force -Path $Wv2Dir | Out-Null
    $nupkgUrl = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$WebView2Version/microsoft.web.webview2.$WebView2Version.nupkg"
    $tmpZip = Join-Path $env:TEMP "knowweave_webview2_$WebView2Version.zip"
    Write-Host "[1/2] Downloading Microsoft.Web.WebView2 $WebView2Version from NuGet..."
    Invoke-WebRequest -Uri $nupkgUrl -OutFile $tmpZip -UseBasicParsing
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($tmpZip)
    try {
        $map = @{
            "lib/net462/Microsoft.Web.WebView2.Core.dll" = $CoreDll
            "lib/net462/Microsoft.Web.WebView2.WinForms.dll" = $WinFormsDll
            "runtimes/win-x64/native/WebView2Loader.dll" = $LoaderDll
        }
        foreach ($kv in $map.GetEnumerator()) {
            $entry = $zip.GetEntry($kv.Key)
            if (-not $entry) {
                throw "Missing entry $($kv.Key) inside Microsoft.Web.WebView2 $WebView2Version nupkg"
            }
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $kv.Value, $true)
        }
    }
    finally {
        $zip.Dispose()
        Remove-Item -Force -ErrorAction SilentlyContinue $tmpZip
    }
    Write-Host "[1/2] Extracted WebView2 SDK binaries -> $Wv2Dir"
}
else {
    Write-Host "[1/2] Reusing cached WebView2 SDK binaries in $Wv2Dir"
}

if ($DownloadOnly) {
    Write-Host "[OK] WebView2 SDK binaries ready in $Wv2Dir (DownloadOnly)"
    exit 0
}

# 2) 使用 Windows 内置 .NET Framework 4.x csc.exe 编译独立桌面壳
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    throw "Could not find .NET Framework C# compiler: $csc"
}

$src = Join-Path $NativeDir "launcher.cs"
$ico = Join-Path $NativeDir "knowweave.ico"
$manifest = Join-Path $NativeDir "app.manifest"
$outExe = Join-Path $RootDir "知络 KnowWeave.exe"

$argsList = @(
    "/nologo",
    "/utf8output",
    "/target:winexe",
    "/platform:x64",
    "/win32icon:$ico",
    "/win32manifest:$manifest",
    "/out:$outExe",
    "/r:System.dll",
    "/r:System.Core.dll",
    "/r:System.Drawing.dll",
    "/r:System.Windows.Forms.dll",
    "/r:System.Web.Extensions.dll",
    "/r:$CoreDll",
    "/r:$WinFormsDll",
    # 内嵌 WebView2 依赖：启动时按字节加载，不受目录完整性标签 / 网络位置限制（0x80131515）影响
    "/resource:$CoreDll,kw.Microsoft.Web.WebView2.Core.dll",
    "/resource:$WinFormsDll,kw.Microsoft.Web.WebView2.WinForms.dll",
    "/resource:$LoaderDll,kw.WebView2Loader.dll"
)
if ($DebugBuild) {
    $argsList += @("/debug+", "/define:DEBUG")
}
else {
    $argsList += @("/optimize+")
}
$argsList += $src

Write-Host "[2/2] Compiling $src -> $outExe ..."
& $csc @argsList
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

# 3) 写入同名 .exe.config。注意：不要再配置 <probing privatePath>——若 CLR 通过探测找到文件但因安全区域拒绝加载，
#    会直接抛出 FileLoadException 而不触发 AssemblyResolve，导致内嵌/按字节加载的兜底逻辑失效。
$cfgPath = "$outExe.config"
$cfgXml = @'
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true"/>
  </runtime>
</configuration>
'@
Set-Content -Path $cfgPath -Value $cfgXml -Encoding UTF8

# 4) 通知 Windows 资源管理器刷新图标缓存，避免桌面对同名 exe 继续显示旧图标
try {
    Add-Type -Namespace KwShell -Name Notify -MemberDefinition @'
        [System.Runtime.InteropServices.DllImport("shell32.dll")]
        public static extern void SHChangeNotify(int wEventId, uint uFlags, System.IntPtr dwItem1, System.IntPtr dwItem2);
'@ -ErrorAction SilentlyContinue
    [KwShell.Notify]::SHChangeNotify(0x08000000, 0x0000, [System.IntPtr]::Zero, [System.IntPtr]::Zero)
} catch {}

$fi = Get-Item $outExe
$fv = $fi.VersionInfo.FileVersion
Write-Host ("[OK] Built Desktop App: {0} (v{1}, {2} bytes, {3})" -f $fi.FullName, $fv, $fi.Length, $fi.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss zzz"))
