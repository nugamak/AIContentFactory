// Private offline kit. No elevation, registry, service or shell profile changes.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

internal static class Setup {
    static readonly string Cycle = "@CYCLE@";
    static readonly bool Discovery = "@DISCOVERY@" == "true";
    const string Digest = "@PAYLOAD@";
    static readonly string Kit = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Home = Path.Combine(Kit, "Factory Beta");
    static readonly string App = Path.Combine(Home, "app-" + Digest.Substring(0, 12));
    static readonly string Link = Path.Combine(Home, "Factory.lnk");
    static readonly string Python = Path.Combine(App, @"runtime\pythonw.exe");

    static string Hash(Stream stream) {
        using (var h = SHA256.Create())
            return BitConverter.ToString(h.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    static void CheckPath(string path) {
        for (string p = path; p != null; p = Path.GetDirectoryName(p)) {
            try {
                if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Link");
            } catch (FileNotFoundException) {
            } catch (DirectoryNotFoundException) {}
        }
    }

    static string Target(ZipArchiveEntry entry) {
        var path = Path.GetFullPath(Path.Combine(App, entry.FullName));
        if (!path.StartsWith(App + "\\", StringComparison.OrdinalIgnoreCase) || entry.FullName.Contains(":"))
            throw new InvalidDataException();
        CheckPath(path);
        return path;
    }

    // Keep interrupted writes outside the executable tree. A later run checks the
    // archive again and never trusts, reuses or scans a previous staging file.
    internal static void WriteNewFile(string file, Stream source, long length, string digest) {
        string staged = Path.Combine(Home, ".unpack-" + Guid.NewGuid().ToString("N") + ".tmp");
        CheckPath(staged);
        bool created = false;
        try {
            using (var output = new FileStream(staged, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None)) {
                created = true;
                source.CopyTo(output);
                output.Flush(true);
                output.Position = 0;
                if (output.Length != length || Hash(output) != digest) throw new InvalidDataException();
            }
            CheckPath(file);
            CheckPath(staged);
            // Same volume, no replacement if another writer created the target.
            File.Move(staged, file);
            created = false;
        } finally {
            if (created) {
                CheckPath(staged);
                File.Delete(staged);
            }
        }
    }

    sealed class KitProblem : IOException {
        public KitProblem(string message) : base(message) {}
    }

    static void RunProbe(string name, string args) {
        var info = new ProcessStartInfo(Path.Combine(App, name), args) {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = App
        };
        using (var process = Process.Start(info)) {
            if (!process.WaitForExit(30000)) {
                process.Kill();
                throw new TimeoutException();
            }
            if (process.ExitCode != 0) throw new InvalidDataException();
        }
    }

    // WScript.Shell can lose path characters outside the system ANSI code page.
    // Keep the native IShellLinkW method order from shobjidl_core.h.
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLink {}

    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellLinkW {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int size, IntPtr find, uint flags);
        void GetIDList(out IntPtr pidl);
        void SetIDList(IntPtr pidl);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int size);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string path);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int size);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetHotkey(out ushort key);
        void SetHotkey(ushort key);
        void GetShowCmd(out int command);
        void SetShowCmd(int command);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int size, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
    }

    const string Marker = "AI Content Factory - Portable Beta";
    const string CpuArgs = "-E -s -B -m factory.desktop";

    static string ShortcutTarget(string path) {
        CheckPath(path);
        var link = (IShellLinkW)new ShellLink();
        try {
            ((IPersistFile)link).Load(path, 0);
            var description = new StringBuilder(512);
            var args = new StringBuilder(1024);
            var target = new StringBuilder(32768);
            var working = new StringBuilder(32768);
            link.GetDescription(description, description.Capacity);
            link.GetArguments(args, args.Capacity);
            link.GetPath(target, target.Capacity, IntPtr.Zero, 4); // SLGP_RAWPATH, never resolve a target
            link.GetWorkingDirectory(working, working.Capacity);
            // A moved kit or an update may still point at an earlier installation.
            string app = working.ToString();
            if (description.ToString() != Marker || args.ToString() != CpuArgs || !Path.IsPathRooted(app) ||
                !System.Text.RegularExpressions.Regex.IsMatch(app, @"\\Factory Beta\\app-[0-9a-f]{12}\z") ||
                target.ToString() != Path.Combine(app, @"runtime\pythonw.exe"))
                throw new IOException("Unrecognized shortcut");
            return target.ToString();
        } finally {
            Marshal.ReleaseComObject(link);
        }
    }

    static void Shortcut(bool remove) {
        CheckPath(Link);
        bool replace = File.Exists(Link);
        string previous = replace ? ShortcutTarget(Link) : null;
        if (remove) {
            if (previous == Python) File.Delete(Link);
            return;
        }
        string temp = Path.Combine(Home, Guid.NewGuid() + ".lnk");
        CheckPath(temp);
        bool saved = false;
        try {
            var link = (IShellLinkW)new ShellLink();
            try {
                link.SetPath(Python);
                link.SetWorkingDirectory(App);
                link.SetArguments(CpuArgs);
                link.SetDescription(Marker);
                link.SetIconLocation(Path.Combine(App, @"frontend\dist\favicon.ico"), 0);
                ((IPersistFile)link).Save(temp, true);
                saved = true;
            } finally {
                Marshal.ReleaseComObject(link);
            }
            if (ShortcutTarget(temp) != Python) throw new IOException("Invalid shortcut");
            CheckPath(Link);
            if (replace) {
                if (ShortcutTarget(Link) != previous) throw new IOException("Shortcut changed");
                File.Replace(temp, Link, null);
            } else File.Move(temp, Link);
            saved = false;
        } finally {
            if (saved) {
                CheckPath(temp);
                File.Delete(temp);
            }
        }
    }

    static void Manage(string action) {
        bool install = action == "install", remove = action == "remove";
        if (!install && !remove && action != "check") throw new ArgumentException();
        CheckPath(Home);
        CheckPath(Path.Combine(Home, "data", "desktop-local"));
        if (new Uri(Home).IsUnc || !Environment.Is64BitOperatingSystem) throw new NotSupportedException();
        using (var gate = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)) {
            gate.ExclusiveAddressUse = true;
            gate.Bind(new IPEndPoint(IPAddress.Loopback, 4771));
            string payload = Path.Combine(Kit, "Factory.zip");
            CheckPath(payload);
            if (!File.Exists(payload))
                throw new KitProblem("Рядом с Factory.exe не найден Factory.zip. Извлеките оба файла из одного комплекта и оставьте их рядом.");
            using (var stream = File.OpenRead(payload)) {
                if (Hash(stream) != Digest)
                    throw new KitProblem("Factory.zip повреждён или от другой версии. Заново извлеките пару Factory.exe и Factory.zip из проверенного архива.");
                stream.Position = 0;
                using (var archive = new ZipArchive(stream, ZipArchiveMode.Read)) {
                    if (Directory.Exists(App) && !remove) {
                        // Reject foreign modules or DLLs before starting the private interpreter.
                        var allowed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                        foreach (var e in archive.Entries)
                            allowed.Add(Path.GetFullPath(Path.Combine(App, e.FullName)));
                        var scan = new Stack<string>();
                        scan.Push(App);
                        while (scan.Count > 0) {
                            var current = scan.Pop();
                            CheckPath(current);
                            foreach (var path in Directory.GetFiles(current))
                                if (!allowed.Contains(path))
                                    throw new KitProblem("В папке программы есть посторонние файлы. Сохраните прежнюю папку и распакуйте комплект в новую пустую папку.");
                            foreach (var dir in Directory.GetDirectories(current)) scan.Push(dir);
                        }
                    }
                    var owned = new List<string>();
                    var dirs = new HashSet<string>();
                    foreach (var entry in archive.Entries) {
                        var file = Target(entry);
                        bool missing = !File.Exists(file);
                        if (missing && remove) continue;
                        if (missing && !install)
                            throw new KitProblem("Установка не завершена. Закройте студию и нажмите «Установить и открыть» ещё раз.");
                        string expected;
                        using (var source = entry.Open()) expected = Hash(source);
                        if (missing) {
                            Directory.CreateDirectory(Path.GetDirectoryName(file));
                            using (var source = entry.Open()) WriteNewFile(file, source, entry.Length, expected);
                        }
                        using (var actual = File.OpenRead(file)) {
                            if (actual.Length != entry.Length || Hash(actual) != expected) {
                                if (remove) continue;
                                throw new KitProblem("Файл программы повреждён или изменён. Он сохранён. Не удаляйте данные. Установите комплект в новую пустую папку по инструкции START-RU.txt.");
                            }
                        }
                        owned.Add(file);
                    }
                    if (remove) {
                        Shortcut(true);
                        foreach (var file in owned) {
                            CheckPath(file);
                            File.Delete(file);
                            for (string d = Path.GetDirectoryName(file); d != Home; d = Path.GetDirectoryName(d))
                                dirs.Add(d);
                        }
                        var order = new List<string>(dirs);
                        order.Sort((a,b) => b.Length.CompareTo(a.Length));
                        foreach (var d in order) {
                            CheckPath(d);
                            if (Directory.GetFileSystemEntries(d).Length == 0) Directory.Delete(d);
                        }
                        return;
                    }
                }
            }
            RunProbe(@"runtime\python.exe", "-B -c \"import tkinter, sqlite3, win32job, opentimelineio, factory.desktop, factory.backend.api.app\"");
            RunProbe(@"tools\ffmpeg\bin\ffprobe.exe", "-version");
            RunProbe(@"tools\ffmpeg\bin\ffmpeg.exe", "-nostdin -v error -f lavfi -i color=size=32x32 -frames:v 1 -c:v libx264 -f null -");
            if (install) Shortcut(false);
        }
    }

    [STAThread]
    static void Main() {
        Application.EnableVisualStyles();
        Application.Run(CreateForm());
    }

    internal static Form CreateForm() {
        var form = new Form { Text = "KadrDeck · Windows Beta", Width = 540, Height = Discovery ? 498 : 400,
                              FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
                              Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath) };
        var note = new Label { Left = 18, Top = 18, AutoSize = true, MaximumSize = new System.Drawing.Size(490, 0),
            Text = "Локальная студия · CPU по умолчанию · без загрузки моделей\r\nФайлы программы и ярлык будут рядом с этим комплектом.\r\nОбновление и удаление сохраняют проекты и настройки." };
        var gpu = new CheckBox { Left = 18, Top = 78, Width = 490, Height = 24,
            Text = Cycle.Length == 0 ? "Локальная GPU на один запуск · продолжить очередь GPU"
                : "Локальная GPU на один запуск · Qwen + Wan + Piper · продолжить очередь" };
        var portLabel = new Label { Left = 18, Top = 109, Width = 330, Height = 24,
            Text = Cycle.Length == 0 ? "Порт работающего ComfyUI (127.0.0.1), если нужен"
                : "Пусто — автозапуск Wan. Свой ComfyUI — порт" };
        var port = new TextBox { Left = 353, Top = 106, Width = 90, MaxLength = 5, Enabled = false,
            AccessibleName = "Порт локального ComfyUI" };
        gpu.CheckedChanged += (sender, e) => { port.Enabled = gpu.Checked; };
        var discovery = new CheckBox { Left = 18, Top = 139, Width = 490, Height = 26, Visible = Discovery,
            Text = "Discovery на один запуск · поиск и оригиналы · CPU" };
        var replicate = new CheckBox { Left = 18, Top = 169, Width = 490, Height = 26, Visible = Discovery,
            Text = "Replicate на один запуск · получить готовые дубли · CPU" };
        var autopilot = new CheckBox { Left = 18, Top = 199, Width = 490, Height = 26, Visible = Discovery,
            Text = "Автопилот на один запуск · выбрать этапы после проверки файлов" };
        // Text-to-video requires no ASR runtime. Keep it independent of the optional Discovery bundle.
        var muse = new CheckBox { Left = 18, Top = Discovery ? 229 : 139, Width = 490, Height = 26,
            Text = "Meta Muse Video 2 · по разрешению · возможны расходы" };
        muse.CheckedChanged += (sender, e) => {
            if (muse.Checked) autopilot.Checked = gpu.Checked = discovery.Checked = replicate.Checked = false;
            autopilot.Enabled = gpu.Enabled = discovery.Enabled = replicate.Enabled = !muse.Checked;
        };
        autopilot.CheckedChanged += (sender, e) => {
            if (autopilot.Checked) gpu.Checked = discovery.Checked = replicate.Checked = false;
            gpu.Enabled = discovery.Enabled = replicate.Enabled = !autopilot.Checked;
        };
        discovery.CheckedChanged += (sender, e) => {
            if (discovery.Checked) gpu.Checked = replicate.Checked = false;
            gpu.Enabled = !discovery.Checked && !replicate.Checked;
        };
        replicate.CheckedChanged += (sender, e) => {
            if (replicate.Checked) gpu.Checked = discovery.Checked = false;
            gpu.Enabled = !discovery.Checked && !replicate.Checked;
        };
        int offset = Discovery ? 126 : 30;
        var status = new Label { Left = 18, Top = 218 + offset, Width = 490, Height = 88, Text = Home };
        form.Controls.AddRange(new Control[]{note, gpu, portLabel, port, discovery, replicate, autopilot, muse, status});
        int left = 18;
        foreach (var mode in new[]{"install","check","remove"}) {
            var action = mode;
            var button = new Button { Left = left, Top = 150 + offset, Width = 156, Height = 46,
                Text = action == "install" ? "Установить и открыть" : action == "check" ? "Диагностика" : "Удалить версию" };
            left += 164;
            form.Controls.Add(button);
            button.Click += async (sender, e) => {
                if (action == "remove" && MessageBox.Show(form, "Удалить только файлы этой версии? Данные останутся в папке data.",
                    "KadrDeck", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
                bool useAuto = action == "install" && Discovery && autopilot.Checked;
                bool useMuse = action == "install" && muse.Checked;
                bool useDiscovery = action == "install" && Discovery && discovery.Checked;
                bool useReplicate = action == "install" && Discovery && replicate.Checked;
                bool useGpu = action == "install" && !useDiscovery && !useReplicate && gpu.Checked;
                string gpuArgs = "-E -s -B -m factory.desktop --local-gpu";
                if (useGpu && port.Text.Length != 0) {
                    int number;
                    if (!Int32.TryParse(port.Text, System.Globalization.NumberStyles.None,
                            System.Globalization.CultureInfo.InvariantCulture, out number)
                        || number < 1024 || number > 65535 || number == 4771) {
                        status.Text = "Укажите порт 1024–65535, кроме 4771. Или оставьте поле пустым.";
                        port.Focus();
                        return;
                    }
                    gpuArgs += " " + number.ToString(System.Globalization.CultureInfo.InvariantCulture);
                }
                if (useGpu && port.Text.Length == 0 && Cycle.Length != 0)
                    gpuArgs = "-E -s -B -m factory.desktop --local-cycle " + Cycle;
                form.Enabled = false;
                status.Text = "Проверяем файлы. При первой установке это может занять несколько минут…";
                try {
                    await System.Threading.Tasks.Task.Run(() => Manage(action));
                    if (action == "install") {
                        if (useGpu || useDiscovery || useReplicate || useAuto || useMuse) {
                            string arguments = useAuto ? "-E -s -B -m factory.desktop --autopilot" + (Cycle.Length == 0 ? "" : " " + Cycle)
                                : useMuse ? "-E -s -B -m factory.desktop --muse-video"
                                : useReplicate ? "-E -s -B -m factory.desktop --replicate"
                                : useDiscovery ? "-E -s -B -m factory.desktop --discovery" : gpuArgs;
                            Process.Start(new ProcessStartInfo(Python, arguments) {
                                WorkingDirectory = App, UseShellExecute = false });
                            gpu.Checked = false;
                            port.Clear();
                            discovery.Checked = false;
                            replicate.Checked = false;
                            autopilot.Checked = false;
                            muse.Checked = false;
                            status.Text = useAuto ? "Выберите этапы автопилота в окне студии. Ярлык запускает только CPU."
                                : useMuse ? "Подтвердите сеанс Meta. Обычный ярлык Factory оставляет сеть выключенной."
                                : useReplicate ? "Подтвердите проверку Replicate. Ярлык Factory запускает только CPU."
                                : useDiscovery ? "Подтвердите запуск Discovery. Ярлык Factory не включает поиск."
                                : "Открываем студию с GPU. Ярлык Factory по-прежнему запускает режим CPU.";
                        } else {
                            if (ShortcutTarget(Link) != Python) throw new IOException("Shortcut changed");
                            Process.Start(new ProcessStartInfo(Link) { UseShellExecute = true });
                            status.Text = "Открываем студию. Для повторного запуска используйте ярлык Factory в папке Factory Beta.";
                        }
                    } else status.Text = action == "remove" ? "Версия удалена. Данные и изменённые файлы сохранены."
                        : "Проверка пройдена. Файлы, Python, SQLite, FFmpeg и ffprobe доступны.";
                } catch (KitProblem ex) {
                    status.Text = ex.Message;
                } catch (SocketException) {
                    status.Text = "Порт 4771 занят. Закройте запущенную студию и повторите.";
                } catch (Exception ex) {
                    status.Text = "Проверьте комплект, длину пути и доступ на запись. Используйте короткий локальный путь. Код " + ex.GetType().Name;
                } finally { form.Enabled = true; }
            };
        }
        return form;
    }
}
