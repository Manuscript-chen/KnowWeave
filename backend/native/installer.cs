using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("知络 KnowWeave 安装程序")]
[assembly: AssemblyDescription("知络 KnowWeave v0.4.1 Windows 独立安装向导")]
[assembly: AssemblyCompany("KnowWeave")]
[assembly: AssemblyProduct("知络 KnowWeave Setup")]
[assembly: AssemblyCopyright("Copyright © 2026 KnowWeave")]
[assembly: AssemblyVersion("0.4.1.0")]
[assembly: AssemblyFileVersion("0.4.1.0")]
[assembly: AssemblyInformationalVersion("0.4.1")]

namespace KnowWeaveInstaller
{
    internal static class ShellRefresh
    {
        [DllImport("shell32.dll")]
        private static extern void SHChangeNotify(int wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);

        public static void RefreshIcons()
        {
            try { SHChangeNotify(0x08000000, 0x0000, IntPtr.Zero, IntPtr.Zero); } catch { }
        }
    }

    internal sealed class InstallConfig
    {
        public const string AppName = "知络 KnowWeave";
        public const string AppVersion = "0.4.1";
        public const string UninstallRegKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\KnowWeave";

        public string InstallDir;
        public bool CreateDesktopShortcut = true;
        public bool CreateStartMenuShortcut = true;
        public bool SetupPythonEnv = true;
        public bool LaunchAfterInstall = true;
        public bool Silent = false;
        public bool UninstallMode = false;
        public bool SkipRegistry = false;
        public bool CheckPythonMode = false;
        public bool CheckLocksMode = false;
        public bool PathOnly = false;

        public InstallConfig()
        {
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            InstallDir = Path.Combine(localApp, "KnowWeave");
        }
    }

    internal static class ShortcutHelper
    {
        public static void Create(string lnkPath, string targetPath, string workingDir, string iconLocation, string description, string arguments = "")
        {
            string dir = Path.GetDirectoryName(lnkPath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) throw new InvalidOperationException("WScript.Shell 不可用");
            dynamic shell = Activator.CreateInstance(shellType);
            dynamic sc = shell.CreateShortcut(lnkPath);
            sc.TargetPath = targetPath;
            if (!string.IsNullOrEmpty(arguments)) sc.Arguments = arguments;
            sc.WorkingDirectory = workingDir;
            sc.Description = description;
            if (!string.IsNullOrEmpty(iconLocation)) sc.IconLocation = iconLocation;
            sc.Save();
        }
    }

    internal sealed class LockEntry
    {
        public int Pid;
        public string ProcessName;
        public string Path;
        public string Reason;
    }

    internal static class NativeProcessAndLock
    {
        private const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;
        private const int CCH_RM_MAX_APP_NAME = 255;
        private const int CCH_RM_MAX_SVC_NAME = 63;
        private const int ERROR_MORE_DATA = 234;

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr OpenProcess(uint dwDesiredAccess, bool bInheritHandle, int dwProcessId);

        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern bool QueryFullProcessImageName(IntPtr hProcess, int dwFlags, StringBuilder lpExeName, ref int lpdwSize);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool CloseHandle(IntPtr hObject);

        [StructLayout(LayoutKind.Sequential)]
        private struct RM_UNIQUE_PROCESS
        {
            public int dwProcessId;
            public System.Runtime.InteropServices.ComTypes.FILETIME ProcessStartTime;
        }

