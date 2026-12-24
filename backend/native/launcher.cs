using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("知络 KnowWeave")]
[assembly: AssemblyDescription("知络 KnowWeave AI 嵌入式学习与知识库工作台")]
[assembly: AssemblyConfiguration("")]
[assembly: AssemblyCompany("KnowWeave")]
[assembly: AssemblyProduct("知络 KnowWeave")]
[assembly: AssemblyCopyright("Copyright © 2026 KnowWeave")]
[assembly: AssemblyVersion("0.4.1.0")]
[assembly: AssemblyFileVersion("0.4.1.0")]
[assembly: AssemblyInformationalVersion("0.4.1")]

namespace KnowWeaveLauncher
{
    internal sealed class ShellOptions
    {
        public int Port = 8765;
        public string ExplicitUrl = null;
        public bool DevTools = false;
        public bool SingleInstance = true;
        public bool ManageBackend = true;
        public bool AllowLan = false;
        public string ProfileSuffix = "";

        private static readonly Regex ProfilePattern = new Regex("^[A-Za-z0-9_-]{1,32}$", RegexOptions.Compiled);

        public static string SanitizeProfileSuffix(string raw)
        {
            if (string.IsNullOrWhiteSpace(raw)) return "";
            string clean = raw.Trim();
            return ProfilePattern.IsMatch(clean) ? clean : "";
        }

        public static bool IsAllowedExternalUrl(string uriStr)
        {
            if (string.IsNullOrWhiteSpace(uriStr)) return false;
            Uri u;
            if (!Uri.TryCreate(uriStr.Trim(), UriKind.Absolute, out u)) return false;
            if (u.Scheme != Uri.UriSchemeHttp && u.Scheme != Uri.UriSchemeHttps) return false;
            return !string.IsNullOrWhiteSpace(u.Host);
        }

