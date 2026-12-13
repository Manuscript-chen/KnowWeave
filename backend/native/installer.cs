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

        public static string FindSystemPython()
        {
            string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            foreach (string rawDir in pathEnv.Split(';'))
            {
                string d = (rawDir ?? "").Trim();
                if (string.IsNullOrEmpty(d)) continue;
                try
                {
                    string cand = Path.Combine(d, "python.exe");
                    if (File.Exists(cand) && !cand.ToLowerInvariant().Contains("windowsapps"))
                        return cand;
                }
                catch { }
            }
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string pyRoot = Path.Combine(localApp, "Programs", "Python");
            if (Directory.Exists(pyRoot))
            {
                foreach (string sub in Directory.GetDirectories(pyRoot, "Python3*"))
                {
                    string cand = Path.Combine(sub, "python.exe");
                    if (File.Exists(cand)) return cand;
                }
            }
            return null;
        }

        public static void RunInstall(InstallConfig cfg, Action<int, string> report)
        {
            string dir = Path.GetFullPath(cfg.InstallDir.Trim());
            report(5, "准备安装目录：" + dir);
            Directory.CreateDirectory(dir);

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
                        if (!dest.StartsWith(dir, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException("检测到非法压缩路径：" + entry.FullName);

                        if (entry.FullName.EndsWith("/") || string.IsNullOrEmpty(entry.Name))
                        {
                            Directory.CreateDirectory(dest);
                            continue;
                        }

                        string parent = Path.GetDirectoryName(dest);
                        if (!string.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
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
            if (cfg.SetupPythonEnv)
            {
                string venvPy = Path.Combine(dir, @"backend\.venv\Scripts\python.exe");
                string reqFile = Path.Combine(dir, @"backend\requirements.txt");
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
                    p.WaitForExit(timeoutMs);
                    return p.HasExited ? p.ExitCode : -2;
                }
            }
            catch
            {
                return -1;
            }
        }

        public static void RunUninstall(InstallConfig cfg, Action<int, string> report)
        {
            string dir = Path.GetFullPath(cfg.InstallDir.Trim());
            report(15, "正在移除快捷方式…");
            try
            {
                string deskLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "知络 KnowWeave.lnk");
                if (File.Exists(deskLnk)) File.Delete(deskLnk);
            }
            catch { }
            try
            {
                string smFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "知络 KnowWeave");
                if (Directory.Exists(smFolder)) Directory.Delete(smFolder, true);
            }
            catch { }

            if (!cfg.SkipRegistry)
            {
                report(40, "正在清理注册表项…");
                try { Registry.CurrentUser.DeleteSubKeyTree(InstallConfig.UninstallRegKey, false); } catch { }
            }

            report(50, "正在停止运行中的知络进程…");
            try
            {
                string normDir = dir.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                foreach (Process proc in Process.GetProcesses())
                {
                    try
                    {
                        if (proc.Id == Process.GetCurrentProcess().Id) continue;
                        string pname = (proc.ProcessName ?? "").ToLowerInvariant();
                        if (!pname.Contains("knowweave") && !pname.Contains("知络") && pname != "python" && pname != "pythonw")
                            continue;
                        string modPath = null;
                        try { modPath = proc.MainModule != null ? proc.MainModule.FileName : null; } catch { }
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

            report(65, "正在清理程序文件与本地虚拟环境（保留用户数据目录 backend\\data 若存在）…");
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
                try
                {
                    if (File.Exists(full)) File.Delete(full);
                    else if (Directory.Exists(full)) Directory.Delete(full, true);
                }
                catch { }
            }

            // 如果目录里只剩空壳和 Uninstall.exe，且不是在当前进程路径内，清理剩余空目录
            try
            {
                string selfFull = Path.GetFullPath(Application.ExecutablePath);
                string dataDir = Path.Combine(dir, @"backend\data");
                if (!Directory.Exists(dataDir))
                {
                    string backendDir = Path.Combine(dir, "backend");
                    if (Directory.Exists(backendDir) && Directory.GetFileSystemEntries(backendDir).Length == 0)
                        Directory.Delete(backendDir, false);
                    string uninst = Path.Combine(dir, "Uninstall.exe");
                    if (File.Exists(uninst) && !string.Equals(Path.GetFullPath(uninst), selfFull, StringComparison.OrdinalIgnoreCase))
                        File.Delete(uninst);
                    if (Directory.Exists(dir) && Directory.GetFileSystemEntries(dir).Length == 0)
                        Directory.Delete(dir, false);
                }
            }
            catch { }

            ShellRefresh.RefreshIcons();
            report(100, "知络 KnowWeave 已卸载完成。");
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
        private readonly ProgressBar _bar;
        private readonly Label _statusLbl;
        private readonly Button _btnInstall;
        private readonly Button _btnCancel;
        private bool _finished = false;

        public SetupForm(InstallConfig cfg)
        {
            _cfg = cfg;
            Text = "知络 KnowWeave v" + InstallConfig.AppVersion + " 安装向导";
            Icon = InstallerCore.LoadEmbeddedIcon();
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(540, 388);
            BackColor = Color.FromArgb(247, 245, 240);
            ForeColor = Color.FromArgb(34, 32, 29);
            Font = new Font("Microsoft YaHei UI", 9.5f);

            var header = new Panel
            {
                Dock = DockStyle.Top,
                Height = 82,
                BackColor = Color.FromArgb(255, 255, 255),
                Padding = new Padding(20, 14, 20, 12)
            };
            var iconPic = new PictureBox
            {
                Size = new Size(48, 48),
                Location = new Point(20, 16),
                SizeMode = PictureBoxSizeMode.Zoom,
                Image = Icon.ToBitmap()
            };
            var titleLbl = new Label
            {
                Text = "知络 KnowWeave  v" + InstallConfig.AppVersion,
                Font = new Font("Microsoft YaHei UI", 13f, FontStyle.Bold),
                AutoSize = true,
                Location = new Point(80, 16)
            };
            var subLbl = new Label
            {
                Text = "AI 嵌入式知识库 · Obsidian 风格笔记与自适应学习工作台",
                ForeColor = Color.FromArgb(110, 106, 99),
                AutoSize = true,
                Location = new Point(80, 44)
            };
            var line = new Panel { Dock = DockStyle.Bottom, Height = 1, BackColor = Color.FromArgb(228, 223, 214) };
            header.Controls.AddRange(new Control[] { iconPic, titleLbl, subLbl, line });
            Controls.Add(header);

            var body = new Panel { Location = new Point(22, 96), Size = new Size(496, 228) };

            var dirLbl = new Label { Text = "安装位置：", AutoSize = true, Location = new Point(0, 4) };
            _dirBox = new TextBox { Text = _cfg.InstallDir, Location = new Point(0, 26), Width = 408 };
            var btnBrowse = new Button { Text = "浏览…", Location = new Point(416, 24), Width = 78, Height = 27 };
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

            _chkDesktop = new CheckBox { Text = "创建桌面快捷方式（使用全新应用图标）", Checked = _cfg.CreateDesktopShortcut, AutoSize = true, Location = new Point(0, 68) };
            _chkStartMenu = new CheckBox { Text = "添加到「开始」菜单", Checked = _cfg.CreateStartMenuShortcut, AutoSize = true, Location = new Point(0, 96) };
            _chkVenv = new CheckBox { Text = "自动检测并配置本地 Python 运行环境（推荐）", Checked = _cfg.SetupPythonEnv, AutoSize = true, Location = new Point(0, 124) };
            _chkLaunch = new CheckBox { Text = "安装完成后立即启动 知络 KnowWeave", Checked = _cfg.LaunchAfterInstall, AutoSize = true, Location = new Point(0, 152) };

            _bar = new ProgressBar { Location = new Point(0, 184), Width = 494, Height = 16, Minimum = 0, Maximum = 100 };
            _statusLbl = new Label { Text = "点击「立即安装」开始部署知络桌面版。", ForeColor = Color.FromArgb(95, 92, 86), AutoSize = true, Location = new Point(0, 206) };

            body.Controls.AddRange(new Control[] { dirLbl, _dirBox, btnBrowse, _chkDesktop, _chkStartMenu, _chkVenv, _chkLaunch, _bar, _statusLbl });
            Controls.Add(body);

            _btnInstall = new Button
            {
                Text = "立即安装",
                Location = new Point(320, 340),
                Width = 104,
                Height = 32,
                BackColor = Color.FromArgb(46, 92, 74),
                ForeColor = Color.White,
                FlatStyle = FlatStyle.Flat
            };
            _btnInstall.FlatAppearance.BorderSize = 0;
            _btnInstall.Click += OnInstallClick;

            _btnCancel = new Button { Text = "取消", Location = new Point(432, 340), Width = 84, Height = 32 };
            _btnCancel.Click += (s, e) => Close();

            Controls.Add(_btnInstall);
            Controls.Add(_btnCancel);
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

            try
            {
                await Task.Run(() => InstallerCore.RunInstall(_cfg, (pct, msg) =>
                {
                    BeginInvoke((Action)(() =>
                    {
                        _bar.Value = Math.Max(0, Math.Min(100, pct));
                        _statusLbl.Text = msg;
                    }));
                }));
                _finished = true;
                _btnInstall.Text = "完成";
                _btnInstall.Enabled = true;
                _btnCancel.Text = "关闭";
                _btnCancel.Enabled = true;
            }
            catch (Exception ex)
            {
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
                else if (a.StartsWith("/DIR=", StringComparison.OrdinalIgnoreCase))
                    cfg.InstallDir = a.Substring(5).Trim('"');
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

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(cfg));
            return 0;
        }
    }
}
