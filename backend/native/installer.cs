using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("知络 KnowWeave 安装程序")]
[assembly: AssemblyDescription("知络 KnowWeave v0.4.0 Windows 独立安装向导")]
[assembly: AssemblyCompany("KnowWeave")]
[assembly: AssemblyProduct("知络 KnowWeave Setup")]
[assembly: AssemblyCopyright("Copyright © 2026 KnowWeave")]
[assembly: AssemblyVersion("0.4.0.0")]
[assembly: AssemblyFileVersion("0.4.0.0")]
[assembly: AssemblyInformationalVersion("0.4.0")]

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
        public const string AppVersion = "0.4.0";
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

        public static void RunInstall(InstallConfig cfg, Action<int, string> report)
        {
            string dir = Path.GetFullPath(cfg.InstallDir.Trim());
            report(5, "准备安装目录：" + dir);
            AssertNoReparsePointAlongPath(dir, dir);
            if (Directory.Exists(dir))
            {
                var locks = NativeProcessAndLock.DetectActiveLocks(dir);
                if (locks.Count > 0)
                {
                    string detail = NativeProcessAndLock.FormatLockReport(locks);
                    report(8, "检测到正在占用安装目录的进程：\n" + detail);
                    throw new InvalidOperationException("检测到以下进程正在占用安装目录，请先关闭知络 KnowWeave 后重试：\n" + detail);
                }
            }
            Directory.CreateDirectory(dir);
            AssertNoReparsePointAlongPath(dir, dir);
            string normInstallDir = dir.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;

            using (Stream resStream = Assembly.GetExecutingAssembly().GetManifestResourceStream("kw.payload.zip"))
            {
                if (resStream == null)
                    throw new InvalidOperationException("安装包内部缺少应用数据资源（kw.payload.zip）。");

                using (var archive = new ZipArchive(resStream, ZipArchiveMode.Read))
                {
                    int total = Math.Max(1, archive.Entries.Count);
                    int idx = 0;
                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        idx++;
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
                        entry.ExtractToFile(dest, true);

                        if (idx % 25 == 0 || idx == total)
                        {
                            int pct = 10 + (int)(55.0 * idx / total);
                            report(pct, "正在释放应用文件 (" + idx + "/" + total + ")…");
                        }
                    }
                }
            }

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

            report(70, "创建快捷方式…");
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

            if (!cfg.SkipRegistry)
            {
                report(76, "写入 Windows 应用卸载注册表…");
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

            string envWarning = null;
            string bundledPy = Path.Combine(dir, @"runtime\python\python.exe");
            if (File.Exists(bundledPy))
            {
                report(92, "已内置独立 Python 3.13 运行环境，跳过联网依赖配置…");
            }
            else if (cfg.SetupPythonEnv)
            {
                string venvPy = Path.Combine(dir, @"backend\.venv\Scripts\python.exe");
                string reqRuntime = Path.Combine(dir, @"backend\requirements-runtime.txt");
                string reqFile = File.Exists(reqRuntime) ? reqRuntime : Path.Combine(dir, @"backend\requirements.txt");
                if (!File.Exists(venvPy))
                {
                    string sysPy = FindSystemPython();
                    if (!string.IsNullOrEmpty(sysPy) && File.Exists(reqFile))
                    {
                        report(82, "检测到 Python，正在初始化本地虚拟环境…");
                        int venvRc = RunCmd(sysPy, "-m venv \"" + Path.Combine(dir, @"backend\.venv") + "\"", dir, 120000);
                        if (venvRc != 0 || !File.Exists(venvPy))
                        {
                            envWarning = "Python 虚拟环境初始化失败（退出码 " + venvRc + "），请稍后手动检查 Python 环境。";
                            report(88, envWarning);
                        }
                        else
                        {
                            report(90, "正在安装知络核心后端依赖（首次约需 1-2 分钟）…");
                            int pipRc = RunCmd(venvPy, "-m pip install --disable-pip-version-check -r \"" + reqFile + "\"", dir, 300000);
                            if (pipRc != 0)
                            {
                                envWarning = "后端依赖安装未成功（pip 退出码 " + pipRc + "），请联网后重新运行依赖安装。";
                                report(95, envWarning);
                            }
                        }
                    }
                    else
                    {
                        envWarning = "未检测到本机 Python，已跳过虚拟环境初始化（启动前请安装 Python 3.10+）。";
                        report(92, envWarning);
                    }
                }
            }

            ShellRefresh.RefreshIcons();
            if (!string.IsNullOrEmpty(envWarning))
            {
                report(100, "应用文件已释放，但环境初始化有提醒：" + envWarning);
            }
            else
            {
                report(100, "知络 KnowWeave v" + InstallConfig.AppVersion + " 安装完成！");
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

    internal sealed class SetupForm : Form
    {
        private readonly InstallConfig _cfg;
        private readonly TextBox _dirBox;
        private readonly CheckBox _chkDesktop;
        private readonly CheckBox _chkStartMenu;
        private readonly CheckBox _chkVenv;
        private readonly CheckBox _chkLaunch;
        private readonly KnowWeaveProgressBar _bar;
        private readonly Label _pctLbl;
        private readonly Label _statusLbl;
        private readonly Button _btnInstall;
        private readonly Button _btnCancel;
        private bool _finished = false;

        public SetupForm(InstallConfig cfg)
        {
            _cfg = cfg;
            float dpi = NativeDpiAndChrome.GetScale();
            Func<int, int> S = (v) => (int)Math.Round(v * dpi);

            AutoScaleMode = AutoScaleMode.None;
            Text = "知络 KnowWeave v" + InstallConfig.AppVersion + " 安装向导";
            Icon = InstallerCore.LoadEmbeddedIcon();
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(S(584), S(448));
            BackColor = Color.FromArgb(246, 242, 233);
            ForeColor = Color.FromArgb(35, 29, 23);
            Font = new Font("Microsoft YaHei UI", 9.5f);
            DoubleBuffered = true;

            var header = new Panel
            {
                Dock = DockStyle.Top,
                Height = S(92),
                BackColor = Color.FromArgb(252, 249, 244),
            };
            var logoBox = new KnowWeaveLogoBox
            {
                Location = new Point(S(24), S(20)),
                Size = new Size(S(50), S(50)),
            };
            var titleLbl = new Label
            {
                Text = "知络 KnowWeave",
                Font = new Font("Microsoft YaHei UI", 13.5f, FontStyle.Bold),
                ForeColor = Color.FromArgb(35, 29, 23),
                BackColor = header.BackColor,
                AutoSize = true,
                Location = new Point(S(86), S(18)),
                UseCompatibleTextRendering = false
            };
            var titleSize = TextRenderer.MeasureText(titleLbl.Text, titleLbl.Font);
            var verBadge = new Label
            {
                Text = "v" + InstallConfig.AppVersion,
                Font = new Font("Consolas", 9f, FontStyle.Bold),
                ForeColor = Color.FromArgb(154, 82, 30),
                BackColor = Color.FromArgb(242, 232, 219),
                AutoSize = true,
                Padding = new Padding(S(6), S(2), S(6), S(2)),
                Location = new Point(S(86) + titleSize.Width + S(8), S(22))
            };
            var subLbl = new Label
            {
                Text = "AI 嵌入式知识库 · 笔记图谱与自适应学习工作台",
                Font = new Font("Microsoft YaHei UI", 9f, FontStyle.Regular),
                ForeColor = Color.FromArgb(109, 97, 83),
                BackColor = header.BackColor,
                AutoSize = true,
                Location = new Point(S(86), S(52))
            };
            var line = new Panel { Dock = DockStyle.Bottom, Height = Math.Max(1, S(1)), BackColor = Color.FromArgb(226, 218, 203) };
            header.Controls.AddRange(new Control[] { logoBox, titleLbl, verBadge, subLbl, line });
            Controls.Add(header);

            var body = new Panel
            {
                Location = new Point(S(26), S(108)),
                Size = new Size(S(532), S(268)),
                BackColor = BackColor
            };

            var dirLbl = new Label
            {
                Text = "安装位置",
                Font = new Font("Microsoft YaHei UI", 9.25f, FontStyle.Bold),
                ForeColor = Color.FromArgb(60, 52, 43),
                AutoSize = true,
                Location = new Point(0, S(2))
            };
            _dirBox = new TextBox
            {
                Text = _cfg.InstallDir,
                Location = new Point(0, S(28)),
                Width = S(434),
                BackColor = Color.FromArgb(252, 249, 244),
                ForeColor = Color.FromArgb(35, 29, 23),
                BorderStyle = BorderStyle.FixedSingle
            };
            int browseH = Math.Max(S(28), _dirBox.PreferredHeight + S(2));
            var btnBrowse = new Button
            {
                Text = "浏览…",
                Location = new Point(S(444), S(27)),
                Width = S(88),
                Height = browseH,
                BackColor = Color.FromArgb(252, 249, 244),
                ForeColor = Color.FromArgb(35, 29, 23),
                FlatStyle = FlatStyle.Flat,
                Cursor = Cursors.Hand
            };
            btnBrowse.FlatAppearance.BorderColor = Color.FromArgb(207, 195, 174);
            btnBrowse.FlatAppearance.MouseOverBackColor = Color.FromArgb(237, 231, 218);
            btnBrowse.Click += (s, e) =>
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

            _chkDesktop = new CheckBox { Text = "创建桌面快捷方式", Checked = _cfg.CreateDesktopShortcut, AutoSize = true, Location = new Point(0, S(72)) };
            _chkStartMenu = new CheckBox { Text = "添加到「开始」菜单", Checked = _cfg.CreateStartMenuShortcut, AutoSize = true, Location = new Point(0, S(104)) };
            _chkVenv = new CheckBox { Text = "自动检测并配置本地 Python 运行环境（推荐）", Checked = _cfg.SetupPythonEnv, AutoSize = true, Location = new Point(0, S(136)) };
            _chkLaunch = new CheckBox { Text = "安装完成后立即启动 知络 KnowWeave", Checked = _cfg.LaunchAfterInstall, AutoSize = true, Location = new Point(0, S(168)) };

            var progDivider = new Panel { Location = new Point(0, S(204)), Size = new Size(S(532), Math.Max(1, S(1))), BackColor = Color.FromArgb(226, 218, 203) };
            _statusLbl = new Label
            {
                Text = "点击「立即安装」开始部署知络桌面版。",
                ForeColor = Color.FromArgb(95, 84, 71),
                Location = new Point(0, S(216)),
                Size = new Size(S(460), S(24)),
                AutoEllipsis = true
            };
            _pctLbl = new Label
            {
                Text = "0%",
                Font = new Font("Consolas", 9.5f, FontStyle.Bold),
                ForeColor = Color.FromArgb(154, 82, 30),
                TextAlign = ContentAlignment.MiddleRight,
                Location = new Point(S(464), S(215)),
                Size = new Size(S(68), S(24))
            };
            _bar = new KnowWeaveProgressBar { Location = new Point(0, S(246)), Width = S(532), Height = Math.Max(8, S(10)), Value = 0 };

            body.Controls.AddRange(new Control[] { dirLbl, _dirBox, btnBrowse, _chkDesktop, _chkStartMenu, _chkVenv, _chkLaunch, progDivider, _statusLbl, _pctLbl, _bar });
            Controls.Add(body);

            var footerLine = new Panel { Location = new Point(0, S(382)), Size = new Size(S(584), Math.Max(1, S(1))), BackColor = Color.FromArgb(226, 218, 203) };
            Controls.Add(footerLine);

            _btnInstall = new Button
            {
                Text = "立即安装",
                Location = new Point(S(344), S(396)),
                Width = S(118),
                Height = S(36),
                BackColor = Color.FromArgb(154, 82, 30),
                ForeColor = Color.FromArgb(255, 253, 249),
                Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Bold),
                FlatStyle = FlatStyle.Flat,
                Cursor = Cursors.Hand
            };
            _btnInstall.FlatAppearance.BorderSize = 0;
            _btnInstall.FlatAppearance.MouseOverBackColor = Color.FromArgb(130, 68, 24);
            _btnInstall.Click += OnInstallClick;

            _btnCancel = new Button
            {
                Text = "取消",
                Location = new Point(S(470), S(396)),
                Width = S(88),
                Height = S(36),
                BackColor = Color.FromArgb(252, 249, 244),
                ForeColor = Color.FromArgb(35, 29, 23),
                FlatStyle = FlatStyle.Flat,
                Cursor = Cursors.Hand
            };
            _btnCancel.FlatAppearance.BorderColor = Color.FromArgb(207, 195, 174);
            _btnCancel.FlatAppearance.MouseOverBackColor = Color.FromArgb(237, 231, 218);
            _btnCancel.Click += (s, e) => Close();

            Controls.Add(_btnInstall);
            Controls.Add(_btnCancel);
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            NativeDpiAndChrome.ApplyWarmPaperTitleBar(Handle);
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

            _cfg.InstallDir = _dirBox.Text.Trim();
            _cfg.CreateDesktopShortcut = _chkDesktop.Checked;
            _cfg.CreateStartMenuShortcut = _chkStartMenu.Checked;
            _cfg.SetupPythonEnv = _chkVenv.Checked;
            _cfg.LaunchAfterInstall = _chkLaunch.Checked;

            _btnInstall.Enabled = false;
            _btnCancel.Enabled = false;
            _dirBox.Enabled = false;
            _bar.Active = true;

            try
            {
                await Task.Run(() => InstallerCore.RunInstall(_cfg, (pct, msg) =>
                {
                    BeginInvoke((Action)(() =>
                    {
                        int clamped = Math.Max(0, Math.Min(100, pct));
                        _bar.Value = clamped;
                        _pctLbl.Text = clamped + "%";
                        if (clamped >= 100) _pctLbl.ForeColor = Color.FromArgb(31, 110, 84);
                        _statusLbl.Text = msg;
                    }));
                }));
                _bar.Active = false;
                _finished = true;
                _btnInstall.Text = "完成";
                _btnInstall.BackColor = Color.FromArgb(31, 110, 84);
                _btnInstall.FlatAppearance.MouseOverBackColor = Color.FromArgb(24, 92, 70);
                _btnInstall.Enabled = true;
                _btnCancel.Text = "关闭";
                _btnCancel.Enabled = true;
            }
            catch (Exception ex)
            {
                _bar.Active = false;
                MessageBox.Show("安装过程中出现错误：\n" + ex.Message, "知络 KnowWeave 安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
                _btnInstall.Enabled = true;
                _btnCancel.Enabled = true;
                _dirBox.Enabled = true;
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