        public static bool IsLoopbackHost(string host)
        {
            if (string.IsNullOrWhiteSpace(host)) return false;
            string clean = host.Trim().TrimStart('[').TrimEnd(']');
            if (string.Equals(clean, "127.0.0.1", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(clean, "localhost", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(clean, "::1", StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
            IPAddress ip;
            return IPAddress.TryParse(clean, out ip) &&
                   (ip.Equals(IPAddress.Loopback) || ip.Equals(IPAddress.IPv6Loopback));
        }

        public static bool IsAllowedLoopbackUrl(string uriStr)
        {
            if (!IsAllowedExternalUrl(uriStr)) return false;
            Uri u;
            if (!Uri.TryCreate(uriStr.Trim(), UriKind.Absolute, out u)) return false;
            if (!string.IsNullOrEmpty(u.UserInfo)) return false;
            return IsLoopbackHost(u.Host);
        }
    }

    internal sealed class WindowStateStore
    {
        public int X = -1;
        public int Y = -1;
        public int Width = 1380;
        public int Height = 880;
        public bool Maximized = false;
        public string Theme = "light";
        public string BgHex = "#EFE9DC";
        public string InkHex = "#5F5447";
        public string LineHex = "#E2DACB";

        public static WindowStateStore Load(string path)
        {
            try
            {
                if (File.Exists(path))
                {
                    var js = new JavaScriptSerializer();
                    var data = js.Deserialize<WindowStateStore>(File.ReadAllText(path));
                    if (data != null)
                    {
                        if (data.Width < 760 || data.Width > 4000) data.Width = 1380;
                        if (data.Height < 520 || data.Height > 2600) data.Height = 880;
                        return data;
                    }
                }
            }
            catch { }
            return new WindowStateStore();
        }

        public void Save(string path)
        {
            try
            {
                var dir = Path.GetDirectoryName(path);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                var js = new JavaScriptSerializer();
                File.WriteAllText(path, js.Serialize(this));
            }
            catch { }
        }
    }

    internal static class NativeWin32
    {
        public const int WM_NCCALCSIZE = 0x0083;
        public const int WM_NCHITTEST = 0x0084;
        public const int WM_NCLBUTTONDOWN = 0x00A1;
        public const int WM_ACTIVATE = 0x0006;
        public const int WM_GETMINMAXINFO = 0x0024;

        public const int HTCAPTION = 2;
        public const int HTLEFT = 10;
        public const int HTRIGHT = 11;
        public const int HTTOP = 12;
        public const int HTTOPLEFT = 13;
        public const int HTTOPRIGHT = 14;
        public const int HTBOTTOM = 15;
        public const int HTBOTTOMLEFT = 16;
        public const int HTBOTTOMRIGHT = 17;

        public const int SM_CXSIZEFRAME = 32;
        public const int SM_CYSIZEFRAME = 33;
        public const int SM_CXPADDEDBORDER = 92;

        public const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;
        public const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
        public const int DWMWA_BORDER_COLOR = 34;
        public const int DWMWCP_ROUND = 2;

        public const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;
        public const int SW_RESTORE = 9;
        public static readonly IntPtr HWND_BROADCAST = new IntPtr(0xFFFF);

        [StructLayout(LayoutKind.Sequential)]
        public struct RECT
        {
            public int Left, Top, Right, Bottom;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct NCCALCSIZE_PARAMS
        {
            public RECT rgrc0;
            public RECT rgrc1;
            public RECT rgrc2;
            public IntPtr lppos;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct MARGINS
        {
            public int cxLeftWidth;
            public int cxRightWidth;
            public int cyTopHeight;
            public int cyBottomHeight;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct JOBOBJECT_BASIC_LIMIT_INFORMATION
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct IO_COUNTERS
        {
            public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
            public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern bool SetDllDirectory(string lpPathName);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern IntPtr LoadLibrary(string lpFileName);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);

        [DllImport("kernel32.dll")]
        public static extern bool SetInformationJobObject(IntPtr hJob, int infoType, ref JOBOBJECT_EXTENDED_LIMIT_INFORMATION lpJobObjectInfo, uint cbJobObjectInfoLength);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool CloseHandle(IntPtr hObject);

        [DllImport("user32.dll")]
        public static extern bool ReleaseCapture();

        [DllImport("user32.dll")]
        public static extern IntPtr SendMessage(IntPtr hWnd, int Msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern uint RegisterWindowMessage(string lpString);

        [DllImport("user32.dll")]
        public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll")]
        public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [DllImport("user32.dll")]
        public static extern bool SetForegroundWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern int GetSystemMetrics(int nIndex);

        [DllImport("user32.dll")]
        public static extern uint GetDpiForSystem();

        [DllImport("advapi32.dll", SetLastError = true)]
        private static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);

        [DllImport("advapi32.dll", SetLastError = true)]
        private static extern bool GetTokenInformation(IntPtr token, int infoClass, IntPtr info, int length, out int returned);

        [DllImport("advapi32.dll")]
        private static extern IntPtr GetSidSubAuthority(IntPtr sid, uint index);

        [DllImport("advapi32.dll")]
        private static extern IntPtr GetSidSubAuthorityCount(IntPtr sid);

        [DllImport("kernel32.dll")]
        private static extern IntPtr GetCurrentProcess();

        /// <summary>当前进程完整性级别 RID：0x1000=Low，0x2000=Medium，0x3000=High；失败返回 -1。</summary>
        public static int GetProcessIntegrityRid()
        {
            IntPtr token = IntPtr.Zero, buf = IntPtr.Zero;
            try
            {
                if (!OpenProcessToken(GetCurrentProcess(), 0x0008 /* TOKEN_QUERY */, out token)) return -1;
                int len;
                GetTokenInformation(token, 25 /* TokenIntegrityLevel */, IntPtr.Zero, 0, out len);
                if (len <= 0) return -1;
                buf = Marshal.AllocHGlobal(len);
                if (!GetTokenInformation(token, 25, buf, len, out len)) return -1;
                IntPtr sid = Marshal.ReadIntPtr(buf);
                int count = Marshal.ReadByte(GetSidSubAuthorityCount(sid));
                return Marshal.ReadInt32(GetSidSubAuthority(sid, (uint)(count - 1)));
            }
            catch { return -1; }
            finally
            {
                if (buf != IntPtr.Zero) Marshal.FreeHGlobal(buf);
                if (token != IntPtr.Zero) CloseHandle(token);
            }
        }

        public static float GetSystemDpiScale()
        {
            try
            {
                uint dpi = GetDpiForSystem();
                if (dpi >= 96 && dpi <= 480) return dpi / 96f;
            }
            catch { }
            try
            {
                using (var g = Graphics.FromHwnd(IntPtr.Zero))
                {
                    if (g.DpiX >= 96f) return g.DpiX / 96f;
                }
            }
            catch { }
            return 1f;
        }

        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        public static extern IntPtr SetProcessDpiAwarenessContext(IntPtr value);

        [DllImport("dwmapi.dll")]
        public static extern int DwmExtendFrameIntoClientArea(IntPtr hWnd, ref MARGINS pMarInset);

        [DllImport("dwmapi.dll")]
        public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

        public static void EnablePerMonitorDpi()
        {
            try
            {
                // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
                SetProcessDpiAwarenessContext(new IntPtr(-4));
            }
            catch
            {
                try { SetProcessDPIAware(); } catch { }
            }
        }

        public static IntPtr CreateKillOnCloseJob()
        {
            IntPtr job = CreateJobObject(IntPtr.Zero, null);
            if (job == IntPtr.Zero) return IntPtr.Zero;
            var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(job, 9, ref info, (uint)Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION)));
            return job;
        }
    }

    internal static class BackendManager
    {
        public static bool IsHealthy(string baseUrl)
        {
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(baseUrl.TrimEnd('/') + "/api/health");
                req.Timeout = 500;
                req.ReadWriteTimeout = 500;
                req.Proxy = null;
                using (var resp = (HttpWebResponse)req.GetResponse())
                {
                    if (resp.StatusCode != HttpStatusCode.OK) return false;
                    using (var st = resp.GetResponseStream())
                    {
                        if (st == null) return false;
                        using (var sr = new StreamReader(st, System.Text.Encoding.UTF8))
                        {
                            string body = sr.ReadToEnd() ?? "";
                            return body.Contains("\"ok\":true") || body.Contains("\"ok\": true");
                        }
                    }
                }
            }
            catch
            {
                return false;
            }
        }

        public static string FindPythonExecutable(string rootDir)
        {
            List<string> skipped;
            string version;
            return FindPythonExecutable(rootDir, false, out version, out skipped);
        }

        public static bool IsWindowsAppsStubPath(string path)
        {
            if (string.IsNullOrWhiteSpace(path)) return false;
            string norm = path.Trim().Trim('"').Replace('/', '\\').ToLowerInvariant();
            return norm.Contains("\\windowsapps\\")
                || norm.EndsWith("\\windowsapps")
                || norm.Contains("\\microsoft\\windowsapps");
        }

        private const uint IO_REPARSE_TAG_APPEXECLINK = 0x8000001B;
        private static readonly IntPtr INVALID_HANDLE_VALUE = new IntPtr(-1);

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct WIN32_FIND_DATA
        {
            public uint dwFileAttributes;
            public System.Runtime.InteropServices.ComTypes.FILETIME ftCreationTime;
            public System.Runtime.InteropServices.ComTypes.FILETIME ftLastAccessTime;
            public System.Runtime.InteropServices.ComTypes.FILETIME ftLastWriteTime;
            public uint nFileSizeHigh;
            public uint nFileSizeLow;
            public uint dwReserved0;
            public uint dwReserved1;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
            public string cFileName;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 14)]
            public string cAlternateFileName;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr FindFirstFile(string lpFileName, out WIN32_FIND_DATA lpFindFileData);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool FindClose(IntPtr hFindFile);

        private static uint TryGetReparseTag(string path)
        {
            WIN32_FIND_DATA data;
            IntPtr h = FindFirstFile(path, out data);
            if (h == INVALID_HANDLE_VALUE) return 0;
            try { return data.dwReserved0; }
            finally { FindClose(h); }
        }

        public static bool IsZeroByteOrAppExecStub(string path)
        {
            try
            {
                var fi = new FileInfo(path);
                if (!fi.Exists) return true;
                if ((fi.Attributes & FileAttributes.ReparsePoint) != 0)
                {
                    // Reject Microsoft Store AppExecLink execution aliases anywhere on disk,
                    // while allowing legitimate NTFS symlinks (e.g., scoop/uv/pyenv) to be verified by ProbeUsablePython.
                    return TryGetReparseTag(path) == IO_REPARSE_TAG_APPEXECLINK;
                }
                return fi.Length == 0;
            }
            catch
            {
                return true;
            }
        }

        private static int ParsePythonDirVersionKey(string dirPath)
        {
            string name = Path.GetFileName(dirPath ?? "") ?? "";
            if (!name.StartsWith("Python3", StringComparison.OrdinalIgnoreCase)) return -1;
            string digits = "";
            for (int i = 7; i < name.Length && char.IsDigit(name[i]); i++) digits += name[i];
            int minor;
            return int.TryParse(digits, out minor) ? minor : -1;
        }

        public static bool ProbeUsablePython(string exePath, out string versionText, out string rejectReason)
        {
            versionText = "";
            rejectReason = "";
            if (string.IsNullOrWhiteSpace(exePath))
            {
                rejectReason = "empty-path";
                return false;
            }
            if (IsWindowsAppsStubPath(exePath))
            {
                rejectReason = "windowsapps-stub";
                return false;
            }
            if (IsZeroByteOrAppExecStub(exePath))
            {
                rejectReason = "zero-byte-or-appexeclink";
                return false;
            }
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = exePath,
                    Arguments = "-c \"import sys; print(str(sys.version_info[0]) + '.' + str(sys.version_info[1]))\"",
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = System.Text.Encoding.UTF8,
                    StandardErrorEncoding = System.Text.Encoding.UTF8,
                };
                using (var p = Process.Start(psi))
                {
                    if (p == null)
                    {
                        rejectReason = "spawn-failed";
                        return false;
                    }
                    var outTask = Task.Run(() => { try { return p.StandardOutput.ReadToEnd(); } catch { return ""; } });
                    var errTask = Task.Run(() => { try { return p.StandardError.ReadToEnd(); } catch { return ""; } });
                    if (!p.WaitForExit(4000))
                    {
                        try { p.Kill(); } catch { }
                        rejectReason = "probe-timeout";
                        return false;
                    }
                    string stdout = (outTask.Wait(1000) ? outTask.Result : "") ?? "";
                    string stderr = (errTask.Wait(1000) ? errTask.Result : "") ?? "";
                    string combinedLower = (stdout + "\n" + stderr).ToLowerInvariant();
                    if (combinedLower.Contains("microsoft store") || combinedLower.Contains("应用商店") || p.ExitCode == 9009)
                    {
                        rejectReason = "microsoft-store-redirect";
                        return false;
                    }
                    if (p.ExitCode != 0)
                    {
                        rejectReason = "exit-code-" + p.ExitCode;
                        return false;
                    }
                    string firstLine = "";
                    foreach (string rawLn in stdout.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
                    {
                        firstLine = rawLn.Trim();
                        break;
                    }
                    string[] parts = firstLine.Split('.');
                    int maj, min;
                    if (parts.Length >= 2 && int.TryParse(parts[0], out maj) && int.TryParse(parts[1], out min))
                    {
                        versionText = maj + "." + min;
                        if (maj == 3 && min >= 10)
                        {
                            return true;
                        }
                        rejectReason = "unsupported-version-" + versionText;
                        return false;
                    }
                    rejectReason = "invalid-version-output";
                    return false;
                }
            }
            catch (Exception ex)
            {
                rejectReason = "probe-exception:" + ex.GetType().Name;
                return false;
            }
        }

        public static string FindPythonExecutable(string rootDir, bool pathOnly, out string versionText, out List<string> skipped)
        {
            string foundVer = "";
            var skippedList = new List<string>();
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            Func<string, bool> tryCandidate = (cand) =>
            {
                if (string.IsNullOrWhiteSpace(cand)) return false;
                string full;
                try { full = Path.GetFullPath(cand.Trim().Trim('"')); }
                catch { return false; }
                if (!seen.Add(full)) return false;
                if (!File.Exists(full)) return false;
                string ver, reason;
                if (ProbeUsablePython(full, out ver, out reason))
                {
                    foundVer = ver;
                    return true;
                }
                skippedList.Add(reason + ":" + full);
                return false;
            };

            string resolved = null;
            if (!pathOnly && !string.IsNullOrWhiteSpace(rootDir))
            {
                string[] localCandidates = new[]
                {
                    Path.Combine(rootDir, @"runtime\python\python.exe"),
                    Path.Combine(rootDir, @"backend\.venv\Scripts\python.exe"),
                };
                foreach (string c in localCandidates)
                {
                    if (tryCandidate(c)) { resolved = Path.GetFullPath(c); break; }
                }
            }

            if (resolved == null)
            {
                string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
                foreach (string rawDir in pathEnv.Split(';'))
                {
                    string d = (rawDir ?? "").Trim().Trim('"');
                    if (string.IsNullOrEmpty(d)) continue;
                    try
                    {
                        string cand = Path.Combine(d, "python.exe");
                        if (tryCandidate(cand)) { resolved = Path.GetFullPath(cand); break; }
                    }
                    catch { }
                }
            }

            if (resolved == null && !pathOnly)
            {
                string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                string pyRoot = Path.Combine(localApp, "Programs", "Python");
                if (Directory.Exists(pyRoot))
                {
                    var dirs = new List<string>(Directory.GetDirectories(pyRoot, "Python3*"));
                    dirs.Sort((a, b) => ParsePythonDirVersionKey(b).CompareTo(ParsePythonDirVersionKey(a)));
                    foreach (string sub in dirs)
                    {
                        string cand = Path.Combine(sub, "python.exe");
                        if (tryCandidate(cand)) { resolved = Path.GetFullPath(cand); break; }
                    }
                }
            }

            versionText = foundVer;
            skipped = skippedList;
            return resolved;
        }

        public static bool EnsureRunning(
            string rootDir,
            string baseUrl,
            int port,
            bool allowStart,
            bool allowLan,
            out Process ownedProc,
            out IntPtr jobHandle,
            out string errorMessage)
        {
            ownedProc = null;
            jobHandle = IntPtr.Zero;
            errorMessage = null;

            if (IsHealthy(baseUrl))
            {
                return true;
            }

            if (!allowStart)
            {
                errorMessage = "未检测到已运行的后端服务：" + baseUrl;
                return false;
            }

            string backendDir = Path.Combine(rootDir, "backend");
            string pyExe = FindPythonExecutable(rootDir);
            if (string.IsNullOrEmpty(pyExe) || !Directory.Exists(backendDir))
            {
                errorMessage = "未找到可用的 Python 运行环境：\n" + Path.Combine(rootDir, @"backend\.venv\Scripts\python.exe") +
                               "\n\n请运行安装目录内的环境初始化，或确认本机已安装 Python 3.10+ 并安装 backend\\requirements.txt 依赖。";
                return false;
            }

            string bindHost = allowLan ? "0.0.0.0" : "127.0.0.1";
            string bundledPy = Path.GetFullPath(Path.Combine(rootDir, @"runtime\python\python.exe"));
            string venvPy = Path.GetFullPath(Path.Combine(rootDir, @"backend\.venv\Scripts\python.exe"));
            bool isBundledPy = string.Equals(Path.GetFullPath(pyExe), bundledPy, StringComparison.OrdinalIgnoreCase);
            bool isVenvPy = string.Equals(Path.GetFullPath(pyExe), venvPy, StringComparison.OrdinalIgnoreCase);

            jobHandle = NativeWin32.CreateKillOnCloseJob();
            var psi = new ProcessStartInfo
            {
                FileName = pyExe,
                Arguments = "-m uvicorn app.main:app --app-dir \"" + backendDir + "\" --host " + bindHost + " --port " + port +
                            " --no-access-log --log-level warning",
                WorkingDirectory = rootDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = System.Text.Encoding.UTF8,
                StandardErrorEncoding = System.Text.Encoding.UTF8,
            };
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            psi.EnvironmentVariables["KW_APP_ROOT"] = rootDir;
            psi.EnvironmentVariables["KW_PYTHON_MODE"] = isBundledPy ? "bundled" : (isVenvPy ? "venv" : "system");
            if (isBundledPy)
            {
                psi.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
                if (psi.EnvironmentVariables.ContainsKey("PYTHONPATH")) psi.EnvironmentVariables.Remove("PYTHONPATH");
                if (psi.EnvironmentVariables.ContainsKey("PYTHONHOME")) psi.EnvironmentVariables.Remove("PYTHONHOME");
            }
            // 当应用安装于 Program Files 等受限只读目录时，自动将可写数据与笔记库定向到 %LOCALAPPDATA%\KnowWeave
            if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("KW_DATA")) && !IsDirWritable(Path.Combine(backendDir, "data")))
            {
                string userRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "KnowWeave");
                string userData = Path.Combine(userRoot, "data");
                string userVault = Path.Combine(userRoot, "vault");
                try { Directory.CreateDirectory(userData); Directory.CreateDirectory(userVault); } catch { }
                psi.EnvironmentVariables["KW_DATA"] = userData;
                if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("KW_VAULT")))
                {
                    psi.EnvironmentVariables["KW_VAULT"] = userVault;
                }
            }

            try
            {
                OpenBackendLog();
                ownedProc = Process.Start(psi);
                if (jobHandle != IntPtr.Zero && ownedProc != null)
                {
                    NativeWin32.AssignProcessToJobObject(jobHandle, ownedProc.Handle);
                }
                if (ownedProc != null)
                {
                    ownedProc.OutputDataReceived += (s, e) => AppendBackendLog(e.Data);
                    ownedProc.ErrorDataReceived += (s, e) => AppendBackendLog(e.Data);
                    ownedProc.BeginOutputReadLine();
                    ownedProc.BeginErrorReadLine();
                }
                ShellLog.Write("已启动后端 PID=" + (ownedProc != null ? ownedProc.Id : 0));
            }
            catch (Exception ex)
            {
                if (jobHandle != IntPtr.Zero)
                {
                    NativeWin32.CloseHandle(jobHandle);
                    jobHandle = IntPtr.Zero;
                }
                errorMessage = "启动知络本地服务失败：\n" + ex.Message;
                return false;
            }

            // 冷启动（首次导入 numpy/sympy、初始化数据库）在机械硬盘或杀毒扫描下可能超过 16 秒，放宽到 45 秒
            var sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < 45000)
            {
                if (IsHealthy(baseUrl))
                {
                    ShellLog.Write("后端就绪，用时 " + sw.ElapsedMilliseconds + " ms");
                    return true;
                }
                if (ownedProc != null && ownedProc.HasExited)
                {
                    StopOwned(ref ownedProc, ref jobHandle);
                    errorMessage = "知络本地后端服务意外退出（端口 " + port + "），请检查端口占用或后端依赖。" + LastBackendLines();
                    return false;
                }
                Thread.Sleep(150);
            }

            StopOwned(ref ownedProc, ref jobHandle);
            errorMessage = "知络本地服务启动超时（端口 " + port + "），请检查是否被占用。";
            return false;
        }

        private static bool IsDirWritable(string dirPath)
        {
            try
            {
                Directory.CreateDirectory(dirPath);
                string probe = Path.Combine(dirPath, ".kw_write_probe_" + Guid.NewGuid().ToString("N"));
                File.WriteAllText(probe, "ok");
                File.Delete(probe);
                return true;
            }
            catch
            {
                return false;
            }
        }

        private static readonly object _logLock = new object();
        private static StreamWriter _backendLog;
        private static readonly Queue<string> _tail = new Queue<string>();

        private static void OpenBackendLog()
        {
            lock (_logLock)
            {
                try
                {
                    Directory.CreateDirectory(ShellLog.Dir);
                    _backendLog = new StreamWriter(ShellLog.BackendLogPath, false, new System.Text.UTF8Encoding(false));
                    _backendLog.AutoFlush = true;
                }
                catch { _backendLog = null; }
            }
        }

        private static void AppendBackendLog(string line)
        {
            if (line == null) return;
            lock (_logLock)
            {
                _tail.Enqueue(line);
                while (_tail.Count > 12) _tail.Dequeue();
                try { if (_backendLog != null) _backendLog.WriteLine(line); } catch { }
            }
        }

        private static string LastBackendLines()
        {
            lock (_logLock)
            {
                if (_tail.Count == 0) return "";
                return "\n\n最后输出：\n" + string.Join("\n", _tail.ToArray());
            }
        }

        public static void StopOwned(ref Process ownedProc, ref IntPtr jobHandle)
        {
            try
            {
                if (ownedProc != null && !ownedProc.HasExited)
                {
                    ownedProc.Kill();
                    ownedProc.WaitForExit(1500);
                }
            }
            catch { }
            finally
            {
                if (ownedProc != null)
                {
                    try { ownedProc.Dispose(); } catch { }
                    ownedProc = null;
                }
            }

            if (jobHandle != IntPtr.Zero)
            {
                try { NativeWin32.CloseHandle(jobHandle); } catch { }
                jobHandle = IntPtr.Zero;
            }

            lock (_logLock)
            {
                if (_backendLog != null)
                {
                    try { _backendLog.Dispose(); } catch { }
                    _backendLog = null;
                }
            }
        }
    }

    internal static class WebView2Probe
    {
        public static string GetInstalledVersion()
        {
            try
            {
                return QueryApi();
            }
            catch (Exception ex)
            {
                ShellLog.Write("GetAvailableBrowserVersionString 异常: " + ex);
                return null;
            }
        }

        // 单独方法：程序集加载异常发生在 JIT 该方法时，可被上层 try/catch 捕获
        [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
        private static string QueryApi()
        {
            string ver = CoreWebView2Environment.GetAvailableBrowserVersionString();
            return string.IsNullOrWhiteSpace(ver) ? null : ver.Trim();
        }

        /// <summary>通过注册表检测 Evergreen WebView2 Runtime（系统级或用户级安装）。</summary>
        public static string GetRegistryVersion()
        {
            const string guid = @"{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
            string[] keys =
            {
                @"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\" + guid,
                @"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\EdgeUpdate\Clients\" + guid,
                @"HKEY_CURRENT_USER\Software\Microsoft\EdgeUpdate\Clients\" + guid,
            };
            foreach (var k in keys)
            {
                try
                {
                    var v = Microsoft.Win32.Registry.GetValue(k, "pv", null) as string;
                    if (!string.IsNullOrWhiteSpace(v) && v != "0.0.0.0") return v.Trim();
                }
                catch { }
            }
            return null;
        }
    }

    internal sealed class MissingRuntimeDialog : Form
    {
        public string UserChoice { get; private set; }

        public MissingRuntimeDialog(string detailReason)
        {
            UserChoice = "cancel";
            Text = "知络 KnowWeave · 缺少桌面窗口运行时";
            FormBorderStyle = FormBorderStyle.FixedDialog;
            StartPosition = FormStartPosition.CenterScreen;
            MaximizeBox = false;
            MinimizeBox = false;
            ShowInTaskbar = true;
            ClientSize = new Size(490, 235);
            BackColor = Color.FromArgb(249, 249, 246);
            Font = new Font("Microsoft YaHei UI", 9.5f);

            var title = new Label
            {
                Text = "需要 Microsoft Edge WebView2 运行时",
                Font = new Font("Microsoft YaHei UI", 12f, FontStyle.Bold),
                ForeColor = Color.FromArgb(21, 21, 25),
                Location = new Point(22, 20),
                AutoSize = true,
            };

            var body = new Label
            {
                Text = "知络桌面版使用系统级 WebView2 内嵌窗口呈现，当前电脑未检测到该组件。\n" +
                       "Windows 11 通常自带；Windows 10 点击下方按钮下载安装（约 2 MB 引导包，微软官方免费），安装后重新双击「知络 KnowWeave.exe」即可。\n\n" +
                       "你也可以先临时用系统浏览器打开使用。" +
                       (string.IsNullOrEmpty(detailReason) ? "" : "\n（详情：" + detailReason + "）"),
                ForeColor = Color.FromArgb(88, 92, 104),
                Location = new Point(22, 54),
                Size = new Size(446, 118),
            };

            var btnDownload = new Button
            {
                Text = "下载安装 WebView2 运行时",
                Location = new Point(22, 184),
                Size = new Size(192, 34),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(61, 74, 224),
                ForeColor = Color.White,
                Cursor = Cursors.Hand,
            };
            btnDownload.FlatAppearance.BorderSize = 0;
            btnDownload.Click += (s, e) => { UserChoice = "download"; Close(); };

            var btnBrowser = new Button
            {
                Text = "先用系统浏览器打开",
                Location = new Point(224, 184),
                Size = new Size(150, 34),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.White,
                ForeColor = Color.FromArgb(21, 21, 25),
                Cursor = Cursors.Hand,
            };
            btnBrowser.FlatAppearance.BorderColor = Color.FromArgb(207, 207, 199);
            btnBrowser.Click += (s, e) => { UserChoice = "browser"; Close(); };

            var btnExit = new Button
            {
                Text = "取消",
                Location = new Point(384, 184),
                Size = new Size(84, 34),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.White,
                ForeColor = Color.FromArgb(92, 92, 102),
                Cursor = Cursors.Hand,
            };
            btnExit.FlatAppearance.BorderColor = Color.FromArgb(207, 207, 199);
            btnExit.Click += (s, e) => { UserChoice = "cancel"; Close(); };

            Controls.AddRange(new Control[] { title, body, btnDownload, btnBrowser, btnExit });
        }
    }

    internal sealed class KnowWeaveTitleBar : Control
    {
        private readonly Form _host;
        private int _hoverBtn = 0; // 0=none, 1=min, 2=max, 3=close
        private Color _bgColor = Color.FromArgb(237, 241, 250);
        private Color _inkColor = Color.FromArgb(60, 66, 87);
        private Color _lineColor = Color.FromArgb(220, 226, 240);
        private bool _isDark = false;
        private string _titleText = "知络 KnowWeave";

        public KnowWeaveTitleBar(Form host)
        {
            _host = host;
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
            Dock = DockStyle.Top;
            Height = Scale(30);
            Cursor = Cursors.Default;
        }

        private int Scale(int px)
        {
            float dpi = DeviceDpi > 0 ? DeviceDpi : 96f;
            return (int)Math.Round(px * (dpi / 96f));
        }

        private int BtnWidth { get { return Scale(44); } }

        public void ApplyPalette(Color bg, Color ink, Color line, bool isDark, string titleText = null)
        {
            _bgColor = bg;
            _inkColor = ink;
            _lineColor = line;
            _isDark = isDark;
            if (!string.IsNullOrWhiteSpace(titleText)) _titleText = titleText;
            BackColor = bg;
            Invalidate();
        }

        private Rectangle GetButtonRect(int which)
        {
            int w = BtnWidth;
            int h = Height;
            if (which == 3) return new Rectangle(Width - w, 0, w, h);
            if (which == 2) return new Rectangle(Width - w * 2, 0, w, h);
            if (which == 1) return new Rectangle(Width - w * 3, 0, w, h);
            return Rectangle.Empty;
        }

        private int HitButton(Point pt)
        {
            if (GetButtonRect(3).Contains(pt)) return 3;
            if (GetButtonRect(2).Contains(pt)) return 2;
            if (GetButtonRect(1).Contains(pt)) return 1;
            return 0;
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            int topBorder = Scale(5);
            if (_host.WindowState == FormWindowState.Normal && e.Y <= topBorder)
            {
                int side = Scale(8);
                if (e.X <= side) Cursor = Cursors.SizeNWSE;
                else if (e.X >= Width - side) Cursor = Cursors.SizeNESW;
                else Cursor = Cursors.SizeNS;
            }
            else
            {
                Cursor = Cursors.Default;
            }

            int h = HitButton(e.Location);
            if (h != _hoverBtn)
            {
                _hoverBtn = h;
                Invalidate();
            }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            if (_hoverBtn != 0)
            {
                _hoverBtn = 0;
                Invalidate();
            }
            Cursor = Cursors.Default;
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (e.Button != MouseButtons.Left) return;

            int topBorder = Scale(5);
            if (_host.WindowState == FormWindowState.Normal && e.Y <= topBorder)
            {
                int side = Scale(8);
                int ht = NativeWin32.HTTOP;
                if (e.X <= side) ht = NativeWin32.HTTOPLEFT;
                else if (e.X >= Width - side) ht = NativeWin32.HTTOPRIGHT;
                NativeWin32.ReleaseCapture();
                NativeWin32.SendMessage(_host.Handle, NativeWin32.WM_NCLBUTTONDOWN, new IntPtr(ht), IntPtr.Zero);
                return;
            }

            int btn = HitButton(e.Location);
            if (btn != 0) return;

            if (e.Clicks == 2)
            {
                ToggleMaximize();
                return;
            }

            NativeWin32.ReleaseCapture();
            NativeWin32.SendMessage(_host.Handle, NativeWin32.WM_NCLBUTTONDOWN, new IntPtr(NativeWin32.HTCAPTION), IntPtr.Zero);
        }

        protected override void OnMouseUp(MouseEventArgs e)
        {
            base.OnMouseUp(e);
            if (e.Button != MouseButtons.Left) return;
            int btn = HitButton(e.Location);
            if (btn == 1) _host.WindowState = FormWindowState.Minimized;
            else if (btn == 2) ToggleMaximize();
            else if (btn == 3) _host.Close();
        }

        private void ToggleMaximize()
        {
            _host.WindowState = _host.WindowState == FormWindowState.Maximized
                ? FormWindowState.Normal
                : FormWindowState.Maximized;
            Invalidate();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            using (var bgBrush = new SolidBrush(_bgColor))
            {
                g.FillRectangle(bgBrush, ClientRectangle);
            }

            // 左侧知络三环极简几何图标 + 轻字标题
            int padL = Scale(14);
            float cy = Height / 2f;
            float icoR = Scale(7);
            float cx = padL + icoR;

            using (var pen = new Pen(Color.FromArgb(200, _inkColor), Math.Max(1.1f, Scale(12) / 10f)))
            {
                for (int k = 0; k < 3; k++)
                {
                    var st = g.Save();
                    g.TranslateTransform(cx, cy);
                    g.RotateTransform(k * 60f);
                    g.DrawEllipse(pen, -icoR, -icoR * 0.43f, icoR * 2f, icoR * 0.86f);
                    g.Restore(st);
                }
            }
            using (var dotBrush = new SolidBrush(_inkColor))
            {
                float dr = Scale(16) / 10f;
                g.FillEllipse(dotBrush, cx - dr, cy - dr, dr * 2f, dr * 2f);
            }

            using (var font = new Font("Microsoft YaHei UI", 8.6f, FontStyle.Regular))
            using (var txtBrush = new SolidBrush(Color.FromArgb(215, _inkColor)))
            {
                var sz = g.MeasureString(_titleText, font);
                float tx = cx + icoR + Scale(8);
                float ty = (Height - sz.Height) / 2f + 0.5f;
                g.DrawString(_titleText, font, txtBrush, tx, ty);
            }

            // 右侧 Windows 11 风格最小化 / 最大化 / 关闭按钮
            Color hoverNeutral = _isDark ? Color.FromArgb(26, 255, 255, 255) : Color.FromArgb(18, 20, 24, 38);
            Color closeHoverBg = Color.FromArgb(232, 17, 35);

            for (int i = 1; i <= 3; i++)
            {
                var r = GetButtonRect(i);
                bool hovered = _hoverBtn == i;
                if (hovered)
                {
                    using (var hb = new SolidBrush(i == 3 ? closeHoverBg : hoverNeutral))
                    {
                        g.FillRectangle(hb, r);
                    }
                }

                Color stroke = (i == 3 && hovered) ? Color.White : _inkColor;
                float strokeW = Math.Max(1.05f, Scale(11) / 10f);
                float mx = r.X + r.Width / 2f;
                float my = r.Y + r.Height / 2f;
                float s = Scale(5);

                using (var p = new Pen(stroke, strokeW))
                {
                    p.StartCap = LineCap.Round;
                    p.EndCap = LineCap.Round;
                    if (i == 1)
                    {
                        g.SmoothingMode = SmoothingMode.None;
                        g.DrawLine(p, mx - s, my + 0.5f, mx + s, my + 0.5f);
                        g.SmoothingMode = SmoothingMode.AntiAlias;
                    }
                    else if (i == 2)
                    {
                        g.SmoothingMode = SmoothingMode.None;
                        if (_host.WindowState == FormWindowState.Maximized)
                        {
                            float d = Scale(2);
                            g.DrawRectangle(p, mx - s, my - s + d, s * 2 - d, s * 2 - d);
                            g.DrawLine(p, mx - s + d, my - s, mx + s, my - s);
                            g.DrawLine(p, mx + s, my - s, mx + s, my + s - d);
                        }
                        else
                        {
                            g.DrawRectangle(p, mx - s, my - s, s * 2, s * 2);
                        }
                        g.SmoothingMode = SmoothingMode.AntiAlias;
                    }
                    else if (i == 3)
                    {
                        float cs = Scale(45) / 10f;
                        g.DrawLine(p, mx - cs, my - cs, mx + cs, my + cs);
                        g.DrawLine(p, mx + cs, my - cs, mx - cs, my + cs);
                    }
                }
            }

            // 顶栏与工作区底色画布融为一体，不绘生硬底部分隔横杠
        }
    }

    /// <summary>
    /// Stage 4 锁定版 60fps 启动载入视图：预渲染缓存背景暖光晕 + Stopwatch 真实时钟驱动 +
    /// 与移动端 #kwBootVeil 100% 一致的 5 层知络徽标开场编排（底板浮现 → 三轨依次描边 → 中心双核弹性绽放 → 标题上浮 + 72px 细星环）。
    /// 在 WebView2 导航完成后无缝停表隐藏，零 CPU 卡顿与双重闪屏。
    /// </summary>
    internal sealed class KnowWeaveSplashPanel : Control
    {
        private Color _bg = Color.FromArgb(239, 233, 220);
        private Color _ink = Color.FromArgb(35, 29, 23);
        private Color _inkSub = Color.FromArgb(109, 97, 83);
        private Color _line = Color.FromArgb(207, 195, 174);
        private Color _accent = Color.FromArgb(154, 82, 30);
        private bool _dark;
        private bool _isError;
        private string _title = "知络 KnowWeave";
        private string _status = "正在启动本机知识引擎…";
        private readonly Stopwatch _clock = Stopwatch.StartNew();
        private readonly System.Windows.Forms.Timer _animTimer;
        private Bitmap _bgCache;
        private int _bgCacheW;
        private int _bgCacheH;

        public long ElapsedMs { get { return _clock.ElapsedMilliseconds; } }

        public KnowWeaveSplashPanel()
        {
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
            Dock = DockStyle.Fill;
            _animTimer = new System.Windows.Forms.Timer { Interval = 16 };
            _animTimer.Tick += (s, e) =>
            {
                if (!Visible || _isError) return;
                // 开场 960ms 内重绘居中舞台区域，之后仅重绘 72px 星环局部脏矩形（<0.4ms/帧，稳定 60fps）
                float dpi = DeviceDpi / 96f;
                int cx = Width / 2;
                int cy = (int)Math.Round(Height / 2f - 28f * dpi);
                if (_clock.ElapsedMilliseconds < 980)
                {
                    int rw = (int)Math.Ceiling(420f * dpi);
                    int rh = (int)Math.Ceiling(260f * dpi);
                    Invalidate(new Rectangle(cx - rw / 2, cy - (int)Math.Ceiling(64f * dpi), rw, rh));
                }
                else
                {
                    int rr = (int)Math.Ceiling(44f * dpi);
                    Invalidate(new Rectangle(cx - rr, cy - rr, rr * 2, rr * 2));
                }
            };
            _animTimer.Start();
        }

        private void InvalidateBgCache()
        {
            if (_bgCache != null)
            {
                _bgCache.Dispose();
                _bgCache = null;
            }
            _bgCacheW = 0;
            _bgCacheH = 0;
        }

        private void EnsureBgCache()
        {
            int w = Math.Max(1, Width);
            int h = Math.Max(1, Height);
            if (_bgCache != null && _bgCacheW == w && _bgCacheH == h) return;
            InvalidateBgCache();
            var bmp = new Bitmap(w, h, System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            using (var g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.Clear(_bg);
                float dpi = DeviceDpi / 96f;
                float cx = w / 2f;
                float cy = h / 2f - 28f * dpi;
                float haloR = Math.Min(w, h) * 0.42f;
                if (haloR > 40f)
                {
                    using (var haloPath = new GraphicsPath())
                    {
                        haloPath.AddEllipse(cx - haloR, cy - haloR, haloR * 2f, haloR * 2f);
                        using (var haloBrush = new PathGradientBrush(haloPath))
                        {
                            haloBrush.CenterPoint = new PointF(cx, cy);
                            haloBrush.CenterColor = Color.FromArgb(_dark ? 20 : 15, _accent);
                            haloBrush.SurroundColors = new[] { Color.FromArgb(0, _accent) };
                            g.FillPath(haloBrush, haloPath);
                        }
                    }
                }
            }
            _bgCache = bmp;
            _bgCacheW = w;
            _bgCacheH = h;
        }

        public void ApplyPalette(Color bg, Color ink, Color line, bool dark)
        {
            _dark = dark;
            _bg = bg;
            _ink = dark ? Color.FromArgb(239, 233, 223) : Color.FromArgb(35, 29, 23);
            _inkSub = ink;
            _line = line;
            _accent = dark ? Color.FromArgb(223, 160, 91) : Color.FromArgb(154, 82, 30);
            BackColor = bg;
            InvalidateBgCache();
            Invalidate();
        }

        public void SetStage(string status, bool isError = false)
        {
            _status = string.IsNullOrWhiteSpace(status) ? "正在载入工作台…" : status.Trim();
            _isError = isError;
            if (_isError) _animTimer.Stop();
            Invalidate();
        }

        public void StopAndHide()
        {
            _animTimer.Stop();
            Visible = false;
            InvalidateBgCache();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                if (_animTimer != null)
                {
                    _animTimer.Stop();
                    _animTimer.Dispose();
                }
                InvalidateBgCache();
            }
            base.Dispose(disposing);
        }

        private static float Clamp01(float v) { return v <= 0f ? 0f : (v >= 1f ? 1f : v); }
        private static float EaseOutCubic(float t) { float u = 1f - Clamp01(t); return 1f - u * u * u; }
        private static float EaseCorePop(float t)
        {
            float c = Clamp01(t);
            if (c <= 0f) return 0f;
            if (c >= 1f) return 1f;
            if (c < 0.72f)
            {
                float k = EaseOutCubic(c / 0.72f);
                return k * 1.14f;
            }
            float b = EaseOutCubic((c - 0.72f) / 0.28f);
            return 1.14f - 0.14f * b;
        }

        private static GraphicsPath CreateRoundedRect(RectangleF r, float radius)
        {
            float d = Math.Min(radius * 2f, Math.Min(r.Width, r.Height));
            var path = new GraphicsPath();
            if (d <= 0.1f) { path.AddRectangle(r); return path; }
            path.AddArc(r.X, r.Y, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            EnsureBgCache();
            if (_bgCache != null)
            {
                var clip = e.ClipRectangle;
                if (clip.Width > 0 && clip.Height > 0)
                {
                    g.DrawImage(_bgCache, clip, clip, GraphicsUnit.Pixel);
                }
                else
                {
                    g.DrawImageUnscaled(_bgCache, 0, 0);
                }
            }
            else
            {
                g.Clear(_bg);
            }

            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            float tMs = (float)_clock.Elapsed.TotalMilliseconds;
            float phase = (tMs % 1040f) / 1040f;
            float dpi = DeviceDpi / 96f;
            float cx = Width / 2f;
            float cy = Height / 2f - 28f * dpi;

            // 1. 外圈 72px 细星环（真实墙钟 1040ms/圈，90° 主题色圆弧）
            float ringR = 33f * dpi;
            Color trackCol = _dark ? Color.FromArgb(44, 255, 255, 255) : Color.FromArgb(56, 110, 98, 82);
            Color arcCol = _isError ? (_dark ? Color.FromArgb(248, 113, 113) : Color.FromArgb(176, 73, 63)) : _accent;
            using (var trackPen = new Pen(trackCol, Math.Max(1.3f, 1.5f * dpi)))
            {
                g.DrawEllipse(trackPen, cx - ringR, cy - ringR, ringR * 2f, ringR * 2f);
            }
            if (!_isError)
            {
                using (var arcPen = new Pen(arcCol, Math.Max(1.8f, 2.0f * dpi)) { StartCap = LineCap.Round, EndCap = LineCap.Round })
                {
                    g.DrawArc(arcPen, cx - ringR, cy - ringR, ringR * 2f, ringR * 2f, phase * 360f - 90f, 90f);
                }
            }

            // 2. 分层 5 轨知络徽标开场（与移动端 #kwBootVeil 完全同源）
            // 2a. 底板浮现 (0-480ms: scale 0.90 -> 1.00, opacity 0 -> 1)
            float plateP = EaseOutCubic(tMs / 480f);
            float plateScale = 0.90f + 0.10f * plateP;
            int plateAlpha = Math.Max(0, Math.Min(255, (int)Math.Round(255f * plateP)));
            float boxSz = 40f * dpi * plateScale;
            var badgeRect = new RectangleF(cx - boxSz / 2f, cy - boxSz / 2f, boxSz, boxSz);
            using (var badgePath = CreateRoundedRect(badgeRect, 10f * dpi * plateScale))
            using (var badgeFill = new SolidBrush(Color.FromArgb(plateAlpha, 18, 22, 38)))
            using (var badgeBorder = new Pen(Color.FromArgb(plateAlpha, 45, 53, 82), Math.Max(1.1f, 1.2f * dpi)))
            {
                g.FillPath(badgeFill, badgePath);
                g.DrawPath(badgeBorder, badgePath);
            }

            // 2b. 三条 60° 几何轨道依次描边展开 (100/220/340ms 起, 560ms)
            float orbR = 11.8f * dpi;
            float[] orbDelays = { 100f, 220f, 340f };
            float[] orbAlphas = { 1.0f, 0.92f, 0.92f };
            for (int i = 0; i < 3; i++)
            {
                float op = EaseOutCubic((tMs - orbDelays[i]) / 560f);
                if (op <= 0.005f) continue;
                int oa = Math.Max(0, Math.Min(255, (int)Math.Round(255f * orbAlphas[i] * (0.2f + 0.8f * op))));
                using (var orbPen = new Pen(Color.FromArgb(oa, 244, 246, 251), Math.Max(1.5f, 1.8f * dpi)) { StartCap = LineCap.Round, EndCap = LineCap.Round })
                {
                    var st = g.Save();
                    g.TranslateTransform(cx, cy);
                    g.RotateTransform(i * 60f);
                    float sweep = Math.Max(4f, 360f * op);
                    g.DrawArc(orbPen, -orbR, -orbR * 0.44f, orbR * 2f, orbR * 0.88f, -90f, sweep);
                    g.Restore(st);
                }
            }

            // 2c. 中心双核原位弹性绽放 (520-900ms, 锁定正中心 (cx, cy) 零侧偏)
            float coreT = Clamp01((tMs - 520f) / 380f);
            if (coreT > 0.001f)
            {
                float coreScale = EaseCorePop(coreT);
                int coreAlpha = Math.Max(0, Math.Min(255, (int)Math.Round(255f * Clamp01(coreT / 0.45f))));
                float coreR = 3.6f * dpi * coreScale;
                using (var coreBrush = new SolidBrush(Color.FromArgb(coreAlpha, 91, 108, 242)))
                {
                    g.FillEllipse(coreBrush, cx - coreR, cy - coreR, coreR * 2f, coreR * 2f);
                }
                float dotR = 1.75f * dpi * coreScale;
                using (var dotBrush = new SolidBrush(Color.FromArgb(coreAlpha, 248, 250, 255)))
                {
                    g.FillEllipse(dotBrush, cx - dotR, cy - dotR, dotR * 2f, dotR * 2f);
                }
            }

            // 3. 产品标题与当前阶段文案（同步平滑上浮渐显）
            float titleP = EaseOutCubic((tMs - 110f) / 340f);
            float titleOffset = (1f - titleP) * 6f * dpi;
            int titleAlpha = Math.Max(0, Math.Min(255, (int)Math.Round(255f * titleP)));
            float titleY = cy + ringR + 18f * dpi + titleOffset;
            if (titleAlpha > 2)
            {
                using (var titleFont = new Font("Microsoft YaHei UI", 12f, FontStyle.Bold))
                using (var titleBrush = new SolidBrush(Color.FromArgb(titleAlpha, _ink)))
                using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Near })
                {
                    g.DrawString(_title, titleFont, titleBrush, new RectangleF(cx - 260f * dpi, titleY, 520f * dpi, 30f * dpi), sf);
                }
            }

            float subP = EaseOutCubic((tMs - 190f) / 340f);
            float subOffset = (1f - subP) * 6f * dpi;
            int subAlpha = Math.Max(0, Math.Min(255, (int)Math.Round(255f * subP)));
            float statusY = cy + ringR + 46f * dpi + subOffset;
            if (subAlpha > 2)
            {
                Color baseSub = _isError ? arcCol : _inkSub;
                using (var subFont = new Font("Microsoft YaHei UI", 9f, FontStyle.Regular))
                using (var subBrush = new SolidBrush(Color.FromArgb(subAlpha, baseSub)))
                using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Near })
                {
                    g.DrawString(_status, subFont, subBrush, new RectangleF(cx - 280f * dpi, statusY, 560f * dpi, 56f * dpi), sf);
                }
            }
        }
    }

    internal sealed class KnowWeaveWindow : Form
    {
        private readonly string _rootDir;
        private readonly ShellOptions _opts;
        private readonly string _baseUrl;
        private readonly string _stateFile;
        private readonly string _userDataDir;
        private readonly uint _activateMsg;

        private WindowStateStore _state;
        private KnowWeaveTitleBar _titleBar;
        private KnowWeaveSplashPanel _loadingPanel;
        private WebView2 _webView;
        private Process _ownedBackend;
        private IntPtr _jobHandle = IntPtr.Zero;
        private Color _currentBg;
        private bool _isDark;
        private bool _closingStarted = false;

        // 浏览器回退时把后端所有权移交给托盘模式（替代旧版 Hide() 后永久隐藏的窗体）
        public bool HandoffToTray { get; private set; }
        public Process HandoffBackend { get; private set; }
        public IntPtr HandoffJob { get; private set; }
        public string BaseUrl { get { return _baseUrl; } }

        public KnowWeaveWindow(string rootDir, ShellOptions opts, uint activateMsg)
        {
            _rootDir = rootDir;
            _opts = opts;
            _activateMsg = activateMsg;
            _baseUrl = string.IsNullOrEmpty(opts.ExplicitUrl)
                ? ("http://127.0.0.1:" + opts.Port)
                : opts.ExplicitUrl.TrimEnd('/');

            string safeProfile = ShellOptions.SanitizeProfileSuffix(opts.ProfileSuffix);
            string localBase = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "KnowWeaveDesktopShell" + (string.IsNullOrEmpty(safeProfile) ? "" : ("_" + safeProfile)));
            Directory.CreateDirectory(localBase);
            _stateFile = Path.Combine(localBase, "window_state.json");
            _userDataDir = Path.Combine(localBase, "WebView2Data");

            _state = WindowStateStore.Load(_stateFile);
            _isDark = string.Equals(_state.Theme, "dark", StringComparison.OrdinalIgnoreCase);
            _currentBg = ParseColor(_state.BgHex, _isDark ? Color.FromArgb(17, 15, 12) : Color.FromArgb(239, 233, 220));
            Color initInk = ParseColor(_state.InkHex, _isDark ? Color.FromArgb(194, 182, 166) : Color.FromArgb(95, 84, 71));
            Color initLine = ParseColor(_state.LineHex, _isDark ? Color.FromArgb(43, 37, 31) : Color.FromArgb(226, 218, 203));

            Text = "知络 KnowWeave";
            FormBorderStyle = FormBorderStyle.Sizable;
            ControlBox = true;
            MinimizeBox = true;
            MaximizeBox = true;
            BackColor = _currentBg;
            DoubleBuffered = true;

            LoadAppIcon();
            RestoreBoundsFromState();

            _titleBar = new KnowWeaveTitleBar(this);
            _titleBar.ApplyPalette(_currentBg, initInk, initLine, _isDark);

            _loadingPanel = new KnowWeaveSplashPanel();
            _loadingPanel.ApplyPalette(_currentBg, initInk, initLine, _isDark);
            _loadingPanel.SetStage("正在启动本机知识引擎…");

            _webView = new WebView2
            {
                Dock = DockStyle.Fill,
                Visible = false,
                DefaultBackgroundColor = _currentBg,
            };

            // WinForms Dock 顺序：后加入的先占据 Fill，Top 控件放最后保证置顶不遮挡 Fill
            Controls.Add(_webView);
            Controls.Add(_loadingPanel);
            Controls.Add(_titleBar);

            Load += OnWindowLoad;
            Resize += (s, e) => { if (_titleBar != null) _titleBar.Invalidate(); };
            FormClosing += OnWindowClosing;
        }

        private void LoadAppIcon()
        {
            var ico = DesktopShellRunner.LoadIcon(_rootDir);
            if (ico != null) Icon = ico;
        }

        private void RestoreBoundsFromState()
        {
            float scale = NativeWin32.GetSystemDpiScale();
            var work = Screen.PrimaryScreen != null ? Screen.PrimaryScreen.WorkingArea : new Rectangle(0, 0, 1920, 1080);

            int minW = Math.Min(work.Width, (int)Math.Round(760 * scale));
            int minH = Math.Min(work.Height, (int)Math.Round(520 * scale));
            MinimumSize = new Size(minW, minH);

            bool hasSavedPos = _state.X >= 0 && _state.Y >= 0;
            int targetW = hasSavedPos ? _state.Width : (int)Math.Round(_state.Width * scale);
            int targetH = hasSavedPos ? _state.Height : (int)Math.Round(_state.Height * scale);
            targetW = Math.Min((int)Math.Round(work.Width * 0.94), Math.Max(minW, targetW));
            targetH = Math.Min((int)Math.Round(work.Height * 0.92), Math.Max(minH, targetH));

            Width = targetW;
            Height = targetH;
            if (hasSavedPos)
            {
                var target = new Rectangle(_state.X, _state.Y, targetW, targetH);
                bool onAnyScreen = false;
                foreach (var scr in Screen.AllScreens)
                {
                    var inter = Rectangle.Intersect(scr.WorkingArea, target);
                    if (inter.Width >= 240 && inter.Height >= 180)
                    {
                        onAnyScreen = true;
                        break;
                    }
                }
                if (onAnyScreen)
                {
                    StartPosition = FormStartPosition.Manual;
                    Location = new Point(_state.X, _state.Y);
                }
                else
                {
                    StartPosition = FormStartPosition.CenterScreen;
                }
            }
            else
            {
                StartPosition = FormStartPosition.CenterScreen;
            }

            if (_state.Maximized)
            {
                WindowState = FormWindowState.Maximized;
            }
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            ApplyDwmAttributes();
        }

        private void ApplyDwmAttributes()
        {
            try
            {
                var margins = new NativeWin32.MARGINS { cxLeftWidth = 0, cxRightWidth = 0, cyTopHeight = 1, cyBottomHeight = 0 };
                NativeWin32.DwmExtendFrameIntoClientArea(Handle, ref margins);

                int corner = NativeWin32.DWMWCP_ROUND;
                NativeWin32.DwmSetWindowAttribute(Handle, NativeWin32.DWMWA_WINDOW_CORNER_PREFERENCE, ref corner, sizeof(int));

                int darkFlag = _isDark ? 1 : 0;
                NativeWin32.DwmSetWindowAttribute(Handle, NativeWin32.DWMWA_USE_IMMERSIVE_DARK_MODE, ref darkFlag, sizeof(int));
            }
            catch { }
        }

        protected override void WndProc(ref Message m)
        {
            if (_activateMsg != 0 && m.Msg == (int)_activateMsg)
            {
                SingleInstanceGuard.Ack();
                if (WindowState == FormWindowState.Minimized)
                {
                    NativeWin32.ShowWindow(Handle, NativeWin32.SW_RESTORE);
                }
                Activate();
                NativeWin32.SetForegroundWindow(Handle);
                return;
            }

            if (m.Msg == NativeWin32.WM_NCCALCSIZE && m.WParam != IntPtr.Zero)
            {
                if (WindowState == FormWindowState.Maximized)
                {
                    var ncp = (NativeWin32.NCCALCSIZE_PARAMS)Marshal.PtrToStructure(m.LParam, typeof(NativeWin32.NCCALCSIZE_PARAMS));
                    int pad = NativeWin32.GetSystemMetrics(NativeWin32.SM_CXPADDEDBORDER);
                    int fx = NativeWin32.GetSystemMetrics(NativeWin32.SM_CXSIZEFRAME) + pad;
                    int fy = NativeWin32.GetSystemMetrics(NativeWin32.SM_CYSIZEFRAME) + pad;
                    ncp.rgrc0.Left += fx;
                    ncp.rgrc0.Top += fy;
                    ncp.rgrc0.Right -= fx;
                    ncp.rgrc0.Bottom -= fy;
                    Marshal.StructureToPtr(ncp, m.LParam, false);
                }
                m.Result = IntPtr.Zero;
                return;
            }

            if (m.Msg == NativeWin32.WM_NCHITTEST)
            {
                base.WndProc(ref m);
                if (WindowState == FormWindowState.Normal)
                {
                    int x = (short)(m.LParam.ToInt64() & 0xFFFF);
                    int y = (short)((m.LParam.ToInt64() >> 16) & 0xFFFF);
                    var pt = PointToClient(new Point(x, y));
                    int b = Math.Max(6, (int)Math.Round(6 * (DeviceDpi / 96f)));

                    bool left = pt.X <= b;
                    bool right = pt.X >= ClientSize.Width - b;
                    bool top = pt.Y <= b;
                    bool bottom = pt.Y >= ClientSize.Height - b;

                    if (top && left) { m.Result = (IntPtr)NativeWin32.HTTOPLEFT; return; }
                    if (top && right) { m.Result = (IntPtr)NativeWin32.HTTOPRIGHT; return; }
                    if (bottom && left) { m.Result = (IntPtr)NativeWin32.HTBOTTOMLEFT; return; }
                    if (bottom && right) { m.Result = (IntPtr)NativeWin32.HTBOTTOMRIGHT; return; }
                    if (top) { m.Result = (IntPtr)NativeWin32.HTTOP; return; }
                    if (bottom) { m.Result = (IntPtr)NativeWin32.HTBOTTOM; return; }
                    if (left) { m.Result = (IntPtr)NativeWin32.HTLEFT; return; }
                    if (right) { m.Result = (IntPtr)NativeWin32.HTRIGHT; return; }
                }
                return;
            }

            if (m.Msg == NativeWin32.WM_ACTIVATE)
            {
                ApplyDwmAttributes();
            }

            base.WndProc(ref m);
        }

        private async void OnWindowLoad(object sender, EventArgs e)
        {
            try
            {
                Process startedProc = null;
                IntPtr startedJob = IntPtr.Zero;
                string err = null;

                bool ok = await Task.Run(() =>
                {
                    return BackendManager.EnsureRunning(
                        _rootDir, _baseUrl, _opts.Port, _opts.ManageBackend, _opts.AllowLan,
                        out startedProc, out startedJob, out err);
                });

                _ownedBackend = startedProc;
                _jobHandle = startedJob;

                if (_closingStarted)
                {
                    BackendManager.StopOwned(ref _ownedBackend, ref _jobHandle);
                    return;
                }

                if (!ok)
                {
                    _loadingPanel.SetStage("启动失败：" + (err ?? "无法连接本机后端服务"), true);
                    ShellLog.Write("后端启动失败: " + err);
                    MessageBox.Show((err ?? "无法启动知络本地后端服务。") + "\n\n后端日志：" + ShellLog.BackendLogPath,
                        "知络 KnowWeave", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    Close();
                    return;
                }

                _loadingPanel.SetStage("正在初始化安全桌面视窗…");

                // 兼容 WebView2 常见 0x800700AA (ERROR_BUSY / 用户数据目录短暂被占或参数冲突)：
                // 依次尝试：1) 标准目录+回环直连参数；2) 稍等后默认参数；3) 独立临时目录兜底，避免弹窗报错退出。
                Func<WebView2> resetWebViewControl = () =>
                {
                    try
                    {
                        if (_webView != null)
                        {
                            Controls.Remove(_webView);
                            _webView.Dispose();
                        }
                    }
                    catch { }
                    _webView = new WebView2
                    {
                        Dock = DockStyle.Fill,
                        Visible = false,
                        DefaultBackgroundColor = _currentBg,
                    };
                    Controls.Add(_webView);
                    // 保证 Dock.Top 顶栏在 Controls 末尾，不遮挡 WebView2
                    Controls.SetChildIndex(_webView, 0);
                    return _webView;
                };

                Exception lastWv2Ex = null;
                string[] attemptModes = new[] { "primary_opts", "primary_default", "fallback_dir" };
                for (int attempt = 0; attempt < attemptModes.Length; attempt++)
                {
                    if (_closingStarted) return;
                    try
                    {
                        if (attempt > 0)
                        {
                            await Task.Delay(300);
                            resetWebViewControl();
                        }
                        string targetDir = _userDataDir;
                        CoreWebView2EnvironmentOptions envOpts = null;
                        if (attemptModes[attempt] == "primary_opts")
                        {
                            envOpts = new CoreWebView2EnvironmentOptions("--proxy-bypass-list=<-loopback>");
                        }
                        else if (attemptModes[attempt] == "fallback_dir")
                        {
                            string baseParent = Path.GetDirectoryName(_userDataDir) ?? Path.GetTempPath();
                            targetDir = Path.Combine(baseParent, "WebView2Data_s" + Process.GetCurrentProcess().Id);
                            Directory.CreateDirectory(targetDir);
                            envOpts = new CoreWebView2EnvironmentOptions("--proxy-bypass-list=<-loopback>");
                        }
                        var env = await CoreWebView2Environment.CreateAsync(null, targetDir, envOpts);
                        await _webView.EnsureCoreWebView2Async(env);
                        lastWv2Ex = null;
                        break;
                    }
                    catch (Exception wvEx)
                    {
                        lastWv2Ex = wvEx;
                        ShellLog.Write("WebView2 初始化尝试 " + attemptModes[attempt] + " 失败: " + wvEx.Message);
                    }
                }
                if (lastWv2Ex != null) throw lastWv2Ex;

                if (_closingStarted) return;

                var core = _webView.CoreWebView2;
                core.Settings.AreDevToolsEnabled = _opts.DevTools;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.AreDefaultContextMenusEnabled = true;
                core.Settings.AreBrowserAcceleratorKeysEnabled = true;
                core.Settings.IsZoomControlEnabled = true;
                core.Settings.AreHostObjectsAllowed = false;

                core.NavigationStarting += OnNavigationStarting;
                core.NewWindowRequested += OnNewWindowRequested;
                core.WebMessageReceived += OnWebMessageReceived;
                core.NavigationCompleted += OnNavigationCompleted;
                core.ProcessFailed += OnWebViewProcessFailed;

                // 注入轻量标识：告知前端正在知络独立桌面壳内运行，且原生 5 层开场屏已完成展示，避免双重闪屏
                await core.AddScriptToExecuteOnDocumentCreatedAsync(
                    "window.__KW_DESKTOP_SHELL__ = true; window.__KW_NATIVE_SPLASH_SHOWN__ = true;");

                _loadingPanel.SetStage("正在载入工作台…");
                core.Navigate(_baseUrl + "/");
            }
            catch (Exception ex)
            {
                ShellLog.Write("窗口初始化失败: " + ex);
                if (!_closingStarted)
                {
                    var ans = MessageBox.Show(
                        "初始化知络 WebView2 桌面窗口失败：\n" + ex.Message +
                        "\n\n本机后端已启动。是否改为直接用系统浏览器打开 " + _baseUrl + "/ ？",
                        "知络 KnowWeave",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Warning);
                    if (ans == DialogResult.Yes)
                    {
                        OpenInDefaultBrowser(_baseUrl + "/");
                        HandoffBackend = _ownedBackend;
                        HandoffJob = _jobHandle;
                        _ownedBackend = null;
                        _jobHandle = IntPtr.Zero;
                        HandoffToTray = HandoffBackend != null;
                        Close();
                        return;
                    }
                    Close();
                }
            }
        }

        private static bool IsLoopbackHost(string host)
        {
            return ShellOptions.IsLoopbackHost(host);
        }

        private bool IsTrustedMessageOrigin(string sourceUri)
        {
            if (string.IsNullOrWhiteSpace(sourceUri)) return false;
            Uri src, expected;
            if (!Uri.TryCreate(sourceUri, UriKind.Absolute, out src)) return false;
            if (!Uri.TryCreate(_baseUrl, UriKind.Absolute, out expected)) return false;
            if (!string.Equals(src.Scheme, expected.Scheme, StringComparison.OrdinalIgnoreCase)) return false;
            if (!IsLoopbackHost(src.Host)) return false;
            return src.Port == expected.Port;
        }

        private bool IsLocalAppUri(string uriStr)
        {
            if (string.IsNullOrWhiteSpace(uriStr)) return true;
            if (uriStr.StartsWith("about:", StringComparison.OrdinalIgnoreCase) ||
                uriStr.StartsWith("blob:", StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
            Uri u;
            if (!Uri.TryCreate(uriStr, UriKind.Absolute, out u)) return false;
            if (!string.Equals(u.Scheme, "http", StringComparison.OrdinalIgnoreCase) &&
                !string.Equals(u.Scheme, "https", StringComparison.OrdinalIgnoreCase))
            {
                return false;
            }
            if (!IsLoopbackHost(u.Host)) return false;
            Uri expected;
            if (Uri.TryCreate(_baseUrl, UriKind.Absolute, out expected) && u.Port != expected.Port)
            {
                return false;
            }
            return true;
        }

        private static void OpenInDefaultBrowser(string uriStr)
        {
            if (!ShellOptions.IsAllowedExternalUrl(uriStr)) return;
            try
            {
                Uri u = new Uri(uriStr.Trim(), UriKind.Absolute);
                Process.Start(new ProcessStartInfo(u.AbsoluteUri) { UseShellExecute = true });
            }
            catch { }
        }

        private void OnNavigationStarting(object sender, CoreWebView2NavigationStartingEventArgs e)
        {
            if (!IsLocalAppUri(e.Uri))
            {
                e.Cancel = true;
                OpenInDefaultBrowser(e.Uri);
            }
        }

        private void OnNewWindowRequested(object sender, CoreWebView2NewWindowRequestedEventArgs e)
        {
            // 外部站点（资料广场外链、开源许可、官网教程等）和辅助演示页统一交由系统默认浏览器打开，保持独立壳纯粹
            e.Handled = true;
            OpenInDefaultBrowser(e.Uri);
        }

        private bool _navRevealScheduled;

        private void RevealWebViewNow()
        {
            if (IsDisposed || _closingStarted) return;
            if (_webView != null && !_webView.Visible)
            {
                _webView.Visible = true;
                if (_loadingPanel != null) _loadingPanel.StopAndHide();
            }
        }

        private void OnNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
        {
            if (!_webView.Visible && !_navRevealScheduled)
            {
                _navRevealScheduled = true;
                long remainMs = _loadingPanel != null ? (780 - _loadingPanel.ElapsedMs) : 0;
                if (remainMs <= 24)
                {
                    RevealWebViewNow();
                }
                else
                {
                    var revealTimer = new System.Windows.Forms.Timer { Interval = (int)Math.Min(780, remainMs) };
                    EventHandler skipHandler = null;
                    skipHandler = (s2, e2) =>
                    {
                        revealTimer.Stop();
                        revealTimer.Dispose();
                        if (_loadingPanel != null) _loadingPanel.Click -= skipHandler;
                        RevealWebViewNow();
                    };
                    if (_loadingPanel != null) _loadingPanel.Click += skipHandler;
                    revealTimer.Tick += skipHandler;
                    revealTimer.Start();
                }
            }
            if (e != null && e.IsSuccess && _webView != null && _webView.Source != null && IsLocalAppUri(_webView.Source.AbsoluteUri))
            {
                if (_titleBar != null && _titleBar.Visible)
                {
                    _titleBar.Visible = false;
                    PerformLayout();
                }
            }
            else if (_titleBar != null && !_titleBar.Visible)
            {
                _titleBar.Visible = true;
                PerformLayout();
            }
        }

        private void OnWebViewProcessFailed(object sender, CoreWebView2ProcessFailedEventArgs e)
        {
            if (_closingStarted) return;
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited)
            {
                MessageBox.Show("知络桌面渲染进程已退出，请重新打开应用。", "知络 KnowWeave", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                Close();
            }
            else
            {
                try
                {
                    if (_webView != null && _webView.CoreWebView2 != null)
                    {
                        _webView.CoreWebView2.Reload();
                    }
                }
                catch { }
            }
        }

        private void OnWebMessageReceived(object sender, CoreWebView2WebMessageReceivedEventArgs e)
        {
            try
            {
                if (e == null || !IsTrustedMessageOrigin(e.Source)) return;
                string raw = e.WebMessageAsJson;
                if (string.IsNullOrWhiteSpace(raw)) return;
                var js = new JavaScriptSerializer();
                var dict = js.Deserialize<Dictionary<string, object>>(raw);
                if (dict == null || !dict.ContainsKey("type")) return;
                string typ = Convert.ToString(dict["type"]);

                if (string.Equals(typ, "kw_theme", StringComparison.OrdinalIgnoreCase))
                {
                    string theme = dict.ContainsKey("theme") ? Convert.ToString(dict["theme"]) : "light";
                    string bgHex = dict.ContainsKey("bg") ? Convert.ToString(dict["bg"]) : "";
                    string inkHex = dict.ContainsKey("ink") ? Convert.ToString(dict["ink"]) : "";
                    string lineHex = dict.ContainsKey("line") ? Convert.ToString(dict["line"]) : "";
                    string titleTxt = dict.ContainsKey("title") ? Convert.ToString(dict["title"]) : null;

                    bool dark = string.Equals(theme, "dark", StringComparison.OrdinalIgnoreCase);
                    Color bg = ParseColor(bgHex, dark ? Color.FromArgb(17, 15, 12) : Color.FromArgb(239, 233, 220));
                    Color ink = ParseColor(inkHex, dark ? Color.FromArgb(194, 182, 166) : Color.FromArgb(95, 84, 71));
                    Color line = ParseColor(lineHex, dark ? Color.FromArgb(43, 37, 31) : Color.FromArgb(226, 218, 203));

                    _isDark = dark;
                    _currentBg = bg;
                    BackColor = bg;
                    _loadingPanel.ApplyPalette(bg, ink, line, dark);
                    if (_webView != null) _webView.DefaultBackgroundColor = bg;
                    _titleBar.ApplyPalette(bg, ink, line, dark, titleTxt);

                    _state.Theme = dark ? "dark" : "light";
                    _state.BgHex = ColorToHex(bg);
                    _state.InkHex = ColorToHex(ink);
                    _state.LineHex = ColorToHex(line);
                    ApplyDwmAttributes();
                }
                else if (string.Equals(typ, "kw_window", StringComparison.OrdinalIgnoreCase))
                {
                    string action = dict.ContainsKey("action") ? Convert.ToString(dict["action"]) : "";
                    if (action == "minimize") WindowState = FormWindowState.Minimized;
                    else if (action == "maximize") WindowState = WindowState == FormWindowState.Maximized ? FormWindowState.Normal : FormWindowState.Maximized;
                    else if (action == "close") Close();
                    else if (action == "drag")
                    {
                        NativeWin32.ReleaseCapture();
                        NativeWin32.SendMessage(Handle, NativeWin32.WM_NCLBUTTONDOWN, new IntPtr(NativeWin32.HTCAPTION), IntPtr.Zero);
                    }
                    else if (action == "use_integrated_titlebar")
                    {
                        if (_titleBar != null && _webView != null && _webView.Visible && _titleBar.Visible)
                        {
                            _titleBar.Visible = false;
                            PerformLayout();
                        }
                    }
                }
            }
            catch { }
        }

        private void OnWindowClosing(object sender, FormClosingEventArgs e)
        {
            _closingStarted = true;
            try
            {
                var r = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
                if (r.Width >= 600 && r.Height >= 400)
                {
                    _state.X = r.X;
                    _state.Y = r.Y;
                    _state.Width = r.Width;
                    _state.Height = r.Height;
                }
                _state.Maximized = (WindowState == FormWindowState.Maximized);
                _state.Save(_stateFile);
            }
            catch { }

            try
            {
                if (_webView != null)
                {
                    _webView.Dispose();
                    _webView = null;
                }
            }
            catch { }

            BackendManager.StopOwned(ref _ownedBackend, ref _jobHandle);
        }

        private static Color ParseColor(string s, Color fallback)
        {
            if (string.IsNullOrWhiteSpace(s)) return fallback;
            s = s.Trim();
            try
            {
                if (s.StartsWith("#"))
                {
                    string h = s.Substring(1);
                    if (h.Length == 3)
                    {
                        int r = Convert.ToInt32(new string(h[0], 2), 16);
                        int g = Convert.ToInt32(new string(h[1], 2), 16);
                        int b = Convert.ToInt32(new string(h[2], 2), 16);
                        return Color.FromArgb(255, r, g, b);
                    }
                    if (h.Length == 6)
                    {
                        int r = Convert.ToInt32(h.Substring(0, 2), 16);
                        int g = Convert.ToInt32(h.Substring(2, 2), 16);
                        int b = Convert.ToInt32(h.Substring(4, 2), 16);
                        return Color.FromArgb(255, r, g, b);
                    }
                }
                else if (s.StartsWith("rgb", StringComparison.OrdinalIgnoreCase))
                {
                    int lp = s.IndexOf('(');
                    int rp = s.IndexOf(')');
                    if (lp > 0 && rp > lp)
                    {
                        var parts = s.Substring(lp + 1, rp - lp - 1).Split(',');
                        if (parts.Length >= 3)
                        {
                            int r = Math.Max(0, Math.Min(255, (int)Math.Round(double.Parse(parts[0].Trim(), System.Globalization.CultureInfo.InvariantCulture))));
                            int g = Math.Max(0, Math.Min(255, (int)Math.Round(double.Parse(parts[1].Trim(), System.Globalization.CultureInfo.InvariantCulture))));
                            int b = Math.Max(0, Math.Min(255, (int)Math.Round(double.Parse(parts[2].Trim(), System.Globalization.CultureInfo.InvariantCulture))));
                            return Color.FromArgb(255, r, g, b);
                        }
                    }
                }
            }
            catch { }
            return fallback;
        }

        private static string ColorToHex(Color c)
        {
            return string.Format("#{0:X2}{1:X2}{2:X2}", c.R, c.G, c.B);
        }
    }

    /// <summary>启动诊断日志：%LOCALAPPDATA%\KnowWeaveDesktopShell\launcher.log（超过 512 KB 自动轮转）。</summary>
    internal static class ShellLog
    {
        private static readonly object _lock = new object();
        public static readonly string Dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "KnowWeaveDesktopShell");
        public static readonly string FilePath = Path.Combine(Dir, "launcher.log");
        public static readonly string BackendLogPath = Path.Combine(Dir, "backend.log");

        public static void Write(string msg)
        {
            try
            {
                lock (_lock)
                {
                    Directory.CreateDirectory(Dir);
                    var fi = new FileInfo(FilePath);
                    if (fi.Exists && fi.Length > 512 * 1024)
                    {
                        string old = FilePath + ".1";
                        if (File.Exists(old)) File.Delete(old);
                        File.Move(FilePath, old);
                    }
                    File.AppendAllText(FilePath,
                        DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + " [" + Process.GetCurrentProcess().Id + "] " + msg + Environment.NewLine);
                }
            }
            catch { }
        }
    }

    /// <summary>
    /// 单实例守卫：已有实例时发送激活消息并等待其通过命名事件应答；
    /// 若旧实例在超时内没有应答（无窗口的僵尸进程，例如旧版浏览器回退模式卡在后台），则结束旧实例并接管，
    /// 避免出现「双击 exe 没有任何反应」。
    /// </summary>
    internal static class SingleInstanceGuard
    {
        private static Mutex _mutex;
        private static EventWaitHandle _ack;
        private static string _pidFile;

        private static string PidFileForPort(int port)
        {
            return Path.Combine(ShellLog.Dir, "instance_" + port + ".pid");
        }

        private static void RecordOwnerPid(int port)
        {
            try
            {
                Directory.CreateDirectory(ShellLog.Dir);
                _pidFile = PidFileForPort(port);
                File.WriteAllText(_pidFile, Process.GetCurrentProcess().Id.ToString());
            }
            catch { }
        }

        public static bool Acquire(int port, uint activateMsg)
        {
            _ack = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\KnowWeaveDesktopShell_Ack_v3_" + port);
            _mutex = new Mutex(false, @"Local\KnowWeaveDesktopShell_v2_" + port);
            if (TryOwn(0))
            {
                RecordOwnerPid(port);
                return true;
            }

            // 已有实例：反复广播激活消息（对方可能刚启动、窗口尚未创建），最多等待约 4 秒应答
            _ack.Reset();
            for (int i = 0; i < 16; i++)
            {
                NativeWin32.PostMessage(NativeWin32.HWND_BROADCAST, activateMsg, IntPtr.Zero, IntPtr.Zero);
                if (_ack.WaitOne(250))
                {
                    ShellLog.Write("另一个实例已应答激活请求，本进程退出。");
                    return false;
                }
                if (TryOwn(0))
                {
                    RecordOwnerPid(port);
                    return true; // 对方恰好退出
                }
            }

            ShellLog.Write("检测到端口 " + port + " 上存在无响应的旧实例，正在定向结束并接管。");
            KillOtherInstances(port);
            if (TryOwn(5000))
            {
                RecordOwnerPid(port);
                return true;
            }

            MessageBox.Show(
                "已有一个「知络 KnowWeave」进程在后台运行且无法自动结束。\n请在任务管理器中结束「知络 KnowWeave.exe」后重新打开。",
                "知络 KnowWeave", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }

        private static bool TryOwn(int timeoutMs)
        {
            try { return _mutex.WaitOne(timeoutMs); }
            catch (AbandonedMutexException) { return true; }
        }

        private static void KillOtherInstances(int port)
        {
            // 仅定向清理同端口 PID 文件记录且无可见窗口的僵尸进程，绝不误杀绑定在其他端口的健康实例
            string pf = PidFileForPort(port);
            if (!File.Exists(pf)) return;
            int targetPid;
            try
            {
                if (!int.TryParse((File.ReadAllText(pf) ?? "").Trim(), out targetPid) || targetPid <= 0)
                    return;
            }
            catch { return; }

            var self = Process.GetCurrentProcess();
            if (targetPid == self.Id) return;
            Process p = null;
            try
            {
                p = Process.GetProcessById(targetPid);
                if (!string.Equals(p.ProcessName, self.ProcessName, StringComparison.OrdinalIgnoreCase)) return;
                if (p.MainWindowHandle != IntPtr.Zero) return;
                p.Kill();
                p.WaitForExit(3000);
                ShellLog.Write("已结束端口 " + port + " 的无响应旧实例 PID=" + p.Id);
            }
            catch (Exception ex) { ShellLog.Write("结束旧实例失败: " + ex.Message); }
            finally { if (p != null) try { p.Dispose(); } catch { } }
        }

        /// <summary>主实例收到激活消息时调用，告知新启动的进程「我还活着」。</summary>
        public static void Ack()
        {
            try { if (_ack != null) _ack.Set(); } catch { }
        }

        public static void Release()
        {
            try
            {
                if (!string.IsNullOrEmpty(_pidFile) && File.Exists(_pidFile))
                {
                    string cur = (File.ReadAllText(_pidFile) ?? "").Trim();
                    if (cur == Process.GetCurrentProcess().Id.ToString()) File.Delete(_pidFile);
                }
            }
            catch { }
            _pidFile = null;
            try { if (_mutex != null) _mutex.ReleaseMutex(); } catch { }
            try { if (_mutex != null) _mutex.Dispose(); } catch { }
            try { if (_ack != null) _ack.Dispose(); } catch { }
            _mutex = null;
            _ack = null;
        }
    }

    /// <summary>
    /// 浏览器回退模式：WebView2 不可用时用系统浏览器打开，并以托盘图标托管本地后端，
    /// 用户可从托盘重新打开或退出（替代旧版无界面无限等待的僵尸进程）。
    /// </summary>
    internal sealed class TrayModeContext : ApplicationContext
    {
        private sealed class MessageWindow : NativeWindow
        {
            private readonly uint _activateMsg;
            private readonly Action _onActivate;

            public MessageWindow(uint activateMsg, Action onActivate)
            {
                _activateMsg = activateMsg;
                _onActivate = onActivate;
                CreateHandle(new CreateParams { Caption = "KnowWeaveTrayHost" });
            }

            protected override void WndProc(ref Message m)
            {
                if (_activateMsg != 0 && m.Msg == (int)_activateMsg)
                {
                    _onActivate();
                    return;
                }
                base.WndProc(ref m);
            }
        }

        private readonly string _url;
        private readonly NotifyIcon _icon;
        private readonly MessageWindow _msgWindow;
        private readonly System.Windows.Forms.Timer _watchdog;
        private Process _proc;
        private IntPtr _job;

        public TrayModeContext(string url, Process proc, IntPtr job, uint activateMsg, Icon icon)
        {
            _url = url;
            _proc = proc;
            _job = job;

            var menu = new ContextMenuStrip();
            menu.Items.Add("在浏览器中打开知络", null, (s, e) => OpenBrowser());
            menu.Items.Add("退出知络（停止本地服务）", null, (s, e) => ExitThread());

            _icon = new NotifyIcon
            {
                Icon = icon ?? SystemIcons.Application,
                Text = "知络 KnowWeave · 本地服务运行中",
                ContextMenuStrip = menu,
                Visible = true,
            };
            _icon.DoubleClick += (s, e) => OpenBrowser();
            _msgWindow = new MessageWindow(activateMsg, () => { SingleInstanceGuard.Ack(); OpenBrowser(); });

            _watchdog = new System.Windows.Forms.Timer { Interval = 2000 };
            _watchdog.Tick += (s, e) =>
            {
                if (_proc != null && _proc.HasExited)
                {
                    ShellLog.Write("托盘模式：后端进程已退出，结束托盘。");
                    ExitThread();
                }
            };
            _watchdog.Start();

            try
            {
                _icon.ShowBalloonTip(4000, "知络 KnowWeave", "已在浏览器中打开。本地服务在托盘后台运行，右键托盘图标可退出。", ToolTipIcon.Info);
            }
            catch { }
        }

        private void OpenBrowser()
        {
            string target = _url + "/";
            if (!ShellOptions.IsAllowedExternalUrl(target)) return;
            try { Process.Start(new ProcessStartInfo(new Uri(target, UriKind.Absolute).AbsoluteUri) { UseShellExecute = true }); } catch { }
        }

        protected override void ExitThreadCore()
        {
            try { _watchdog.Stop(); _watchdog.Dispose(); } catch { }
            try { _icon.Visible = false; _icon.Dispose(); } catch { }
            try { _msgWindow.DestroyHandle(); } catch { }
            BackendManager.StopOwned(ref _proc, ref _job);
            base.ExitThreadCore();
        }
    }

    internal static class DesktopShellRunner
    {
        public static Icon LoadIcon(string rootDir)
        {
            try
            {
                string icoPath = Path.Combine(rootDir, @"backend\native\knowweave.ico");
                if (File.Exists(icoPath)) return new Icon(icoPath);
            }
            catch { }
            try { return Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            return null;
        }

        public static void Run(string rootDir, ShellOptions opts, uint activateMsg)
        {
            string ver = WebView2Probe.GetInstalledVersion();
            if (string.IsNullOrEmpty(ver))
            {
                // API 探测失败不一定代表未安装（例如程序集加载受限），再查注册表确认，避免误报「缺少运行时」
                string regVer = WebView2Probe.GetRegistryVersion();
                ShellLog.Write("WebView2 API 探测失败，注册表版本=" + (regVer ?? "(无)"));
                if (string.IsNullOrEmpty(regVer))
                {
                    HandleMissingRuntime(rootDir, opts, "未检测到 Evergreen WebView2 Runtime", activateMsg);
                    return;
                }
            }
            else
            {
                ShellLog.Write("WebView2 Runtime " + ver);
            }

            var win = new KnowWeaveWindow(rootDir, opts, activateMsg);
            Application.Run(win);
            if (win.HandoffToTray)
            {
                Application.Run(new TrayModeContext(win.BaseUrl, win.HandoffBackend, win.HandoffJob, activateMsg, LoadIcon(rootDir)));
            }
        }

        public static void HandleMissingRuntime(string rootDir, ShellOptions opts, string reason, uint activateMsg)
        {
            ShellLog.Write("进入缺少运行时引导：" + reason);
            using (var dlg = new MissingRuntimeDialog(reason))
            {
                dlg.ShowDialog();
                if (dlg.UserChoice == "download")
                {
                    try
                    {
                        Process.Start(new ProcessStartInfo("https://go.microsoft.com/fwlink/p/?LinkId=2124703") { UseShellExecute = true });
                    }
                    catch { }
                }
                else if (dlg.UserChoice == "browser")
                {
                    string baseUrl = string.IsNullOrEmpty(opts.ExplicitUrl)
                        ? ("http://127.0.0.1:" + opts.Port)
                        : opts.ExplicitUrl.TrimEnd('/');
                    Process ownedProc;
                    IntPtr jobHandle;
                    string err;
                    if (!BackendManager.EnsureRunning(rootDir, baseUrl, opts.Port, opts.ManageBackend, opts.AllowLan, out ownedProc, out jobHandle, out err))
                    {
                        MessageBox.Show(err ?? "无法启动本地后端服务。", "知络 KnowWeave", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        return;
                    }
                    try
                    {
                        string target = baseUrl + "/";
                        if (ShellOptions.IsAllowedExternalUrl(target))
                        {
                            Process.Start(new ProcessStartInfo(new Uri(target, UriKind.Absolute).AbsoluteUri) { UseShellExecute = true });
                        }
                    }
                    catch { }
                    if (ownedProc != null)
                    {
                        // 旧版在此无限 WaitForExit 且无任何界面，导致之后双击 exe 毫无反应；改为托盘托管
                        Application.Run(new TrayModeContext(baseUrl, ownedProc, jobHandle, activateMsg, LoadIcon(rootDir)));
                    }
                }
            }
        }
    }

    internal static class Program
    {
        private static string _webview2Dir;

        private static ShellOptions ParseArgs(string[] args)
        {
            var opts = new ShellOptions();
            string envDev = Environment.GetEnvironmentVariable("KW_DEVTOOLS");
            if (envDev == "1" || string.Equals(envDev, "true", StringComparison.OrdinalIgnoreCase))
            {
                opts.DevTools = true;
            }
            string envLan = Environment.GetEnvironmentVariable("KW_LAN");
            if (envLan == "1" || string.Equals(envLan, "true", StringComparison.OrdinalIgnoreCase))
            {
                opts.AllowLan = true;
            }

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i] ?? "";
                if (a == "--devtools" || a == "--debug")
                {
                    opts.DevTools = true;
                }
                else if (a == "--lan")
                {
                    opts.AllowLan = true;
                }
                else if (a == "--no-single-instance" || a == "--new-window")
                {
                    opts.SingleInstance = false;
                }
                else if (a == "--no-backend")
                {
                    opts.ManageBackend = false;
                }
                else if (a == "--port" && i + 1 < args.Length)
                {
                    int p;
                    if (int.TryParse(args[++i], out p) && p > 0 && p < 65536) opts.Port = p;
                }
                else if (a == "--url" && i + 1 < args.Length)
                {
                    string candidate = args[++i];
                    if (ShellOptions.IsAllowedLoopbackUrl(candidate))
                    {
                        opts.ExplicitUrl = candidate.Trim();
                    }
                }
                else if (a == "--profile" && i + 1 < args.Length)
                {
                    opts.ProfileSuffix = ShellOptions.SanitizeProfileSuffix(args[++i]);
                }
            }
            return opts;
        }

        private static readonly Dictionary<string, Assembly> _resolved = new Dictionary<string, Assembly>(StringComparer.OrdinalIgnoreCase);

        /// <summary>
        /// 从字节加载程序集。项目目录若带有「Low Mandatory Level」完整性标签（例如被某些沙箱工具处理过），
        /// .NET Framework 会把其中的 DLL 视为「网络位置」并拒绝 LoadFrom（0x80131515），
        /// 这正是「双击 exe 打不开」的根因；按字节加载不受该限制。
        /// </summary>
        private static Assembly TryLoadAssemblyFile(string path)
        {
            if (string.IsNullOrEmpty(path) || !File.Exists(path)) return null;
            try
            {
                return Assembly.Load(File.ReadAllBytes(path));
            }
            catch (Exception ex)
            {
                ShellLog.Write("按字节加载程序集失败 " + path + ": " + ex.Message);
                try { return Assembly.LoadFrom(path); }
                catch { return null; }
            }
        }

        private static Assembly TryLoadEmbedded(string fileName)
        {
            try
            {
                using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("kw." + fileName))
                {
                    if (s == null) return null;
                    var buf = new byte[s.Length];
                    int read = 0;
                    while (read < buf.Length)
                    {
                        int n = s.Read(buf, read, buf.Length - read);
                        if (n <= 0) break;
                        read += n;
                    }
                    return Assembly.Load(buf);
                }
            }
            catch (Exception ex)
            {
                ShellLog.Write("加载内嵌程序集失败 " + fileName + ": " + ex.Message);
                return null;
            }
        }

        internal static bool HasEmbedded(string fileName)
        {
            try
            {
                using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("kw." + fileName))
                {
                    return s != null;
                }
            }
            catch { return false; }
        }

        private static Assembly OnAssemblyResolve(object sender, ResolveEventArgs args)
        {
            try
            {
                string simpleName = new AssemblyName(args.Name).Name + ".dll";
                lock (_resolved)
                {
                    Assembly cached;
                    if (_resolved.TryGetValue(simpleName, out cached)) return cached;

                    Assembly loaded = TryLoadEmbedded(simpleName);
                    if (loaded == null && !string.IsNullOrEmpty(_webview2Dir))
                        loaded = TryLoadAssemblyFile(Path.Combine(_webview2Dir, simpleName));
                    if (loaded == null)
                        loaded = TryLoadAssemblyFile(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, simpleName));
                    if (loaded != null) _resolved[simpleName] = loaded;
                    return loaded;
                }
            }
            catch { }
            return null;
        }

        /// <summary>准备原生 WebView2Loader.dll：优先用 backend\native\webview2 下的，缺失则从 exe 内嵌资源释放到 LocalAppData。</summary>
        private static void PrepareNativeLoader()
        {
            string dir = _webview2Dir;
            string loader = Path.Combine(dir, "WebView2Loader.dll");
            if (!File.Exists(loader) && HasEmbedded("WebView2Loader.dll"))
            {
                try
                {
                    dir = Path.Combine(ShellLog.Dir, "runtime");
                    Directory.CreateDirectory(dir);
                    loader = Path.Combine(dir, "WebView2Loader.dll");
                    using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("kw.WebView2Loader.dll"))
                    {
                        if (!File.Exists(loader) || new FileInfo(loader).Length != s.Length)
                        {
                            using (var fs = File.Create(loader)) s.CopyTo(fs);
                        }
                    }
                }
                catch (Exception ex) { ShellLog.Write("释放 WebView2Loader.dll 失败: " + ex.Message); }
            }
            if (File.Exists(loader))
            {
                NativeWin32.SetDllDirectory(dir);
                if (NativeWin32.LoadLibrary(loader) == IntPtr.Zero)
                    ShellLog.Write("LoadLibrary(WebView2Loader.dll) 失败，Win32 错误 " + Marshal.GetLastWin32Error());
            }
            else
            {
                ShellLog.Write("未找到 WebView2Loader.dll");
            }
        }

        private static void ReportFatal(string where, Exception ex)
        {
            ShellLog.Write(where + ": " + ex);
            try
            {
                MessageBox.Show(
                    "知络桌面窗口运行异常：\n" + ex.Message + "\n\n详细日志：" + ShellLog.FilePath,
                    "知络 KnowWeave", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            catch { }
        }

        [STAThread]
        private static int Main(string[] args)
        {
            string rootDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            bool checkPython = false;
            bool pathOnly = false;
            foreach (string raw in args ?? new string[0])
            {
                if (string.Equals(raw, "--check-python", StringComparison.OrdinalIgnoreCase)) checkPython = true;
                else if (string.Equals(raw, "--path-only", StringComparison.OrdinalIgnoreCase)) pathOnly = true;
            }
            if (checkPython)
            {
                try { Console.OutputEncoding = new System.Text.UTF8Encoding(false); } catch { }
                string ver;
                List<string> skipped;
                string found = BackendManager.FindPythonExecutable(rootDir, pathOnly, out ver, out skipped);
                var js = new JavaScriptSerializer();
                var payload = new Dictionary<string, object>
                {
                    { "ok", !string.IsNullOrEmpty(found) },
                    { "python", found ?? "" },
                    { "version", ver ?? "" },
                    { "skipped", skipped },
                };
                Console.WriteLine(js.Serialize(payload));
                return string.IsNullOrEmpty(found) ? 2 : 0;
            }

            Application.ThreadException += (s, e) => ReportFatal("UI 线程异常", e.Exception);
            AppDomain.CurrentDomain.UnhandledException += (s, e) =>
            {
                var ex = e.ExceptionObject as Exception;
                ShellLog.Write("未处理异常: " + (ex != null ? ex.ToString() : Convert.ToString(e.ExceptionObject)));
            };

            NativeWin32.EnablePerMonitorDpi();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            var opts = ParseArgs(args);

            // exe 文件若带「Low Mandatory Level」标签，Windows 会以低完整性级别启动本进程：
            // 无法写入 %LOCALAPPDATA%（WebView2 用户数据、日志），窗口必然初始化失败。直接说明原因，而不是在后台静默失败。
            int il = NativeWin32.GetProcessIntegrityRid();
            if (il >= 0 && il < 0x2000)
            {
                MessageBox.Show(
                    "「知络 KnowWeave」正以「低完整性级别」运行，无法创建桌面窗口。\n\n" +
                    "原因：项目文件夹被某些沙箱工具打上了 Low 完整性标签。\n" +
                    "解决：在 PowerShell 中运行以下命令后重新打开：\n\n" +
                    "icacls \"" + rootDir + "\" /setintegritylevel (OI)(CI)M",
                    "知络 KnowWeave", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return 1;
            }
            ShellLog.Write("===== 启动 " + Application.ExecutablePath + " args=" + string.Join(" ", args));

            _webview2Dir = Path.Combine(rootDir, @"backend\native\webview2");
            AppDomain.CurrentDomain.AssemblyResolve += OnAssemblyResolve;
            PrepareNativeLoader();

            uint activateMsg = NativeWin32.RegisterWindowMessage("KnowWeave_ActivateDesktopWindow_" + opts.Port);

            if (opts.SingleInstance && !SingleInstanceGuard.Acquire(opts.Port, activateMsg))
            {
                return 0;
            }

            try
            {
                // 检查 WebView2 托管程序集：内嵌在 exe 中或随目录分发均可
                bool hasCore = HasEmbedded("Microsoft.Web.WebView2.Core.dll") ||
                               File.Exists(Path.Combine(_webview2Dir, "Microsoft.Web.WebView2.Core.dll")) ||
                               File.Exists(Path.Combine(rootDir, "Microsoft.Web.WebView2.Core.dll"));
                bool hasWinForms = HasEmbedded("Microsoft.Web.WebView2.WinForms.dll") ||
                                   File.Exists(Path.Combine(_webview2Dir, "Microsoft.Web.WebView2.WinForms.dll")) ||
                                   File.Exists(Path.Combine(rootDir, "Microsoft.Web.WebView2.WinForms.dll"));
                if (!hasCore || !hasWinForms)
                {
                    DesktopShellRunner.HandleMissingRuntime(
                        rootDir,
                        opts,
                        "缺少 WebView2 组件，请运行 backend\\native\\build_desktop.bat 重新生成。",
                        activateMsg);
                    return 0;
                }

                DesktopShellRunner.Run(rootDir, opts, activateMsg);
                return 0;
            }
            catch (Exception ex)
            {
                ReportFatal("启动失败", ex);
                return 1;
            }
            finally
            {
                SingleInstanceGuard.Release();
                ShellLog.Write("===== 退出");
            }
        }
    }
}