        private enum RM_APP_TYPE
        {
            RmUnknownApp = 0,
            RmMainWindow = 1,
            RmOtherWindow = 2,
            RmService = 3,
            RmExplorer = 4,
            RmConsole = 5,
            RmCritical = 1000
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct RM_PROCESS_INFO
        {
            public RM_UNIQUE_PROCESS Process;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = CCH_RM_MAX_APP_NAME + 1)]
            public string strAppName;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = CCH_RM_MAX_SVC_NAME + 1)]
            public string strServiceShortName;
            public RM_APP_TYPE ApplicationType;
            public uint AppStatus;
            public uint TSSessionId;
            [MarshalAs(UnmanagedType.Bool)]
            public bool bRestartable;
        }

        [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
        private static extern int RmStartSession(out uint pSessionHandle, int dwSessionFlags, StringBuilder strSessionKey);

        [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
        private static extern int RmRegisterResources(
            uint pSessionHandle,
            uint nFiles,
            string[] rgsFileNames,
            uint nApplications,
            [In] RM_UNIQUE_PROCESS[] rgApplications,
            uint nServices,
            string[] rgsServiceNames);

        [DllImport("rstrtmgr.dll")]
        private static extern int RmGetList(
            uint dwSessionHandle,
            out uint pnProcInfoNeeded,
            ref uint pnProcInfo,
            [In, Out] RM_PROCESS_INFO[] rgAffectedApps,
            ref uint lpdwRebootReasons);

        [DllImport("rstrtmgr.dll")]
        private static extern int RmEndSession(uint pSessionHandle);

        public static string TryGetProcessImagePath(Process proc)
        {
            if (proc == null) return null;
            IntPtr handle = IntPtr.Zero;
            try
            {
                handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, proc.Id);
                if (handle != IntPtr.Zero)
                {
                    var sb = new StringBuilder(1024);
                    int size = sb.Capacity;
                    if (QueryFullProcessImageName(handle, 0, sb, ref size) && size > 0)
                    {
                        return sb.ToString();
                    }
                }
            }
            catch { }
            finally
            {
                if (handle != IntPtr.Zero)
                {
                    try { CloseHandle(handle); } catch { }
                }
            }
            try
            {
                return proc.MainModule != null ? proc.MainModule.FileName : null;
            }
            catch
            {
                return null;
            }
        }

        public static List<LockEntry> QueryRestartManagerLocks(string[] filePaths)
        {
            var results = new List<LockEntry>();
            if (filePaths == null || filePaths.Length == 0) return results;

            int selfPid = Process.GetCurrentProcess().Id;
            foreach (string filePath in filePaths)
            {
                if (string.IsNullOrWhiteSpace(filePath) || !File.Exists(filePath)) continue;
                uint handle;
                var key = new StringBuilder(Guid.NewGuid().ToString("N"));
                int rc = -1;
                try { rc = RmStartSession(out handle, 0, key); }
                catch { continue; }
                if (rc != 0) continue;
                try
                {
                    string[] resources = new[] { filePath };
                    if (RmRegisterResources(handle, 1, resources, 0, null, 0, null) != 0)
                        continue;

                    uint needed = 0;
                    uint count = 0;
                    uint rebootReasons = 0;
                    int listRc = RmGetList(handle, out needed, ref count, null, ref rebootReasons);
                    if (listRc == ERROR_MORE_DATA && needed > 0)
                    {
                        var infos = new RM_PROCESS_INFO[needed];
                        count = needed;
                        listRc = RmGetList(handle, out needed, ref count, infos, ref rebootReasons);
                        if (listRc == 0)
                        {
                            for (int i = 0; i < count; i++)
                            {
                                int pid = infos[i].Process.dwProcessId;
                                if (pid == selfPid || pid <= 0) continue;
                                string name = infos[i].strAppName;
                                if (string.IsNullOrWhiteSpace(name))
                                {
                                    try { using (var p = Process.GetProcessById(pid)) name = p.ProcessName; }
                                    catch { name = "process"; }
                                }
                                results.Add(new LockEntry
                                {
                                    Pid = pid,
                                    ProcessName = name ?? "process",
                                    Path = filePath,
                                    Reason = "file-handle-lock",
                                });
                            }
                        }
                    }
                }
                catch { }
                finally
                {
                    try { RmEndSession(handle); } catch { }
                }
            }
            return results;
        }

        private static bool IsFileLockedExclusively(string filePath)
        {
            try
            {
                using (var fs = new FileStream(filePath, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
                {
                    return false;
                }
            }
            catch (IOException)
            {
                return true;
            }
            catch (UnauthorizedAccessException)
            {
                return true;
            }
            catch
            {
                return false;
            }
        }

        public static List<LockEntry> DetectActiveLocks(string installDir)
        {
            var found = new List<LockEntry>();
            if (string.IsNullOrWhiteSpace(installDir) || !Directory.Exists(installDir))
                return found;

            string fullDir = Path.GetFullPath(installDir.Trim());
            string normDir = fullDir.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            string selfPath = Path.GetFullPath(Application.ExecutablePath);
            int selfPid = Process.GetCurrentProcess().Id;
            var dedup = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            Action<LockEntry> addEntry = (e) =>
            {
                string k = e.Pid + "|" + (e.Path ?? "") + "|" + (e.Reason ?? "");
                if (dedup.Add(k)) found.Add(e);
            };

            // 1) Scan running processes executing directly from inside installDir
            try
            {
                foreach (Process proc in Process.GetProcesses())
                {
                    try
                    {
                        if (proc.Id == selfPid) continue;
                        string img = TryGetProcessImagePath(proc);
                        if (!string.IsNullOrEmpty(img) && img.StartsWith(normDir, StringComparison.OrdinalIgnoreCase))
                        {
                            addEntry(new LockEntry
                            {
                                Pid = proc.Id,
                                ProcessName = proc.ProcessName ?? "process",
                                Path = img,
                                Reason = "running-in-install-dir",
                            });
                        }
                    }
                    catch { }
                    finally { try { proc.Dispose(); } catch { } }
                }
            }
            catch { }

            // 2) Probe key binary/runtime files inside installDir for active file locks + Restart Manager PID attribution
            var candidateFiles = new List<string>();
            string[] priorityRel = new[]
            {
                "知络 KnowWeave.exe",
                "Uninstall.exe",
                @"backend\native\webview2\WebView2Loader.dll",
                @"backend\native\webview2\Microsoft.Web.WebView2.Core.dll",
                @"backend\native\webview2\Microsoft.Web.WebView2.WinForms.dll",
                @"backend\.venv\Scripts\python.exe",
                @"backend\.venv\Scripts\pythonw.exe",
            };
            var seenFiles = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string rel in priorityRel)
            {
                string fp = Path.Combine(fullDir, rel);
                if (File.Exists(fp) && !string.Equals(Path.GetFullPath(fp), selfPath, StringComparison.OrdinalIgnoreCase))
                {
                    if (seenFiles.Add(fp)) candidateFiles.Add(fp);
                }
            }
            try
            {
                foreach (string fp in Directory.EnumerateFiles(fullDir, "*.*", SearchOption.AllDirectories))
                {
                    if (candidateFiles.Count >= 160) break;
                    string ext = Path.GetExtension(fp).ToLowerInvariant();
                    if (ext != ".exe" && ext != ".dll" && ext != ".pyd") continue;
                    if (string.Equals(Path.GetFullPath(fp), selfPath, StringComparison.OrdinalIgnoreCase)) continue;
                    if (seenFiles.Add(fp)) candidateFiles.Add(fp);
                }
            }
            catch { }

            var lockedFiles = new List<string>();
            foreach (string fp in candidateFiles)
            {
                if (IsFileLockedExclusively(fp)) lockedFiles.Add(fp);
            }

            if (lockedFiles.Count > 0)
            {
                var rmLocks = QueryRestartManagerLocks(lockedFiles.ToArray());
                var attributedPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var entry in rmLocks)
                {
                    attributedPaths.Add(entry.Path ?? "");
                    addEntry(entry);
                }
                foreach (string fp in lockedFiles)
                {
                    if (!attributedPaths.Contains(fp))
                    {
                        addEntry(new LockEntry
                        {
                            Pid = 0,
                            ProcessName = "unknown",
                            Path = fp,
                            Reason = "file-locked",
                        });
                    }
                }
            }

            return found;
        }

        public static string FormatLockReport(List<LockEntry> locks)
        {
            var sb = new StringBuilder();
            foreach (var l in locks)
            {
                sb.Append(" - PID ").Append(l.Pid)
                  .Append(" (").Append(l.ProcessName).Append(") [").Append(l.Reason).Append("] -> ")
                  .AppendLine(l.Path);
            }
            return sb.ToString().TrimEnd();
        }
    }

    internal static class JsonMini
    {
        public static string Escape(string s)
        {
            if (s == null) return "";
            var sb = new StringBuilder(s.Length + 8);
            foreach (char c in s)
            {
                switch (c)
                {
                    case '\\': sb.Append("\\\\"); break;
                    case '"': sb.Append("\\\""); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.AppendFormat("\\u{0:x4}", (int)c);
                        else sb.Append(c);
                        break;
                }
            }
            return sb.ToString();
        }

        public static string StringArray(List<string> items)
        {
            var sb = new StringBuilder("[");
            for (int i = 0; i < items.Count; i++)
            {
                if (i > 0) sb.Append(",");
                sb.Append("\"").Append(Escape(items[i])).Append("\"");
            }
            sb.Append("]");
            return sb.ToString();
        }
    }

    internal sealed class InstallProgress
    {
        public int StepIndex;
        public int Percent;
        public string StageTitle;
        public string DetailLine;
        public string SpeedOrMirror;
        public string ElapsedText;
        public string LogLine;
    }

    internal sealed class PypiMirror
    {
        public string Name;
        public string IndexUrl;
        public string Host;
        public int LatencyMs;
        public bool Reachable;
    }

    internal static class InstallerCore
    {
        public static Icon LoadEmbeddedIcon()
        {
            try
            {
                return Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            }
            catch
            {
                return SystemIcons.Application;
            }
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
                    StandardOutputEncoding = Encoding.UTF8,
                    StandardErrorEncoding = Encoding.UTF8,
                };
                using (Process p = Process.Start(psi))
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
                        if (maj == 3 && min >= 10) return true;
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

        public static string FindSystemPython()
        {
            string ver;
            List<string> skipped;
            return FindSystemPython(false, out ver, out skipped);
        }

        public static string FindSystemPython(bool pathOnly, out string versionText, out List<string> skipped)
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

        private static bool IsReparsePointPath(string path)
        {
            if (string.IsNullOrWhiteSpace(path)) return false;
            try
            {
                if (!File.Exists(path) && !Directory.Exists(path)) return false;
                return (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
            }
            catch
            {
                return true;
            }
        }

        internal static void AssertNoReparsePointAlongPath(string rootDir, string targetPath)
        {
            string fullRoot = Path.GetFullPath(rootDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string fullTarget = Path.GetFullPath(targetPath).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (IsReparsePointPath(fullRoot))
                throw new InvalidOperationException("检测到非法 NTFS 重解析点（符号链接/联接），已拒绝写入：" + fullRoot);

            if (string.Equals(fullRoot, fullTarget, StringComparison.OrdinalIgnoreCase))
                return;

            string prefix = fullRoot + Path.DirectorySeparatorChar;
            if (!fullTarget.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("目标路径越界：" + targetPath);

            string rel = fullTarget.Substring(prefix.Length);
            string cur = fullRoot;
            foreach (string seg in rel.Split(new[] { Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries))
            {
                cur = Path.Combine(cur, seg);
                if (IsReparsePointPath(cur))
                    throw new InvalidOperationException("检测到非法 NTFS 重解析点（符号链接/联接），已拒绝写入：" + cur);
            }
        }

        internal static void ValidateSafeUninstallDir(string rawDir)
        {
            if (string.IsNullOrWhiteSpace(rawDir))
                throw new InvalidOperationException("卸载目录不能为空。");

            string full = Path.GetFullPath(rawDir.Trim()).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (IsReparsePointPath(full))
                throw new InvalidOperationException("已拒绝卸载重解析点（符号链接/联接）目录：" + full);
            string root = (Path.GetPathRoot(full) ?? "").TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (string.IsNullOrEmpty(root) || string.Equals(full, root, StringComparison.OrdinalIgnoreCase) || full.Length <= 3)
                throw new InvalidOperationException("已拒绝卸载系统根目录：" + rawDir);

            string winDir = (Environment.GetFolderPath(Environment.SpecialFolder.Windows) ?? @"C:\Windows").TrimEnd(Path.DirectorySeparatorChar);
            if (string.Equals(full, winDir, StringComparison.OrdinalIgnoreCase) ||
                full.StartsWith(winDir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidOperationException("已拒绝卸载 Windows 系统目录：" + full);
            }

            string[] protectedExactRoots = new[]
            {
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                Path.GetTempPath(),
            };
            foreach (string prot in protectedExactRoots)
            {
                if (string.IsNullOrWhiteSpace(prot)) continue;
                string normProt = Path.GetFullPath(prot).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                if (string.Equals(full, normProt, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("已拒绝卸载受保护的系统/用户根目录：" + full);
            }

            bool hasAppExe = File.Exists(Path.Combine(full, "知络 KnowWeave.exe"));
            bool hasBackendMain = File.Exists(Path.Combine(full, @"backend\app\main.py"));
            if (!hasAppExe && !hasBackendMain)
                throw new InvalidOperationException("目标目录未包含知络 KnowWeave 安装标记（知络 KnowWeave.exe 或 backend\\app\\main.py），已拒绝卸载：" + full);
        }

        public static string FormatElapsed(TimeSpan elapsed)
        {
            if (elapsed.TotalSeconds < 0) elapsed = TimeSpan.Zero;
            int totalMins = (int)elapsed.TotalMinutes;
            return string.Format(CultureInfo.InvariantCulture, "{0:00}:{1:00}", totalMins, elapsed.Seconds);
        }

        public static string FormatBytes(long bytes)
        {
            if (bytes < 0) bytes = 0;
            if (bytes < 1024L) return bytes + " B";
            double kb = bytes / 1024.0;
            if (kb < 1024.0) return string.Format(CultureInfo.InvariantCulture, "{0:0.0} KB", kb);
            double mb = kb / 1024.0;
            if (mb < 1024.0) return string.Format(CultureInfo.InvariantCulture, "{0:0.0} MB", mb);
            double gb = mb / 1024.0;
            return string.Format(CultureInfo.InvariantCulture, "{0:0.00} GB", gb);
        }

        public static string FormatSpeed(double bytesPerSec)
        {
            if (bytesPerSec <= 0 || double.IsNaN(bytesPerSec) || double.IsInfinity(bytesPerSec))
                return "0.0 MB/s";
            if (bytesPerSec < 1024.0)
                return string.Format(CultureInfo.InvariantCulture, "{0:0} B/s", bytesPerSec);
            double kb = bytesPerSec / 1024.0;
            if (kb < 1024.0)
                return string.Format(CultureInfo.InvariantCulture, "{0:0.0} KB/s", kb);
            double mb = kb / 1024.0;
            return string.Format(CultureInfo.InvariantCulture, "{0:0.1} MB/s", mb);
        }

        public static bool PayloadHasBundledPython()
        {
            try
            {
                using (Stream resStream = Assembly.GetExecutingAssembly().GetManifestResourceStream("kw.payload.zip"))
                {
                    if (resStream == null) return false;
                    using (var archive = new ZipArchive(resStream, ZipArchiveMode.Read))
                    {
                        foreach (ZipArchiveEntry entry in archive.Entries)
                        {
                            string norm = (entry.FullName ?? "").Replace('\\', '/').TrimStart('/');
                            if (string.Equals(norm, "runtime/python/python.exe", StringComparison.OrdinalIgnoreCase))
                                return true;
                        }
                    }
                }
            }
            catch { }
            return false;
        }

        private static int CountRequirements(string reqFile)
        {
            int count = 0;
            try
            {
                if (!File.Exists(reqFile)) return 16;
                foreach (string raw in File.ReadAllLines(reqFile, Encoding.UTF8))
                {
                    string ln = (raw ?? "").Trim();
                    if (ln.Length == 0 || ln.StartsWith("#") || ln.StartsWith("-")) continue;
                    count++;
                }
            }
            catch { }
            return count > 0 ? count : 16;
        }

        private static string ExtractPipTarget(string rawRest)
        {
            string s = (rawRest ?? "").Trim();
            if (s.Length == 0) return "";
            int parenIdx = s.IndexOf(" (from ", StringComparison.OrdinalIgnoreCase);
            if (parenIdx > 0) s = s.Substring(0, parenIdx).Trim();
            if (s.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || s.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
            {
                int spaceIdx = s.IndexOf(' ');
                string urlPart = spaceIdx > 0 ? s.Substring(0, spaceIdx) : s;
                string tailPart = spaceIdx > 0 ? s.Substring(spaceIdx) : "";
                int slashIdx = urlPart.LastIndexOf('/');
                if (slashIdx >= 0 && slashIdx + 1 < urlPart.Length)
                    s = urlPart.Substring(slashIdx + 1) + tailPart;
            }
            if (s.Length > 72) s = s.Substring(0, 69) + "…";
            return s;
        }

        internal static List<PypiMirror> SelectFastestPypiMirrors(Action<string> logLine, CancellationToken ct)
        {
            ct.ThrowIfCancellationRequested();
            try
            {
                // Explicitly enable TLS 1.2 (3072) on .NET Framework 4.x
                ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072;
            }
            catch { }

            var mirrors = new List<PypiMirror>
            {
                new PypiMirror { Name = "清华源", IndexUrl = "https://pypi.tuna.tsinghua.edu.cn/simple", Host = "pypi.tuna.tsinghua.edu.cn", LatencyMs = int.MaxValue, Reachable = false },
                new PypiMirror { Name = "阿里云", IndexUrl = "https://mirrors.aliyun.com/pypi/simple/", Host = "mirrors.aliyun.com", LatencyMs = int.MaxValue, Reachable = false },
                new PypiMirror { Name = "中科大", IndexUrl = "https://pypi.mirrors.ustc.edu.cn/simple/", Host = "pypi.mirrors.ustc.edu.cn", LatencyMs = int.MaxValue, Reachable = false },
                new PypiMirror { Name = "PyPI 官方", IndexUrl = "https://pypi.org/simple", Host = "pypi.org", LatencyMs = int.MaxValue, Reachable = false },
            };

            var tasks = new Task[mirrors.Count];
            var activeReqs = new HttpWebRequest[mirrors.Count];

            for (int i = 0; i < mirrors.Count; i++)
            {
                int idx = i;
                PypiMirror m = mirrors[idx];
                tasks[idx] = Task.Run(() =>
                {
                    var sw = Stopwatch.StartNew();
                    try
                    {
                        if (ct.IsCancellationRequested) return;
                        HttpWebRequest req = (HttpWebRequest)WebRequest.Create(m.IndexUrl);
                        activeReqs[idx] = req;
                        req.Method = "HEAD";
                        req.Timeout = 1800;
                        req.ReadWriteTimeout = 1800;
                        req.AllowAutoRedirect = true;
                        req.KeepAlive = false;
                        req.UserAgent = "KnowWeave-Setup/" + InstallConfig.AppVersion;
                        using (var resp = (HttpWebResponse)req.GetResponse())
                        {
                            int code = (int)resp.StatusCode;
                            if (code >= 200 && code < 400)
                            {
                                m.LatencyMs = (int)Math.Max(1L, sw.ElapsedMilliseconds);
                                m.Reachable = true;
                            }
                        }
                    }
                    catch (WebException wex)
                    {
                        try
                        {
                            var httpResp = wex.Response as HttpWebResponse;
                            if (httpResp != null)
                            {
                                int code = (int)httpResp.StatusCode;
                                httpResp.Close();
                                if (code == 405 || (code >= 200 && code < 400))
                                {
                                    m.LatencyMs = (int)Math.Max(1L, sw.ElapsedMilliseconds);
                                    m.Reachable = true;
                                }
                            }
                        }
                        catch { }
                    }
                    catch { }
                });
            }

            try
            {
                var gateWatch = Stopwatch.StartNew();
                while (gateWatch.ElapsedMilliseconds < 2200)
                {
                    ct.ThrowIfCancellationRequested();
                    bool allDone = true;
                    for (int i = 0; i < tasks.Length; i++)
                    {
                        if (!tasks[i].IsCompleted) { allDone = false; break; }
                    }
                    if (allDone) break;
                    int waitSlice = (int)Math.Max(10L, Math.Min(80L, 2200L - gateWatch.ElapsedMilliseconds));
                    try { Task.WaitAll(tasks, waitSlice); } catch { }
                }
            }
            finally
            {
                for (int i = 0; i < activeReqs.Length; i++)
                {
                    if (!tasks[i].IsCompleted && activeReqs[i] != null)
                    {
                        try { activeReqs[i].Abort(); } catch { }
                    }
                }
            }

            ct.ThrowIfCancellationRequested();

            var ordered = new List<PypiMirror>(mirrors);
            ordered.Sort((a, b) =>
            {
                if (a.Reachable != b.Reachable) return a.Reachable ? -1 : 1;
                if (a.Reachable && b.Reachable) return a.LatencyMs.CompareTo(b.LatencyMs);
                return mirrors.IndexOf(a).CompareTo(mirrors.IndexOf(b));
            });

            if (logLine != null)
            {
                var summary = new StringBuilder("PyPI 镜像测速结果：");
                for (int i = 0; i < ordered.Count; i++)
                {
                    if (i > 0) summary.Append("，");
                    PypiMirror m = ordered[i];
                    if (m.Reachable)
                        summary.Append(m.Name).Append(" ").Append(m.LatencyMs).Append(" ms");
                    else
                        summary.Append(m.Name).Append(" 超时/不可达");
                }
                logLine(summary.ToString());

                if (ordered.Count > 0 && ordered[0].Reachable)
                {
                    logLine("已择优镜像：" + ordered[0].Name + " (" + ordered[0].LatencyMs + " ms)");
                }
                else
                {
                    logLine("未收到镜像快速响应，将按国内优先顺序自动回退尝试。");
                }
            }

            return ordered;
        }

        public static void RunInstall(InstallConfig cfg, Action<int, string> report)
        {
            Action<InstallProgress> adapter = null;
            if (report != null)
            {
                adapter = (p) =>
                {
                    if (p == null) return;
                    string msg = p.StageTitle ?? "";
                    if (!string.IsNullOrEmpty(p.DetailLine))
                    {
                        msg = string.IsNullOrEmpty(msg) ? p.DetailLine : (msg + " · " + p.DetailLine);
                    }
                    report(p.Percent, msg);
                };
            }
            RunInstall(cfg, adapter, CancellationToken.None);
        }

        public static void RunInstall(InstallConfig cfg, Action<InstallProgress> onProgress, CancellationToken cancelToken)
        {
            var totalWatch = Stopwatch.StartNew();
            Action<int, int, string, string, string, string> emit = (step, pct, stage, detail, speed, log) =>
            {
                if (onProgress == null) return;
                int clamped = Math.Max(0, Math.Min(100, pct));
                onProgress(new InstallProgress
                {
                    StepIndex = step,
                    Percent = clamped,
                    StageTitle = stage ?? "",
                    DetailLine = detail ?? "",
                    SpeedOrMirror = speed ?? "",
                    ElapsedText = FormatElapsed(totalWatch.Elapsed),
                    LogLine = log,
                });
            };

            cancelToken.ThrowIfCancellationRequested();
            if (cfg == null || string.IsNullOrWhiteSpace(cfg.InstallDir))
                throw new InvalidOperationException("安装目录不能为空。");

            string dir = Path.GetFullPath(cfg.InstallDir.Trim());
            emit(0, 3, "准备安装目录", dir, "", "准备安装目录：" + dir);
            AssertNoReparsePointAlongPath(dir, dir);
            if (Directory.Exists(dir))
            {
                emit(0, 6, "检查目录占用进程", dir, "", "检测安装目录内是否存在锁定或运行中的进程…");
                var locks = NativeProcessAndLock.DetectActiveLocks(dir);
                if (locks.Count > 0)
                {
                    string detail = NativeProcessAndLock.FormatLockReport(locks);
                    emit(0, 8, "检测到正在占用安装目录的进程", detail, "", "检测到占用进程：\r\n" + detail);
                    throw new InvalidOperationException("检测到以下进程正在占用安装目录，请先关闭知络 KnowWeave 后重试：\n" + detail);
                }
            }
            cancelToken.ThrowIfCancellationRequested();
            Directory.CreateDirectory(dir);
            AssertNoReparsePointAlongPath(dir, dir);
            string normInstallDir = dir.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            emit(0, 10, "安装目录已就绪", dir, "", "安装目录校验通过：" + dir);

            // Step 1: 字节加权 64 KB 平滑解压 kw.payload.zip (10% - 65%)
            using (Stream resStream = Assembly.GetExecutingAssembly().GetManifestResourceStream("kw.payload.zip"))
            {
                if (resStream == null)
                    throw new InvalidOperationException("安装包内部缺少应用数据资源（kw.payload.zip）。");

                using (var archive = new ZipArchive(resStream, ZipArchiveMode.Read))
                {
                    long totalBytes = 0;
                    int totalFiles = 0;
                    foreach (ZipArchiveEntry e in archive.Entries)
                    {
                        if (string.IsNullOrEmpty(e.FullName)) continue;
                        if (e.FullName.EndsWith("/") || string.IsNullOrEmpty(e.Name)) continue;
                        totalFiles++;
                        if (e.Length > 0) totalBytes += e.Length;
                    }

                    emit(
                        1,
                        10,
                        "正在释放应用文件",
                        string.Format(CultureInfo.InvariantCulture, "共 {0} 个文件（{1}）", totalFiles, FormatBytes(totalBytes)),
                        "",
                        string.Format(CultureInfo.InvariantCulture, "开始释放内置载荷：{0} 个文件，总计 {1}", totalFiles, FormatBytes(totalBytes))
                    );

                    byte[] buffer = new byte[65536];
                    var extractWatch = Stopwatch.StartNew();
                    long bytesDone = 0;
                    int filesDone = 0;
                    long lastReportMs = -1000;

                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        cancelToken.ThrowIfCancellationRequested();
                        string rel = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                        if (string.IsNullOrEmpty(rel)) continue;
                        string dest = Path.GetFullPath(Path.Combine(dir, rel));
                        if (!dest.StartsWith(normInstallDir, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException("检测到非法压缩路径：" + entry.FullName);

                        AssertNoReparsePointAlongPath(dir, dest);

                        if (entry.FullName.EndsWith("/") || string.IsNullOrEmpty(entry.Name))
                        {
                            Directory.CreateDirectory(dest);
                            continue;
                        }

                        string parent = Path.GetDirectoryName(dest);
                        if (!string.IsNullOrEmpty(parent))
                        {
                            AssertNoReparsePointAlongPath(dir, parent);
                            Directory.CreateDirectory(parent);
                        }
                        AssertNoReparsePointAlongPath(dir, dest);

                        bool partialCancelled = false;
                        try
                        {
                            using (Stream entryStream = entry.Open())
                            using (var outStream = new FileStream(dest, FileMode.Create, FileAccess.Write, FileShare.None, 65536))
                            {
                                int read;
                                while ((read = entryStream.Read(buffer, 0, buffer.Length)) > 0)
                                {
                                    cancelToken.ThrowIfCancellationRequested();
                                    outStream.Write(buffer, 0, read);
                                    bytesDone += read;

                                    long nowMs = extractWatch.ElapsedMilliseconds;
                                    if (nowMs - lastReportMs >= 60)
                                    {
                                        lastReportMs = nowMs;
                                        double ratio = totalBytes > 0
                                            ? Math.Min(1.0, (double)bytesDone / (double)totalBytes)
                                            : Math.Min(1.0, (double)(filesDone + 1) / (double)Math.Max(1, totalFiles));
                                        int pct = 10 + (int)Math.Round(55.0 * ratio);
                                        double sec = Math.Max(0.05, extractWatch.Elapsed.TotalSeconds);
                                        string speedText = FormatSpeed(bytesDone / sec);
                                        emit(
                                            1,
                                            pct,
                                            string.Format(CultureInfo.InvariantCulture, "正在释放应用文件 ({0}/{1})", Math.Min(filesDone + 1, Math.Max(1, totalFiles)), Math.Max(1, totalFiles)),
                                            "正在写入：" + entry.FullName,
                                            speedText,
                                            null
                                        );
                                    }
                                }
                            }
                        }
                        catch (OperationCanceledException)
                        {
                            partialCancelled = true;
                            throw;
                        }
                        finally
                        {
                            if (partialCancelled)
                            {
                                try { if (File.Exists(dest)) File.Delete(dest); } catch { }
                            }
                        }

                        try
                        {
                            if (entry.LastWriteTime.Year >= 1980)
                                File.SetLastWriteTime(dest, entry.LastWriteTime.DateTime);
                        }
                        catch { }

                        filesDone++;
                    }

                    double totalExtractSec = Math.Max(0.02, extractWatch.Elapsed.TotalSeconds);
                    string avgSpeed = FormatSpeed(bytesDone / totalExtractSec);
                    emit(
                        1,
                        65,
                        "应用文件释放完成",
                        string.Format(CultureInfo.InvariantCulture, "已释放 {0} 个文件（{1}）", filesDone, FormatBytes(bytesDone)),
                        avgSpeed,
                        string.Format(CultureInfo.InvariantCulture, "文件释放完成：{0} 个文件，总计 {1}，平均速度 {2}", filesDone, FormatBytes(bytesDone), avgSpeed)
                    );
                }
            }

            cancelToken.ThrowIfCancellationRequested();

            // 复制自身作为卸载程序
            string uninstExe = Path.Combine(dir, "Uninstall.exe");
            AssertNoReparsePointAlongPath(dir, uninstExe);
            try
            {
                if (!string.Equals(Path.GetFullPath(Application.ExecutablePath), Path.GetFullPath(uninstExe), StringComparison.OrdinalIgnoreCase))
                {
                    File.Copy(Application.ExecutablePath, uninstExe, true);
                }
            }
            catch { }

            string appExe = Path.Combine(dir, "知络 KnowWeave.exe");
            string icoPath = Path.Combine(dir, @"backend\native\knowweave.ico");
            string iconLoc = File.Exists(icoPath) ? (icoPath + ",0") : (appExe + ",0");

            emit(1, 70, "创建快捷方式", "配置桌面与“开始”菜单入口…", "", "正在创建快捷方式…");
            if (cfg.CreateDesktopShortcut)
            {
                string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                ShortcutHelper.Create(
                    Path.Combine(desktop, "知络 KnowWeave.lnk"),
                    appExe,
                    dir,
                    iconLoc,
                    "知络 KnowWeave v" + InstallConfig.AppVersion + " · AI 嵌入式知识库与自适应学习工作台"
                );
            }
            if (cfg.CreateStartMenuShortcut)
            {
                string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                string smFolder = Path.Combine(programs, "知络 KnowWeave");
                Directory.CreateDirectory(smFolder);
                ShortcutHelper.Create(
                    Path.Combine(smFolder, "知络 KnowWeave.lnk"),
                    appExe,
                    dir,
                    iconLoc,
                    "启动知络 KnowWeave"
                );
                ShortcutHelper.Create(
                    Path.Combine(smFolder, "卸载 知络 KnowWeave.lnk"),
                    uninstExe,
                    dir,
                    iconLoc,
                    "卸载知络 KnowWeave",
                    "/UNINSTALL /DIR=\"" + dir + "\""
                );
            }

            cancelToken.ThrowIfCancellationRequested();

            if (!cfg.SkipRegistry)
            {
                emit(1, 76, "写入卸载注册表", "登记 Windows 应用列表与卸载命令…", "", "正在写入 Windows 应用卸载注册表…");
                using (RegistryKey key = Registry.CurrentUser.CreateSubKey(InstallConfig.UninstallRegKey))
                {
                    if (key != null)
                    {
                        key.SetValue("DisplayName", InstallConfig.AppName);
                        key.SetValue("DisplayVersion", InstallConfig.AppVersion);
                        key.SetValue("Publisher", "KnowWeave");
                        key.SetValue("InstallLocation", dir);
                        key.SetValue("DisplayIcon", File.Exists(icoPath) ? icoPath : appExe);
                        key.SetValue("UninstallString", "\"" + uninstExe + "\" /UNINSTALL /DIR=\"" + dir + "\"");
                        key.SetValue("QuietUninstallString", "\"" + uninstExe + "\" /UNINSTALL /VERYSILENT /DIR=\"" + dir + "\"");
                        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    }
                }
            }

            cancelToken.ThrowIfCancellationRequested();

            // Step 2: 运行环境配置 (76% - 98%)
            string envWarning = null;
            string bundledPy = Path.Combine(dir, @"runtime\python\python.exe");
            if (File.Exists(bundledPy))
            {
                emit(
                    2,
                    92,
                    "已内置独立 Python 3.13 运行环境",
                    "跳过联网依赖配置，即开即用",
                    "内置 Python 3.13（免联网）",
                    "检测到内置独立 Python 3.13（runtime\\python\\python.exe），跳过联网依赖配置。"
                );
            }
            else if (cfg.SetupPythonEnv)
            {
                string venvPy = Path.Combine(dir, @"backend\.venv\Scripts\python.exe");
                string reqRuntime = Path.Combine(dir, @"backend\requirements-runtime.txt");
                string reqFile = File.Exists(reqRuntime) ? reqRuntime : Path.Combine(dir, @"backend\requirements.txt");
                if (File.Exists(venvPy))
                {
                    emit(
                        2,
                        94,
                        "检测到现有本地 Python 虚拟环境",
                        "沿用已有 backend\\.venv，跳过重复安装",
                        "已有虚拟环境",
                        "检测到已有本地虚拟环境：" + venvPy
                    );
                }
                else
                {
                    string sysPy = FindSystemPython();
                    if (!string.IsNullOrEmpty(sysPy) && File.Exists(reqFile))
                    {
                        emit(2, 78, "初始化本地 Python 虚拟环境", "使用：" + sysPy, "创建 .venv", "检测到系统 Python：" + sysPy);
                        int venvRc = RunCmdStreaming(
                            sysPy,
                            "-m venv \"" + Path.Combine(dir, @"backend\.venv") + "\"",
                            dir,
                            120000,
                            (ln) =>
                            {
                                emit(2, 79, "正在初始化本地虚拟环境", ln, "创建 .venv", ln);
                            },
                            cancelToken
                        );
                        if (venvRc != 0 || !File.Exists(venvPy))
                        {
                            envWarning = "Python 虚拟环境初始化失败（退出码 " + venvRc + "），请稍后手动检查 Python 环境。";
                            emit(2, 88, "虚拟环境初始化未完成", envWarning, "", envWarning);
                        }
                        else
                        {
                            emit(2, 80, "正在探测最快 PyPI 镜像源", "并发测速：清华源 / 阿里云 / 中科大 / PyPI 官方…", "镜像测速中…", "开始并发测速 4 组 PyPI 镜像源（单源 1800ms，总等待 <= 2200ms）…");
                            List<PypiMirror> mirrors = SelectFastestPypiMirrors(
                                (logLn) => emit(2, 80, "正在探测最快 PyPI 镜像源", logLn, "镜像测速中…", logLn),
                                cancelToken
                            );

                            int reqCount = CountRequirements(reqFile);
                            int estPackages = Math.Max(12, reqCount * 2);
                            int maxTries = Math.Min(3, mirrors.Count);
                            bool pipOk = false;
                            int lastPipRc = -1;

                            for (int mi = 0; mi < maxTries; mi++)
                            {
                                cancelToken.ThrowIfCancellationRequested();
                                PypiMirror mirror = mirrors[mi];
                                string mirrorTag = mirror.Reachable
                                    ? ("镜像：" + mirror.Name + " (" + mirror.LatencyMs + " ms)")
                                    : ("镜像：" + mirror.Name);
                                int pipPct = 81;
                                int collectedCount = 0;
                                int downloadedCount = 0;
                                string currentStage = "正在安装知络核心后端依赖";

                                emit(
                                    2,
                                    pipPct,
                                    currentStage,
                                    "正在连接 " + mirror.Name + " 解析依赖清单…",
                                    mirrorTag,
                                    string.Format(CultureInfo.InvariantCulture, "尝试镜像 [{0}/{1}]：{2} ({3})", mi + 1, maxTries, mirror.Name, mirror.IndexUrl)
                                );

                                string pipArgs = "-m pip install --disable-pip-version-check --prefer-binary --progress-bar off -i \"" + mirror.IndexUrl + "\" --trusted-host " + mirror.Host + " -r \"" + reqFile + "\"";
                                int pipRc = RunCmdStreaming(
                                    venvPy,
                                    pipArgs,
                                    dir,
                                    300000,
                                    (rawLine) =>
                                    {
                                        string ln = (rawLine ?? "").Trim();
                                        if (ln.Length == 0) return;

                                        string detail = ln;
                                        if (ln.StartsWith("Collecting ", StringComparison.OrdinalIgnoreCase))
                                        {
                                            collectedCount++;
                                            string pkg = ExtractPipTarget(ln.Substring(11));
                                            int target = 81 + (int)Math.Min(7, Math.Round(7.0 * collectedCount / (double)estPackages));
                                            if (target > pipPct) pipPct = target;
                                            currentStage = "正在解析并拉取依赖包";
                                            detail = "解析依赖：" + pkg;
                                        }
                                        else if (ln.StartsWith("Downloading ", StringComparison.OrdinalIgnoreCase))
                                        {
                                            downloadedCount++;
                                            string pkg = ExtractPipTarget(ln.Substring(12));
                                            int target = 84 + (int)Math.Min(9, Math.Round(9.0 * downloadedCount / (double)estPackages));
                                            if (target > pipPct) pipPct = target;
                                            currentStage = "正在下载 Python 依赖包";
                                            detail = "正在下载：" + pkg;
                                        }
                                        else if (ln.StartsWith("Using cached ", StringComparison.OrdinalIgnoreCase))
                                        {
                                            downloadedCount++;
                                            string pkg = ExtractPipTarget(ln.Substring(13));
                                            int target = 84 + (int)Math.Min(9, Math.Round(9.0 * downloadedCount / (double)estPackages));
                                            if (target > pipPct) pipPct = target;
                                            currentStage = "正在复用本地依赖缓存";
                                            detail = "命中缓存：" + pkg;
                                        }
                                        else if (ln.StartsWith("Building wheels for collected packages", StringComparison.OrdinalIgnoreCase))
                                        {
                                            if (pipPct < 93) pipPct = 93;
                                            currentStage = "正在构建本地扩展依赖";
                                            detail = ln.Length > 72 ? (ln.Substring(0, 69) + "…") : ln;
                                        }
                                        else if (ln.StartsWith("Installing collected packages:", StringComparison.OrdinalIgnoreCase))
                                        {
                                            if (pipPct < 95) pipPct = 95;
                                            currentStage = "正在安装已下载的依赖包";
                                            string pkgList = ln.Substring(30).Trim();
                                            int pkgNum = pkgList.Length == 0 ? 0 : pkgList.Split(',').Length;
                                            string preview = pkgList.Length > 46 ? (pkgList.Substring(0, 46) + "…") : pkgList;
                                            detail = pkgNum > 0
                                                ? string.Format(CultureInfo.InvariantCulture, "写入 {0} 个包：{1}", pkgNum, preview)
                                                : "正在写入依赖包到虚拟环境…";
                                        }
                                        else if (ln.StartsWith("Successfully installed", StringComparison.OrdinalIgnoreCase))
                                        {
                                            pipPct = 98;
                                            currentStage = "后端依赖安装完成";
                                            detail = "全部 Python 核心依赖已安装就绪";
                                        }
                                        else
                                        {
                                            detail = ln.Length > 72 ? (ln.Substring(0, 69) + "…") : ln;
                                        }

                                        emit(2, pipPct, currentStage, detail, mirrorTag, ln);
                                    },
                                    cancelToken
                                );

                                if (pipRc == 0)
                                {
                                    pipOk = true;
                                    emit(2, 98, "Python 依赖环境就绪", "已通过 " + mirror.Name + " 完成依赖安装", mirrorTag, "依赖安装成功（镜像：" + mirror.Name + "）。");
                                    break;
                                }

                                lastPipRc = pipRc;
                                cancelToken.ThrowIfCancellationRequested();
                                if (mi + 1 < maxTries)
                                {
                                    string nextName = mirrors[mi + 1].Name;
                                    emit(
                                        2,
                                        81,
                                        "首选镜像安装受阻，切换备用镜像",
                                        "正在顺延尝试：" + nextName,
                                        "切换至：" + nextName,
                                        string.Format(CultureInfo.InvariantCulture, "镜像 {0} 安装失败（退出码 {1}），自动顺延尝试下一个镜像：{2}", mirror.Name, pipRc, nextName)
                                    );
                                }
                            }

                            if (!pipOk)
                            {
                                envWarning = "后端依赖安装未成功（pip 退出码 " + lastPipRc + "），请联网后重新运行依赖安装。";
                                emit(2, 95, "后端依赖安装未成功", envWarning, "", envWarning);
                            }
                        }
                    }
                    else
                    {
                        envWarning = "未检测到本机 Python，已跳过虚拟环境初始化（启动前请安装 Python 3.10+）。";
                        emit(2, 92, "未检测到本机 Python", envWarning, "", envWarning);
                    }
                }
            }
            else
            {
                emit(2, 95, "已按选项跳过 Python 环境配置", "安装完成后可按需手动配置环境", "已跳过", "用户已关闭自动 Python 环境配置。");
            }

            cancelToken.ThrowIfCancellationRequested();

            // Step 3: 完成 (100%)
            ShellRefresh.RefreshIcons();
            if (!string.IsNullOrEmpty(envWarning))
            {
                emit(3, 100, "应用文件已释放，但环境初始化有提醒", envWarning, "", "安装完成（含环境提醒）：" + envWarning);
            }
            else
            {
                emit(3, 100, "知络 KnowWeave v" + InstallConfig.AppVersion + " 安装完成！", "点击“完成”即可开始使用知络工作台", "", "知络 KnowWeave v" + InstallConfig.AppVersion + " 安装完成！");
            }
        }

        private static int RunCmd(string file, string args, string workDir, int timeoutMs)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = file,
                    Arguments = args,
                    WorkingDirectory = workDir,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                };
                using (Process p = Process.Start(psi))
                {
                    if (p == null) return -1;
                    if (!p.WaitForExit(timeoutMs))
                    {
                        try { p.Kill(); } catch { }
                        try { p.WaitForExit(2000); } catch { }
                        return -2;
                    }
                    return p.ExitCode;
                }
            }
            catch
            {
                return -1;
            }
        }

        private static void KillProcessTree(Process p)
        {
            if (p == null) return;
            int pid = 0;
            try { pid = p.Id; } catch { }
            if (pid > 0)
            {
                try
                {
                    var tk = new ProcessStartInfo
                    {
                        FileName = "taskkill",
                        Arguments = "/PID " + pid + " /T /F",
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        WindowStyle = ProcessWindowStyle.Hidden,
                    };
                    using (Process kp = Process.Start(tk))
                    {
                        if (kp != null) kp.WaitForExit(3000);
                    }
                }
                catch { }
            }
            try
            {
                if (!p.HasExited) p.Kill();
            }
            catch { }
            try { p.WaitForExit(2000); } catch { }
        }

        private static int RunCmdStreaming(
            string file,
            string args,
            string workDir,
            int timeoutMs,
            Action<string> onLine,
            CancellationToken ct)
        {
            ct.ThrowIfCancellationRequested();
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = file,
                    Arguments = args,
                    WorkingDirectory = workDir,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8,
                    StandardErrorEncoding = Encoding.UTF8,
                };
                try
                {
                    psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                    psi.EnvironmentVariables["PYTHONUTF8"] = "1";
                    psi.EnvironmentVariables["PIP_NO_COLOR"] = "1";
                }
                catch { }

                using (var p = new Process { StartInfo = psi })
                {
                    object lineLock = new object();
                    DataReceivedEventHandler handler = (s, e) =>
                    {
                        if (e == null || string.IsNullOrEmpty(e.Data)) return;
                        if (onLine != null)
                        {
                            lock (lineLock)
                            {
                                try { onLine(e.Data); } catch { }
                            }
                        }
                    };
                    p.OutputDataReceived += handler;
                    p.ErrorDataReceived += handler;

                    if (!p.Start()) return -1;
                    p.BeginOutputReadLine();
                    p.BeginErrorReadLine();

                    var sw = Stopwatch.StartNew();
                    while (!p.WaitForExit(200))
                    {
                        if (ct.IsCancellationRequested)
                        {
                            KillProcessTree(p);
                            ct.ThrowIfCancellationRequested();
                        }
                        if (timeoutMs > 0 && sw.ElapsedMilliseconds >= timeoutMs)
                        {
                            KillProcessTree(p);
                            return -2;
                        }
                    }
                    try { p.WaitForExit(); } catch { }
                    return p.ExitCode;
                }
            }
            catch (OperationCanceledException)
            {
                throw;
            }
            catch
            {
                return -1;
            }
        }

        public static void RunUninstall(InstallConfig cfg, Action<int, string> report)
        {
            ValidateSafeUninstallDir(cfg.InstallDir);
            string dir = Path.GetFullPath(cfg.InstallDir.Trim());

            // 1) Detect & stop running KnowWeave processes FIRST before mutating shortcuts, registry, or files.
            report(15, "正在检测并停止运行中的知络进程…");
            var initialLocks = NativeProcessAndLock.DetectActiveLocks(dir);
            if (initialLocks.Count > 0)
            {
                report(20, "检测到占用进程：\n" + NativeProcessAndLock.FormatLockReport(initialLocks));
            }
            try
            {
                string normDir = dir.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                int selfPid = Process.GetCurrentProcess().Id;
                foreach (Process proc in Process.GetProcesses())
                {
                    try
                    {
                        if (proc.Id == selfPid) continue;
                        string pname = (proc.ProcessName ?? "").ToLowerInvariant();
                        if (!pname.Contains("knowweave") && !pname.Contains("知络") && pname != "python" && pname != "pythonw")
                            continue;
                        string modPath = NativeProcessAndLock.TryGetProcessImagePath(proc);
                        if (!string.IsNullOrEmpty(modPath) && modPath.StartsWith(normDir, StringComparison.OrdinalIgnoreCase))
                        {
                            proc.Kill();
                            proc.WaitForExit(3000);
                        }
                    }
                    catch { }
                    finally { try { proc.Dispose(); } catch { } }
                }
            }
            catch { }

            var remainingLocks = NativeProcessAndLock.DetectActiveLocks(dir);
            if (remainingLocks.Count > 0)
            {
                string detail = NativeProcessAndLock.FormatLockReport(remainingLocks);
                throw new InvalidOperationException("仍有进程占用程序文件，请先关闭后再卸载：\n" + detail);
            }

            // 2) Only after locks are clear, remove shortcuts (respecting /NOSHORTCUTS) and uninstall registry entry.
            if (cfg.CreateDesktopShortcut || cfg.CreateStartMenuShortcut)
            {
                report(40, "正在移除快捷方式…");
                if (cfg.CreateDesktopShortcut)
                {
                    try
                    {
                        string deskLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "知络 KnowWeave.lnk");
                        if (File.Exists(deskLnk)) File.Delete(deskLnk);
                    }
                    catch { }
                }
                if (cfg.CreateStartMenuShortcut)
                {
                    try
                    {
                        string smFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "知络 KnowWeave");
                        if (Directory.Exists(smFolder)) Directory.Delete(smFolder, true);
                    }
                    catch { }
                }
            }

            if (!cfg.SkipRegistry)
            {
                report(50, "正在清理注册表项…");
                try { Registry.CurrentUser.DeleteSubKeyTree(InstallConfig.UninstallRegKey, false); } catch { }
            }

            report(65, "正在清理程序文件与本地虚拟环境（保留用户数据目录 backend\\data 与 backend\\vault 若存在）…");
            string[] itemsToRemove = new[]
            {
                "知络 KnowWeave.exe",
                "知络 KnowWeave.exe.config",
                "start.bat",
                "start_lan.bat",
                "README.md",
                "frontend",
                "knowweave-content-packs",
                @"backend\app",
                @"backend\native",
                @"backend\.venv",
                @"backend\requirements.txt",
            };
            foreach (string rel in itemsToRemove)
            {
                string full = Path.Combine(dir, rel);
                if (!File.Exists(full) && !Directory.Exists(full)) continue;
                AssertNoReparsePointAlongPath(dir, full);
                try
                {
                    if (File.Exists(full)) File.Delete(full);
                    else if (Directory.Exists(full)) Directory.Delete(full, true);
                }
                catch (Exception ex)
                {
                    throw new InvalidOperationException("清理失败（文件可能仍被占用）：" + full + " (" + ex.Message + ")", ex);
                }
            }

            // 如果目录里无用户数据（backend\data / backend\vault），彻底零残留清理空目录与 Uninstall.exe
            try
            {
                string selfFull = Path.GetFullPath(Application.ExecutablePath);
                string dataDir = Path.Combine(dir, @"backend\data");
                string vaultDir = Path.Combine(dir, @"backend\vault");
                bool hasUserData = Directory.Exists(dataDir) || Directory.Exists(vaultDir);
                if (!hasUserData)
                {
                    string backendDir = Path.Combine(dir, "backend");
                    if (Directory.Exists(backendDir) && Directory.GetFileSystemEntries(backendDir).Length == 0)
                        Directory.Delete(backendDir, false);

                    string uninst = Path.Combine(dir, "Uninstall.exe");
                    if (File.Exists(uninst))
                    {
                        if (!string.Equals(Path.GetFullPath(uninst), selfFull, StringComparison.OrdinalIgnoreCase))
                        {
                            File.Delete(uninst);
                        }
                        else
                        {
                            ScheduleSelfDelete(selfFull, dir);
                        }
                    }

                    if (Directory.Exists(dir) && Directory.GetFileSystemEntries(dir).Length == 0)
                        Directory.Delete(dir, false);
                }
            }
            catch { }

            ShellRefresh.RefreshIcons();
            report(100, "知络 KnowWeave 已卸载完成。");
        }

        private static void ScheduleSelfDelete(string exePath, string installDir)
        {
            try
            {
                string cmdArgs = "/C ping 127.0.0.1 -n 2 >NUL & del /F /Q \"" + exePath + "\" & rd \"" + installDir + "\"";
                Process.Start(new ProcessStartInfo
                {
                    FileName = "cmd.exe",
                    Arguments = cmdArgs,
                    WorkingDirectory = Path.GetTempPath(),
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden,
                });
            }
            catch { }
        }
    }

    internal static class NativeDpiAndChrome
    {
        private static readonly IntPtr DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = new IntPtr(-4);
        private const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
        private const int DWMWA_BORDER_COLOR = 34;
        private const int DWMWA_CAPTION_COLOR = 35;
        private const int DWMWA_TEXT_COLOR = 36;
        private const int DWMWCP_ROUND = 2;

        [DllImport("user32.dll")]
        private static extern bool SetProcessDpiAwarenessContext(IntPtr dpiContext);

        [DllImport("shcore.dll")]
        private static extern int SetProcessDpiAwareness(int value);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        private static extern uint GetDpiForSystem();

        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

        public static void EnablePerMonitorV2()
        {
            try
            {
                if (SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)) return;
            }
            catch { }
            try
            {
                if (SetProcessDpiAwareness(2) == 0) return;
            }
            catch { }
            try { SetProcessDPIAware(); } catch { }
        }

        public static float GetScale()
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
                    if (g.DpiX >= 96f && g.DpiX <= 480f) return g.DpiX / 96f;
                }
            }
            catch { }
            return 1f;
        }

        public static void ApplyWarmPaperTitleBar(IntPtr hwnd)
        {
            if (hwnd == IntPtr.Zero) return;
            try
            {
                int round = DWMWCP_ROUND;
                DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ref round, sizeof(int));
                // COLORREF is 0x00BBGGRR: #FCF9F4 -> 0x00F4F9FC, #231D17 -> 0x00171D23, #CFC3AE -> 0x00AEC3CF
                int captionCol = 0x00F4F9FC;
                DwmSetWindowAttribute(hwnd, DWMWA_CAPTION_COLOR, ref captionCol, sizeof(int));
                int textCol = 0x00171D23;
                DwmSetWindowAttribute(hwnd, DWMWA_TEXT_COLOR, ref textCol, sizeof(int));
                int borderCol = 0x00AEC3CF;
                DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ref borderCol, sizeof(int));
            }
            catch { }
        }
    }

    internal sealed class KnowWeaveLogoBox : Control
    {
        public KnowWeaveLogoBox()
        {
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
            g.Clear(Parent != null ? Parent.BackColor : Color.FromArgb(252, 249, 244));

            float pad = Math.Max(1.5f, Width * 0.04f);
            float sz = Math.Min(Width, Height) - pad * 2f;
            float rx = (Width - sz) / 2f;
            float ry = (Height - sz) / 2f;
            float rad = sz * 0.25f;

            var rect = new RectangleF(rx, ry, sz, sz);
            using (var path = new System.Drawing.Drawing2D.GraphicsPath())
            {
                float d = rad * 2f;
                path.AddArc(rect.X, rect.Y, d, d, 180, 90);
                path.AddArc(rect.Right - d, rect.Y, d, d, 270, 90);
                path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
                path.AddArc(rect.X, rect.Bottom - d, d, d, 90, 90);
                path.CloseFigure();

                using (var fill = new SolidBrush(Color.FromArgb(18, 22, 38)))
                using (var border = new Pen(Color.FromArgb(45, 53, 82), Math.Max(1.2f, sz * 0.032f)))
                {
                    g.FillPath(fill, path);
                    g.DrawPath(border, path);
                }
            }

            float cx = Width / 2f;
            float cy = Height / 2f;
            float orbR = sz * 0.305f;
            using (var orbPen = new Pen(Color.FromArgb(244, 246, 251), Math.Max(1.4f, sz * 0.046f)))
            {
                var st = g.Save();
                g.TranslateTransform(cx, cy);
                for (int i = 0; i < 3; i++)
                {
                    g.DrawEllipse(orbPen, -orbR, -orbR * 0.44f, orbR * 2f, orbR * 0.88f);
                    g.RotateTransform(60f);
                }
                g.Restore(st);
            }
            float coreR = sz * 0.092f;
            using (var core = new SolidBrush(Color.FromArgb(91, 108, 242)))
            {
                g.FillEllipse(core, cx - coreR, cy - coreR, coreR * 2f, coreR * 2f);
            }
            float dotR = sz * 0.042f;
            using (var dot = new SolidBrush(Color.FromArgb(248, 250, 255)))
            {
                g.FillEllipse(dot, cx - dotR, cy - dotR, dotR * 2f, dotR * 2f);
            }
        }
    }

    internal sealed class KnowWeaveProgressBar : Control
    {
        private int _value;
        private bool _active;
        private float _sweep;
        private readonly System.Windows.Forms.Timer _timer;

        public int Value
        {
            get { return _value; }
            set
            {
                int v = Math.Max(0, Math.Min(100, value));
                if (_value != v) { _value = v; Invalidate(); }
            }
        }

        public bool Active
        {
            get { return _active; }
            set
            {
                _active = value;
                if (_active) _timer.Start();
                else _timer.Stop();
                Invalidate();
            }
        }

        public KnowWeaveProgressBar()
        {
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
            Height = 10;
            _timer = new System.Windows.Forms.Timer { Interval = 28 };
            _timer.Tick += (s, e) =>
            {
                _sweep = (_sweep + 0.03f) % 1f;
                Invalidate();
            };
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && _timer != null)
            {
                _timer.Stop();
                _timer.Dispose();
            }
            base.Dispose(disposing);
        }

        private static System.Drawing.Drawing2D.GraphicsPath Rounded(RectangleF r, float rad)
        {
            float d = Math.Min(rad * 2f, Math.Min(r.Width, r.Height));
            var p = new System.Drawing.Drawing2D.GraphicsPath();
            if (d <= 0.1f) { p.AddRectangle(r); return p; }
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.Clear(Parent != null ? Parent.BackColor : Color.FromArgb(246, 242, 233));

            var rect = new RectangleF(0.5f, 1f, Math.Max(2f, Width - 1f), Math.Max(4f, Height - 2f));
            float rad = rect.Height / 2f;
            using (var trackPath = Rounded(rect, rad))
            using (var trackFill = new SolidBrush(Color.FromArgb(234, 227, 214)))
            using (var trackBorder = new Pen(Color.FromArgb(207, 195, 174), 1f))
            {
                g.FillPath(trackFill, trackPath);
                if (_value > 0)
                {
                    float fillW = Math.Max(rect.Height, rect.Width * (_value / 100f));
                    var fillRect = new RectangleF(rect.X, rect.Y, Math.Min(rect.Width, fillW), rect.Height);
                    Color fillCol = _value >= 100 ? Color.FromArgb(31, 110, 84) : Color.FromArgb(154, 82, 30);
                    var prevClip = g.Save();
                    g.SetClip(trackPath);
                    using (var fillPath = Rounded(fillRect, rad))
                    using (var fillBrush = new SolidBrush(fillCol))
                    {
                        g.FillPath(fillBrush, fillPath);
                    }
                    if (_active && _value < 100 && fillRect.Width > 24f)
                    {
                        float sheenW = Math.Max(26f, fillRect.Width * 0.28f);
                        float sheenX = fillRect.X - sheenW + (fillRect.Width + sheenW) * _sweep;
                        var sheenRect = new RectangleF(sheenX, fillRect.Y, sheenW, fillRect.Height);
                        using (var sheenBrush = new System.Drawing.Drawing2D.LinearGradientBrush(
                            sheenRect,
                            Color.FromArgb(0, 255, 253, 249),
                            Color.FromArgb(72, 255, 253, 249),
                            0f))
                        {
                            g.FillRectangle(sheenBrush, sheenRect);
                        }
                    }
                    g.Restore(prevClip);
                }
                g.DrawPath(trackBorder, trackPath);
            }
        }
    }

    internal static class KnowWeaveGfx
    {
        public static System.Drawing.Drawing2D.GraphicsPath CreateRoundedRect(RectangleF r, float radius)
        {
            var path = new System.Drawing.Drawing2D.GraphicsPath();
            if (r.Width <= 0.1f || r.Height <= 0.1f)
            {
                path.AddRectangle(r);
                return path;
            }
            float rad = Math.Max(0f, Math.Min(radius, Math.Min(r.Width, r.Height) / 2f));
            float d = rad * 2f;
            if (d <= 0.2f)
            {
                path.AddRectangle(r);
                return path;
            }
            path.AddArc(r.X, r.Y, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }
    }

    internal sealed class KnowWeaveCardPanel : Panel
    {
        private float _cornerRadius = 10f;
        private Color _borderColor = Color.FromArgb(223, 214, 197);

        public float CornerRadius
        {
            get { return _cornerRadius; }
            set { _cornerRadius = Math.Max(0f, value); Invalidate(); }
        }

        public Color BorderColor
        {
            get { return _borderColor; }
            set { _borderColor = value; Invalidate(); }
        }

        public KnowWeaveCardPanel()
        {
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
            BackColor = Color.FromArgb(252, 249, 244);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
            g.Clear(Parent != null ? Parent.BackColor : Color.FromArgb(246, 242, 233));

            var rect = new RectangleF(0.5f, 0.5f, Math.Max(2f, Width - 1.5f), Math.Max(2f, Height - 1.5f));
            using (var path = KnowWeaveGfx.CreateRoundedRect(rect, _cornerRadius))
            using (var bg = new SolidBrush(BackColor))
            using (var border = new Pen(_borderColor, 1f))
            {
                g.FillPath(bg, path);
                g.DrawPath(border, path);
            }
        }
    }

    internal enum KnowWeaveButtonStyle
    {
        Primary,
        Secondary,
        Ghost,
    }

    internal sealed class KnowWeaveButton : Control, IButtonControl
    {
        private KnowWeaveButtonStyle _style = KnowWeaveButtonStyle.Secondary;
        private bool _successMode = false;
        private bool _pillShape = false;
        private float _cornerRadius = 10f;
        private bool _hovered = false;
        private bool _pressed = false;
        private bool _isDefault = false;
        private DialogResult _dialogResult = DialogResult.None;

        public KnowWeaveButtonStyle ButtonStyle
        {
            get { return _style; }
            set { if (_style != value) { _style = value; Invalidate(); } }
        }

        public bool SuccessMode
        {
            get { return _successMode; }
            set { if (_successMode != value) { _successMode = value; Invalidate(); } }
        }

        public bool PillShape
        {
            get { return _pillShape; }
            set { if (_pillShape != value) { _pillShape = value; Invalidate(); } }
        }

        public float CornerRadius
        {
            get { return _cornerRadius; }
            set { _cornerRadius = Math.Max(0f, value); Invalidate(); }
        }

        public DialogResult DialogResult
        {
            get { return _dialogResult; }
            set { _dialogResult = value; }
        }

        public KnowWeaveButton()
        {
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw |
                ControlStyles.Selectable |
                ControlStyles.StandardClick,
                true);
            SetStyle(ControlStyles.StandardDoubleClick, false);
            TabStop = true;
            Cursor = Cursors.Hand;
        }

        public void NotifyDefault(bool value)
        {
            if (_isDefault != value)
            {
                _isDefault = value;
                Invalidate();
            }
        }

        public void PerformClick()
        {
            if (Enabled && Visible)
                OnClick(EventArgs.Empty);
        }

        protected override void OnTextChanged(EventArgs e)
        {
            base.OnTextChanged(e);
            Invalidate();
        }

        protected override void OnEnabledChanged(EventArgs e)
        {
            base.OnEnabledChanged(e);
            if (!Enabled)
            {
                _hovered = false;
                _pressed = false;
            }
            Cursor = Enabled ? Cursors.Hand : Cursors.Default;
            Invalidate();
        }

        protected override void OnMouseEnter(EventArgs e)
        {
            base.OnMouseEnter(e);
            if (Enabled) { _hovered = true; Invalidate(); }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            if (_hovered || _pressed) { _hovered = false; _pressed = false; Invalidate(); }
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (Enabled && e.Button == MouseButtons.Left)
            {
                if (TabStop) Focus();
                _pressed = true;
                Invalidate();
            }
        }

        protected override void OnMouseUp(MouseEventArgs e)
        {
            base.OnMouseUp(e);
            if (_pressed)
            {
                _pressed = false;
                Invalidate();
            }
        }

        protected override void OnGotFocus(EventArgs e)
        {
            base.OnGotFocus(e);
            Invalidate();
        }

        protected override void OnLostFocus(EventArgs e)
        {
            base.OnLostFocus(e);
            _pressed = false;
            Invalidate();
        }

        protected override bool IsInputKey(Keys keyData)
        {
            Keys k = keyData & Keys.KeyCode;
            if (k == Keys.Space || k == Keys.Enter) return true;
            return base.IsInputKey(keyData);
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (!Enabled) return;
            if (e.KeyCode == Keys.Space || e.KeyCode == Keys.Enter)
            {
                _pressed = true;
                Invalidate();
                e.Handled = true;
                if (e.KeyCode == Keys.Enter)
                {
                    _pressed = false;
                    Invalidate();
                    PerformClick();
                }
            }
        }

        protected override void OnKeyUp(KeyEventArgs e)
        {
            base.OnKeyUp(e);
            if (e.KeyCode == Keys.Space && _pressed)
            {
                _pressed = false;
                Invalidate();
                e.Handled = true;
                PerformClick();
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            Color parentBg = Parent != null ? Parent.BackColor : Color.FromArgb(246, 242, 233);
            g.Clear(parentBg);

            var rect = new RectangleF(1f, 1f, Math.Max(2f, Width - 2.5f), Math.Max(2f, Height - 2.5f));
            float rad = _pillShape ? (rect.Height / 2f) : _cornerRadius;

            Color fillCol = parentBg;
            Color borderCol = Color.Transparent;
            Color textCol = Color.FromArgb(35, 29, 23);
            bool drawFill = true;
            bool drawBorder = false;

            if (_style == KnowWeaveButtonStyle.Primary)
            {
                if (!Enabled)
                {
                    fillCol = _successMode ? Color.FromArgb(148, 186, 173) : Color.FromArgb(207, 184, 162);
                    textCol = Color.FromArgb(250, 246, 240);
                }
                else if (_successMode)
                {
                    fillCol = _pressed
                        ? Color.FromArgb(19, 74, 56)
                        : (_hovered ? Color.FromArgb(24, 92, 70) : Color.FromArgb(31, 110, 84));
                    textCol = Color.FromArgb(255, 253, 249);
                }
                else
                {
                    fillCol = _pressed
                        ? Color.FromArgb(111, 55, 18)
                        : (_hovered ? Color.FromArgb(132, 68, 24) : Color.FromArgb(154, 82, 30));
                    textCol = Color.FromArgb(255, 253, 249);
                }
            }
            else if (_style == KnowWeaveButtonStyle.Secondary)
            {
                drawBorder = true;
                if (!Enabled)
                {
                    fillCol = Color.FromArgb(243, 238, 228);
                    borderCol = Color.FromArgb(222, 213, 197);
                    textCol = Color.FromArgb(168, 157, 141);
                }
                else if (_pressed)
                {
                    fillCol = Color.FromArgb(227, 217, 197);
                    borderCol = Color.FromArgb(182, 165, 139);
                    textCol = Color.FromArgb(35, 29, 23);
                }
                else if (_hovered)
                {
                    fillCol = Color.FromArgb(237, 231, 218);
                    borderCol = Color.FromArgb(191, 175, 150);
                    textCol = Color.FromArgb(35, 29, 23);
                }
                else
                {
                    fillCol = Color.FromArgb(252, 249, 244);
                    borderCol = Color.FromArgb(207, 195, 174);
                    textCol = Color.FromArgb(35, 29, 23);
                }
            }
            else
            {
                // Ghost style: transparent rest state, soft warm-paper rounded hover/press
                if (!Enabled)
                {
                    drawFill = false;
                    textCol = Color.FromArgb(182, 169, 153);
                }
                else if (_pressed)
                {
                    fillCol = Color.FromArgb(227, 217, 197);
                    textCol = Color.FromArgb(111, 55, 18);
                }
                else if (_hovered)
                {
                    fillCol = Color.FromArgb(237, 231, 218);
                    textCol = Color.FromArgb(132, 68, 24);
                }
                else
                {
                    drawFill = false;
                    textCol = Color.FromArgb(154, 82, 30);
                }
            }

            using (var path = KnowWeaveGfx.CreateRoundedRect(rect, rad))
            {
                if (drawFill)
                {
                    using (var fillBrush = new SolidBrush(fillCol))
                    {
                        g.FillPath(fillBrush, path);
                    }
                }
                if (drawBorder)
                {
                    using (var borderPen = new Pen(borderCol, 1f))
                    {
                        g.DrawPath(borderPen, path);
                    }
                }
            }

            if (Focused && Enabled)
            {
                var fRect = new RectangleF(rect.X + 2f, rect.Y + 2f, Math.Max(2f, rect.Width - 4f), Math.Max(2f, rect.Height - 4f));
                float fRad = _pillShape ? (fRect.Height / 2f) : Math.Max(2f, rad - 1.5f);
                Color focusCol = _style == KnowWeaveButtonStyle.Primary
                    ? Color.FromArgb(205, 255, 253, 249)
                    : Color.FromArgb(190, 154, 82, 30);
                using (var fPath = KnowWeaveGfx.CreateRoundedRect(fRect, fRad))
                using (var fPen = new Pen(focusCol, 1.15f))
                {
                    fPen.DashStyle = System.Drawing.Drawing2D.DashStyle.Dot;
                    g.DrawPath(fPen, fPath);
                }
            }

            var textRect = new RectangleF(rect.X + 6f, rect.Y + 0.5f, Math.Max(2f, rect.Width - 12f), rect.Height);
            using (var sf = new StringFormat
            {
                Alignment = StringAlignment.Center,
                LineAlignment = StringAlignment.Center,
                FormatFlags = StringFormatFlags.NoWrap,
                Trimming = StringTrimming.EllipsisCharacter,
            })
            using (var textBrush = new SolidBrush(textCol))
            {
                g.DrawString(Text ?? "", Font, textBrush, textRect, sf);
            }
        }
    }

    internal sealed class KnowWeavePillBadge : Control
    {
        private Color _fillColor = Color.FromArgb(242, 232, 219);
        private Color _borderColor = Color.FromArgb(227, 212, 191);
        private Color _textColor = Color.FromArgb(154, 82, 30);

        public Color FillColor
        {
            get { return _fillColor; }
            set { _fillColor = value; Invalidate(); }
        }

        public Color BorderColor
        {
            get { return _borderColor; }
            set { _borderColor = value; Invalidate(); }
        }

        public Color TextColor
        {
            get { return _textColor; }
            set { _textColor = value; Invalidate(); }
        }

        public KnowWeavePillBadge()
        {
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
            TabStop = false;
        }

        public void SizeToFit(float dpi, int padX, int heightLogical)
        {
            float scale = dpi > 0.5f ? dpi : 1f;
            int h = Math.Max(18, (int)Math.Round(heightLogical * scale));
            int w;
            using (var bmp = new Bitmap(1, 1))
            using (var g = Graphics.FromImage(bmp))
            {
                g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
                SizeF sz = g.MeasureString(Text ?? "", Font);
                w = (int)Math.Ceiling(sz.Width) + (int)Math.Round(padX * 2f * scale);
            }
            Size = new Size(Math.Max(h + 8, w), h);
        }

        protected override void OnTextChanged(EventArgs e)
        {
            base.OnTextChanged(e);
            Invalidate();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            Color parentBg = Parent != null ? Parent.BackColor : Color.FromArgb(252, 249, 244);
            g.Clear(parentBg);

            var rect = new RectangleF(0.5f, 0.5f, Math.Max(2f, Width - 1.5f), Math.Max(2f, Height - 1.5f));
            float rad = rect.Height / 2f;
            using (var path = KnowWeaveGfx.CreateRoundedRect(rect, rad))
            using (var fill = new SolidBrush(_fillColor))
            using (var border = new Pen(_borderColor, 1f))
            {
                g.FillPath(fill, path);
                g.DrawPath(border, path);
            }

            var textRect = new RectangleF(rect.X + 4f, rect.Y + 0.5f, Math.Max(2f, rect.Width - 8f), rect.Height);
            using (var sf = new StringFormat
            {
                Alignment = StringAlignment.Center,
                LineAlignment = StringAlignment.Center,
                FormatFlags = StringFormatFlags.NoWrap,
            })
            using (var txtBrush = new SolidBrush(_textColor))
            {
                g.DrawString(Text ?? "", Font, txtBrush, textRect, sf);
            }
        }
    }

    internal sealed class KnowWeaveTextBox : Panel
    {
        private readonly TextBox _inner;
        private readonly float _dpi;
        private float _cornerRadius;
        private bool _focused = false;
        private bool _hovered = false;
        private bool _inputEnabled = true;

        public new event EventHandler TextChanged;

        public override string Text
        {
            get { return _inner.Text; }
            set { _inner.Text = value ?? ""; }
        }

        public new bool Enabled
        {
            get { return _inputEnabled; }
            set
            {
                if (_inputEnabled != value)
                {
                    _inputEnabled = value;
                    ApplyInnerColors();
                    Invalidate();
                }
            }
        }

        public float CornerRadius
        {
            get { return _cornerRadius; }
            set { _cornerRadius = Math.Max(0f, value); Invalidate(); }
        }

        public KnowWeaveTextBox(float dpi)
        {
            _dpi = dpi > 0.5f ? dpi : 1f;
            _cornerRadius = 10f * _dpi;

            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
            BackColor = Color.FromArgb(252, 249, 244);
            Cursor = Cursors.IBeam;

            _inner = new TextBox
            {
                BorderStyle = BorderStyle.None,
                BackColor = Color.FromArgb(252, 249, 244),
                ForeColor = Color.FromArgb(35, 29, 23),
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Regular),
            };
            _inner.GotFocus += (s, e) => { _focused = true; Invalidate(); };
            _inner.LostFocus += (s, e) => { _focused = false; Invalidate(); };
            _inner.MouseEnter += (s, e) => { _hovered = true; Invalidate(); };
            _inner.MouseLeave += (s, e) => { _hovered = false; Invalidate(); };
            _inner.TextChanged += (s, e) =>
            {
                EventHandler h = TextChanged;
                if (h != null) h(this, e);
            };
            Controls.Add(_inner);
            ApplyInnerColors();
            LayoutInner();
        }

        private void ApplyInnerColors()
        {
            Color fill = _inputEnabled ? Color.FromArgb(252, 249, 244) : Color.FromArgb(242, 237, 227);
            Color fg = _inputEnabled ? Color.FromArgb(35, 29, 23) : Color.FromArgb(148, 134, 117);
            _inner.ReadOnly = !_inputEnabled;
            _inner.TabStop = _inputEnabled;
            _inner.BackColor = fill;
            _inner.ForeColor = fg;
            _inner.Cursor = _inputEnabled ? Cursors.IBeam : Cursors.Default;
            Cursor = _inputEnabled ? Cursors.IBeam : Cursors.Default;
            if (!_inputEnabled) _focused = false;
        }

        private void LayoutInner()
        {
            int padX = Math.Max(8, (int)Math.Round(11f * _dpi));
            int innerH = _inner.PreferredHeight;
            int y = Math.Max(2, (Height - innerH) / 2);
            _inner.Location = new Point(padX, y);
            _inner.Width = Math.Max(10, Width - padX * 2);
        }

        protected override void OnFontChanged(EventArgs e)
        {
            base.OnFontChanged(e);
            if (_inner != null)
            {
                _inner.Font = Font;
                LayoutInner();
            }
        }

        protected override void OnResize(EventArgs eventargs)
        {
            base.OnResize(eventargs);
            if (_inner != null) LayoutInner();
        }

        protected override void OnMouseEnter(EventArgs e)
        {
            base.OnMouseEnter(e);
            if (_inputEnabled) { _hovered = true; Invalidate(); }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            if (_hovered) { _hovered = false; Invalidate(); }
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (_inputEnabled) _inner.Focus();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;

            Color parentBg = Parent != null ? Parent.BackColor : Color.FromArgb(252, 249, 244);
            g.Clear(parentBg);

            Color fillCol = _inputEnabled ? Color.FromArgb(252, 249, 244) : Color.FromArgb(242, 237, 227);
            Color borderCol;
            float borderW = 1f;
            if (!_inputEnabled)
            {
                borderCol = Color.FromArgb(221, 213, 199);
            }
            else if (_focused)
            {
                borderCol = Color.FromArgb(154, 82, 30);
                borderW = 1.4f;
            }
            else if (_hovered)
            {
                borderCol = Color.FromArgb(182, 165, 140);
            }
            else
            {
                borderCol = Color.FromArgb(207, 195, 174);
            }

            var rect = new RectangleF(0.75f, 0.75f, Math.Max(2f, Width - 2f), Math.Max(2f, Height - 2f));
            using (var path = KnowWeaveGfx.CreateRoundedRect(rect, _cornerRadius))
            using (var fill = new SolidBrush(fillCol))
            using (var border = new Pen(borderCol, borderW))
            {
                g.FillPath(fill, path);
                g.DrawPath(border, path);
            }
        }
    }

    internal sealed class KnowWeaveCheckBox : Control
    {
        private readonly float _dpi;
        private bool _checked = false;
        private bool _hovered = false;

        public event EventHandler CheckedChanged;

        public bool Checked
        {
            get { return _checked; }
            set
            {
                if (_checked != value)
                {
                    _checked = value;
                    Invalidate();
                    EventHandler h = CheckedChanged;
                    if (h != null) h(this, EventArgs.Empty);
                }
            }
        }

        public KnowWeaveCheckBox(float dpi)
        {
            _dpi = dpi > 0.5f ? dpi : 1f;
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw |
                ControlStyles.Selectable |
                ControlStyles.StandardClick,
                true);
            SetStyle(ControlStyles.StandardDoubleClick, false);
            TabStop = true;
            Cursor = Cursors.Hand;
        }

        protected override void OnTextChanged(EventArgs e)
        {
            base.OnTextChanged(e);
            Invalidate();
        }

        protected override void OnEnabledChanged(EventArgs e)
        {
            base.OnEnabledChanged(e);
            if (!Enabled) _hovered = false;
            Cursor = Enabled ? Cursors.Hand : Cursors.Default;
            Invalidate();
        }

        protected override void OnMouseEnter(EventArgs e)
        {
            base.OnMouseEnter(e);
            if (Enabled) { _hovered = true; Invalidate(); }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            if (_hovered) { _hovered = false; Invalidate(); }
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (Enabled && e.Button == MouseButtons.Left && TabStop)
                Focus();
        }

        protected override void OnClick(EventArgs e)
        {
            base.OnClick(e);
            if (Enabled) Checked = !Checked;
        }

        protected override void OnGotFocus(EventArgs e)
        {
            base.OnGotFocus(e);
            Invalidate();
        }

        protected override void OnLostFocus(EventArgs e)
        {
            base.OnLostFocus(e);
            Invalidate();
        }

        protected override bool IsInputKey(Keys keyData)
        {
            if ((keyData & Keys.KeyCode) == Keys.Space) return true;
            return base.IsInputKey(keyData);
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (Enabled && e.KeyCode == Keys.Space)
            {
                Checked = !Checked;
                e.Handled = true;
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            Color parentBg = Parent != null ? Parent.BackColor : Color.FromArgb(252, 249, 244);
            g.Clear(parentBg);

            float boxSz = 16f * _dpi;
            float boxRad = 5f * _dpi;
            float boxX = 2f;
            float boxY = (Height - boxSz) / 2f;
            var boxRect = new RectangleF(boxX, boxY, boxSz, boxSz);

            if (Focused && Enabled)
            {
                var halo = new RectangleF(boxRect.X - 2f, boxRect.Y - 2f, boxRect.Width + 4f, boxRect.Height + 4f);
                using (var haloPath = KnowWeaveGfx.CreateRoundedRect(halo, boxRad + 1.5f))
                using (var haloPen = new Pen(Color.FromArgb(140, 154, 82, 30), 1.2f))
                {
                    g.DrawPath(haloPen, haloPath);
                }
            }

            if (_checked)
            {
                Color fillCol = !Enabled
                    ? Color.FromArgb(196, 178, 158)
                    : (_hovered ? Color.FromArgb(132, 68, 24) : Color.FromArgb(154, 82, 30));
                using (var boxPath = KnowWeaveGfx.CreateRoundedRect(boxRect, boxRad))
                using (var fill = new SolidBrush(fillCol))
                {
                    g.FillPath(fill, boxPath);
                }

                using (var chkPen = new Pen(Color.FromArgb(255, 253, 249), Math.Max(1.8f, 1.85f * _dpi)))
                {
                    chkPen.StartCap = System.Drawing.Drawing2D.LineCap.Round;
                    chkPen.EndCap = System.Drawing.Drawing2D.LineCap.Round;
                    chkPen.LineJoin = System.Drawing.Drawing2D.LineJoin.Round;
                    var pts = new PointF[]
                    {
                        new PointF(boxRect.X + boxSz * 0.24f, boxRect.Y + boxSz * 0.52f),
                        new PointF(boxRect.X + boxSz * 0.43f, boxRect.Y + boxSz * 0.72f),
                        new PointF(boxRect.X + boxSz * 0.77f, boxRect.Y + boxSz * 0.30f),
                    };
                    g.DrawLines(chkPen, pts);
                }
            }
            else
            {
                Color fillCol = !Enabled
                    ? Color.FromArgb(242, 237, 227)
                    : (_hovered ? Color.FromArgb(245, 239, 228) : Color.FromArgb(252, 249, 244));
                Color borderCol = !Enabled
                    ? Color.FromArgb(219, 210, 194)
                    : (_hovered ? Color.FromArgb(154, 82, 30) : Color.FromArgb(196, 183, 161));
                using (var boxPath = KnowWeaveGfx.CreateRoundedRect(boxRect, boxRad))
                using (var fill = new SolidBrush(fillCol))
                using (var border = new Pen(borderCol, 1.2f))
                {
                    g.FillPath(fill, boxPath);
                    g.DrawPath(border, boxPath);
                }
            }

            Color textCol = Enabled ? Color.FromArgb(35, 29, 23) : Color.FromArgb(148, 134, 117);
            float textX = boxRect.Right + 8f * _dpi;
            var textRect = new RectangleF(textX, 0.5f, Math.Max(10f, Width - textX - 2f), Height);
            using (var sf = new StringFormat
            {
                Alignment = StringAlignment.Near,
                LineAlignment = StringAlignment.Center,
                FormatFlags = StringFormatFlags.NoWrap,
                Trimming = StringTrimming.EllipsisCharacter,
            })
            using (var textBrush = new SolidBrush(textCol))
            {
                g.DrawString(Text ?? "", Font, textBrush, textRect, sf);
            }
        }
    }

    internal sealed class KnowWeaveStepBar : Control
    {
        private static readonly string[] StepLabels = new[] { "准备目录", "释放文件", "运行环境", "完成" };
        private int _currentStep = 0;
        private bool _completed = false;
        private readonly float _dpi;

        public int CurrentStep
        {
            get { return _currentStep; }
            set
            {
                int v = Math.Max(0, Math.Min(StepLabels.Length - 1, value));
                if (_currentStep != v) { _currentStep = v; Invalidate(); }
            }
        }

        public bool Completed
        {
            get { return _completed; }
            set
            {
                if (_completed != value) { _completed = value; Invalidate(); }
            }
        }

        public KnowWeaveStepBar(float dpi)
        {
            _dpi = dpi > 0.5f ? dpi : 1f;
            SetStyle(
                ControlStyles.AllPaintingInWmPaint |
                ControlStyles.OptimizedDoubleBuffer |
                ControlStyles.UserPaint |
                ControlStyles.ResizeRedraw,
                true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
            g.Clear(Parent != null ? Parent.BackColor : Color.FromArgb(246, 242, 233));

            int count = StepLabels.Length;
            float circleD = 22f * _dpi;
            float gapText = 7f * _dpi;
            float connPad = 10f * _dpi;
            float cy = Height / 2f;

            var colAccent = Color.FromArgb(154, 82, 30);
            var colDone = Color.FromArgb(31, 110, 84);
            var colCard = Color.FromArgb(252, 249, 244);
            var colMuted = Color.FromArgb(148, 134, 117);
            var colBorder = Color.FromArgb(207, 195, 174);
            var colLineOff = Color.FromArgb(216, 206, 188);

            using (var numFont = new Font("Consolas", 8.5f, FontStyle.Bold))
            using (var lblRegFont = new Font("Microsoft YaHei UI", 8.8f, FontStyle.Regular))
            using (var lblBoldFont = new Font("Microsoft YaHei UI", 8.8f, FontStyle.Bold))
            using (var sfCenter = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
            {
                var itemWidths = new float[count];
                var labelSizes = new SizeF[count];
                float totalContentW = 0f;
                for (int i = 0; i < count; i++)
                {
                    bool isBold = (_completed && i == count - 1) || (!_completed && i == _currentStep);
                    labelSizes[i] = g.MeasureString(StepLabels[i], isBold ? lblBoldFont : lblRegFont);
                    itemWidths[i] = circleD + gapText + labelSizes[i].Width;
                    totalContentW += itemWidths[i];
                }

                float sidePad = 4f * _dpi;
                float availW = Math.Max(totalContentW, Width - sidePad * 2f);
                float spacing = count > 1 ? Math.Max(14f * _dpi, (availW - totalContentW) / (count - 1)) : 0f;

                var leftXs = new float[count];
                var rightXs = new float[count];
                float curX = sidePad;
                for (int i = 0; i < count; i++)
                {
                    leftXs[i] = curX;
                    rightXs[i] = curX + itemWidths[i];
                    curX = rightXs[i] + spacing;
                }

                // Draw connectors first
                for (int i = 0; i < count - 1; i++)
                {
                    float x1 = rightXs[i] + connPad;
                    float x2 = leftXs[i + 1] - connPad;
                    if (x2 > x1 + 4f)
                    {
                        bool passed = _completed || i < _currentStep;
                        using (var connPen = new Pen(passed ? colDone : colLineOff, Math.Max(1.5f, 1.5f * _dpi)))
                        {
                            g.DrawLine(connPen, x1, cy, x2, cy);
                        }
                    }
                }

                // Draw step badges & labels
                for (int i = 0; i < count; i++)
                {
                    bool isDone = _completed || i < _currentStep;
                    bool isActive = !_completed && i == _currentStep;

                    var cRect = new RectangleF(leftXs[i], cy - circleD / 2f, circleD, circleD);
                    if (isDone)
                    {
                        using (var fill = new SolidBrush(colDone))
                        {
                            g.FillEllipse(fill, cRect);
                        }
                        // Crisp vector checkmark
                        using (var chkPen = new Pen(Color.FromArgb(255, 253, 249), Math.Max(1.8f, 1.8f * _dpi)))
                        {
                            chkPen.StartCap = System.Drawing.Drawing2D.LineCap.Round;
                            chkPen.EndCap = System.Drawing.Drawing2D.LineCap.Round;
                            chkPen.LineJoin = System.Drawing.Drawing2D.LineJoin.Round;
                            var pts = new PointF[]
                            {
                                new PointF(cRect.X + circleD * 0.27f, cRect.Y + circleD * 0.52f),
                                new PointF(cRect.X + circleD * 0.44f, cRect.Y + circleD * 0.69f),
                                new PointF(cRect.X + circleD * 0.74f, cRect.Y + circleD * 0.34f),
                            };
                            g.DrawLines(chkPen, pts);
                        }
                    }
                    else if (isActive)
                    {
                        using (var fill = new SolidBrush(colAccent))
                        {
                            g.FillEllipse(fill, cRect);
                        }
                        using (var txtBrush = new SolidBrush(Color.FromArgb(255, 253, 249)))
                        {
                            g.DrawString((i + 1).ToString(CultureInfo.InvariantCulture), numFont, txtBrush, cRect, sfCenter);
                        }
                    }
                    else
                    {
                        using (var fill = new SolidBrush(colCard))
                        using (var border = new Pen(colBorder, Math.Max(1.2f, 1.2f * _dpi)))
                        using (var txtBrush = new SolidBrush(colMuted))
                        {
                            g.FillEllipse(fill, cRect);
                            g.DrawEllipse(border, cRect);
                            g.DrawString((i + 1).ToString(CultureInfo.InvariantCulture), numFont, txtBrush, cRect, sfCenter);
                        }
                    }

                    Color labelCol = isDone ? colDone : (isActive ? colAccent : colMuted);
                    Font lblFont = (isActive || (_completed && i == count - 1)) ? lblBoldFont : lblRegFont;
                    float textX = cRect.Right + gapText;
                    float textY = cy - labelSizes[i].Height / 2f;
                    using (var lblBrush = new SolidBrush(labelCol))
                    {
                        g.DrawString(StepLabels[i], lblFont, lblBrush, textX, textY);
                    }
                }
            }
        }
    }

    internal sealed class SetupForm : Form
    {
        private readonly InstallConfig _cfg;
        private readonly float _dpi;
        private readonly bool _hasBundledPython;
        private readonly KnowWeaveStepBar _stepBar;
        private readonly KnowWeaveTextBox _dirBox;
        private readonly KnowWeaveButton _btnBrowse;
        private readonly Label _diskSpaceLbl;
        private readonly KnowWeaveCheckBox _chkDesktop;
        private readonly KnowWeaveCheckBox _chkStartMenu;
        private readonly KnowWeaveCheckBox _chkVenv;
        private readonly KnowWeaveCheckBox _chkLaunch;
        private readonly KnowWeaveProgressBar _bar;
        private readonly Label _stageLbl;
        private readonly Label _detailLbl;
        private readonly Label _pctLbl;
        private readonly Label _metaLbl;
        private readonly KnowWeaveButton _btnToggleLog;
        private readonly KnowWeaveCardPanel _logPanel;
        private readonly TextBox _logBox;
        private readonly KnowWeaveButton _btnInstall;
        private readonly KnowWeaveButton _btnCancel;
        private readonly System.Windows.Forms.Timer _elapsedTimer;
        private readonly System.Windows.Forms.Timer _resizeTimer;
        private readonly Stopwatch _uiWatch = new Stopwatch();
        private CancellationTokenSource _cts = null;
        private string _lastSpeedOrMirror = "";
        private bool _installing = false;
        private bool _finished = false;
        private bool _logExpanded = false;
        private int _targetClientHeight;
        private int _installSeq = 0;

        private int S(int v)
        {
            return (int)Math.Round(v * _dpi);
        }

        public SetupForm(InstallConfig cfg)
        {
            _cfg = cfg;
            _dpi = NativeDpiAndChrome.GetScale();
            _hasBundledPython = InstallerCore.PayloadHasBundledPython();
            _targetClientHeight = S(520);

            AutoScaleMode = AutoScaleMode.None;
            Text = "知络 KnowWeave v" + InstallConfig.AppVersion + " 安装向导";
            Icon = InstallerCore.LoadEmbeddedIcon();
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(S(640), S(520));
            BackColor = Color.FromArgb(246, 242, 233);
            ForeColor = Color.FromArgb(35, 29, 23);
            Font = new Font("Microsoft YaHei UI", 9.25f);
            DoubleBuffered = true;

            // 1) Header
            var header = new Panel
            {
                Dock = DockStyle.Top,
                Height = S(76),
                BackColor = Color.FromArgb(252, 249, 244),
            };
            var logoBox = new KnowWeaveLogoBox
            {
                Location = new Point(S(24), S(15)),
                Size = new Size(S(46), S(46)),
            };
            var titleLbl = new Label
            {
                Text = "知络 KnowWeave",
                Font = new Font("Microsoft YaHei UI", 13f, FontStyle.Bold),
                ForeColor = Color.FromArgb(35, 29, 23),
                BackColor = header.BackColor,
                AutoSize = true,
                Location = new Point(S(82), S(13)),
                UseCompatibleTextRendering = false,
            };
            var titleSize = TextRenderer.MeasureText(titleLbl.Text, titleLbl.Font);
            var verBadge = new KnowWeavePillBadge
            {
                Text = "v" + InstallConfig.AppVersion,
                Font = new Font("Consolas", 8.5f, FontStyle.Bold),
                FillColor = Color.FromArgb(242, 232, 219),
                BorderColor = Color.FromArgb(227, 212, 191),
                TextColor = Color.FromArgb(154, 82, 30),
                Location = new Point(S(82) + titleSize.Width + S(8), S(16)),
            };
            verBadge.SizeToFit(_dpi, 9, 21);

            var subLbl = new Label
            {
                Text = "AI 嵌入式知识库 · 笔记图谱与自适应学习工作台",
                Font = new Font("Microsoft YaHei UI", 8.8f, FontStyle.Regular),
                ForeColor = Color.FromArgb(109, 97, 83),
                BackColor = header.BackColor,
                AutoSize = true,
                Location = new Point(S(82), S(44)),
            };
            var headerLine = new Panel
            {
                Dock = DockStyle.Bottom,
                Height = Math.Max(1, S(1)),
                BackColor = Color.FromArgb(226, 218, 203),
            };
            header.Controls.AddRange(new Control[] { logoBox, titleLbl, verBadge, subLbl, headerLine });
            Controls.Add(header);

            // 2) Step Bar (44px)
            _stepBar = new KnowWeaveStepBar(_dpi)
            {
                Location = new Point(S(24), S(84)),
                Size = new Size(S(592), S(44)),
                CurrentStep = 0,
                Completed = false,
            };
            Controls.Add(_stepBar);

            // 3) Cardified Path & Options Area
            var configCard = new KnowWeaveCardPanel
            {
                Location = new Point(S(24), S(136)),
                Size = new Size(S(592), S(198)),
                CornerRadius = S(10),
            };

            var dirLbl = new Label
            {
                Text = "安装位置",
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Bold),
                ForeColor = Color.FromArgb(60, 52, 43),
                BackColor = configCard.BackColor,
                AutoSize = true,
                Location = new Point(S(18), S(12)),
            };
            _diskSpaceLbl = new Label
            {
                Text = "",
                Font = new Font("Microsoft YaHei UI", 8.5f, FontStyle.Regular),
                ForeColor = Color.FromArgb(109, 97, 83),
                BackColor = configCard.BackColor,
                TextAlign = ContentAlignment.MiddleRight,
                Location = new Point(S(136), S(11)),
                Size = new Size(S(438), S(20)),
                AutoEllipsis = true,
            };
            _dirBox = new KnowWeaveTextBox(_dpi)
            {
                Text = _cfg.InstallDir,
                Location = new Point(S(18), S(37)),
                Size = new Size(S(462), S(32)),
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Regular),
                CornerRadius = S(10),
            };
            _dirBox.TextChanged += (s, e) => UpdateDiskSpaceInfo();

            _btnBrowse = new KnowWeaveButton
            {
                Text = "浏览…",
                ButtonStyle = KnowWeaveButtonStyle.Secondary,
                CornerRadius = S(10),
                Font = new Font("Microsoft YaHei UI", 9f, FontStyle.Regular),
                Location = new Point(S(488), S(37)),
                Size = new Size(S(86), S(32)),
            };
            _btnBrowse.Click += (s, e) =>
            {
                using (var dlg = new FolderBrowserDialog { SelectedPath = _dirBox.Text, Description = "选择知络 KnowWeave 安装目录" })
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        string sel = dlg.SelectedPath;
                        if (!sel.EndsWith("KnowWeave", StringComparison.OrdinalIgnoreCase))
                            sel = Path.Combine(sel, "KnowWeave");
                        _dirBox.Text = sel;
                    }
                }
            };

            var cardDivider = new Panel
            {
                Location = new Point(S(18), S(80)),
                Size = new Size(S(556), Math.Max(1, S(1))),
                BackColor = Color.FromArgb(234, 226, 211),
            };
            var optLbl = new Label
            {
                Text = "安装选项",
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Bold),
                ForeColor = Color.FromArgb(60, 52, 43),
                BackColor = configCard.BackColor,
                AutoSize = true,
                Location = new Point(S(18), S(91)),
            };
            if (_hasBundledPython)
            {
                var rtBadge = new KnowWeavePillBadge
                {
                    Text = "已内置独立 Python 3.13（免联网）",
                    Font = new Font("Microsoft YaHei UI", 8.2f, FontStyle.Bold),
                    FillColor = Color.FromArgb(228, 241, 236),
                    BorderColor = Color.FromArgb(196, 224, 213),
                    TextColor = Color.FromArgb(31, 110, 84),
                };
                rtBadge.SizeToFit(_dpi, 10, 22);
                int badgeX = Math.Max(S(140), S(574) - rtBadge.Width);
                rtBadge.Location = new Point(badgeX, S(88));
                configCard.Controls.Add(rtBadge);
            }

            _chkDesktop = new KnowWeaveCheckBox(_dpi)
            {
                Text = "创建桌面快捷方式",
                Checked = _cfg.CreateDesktopShortcut,
                Font = new Font("Microsoft YaHei UI", 9.1f, FontStyle.Regular),
                Location = new Point(S(18), S(120)),
                Size = new Size(S(272), S(26)),
            };
            _chkStartMenu = new KnowWeaveCheckBox(_dpi)
            {
                Text = "添加到“开始”菜单",
                Checked = _cfg.CreateStartMenuShortcut,
                Font = new Font("Microsoft YaHei UI", 9.1f, FontStyle.Regular),
                Location = new Point(S(302), S(120)),
                Size = new Size(S(272), S(26)),
            };
            _chkVenv = new KnowWeaveCheckBox(_dpi)
            {
                Text = _hasBundledPython ? "已内置独立 Python 3.13（免联网）" : "自动配置本地 Python 环境（推荐）",
                Checked = _hasBundledPython ? true : _cfg.SetupPythonEnv,
                Enabled = !_hasBundledPython,
                Font = new Font("Microsoft YaHei UI", 9.1f, FontStyle.Regular),
                Location = new Point(S(18), S(154)),
                Size = new Size(S(272), S(26)),
            };
            _chkLaunch = new KnowWeaveCheckBox(_dpi)
            {
                Text = "安装完成后立即启动 知络",
                Checked = _cfg.LaunchAfterInstall,
                Font = new Font("Microsoft YaHei UI", 9.1f, FontStyle.Regular),
                Location = new Point(S(302), S(154)),
                Size = new Size(S(272), S(26)),
            };

            configCard.Controls.AddRange(new Control[]
            {
                dirLbl, _diskSpaceLbl, _dirBox, _btnBrowse, cardDivider, optLbl,
                _chkDesktop, _chkStartMenu, _chkVenv, _chkLaunch
            });
            Controls.Add(configCard);

            // 4) Real-Time Transfer Status Area
            var statusCard = new KnowWeaveCardPanel
            {
                Location = new Point(S(24), S(344)),
                Size = new Size(S(592), S(102)),
                CornerRadius = S(10),
            };

            _stageLbl = new Label
            {
                Text = "点击“立即安装”开始部署知络桌面版。",
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Bold),
                ForeColor = Color.FromArgb(35, 29, 23),
                BackColor = statusCard.BackColor,
                Location = new Point(S(18), S(11)),
                Size = new Size(S(480), S(22)),
                AutoEllipsis = true,
            };
            _pctLbl = new Label
            {
                Text = "0%",
                Font = new Font("Consolas", 10.5f, FontStyle.Bold),
                ForeColor = Color.FromArgb(154, 82, 30),
                BackColor = statusCard.BackColor,
                TextAlign = ContentAlignment.MiddleRight,
                Location = new Point(S(502), S(10)),
                Size = new Size(S(72), S(22)),
            };
            _detailLbl = new Label
            {
                Text = _hasBundledPython
                    ? "已检测到内置独立 Python 运行时，安装过程无需联网。"
                    : "安装期间将自动测速择优高速 PyPI 镜像并实时汇报进度。",
                Font = new Font("Microsoft YaHei UI", 8.4f, FontStyle.Regular),
                ForeColor = Color.FromArgb(109, 97, 83),
                BackColor = statusCard.BackColor,
                Location = new Point(S(18), S(35)),
                Size = new Size(S(556), S(18)),
                AutoEllipsis = true,
            };
            _bar = new KnowWeaveProgressBar
            {
                Location = new Point(S(18), S(58)),
                Width = S(556),
                Height = Math.Max(8, S(10)),
                Value = 0,
            };
            _metaLbl = new Label
            {
                Text = "已耗时 00:00",
                Font = new Font("Consolas", 8.4f, FontStyle.Regular),
                ForeColor = Color.FromArgb(109, 97, 83),
                BackColor = statusCard.BackColor,
                Location = new Point(S(18), S(74)),
                Size = new Size(S(426), S(20)),
                AutoEllipsis = true,
            };
            _btnToggleLog = new KnowWeaveButton
            {
                Text = "查看详细日志 ▾",
                ButtonStyle = KnowWeaveButtonStyle.Ghost,
                PillShape = true,
                Font = new Font("Microsoft YaHei UI", 8.4f, FontStyle.Regular),
                Location = new Point(S(452), S(71)),
                Size = new Size(S(122), S(24)),
            };
            _btnToggleLog.Click += OnToggleLogClick;

            statusCard.Controls.AddRange(new Control[] { _stageLbl, _pctLbl, _detailLbl, _bar, _metaLbl, _btnToggleLog });
            Controls.Add(statusCard);

            // 5) Collapsible Rounded Warm-Paper Monospace Log Card (hidden by default)
            _logPanel = new KnowWeaveCardPanel
            {
                Location = new Point(S(24), S(454)),
                Size = new Size(S(592), S(114)),
                BackColor = Color.FromArgb(250, 246, 238),
                BorderColor = Color.FromArgb(220, 210, 192),
                CornerRadius = S(10),
                Padding = new Padding(S(10), S(8), S(10), S(8)),
                Visible = false,
            };
            _logBox = new TextBox
            {
                Dock = DockStyle.Fill,
                Multiline = true,
                ReadOnly = true,
                WordWrap = false,
                ScrollBars = ScrollBars.Vertical,
                Font = new Font("Consolas", 8.4f, FontStyle.Regular),
                BackColor = Color.FromArgb(250, 246, 238),
                ForeColor = Color.FromArgb(60, 52, 43),
                BorderStyle = BorderStyle.None,
            };
            _logPanel.Controls.Add(_logBox);
            Controls.Add(_logPanel);

            // 6) Footer Bar (docked at bottom so smooth height expansion moves buttons cleanly)
            var footer = new Panel
            {
                Dock = DockStyle.Bottom,
                Height = S(62),
                BackColor = BackColor,
            };
            var footerLine = new Panel
            {
                Dock = DockStyle.Top,
                Height = Math.Max(1, S(1)),
                BackColor = Color.FromArgb(226, 218, 203),
            };
            var footerHint = new Label
            {
                Text = "免管理员权限 · 默认安装至当前用户目录",
                Font = new Font("Microsoft YaHei UI", 8.4f, FontStyle.Regular),
                ForeColor = Color.FromArgb(148, 134, 117),
                BackColor = footer.BackColor,
                AutoSize = true,
                Location = new Point(S(24), S(22)),
            };
            _btnInstall = new KnowWeaveButton
            {
                Text = "立即安装",
                ButtonStyle = KnowWeaveButtonStyle.Primary,
                CornerRadius = S(10),
                Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Bold),
                Location = new Point(S(392), S(13)),
                Size = new Size(S(120), S(36)),
            };
            _btnInstall.Click += OnInstallClick;

            _btnCancel = new KnowWeaveButton
            {
                Text = "取消",
                ButtonStyle = KnowWeaveButtonStyle.Secondary,
                CornerRadius = S(10),
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Regular),
                Location = new Point(S(520), S(13)),
                Size = new Size(S(96), S(36)),
            };
            _btnCancel.Click += OnCancelClick;

            footer.Controls.AddRange(new Control[] { footerLine, footerHint, _btnInstall, _btnCancel });
            Controls.Add(footer);
            footer.BringToFront();

            AcceptButton = _btnInstall;
            CancelButton = _btnCancel;

            // Timers for live elapsed clock & smooth log drawer expansion
            _elapsedTimer = new System.Windows.Forms.Timer { Interval = 500 };
            _elapsedTimer.Tick += (s, e) =>
            {
                if (_installing && _uiWatch.IsRunning)
                    RefreshMetaLine(InstallerCore.FormatElapsed(_uiWatch.Elapsed));
            };

            _resizeTimer = new System.Windows.Forms.Timer { Interval = 15 };
            _resizeTimer.Tick += OnResizeTimerTick;

            UpdateDiskSpaceInfo();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                if (_elapsedTimer != null)
                {
                    _elapsedTimer.Stop();
                    _elapsedTimer.Dispose();
                }
                if (_resizeTimer != null)
                {
                    _resizeTimer.Stop();
                    _resizeTimer.Dispose();
                }
                if (_cts != null)
                {
                    try { _cts.Cancel(); } catch { }
                    try { _cts.Dispose(); } catch { }
                    _cts = null;
                }
            }
            base.Dispose(disposing);
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            NativeDpiAndChrome.ApplyWarmPaperTitleBar(Handle);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (_installing)
            {
                e.Cancel = true;
                RequestAbortInstall();
                return;
            }
            base.OnFormClosing(e);
        }

        private void UpdateDiskSpaceInfo()
        {
            string raw = (_dirBox.Text ?? "").Trim();
            if (string.IsNullOrEmpty(raw))
            {
                _diskSpaceLbl.ForeColor = Color.FromArgb(148, 134, 117);
                _diskSpaceLbl.Text = "请输入有效的安装路径";
                return;
            }
            try
            {
                string full = Path.GetFullPath(raw);
                string root = Path.GetPathRoot(full);
                if (string.IsNullOrEmpty(root) || root.StartsWith(@"\\", StringComparison.Ordinal))
                {
                    _diskSpaceLbl.ForeColor = Color.FromArgb(109, 97, 83);
                    _diskSpaceLbl.Text = "网络路径（跳过剩余空间检测）";
                    return;
                }
                var di = new DriveInfo(root);
                if (!di.IsReady)
                {
                    _diskSpaceLbl.ForeColor = Color.FromArgb(180, 83, 9);
                    _diskSpaceLbl.Text = "目标磁盘未就绪";
                    return;
                }
                long freeBytes = di.AvailableFreeSpace;
                const long MinRecommended = 500L * 1024L * 1024L;
                string driveLabel = root.TrimEnd('\\');
                if (freeBytes < MinRecommended)
                {
                    _diskSpaceLbl.ForeColor = Color.FromArgb(180, 83, 9);
                    _diskSpaceLbl.Text = string.Format(
                        CultureInfo.InvariantCulture,
                        "{0} 可用空间偏低：{1}（建议 >= 500 MB）",
                        driveLabel,
                        InstallerCore.FormatBytes(freeBytes)
                    );
                }
                else
                {
                    _diskSpaceLbl.ForeColor = Color.FromArgb(109, 97, 83);
                    _diskSpaceLbl.Text = string.Format(
                        CultureInfo.InvariantCulture,
                        "{0} 可用空间：{1}",
                        driveLabel,
                        InstallerCore.FormatBytes(freeBytes)
                    );
                }
            }
            catch
            {
                _diskSpaceLbl.ForeColor = Color.FromArgb(148, 134, 117);
                _diskSpaceLbl.Text = "无法检测目标磁盘剩余空间";
            }
        }

        private void RefreshMetaLine(string elapsedText)
        {
            string el = string.IsNullOrEmpty(elapsedText) ? "00:00" : elapsedText;
            if (string.IsNullOrEmpty(_lastSpeedOrMirror))
                _metaLbl.Text = "已耗时 " + el;
            else
                _metaLbl.Text = _lastSpeedOrMirror + " · 已耗时 " + el;
        }

        private void AppendLog(string line)
        {
            if (string.IsNullOrEmpty(line) || _logBox.IsDisposed) return;
            string ts = DateTime.Now.ToString("HH:mm:ss", CultureInfo.InvariantCulture);
            string entry = "[" + ts + "] " + line + Environment.NewLine;
            if (_logBox.TextLength > 80000)
            {
                _logBox.Text = _logBox.Text.Substring(_logBox.TextLength - 40000);
            }
            _logBox.AppendText(entry);
        }

        private void OnToggleLogClick(object sender, EventArgs e)
        {
            _logExpanded = !_logExpanded;
            _btnToggleLog.Text = _logExpanded ? "收起详细日志 ▴" : "查看详细日志 ▾";
            _targetClientHeight = _logExpanded ? S(640) : S(520);
            if (_logExpanded)
                _logPanel.Visible = true;
            _resizeTimer.Start();
        }

        private void OnResizeTimerTick(object sender, EventArgs e)
        {
            int curH = ClientSize.Height;
            int diff = _targetClientHeight - curH;
            int step = Math.Max(16, S(26));
            if (Math.Abs(diff) <= step)
            {
                ClientSize = new Size(S(640), _targetClientHeight);
                _resizeTimer.Stop();
                if (!_logExpanded)
                    _logPanel.Visible = false;
                return;
            }
            int nextH = curH + (diff > 0 ? step : -step);
            ClientSize = new Size(S(640), nextH);
        }

        private void SetConfigControlsEnabled(bool enabled)
        {
            _dirBox.Enabled = enabled;
            _btnBrowse.Enabled = enabled;
            _chkDesktop.Enabled = enabled;
            _chkStartMenu.Enabled = enabled;
            _chkVenv.Enabled = enabled && !_hasBundledPython;
            _chkLaunch.Enabled = enabled;
        }

        private void OnCancelClick(object sender, EventArgs e)
        {
            if (_installing)
            {
                RequestAbortInstall();
            }
            else
            {
                Close();
            }
        }

        private void RequestAbortInstall()
        {
            if (!_installing) return;
            if (_cts != null && _cts.IsCancellationRequested) return;
            var ans = MessageBox.Show(
                this,
                "确定要取消当前安装吗？\n正在进行的解压或依赖安装子进程将被安全中止。",
                "取消安装",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning
            );
            if (ans == DialogResult.Yes && _cts != null && !_cts.IsCancellationRequested)
            {
                _btnCancel.Enabled = false;
                _btnCancel.Text = "正在取消…";
                _stageLbl.Text = "正在安全中止安装…";
                _detailLbl.Text = "正在回收后台任务，请稍候…";
                AppendLog("用户确认取消安装，正在安全中止后台任务…");
                try { _cts.Cancel(); } catch { }
            }
        }

        private void ApplyProgressUi(InstallProgress prog)
        {
            if (prog == null || IsDisposed) return;
            int clamped = Math.Max(0, Math.Min(100, prog.Percent));
            _stepBar.CurrentStep = prog.StepIndex;
            _stepBar.Completed = (prog.StepIndex >= 3 && clamped >= 100);
            _bar.Value = clamped;
            _pctLbl.Text = clamped + "%";
            _pctLbl.ForeColor = clamped >= 100
                ? Color.FromArgb(31, 110, 84)
                : Color.FromArgb(154, 82, 30);

            if (!string.IsNullOrEmpty(prog.StageTitle))
                _stageLbl.Text = prog.StageTitle;
            if (!string.IsNullOrEmpty(prog.DetailLine))
                _detailLbl.Text = prog.DetailLine;
            if (!string.IsNullOrEmpty(prog.SpeedOrMirror))
                _lastSpeedOrMirror = prog.SpeedOrMirror;

            RefreshMetaLine(prog.ElapsedText);
            if (!string.IsNullOrEmpty(prog.LogLine))
                AppendLog(prog.LogLine);
        }

        private async void OnInstallClick(object sender, EventArgs e)
        {
            if (_finished)
            {
                if (_chkLaunch.Checked)
                {
                    string exe = Path.Combine(_cfg.InstallDir, "知络 KnowWeave.exe");
                    if (File.Exists(exe))
                    {
                        try { Process.Start(new ProcessStartInfo { FileName = exe, WorkingDirectory = _cfg.InstallDir, UseShellExecute = true }); } catch { }
                    }
                }
                Close();
                return;
            }

            string targetDir = (_dirBox.Text ?? "").Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show(this, "请先选择有效的安装位置。", "知络 KnowWeave 安装向导", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _cfg.InstallDir = targetDir;
            _cfg.CreateDesktopShortcut = _chkDesktop.Checked;
            _cfg.CreateStartMenuShortcut = _chkStartMenu.Checked;
            _cfg.SetupPythonEnv = _chkVenv.Checked;
            _cfg.LaunchAfterInstall = _chkLaunch.Checked;

            _installing = true;
            _lastSpeedOrMirror = "";
            _stepBar.CurrentStep = 0;
            _stepBar.Completed = false;
            _bar.Value = 0;
            _bar.Active = true;
            _pctLbl.Text = "0%";
            _pctLbl.ForeColor = Color.FromArgb(154, 82, 30);
            _logBox.Clear();
            AppendLog("开始安装 知络 KnowWeave v" + InstallConfig.AppVersion + " -> " + _cfg.InstallDir);

            SetConfigControlsEnabled(false);
            _btnInstall.Enabled = false;
            _btnInstall.Text = "安装中…";
            _btnCancel.Enabled = true;
            _btnCancel.Text = "取消安装";

            _uiWatch.Restart();
            _elapsedTimer.Start();
            _cts = new CancellationTokenSource();
            CancellationToken token = _cts.Token;
            int runSeq = ++_installSeq;

            try
            {
                await Task.Run(() => InstallerCore.RunInstall(_cfg, (prog) =>
                {
                    if (IsDisposed || !IsHandleCreated) return;
                    try
                    {
                        BeginInvoke((Action)(() =>
                        {
                            if (runSeq != _installSeq) return;
                            ApplyProgressUi(prog);
                        }));
                    }
                    catch { }
                }, token));

                _uiWatch.Stop();
                _elapsedTimer.Stop();
                _bar.Active = false;
                _installing = false;
                _finished = true;
                _stepBar.CurrentStep = 3;
                _stepBar.Completed = true;
                _bar.Value = 100;
                _pctLbl.Text = "100%";
                _pctLbl.ForeColor = Color.FromArgb(31, 110, 84);
                RefreshMetaLine(InstallerCore.FormatElapsed(_uiWatch.Elapsed));

                _btnInstall.Text = "完成";
                _btnInstall.SuccessMode = true;
                _btnInstall.Enabled = true;
                _btnCancel.Text = "关闭";
                _btnCancel.Enabled = true;
                UpdateDiskSpaceInfo();
            }
            catch (OperationCanceledException)
            {
                _installSeq++;
                _uiWatch.Stop();
                _elapsedTimer.Stop();
                _bar.Active = false;
                _installing = false;
                _stepBar.CurrentStep = 0;
                _stepBar.Completed = false;
                _stageLbl.Text = "安装已取消 — 可调整选项后重新点击“立即安装”";
                _detailLbl.Text = "已安全中止后台任务，未残留运行中的子进程。";
                AppendLog("安装已由用户安全取消，表单已恢复可用。");

                SetConfigControlsEnabled(true);
                _btnInstall.Text = "立即安装";
                _btnInstall.Enabled = true;
                _btnCancel.Text = "取消";
                _btnCancel.Enabled = true;
                UpdateDiskSpaceInfo();
            }
            catch (Exception ex)
            {
                _installSeq++;
                _uiWatch.Stop();
                _elapsedTimer.Stop();
                _bar.Active = false;
                _installing = false;
                AppendLog("安装失败：" + ex.Message);
                MessageBox.Show(this, "安装过程中出现错误：\n" + ex.Message, "知络 KnowWeave 安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);

                SetConfigControlsEnabled(true);
                _btnInstall.Text = "立即安装";
                _btnInstall.Enabled = true;
                _btnCancel.Text = "取消";
                _btnCancel.Enabled = true;
                UpdateDiskSpaceInfo();
            }
            finally
            {
                if (_cts != null)
                {
                    try { _cts.Dispose(); } catch { }
                    _cts = null;
                }
            }
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            var cfg = new InstallConfig();
            foreach (string raw in args ?? new string[0])
            {
                string a = (raw ?? "").Trim();
                if (a.Equals("/VERYSILENT", StringComparison.OrdinalIgnoreCase) || a.Equals("/SILENT", StringComparison.OrdinalIgnoreCase))
                    cfg.Silent = true;
                else if (a.Equals("/UNINSTALL", StringComparison.OrdinalIgnoreCase))
                    cfg.UninstallMode = true;
                else if (a.Equals("/NOSHORTCUTS", StringComparison.OrdinalIgnoreCase))
                {
                    cfg.CreateDesktopShortcut = false;
                    cfg.CreateStartMenuShortcut = false;
                }
                else if (a.Equals("/NOVENV", StringComparison.OrdinalIgnoreCase))
                    cfg.SetupPythonEnv = false;
                else if (a.Equals("/NOLAUNCH", StringComparison.OrdinalIgnoreCase))
                    cfg.LaunchAfterInstall = false;
                else if (a.Equals("/NOREGISTRY", StringComparison.OrdinalIgnoreCase))
                    cfg.SkipRegistry = true;
                else if (a.Equals("/CHECKPYTHON", StringComparison.OrdinalIgnoreCase) || a.Equals("--check-python", StringComparison.OrdinalIgnoreCase))
                    cfg.CheckPythonMode = true;
                else if (a.Equals("/CHECKLOCKS", StringComparison.OrdinalIgnoreCase) || a.Equals("--check-locks", StringComparison.OrdinalIgnoreCase))
                    cfg.CheckLocksMode = true;
                else if (a.Equals("/PATHONLY", StringComparison.OrdinalIgnoreCase) || a.Equals("--path-only", StringComparison.OrdinalIgnoreCase))
                    cfg.PathOnly = true;
                else if (a.StartsWith("/DIR=", StringComparison.OrdinalIgnoreCase))
                    cfg.InstallDir = a.Substring(5).Trim('"');
            }

            if (cfg.CheckPythonMode)
            {
                try { Console.OutputEncoding = new UTF8Encoding(false); } catch { }
                string ver;
                List<string> skipped;
                string found = InstallerCore.FindSystemPython(cfg.PathOnly, out ver, out skipped);
                Console.WriteLine(
                    "{\"ok\":" + (!string.IsNullOrEmpty(found) ? "true" : "false")
                    + ",\"python\":\"" + JsonMini.Escape(found ?? "")
                    + "\",\"version\":\"" + JsonMini.Escape(ver ?? "")
                    + "\",\"skipped\":" + JsonMini.StringArray(skipped) + "}"
                );
                return string.IsNullOrEmpty(found) ? 2 : 0;
            }

            if (cfg.CheckLocksMode)
            {
                try { Console.OutputEncoding = new UTF8Encoding(false); } catch { }
                string rawDir = (cfg.InstallDir ?? "").Trim();
                string resolvedDir = string.IsNullOrEmpty(rawDir) ? "" : Path.GetFullPath(rawDir);
                var locks = string.IsNullOrEmpty(resolvedDir) ? new List<LockEntry>() : NativeProcessAndLock.DetectActiveLocks(resolvedDir);
                var sb = new StringBuilder();
                sb.Append("{\"ok\":").Append(locks.Count == 0 ? "true" : "false")
                  .Append(",\"dir\":\"").Append(JsonMini.Escape(resolvedDir))
                  .Append("\",\"locks\":[");
                for (int i = 0; i < locks.Count; i++)
                {
                    if (i > 0) sb.Append(",");
                    var lk = locks[i];
                    sb.Append("{\"pid\":").Append(lk.Pid)
                      .Append(",\"process\":\"").Append(JsonMini.Escape(lk.ProcessName))
                      .Append("\",\"path\":\"").Append(JsonMini.Escape(lk.Path))
                      .Append("\",\"reason\":\"").Append(JsonMini.Escape(lk.Reason)).Append("\"}");
                }
                sb.Append("]}");
                Console.WriteLine(sb.ToString());
                return locks.Count == 0 ? 0 : 3;
            }

            if (cfg.UninstallMode)
            {
                if (!cfg.Silent)
                {
                    var ans = MessageBox.Show(
                        "确定要从以下目录卸载 知络 KnowWeave 吗？\n" + cfg.InstallDir + "\n（您的笔记与学习数据库 backend\\data 将会被安全保留）",
                        "卸载 知络 KnowWeave",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Question
                    );
                    if (ans != DialogResult.Yes) return 0;
                }
                try
                {
                    InstallerCore.RunUninstall(cfg, (p, m) => { });
                    if (!cfg.Silent)
                        MessageBox.Show("知络 KnowWeave 已卸载完成。", "卸载完成", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return 0;
                }
                catch (Exception ex)
                {
                    if (!cfg.Silent)
                        MessageBox.Show("卸载失败：\n" + ex.Message, "错误", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    return 1;
                }
            }

            if (cfg.Silent)
            {
                try
                {
                    InstallerCore.RunInstall(cfg, (p, m) => { });
                    return 0;
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine(ex.ToString());
                    return 1;
                }
            }

            NativeDpiAndChrome.EnablePerMonitorV2();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(cfg));
            return 0;
        }
    }
}
