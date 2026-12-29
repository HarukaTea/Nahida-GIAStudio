using System.Diagnostics;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Web.WebView2.Wpf;

namespace NahidaGIAStudio.Desktop;

internal static partial class Program
{
    internal static readonly string Title = "NahidaGIAStudio " +
        typeof(Program).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()!.InformationalVersion;

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            var options = LaunchOptions.Parse(args);
            var paths = HostPaths.Resolve(options.Root, AppContext.BaseDirectory, Environment.ProcessPath!);
            var key = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(paths.DataDir.ToUpperInvariant())));
            using var signal = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\NahidaGIAStudio.Activate." + key);
            using var opened = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\NahidaGIAStudio.Opened." + key);
            using var mutex = new Mutex(false, @"Local\NahidaGIAStudio.Instance." + key);
            using var ownerMap = MemoryMappedFile.CreateOrOpen(@"Local\NahidaGIAStudio.Owner." + key, sizeof(int));
            using var owner = ownerMap.CreateViewAccessor(0, sizeof(int));
            bool first;
            try { first = mutex.WaitOne(0); }
            catch (AbandonedMutexException) { first = true; }
            if (!first)
            {
                int pid = owner.ReadInt32(0);
                if (pid > 0) AllowSetForegroundWindow(pid);
                List<string> errors = options.Files.Count == 0 ? [] :
                    SceneFiles.Open(PythonBackend.WaitForExisting(paths.DataDir), options.Files);
                if (errors.Count < options.Files.Count) opened.Set();
                signal.Set();
                if (errors.Count > 0) throw new InvalidOperationException(string.Join(Environment.NewLine, errors));
                return 0;
            }
            int exitCode;
            try
            {
                owner.Write(0, Environment.ProcessId);
                using var backend = PythonBackend.Start(paths);
                var errors = SceneFiles.Open(backend.Origin, options.Files);
                var app = new Application { ShutdownMode = ShutdownMode.OnMainWindowClose };
                var browser = CreateBrowser();
                var main = CreateWindow(Title, browser, maximize: true);
                var workspace = new Workspace(main, browser, backend.Origin, paths.DataDir, options.Development);
                main.Closing += workspace.OnEditorClosing;
                var activation = ThreadPool.RegisterWaitForSingleObject(signal,
                    (_, _) => main.Dispatcher.InvokeAsync(() =>
                    {
                        Activate(main);
                        if (opened.WaitOne(0)) workspace.ShowOpenedScene();
                    }), null, -1, false);
                try
                {
                    main.Loaded += async (_, _) =>
                    {
                        try
                        {
                            await workspace.OpenEditorAsync(options.Files.Count > 0 ? "/editor" : "/");
                            if (main.IsVisible && errors.Count > 0) ShowError(new InvalidOperationException(string.Join(Environment.NewLine, errors)));
                        }
                        catch (Exception error) { if (main.IsVisible) { ShowError(error); main.Close(); } }
                    };
                    exitCode = app.Run(main);
                }
                finally { activation.Unregister(null); }
            }
            finally { mutex.ReleaseMutex(); }
            LaunchPendingUpdate(paths.DataDir);
            return exitCode;
        }
        catch (ArgumentException error) when (Console.IsErrorRedirected)
        {
            Console.Error.WriteLine(error.Message);
            return 2;
        }
        catch (Exception error) { ShowError(error); return 1; }
    }

    internal static void ShowError(Exception error) =>
        MessageBox.Show(error.Message, Title, MessageBoxButton.OK, MessageBoxImage.Error);

    private static void LaunchPendingUpdate(string dataDir)
    {
        var updatesDir = Path.GetFullPath(Path.Combine(dataDir, ".runtime", "updates"));
        var handoffPath = Path.Combine(updatesDir, "pending_apply.json");
        if (!File.Exists(handoffPath)) return;
        string? scriptPath = null;
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(handoffPath));
            if (doc.RootElement.TryGetProperty("script", out var el))
                scriptPath = el.GetString();
        }
        catch { return; }
        finally
        {
            try { File.Delete(handoffPath); } catch { }
        }
        if (string.IsNullOrWhiteSpace(scriptPath)) return;
        var resolved = Path.GetFullPath(scriptPath);
        if (!resolved.StartsWith(updatesDir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) ||
            !File.Exists(resolved)) return;
        var psi = new ProcessStartInfo("powershell.exe")
        {
            WorkingDirectory = updatesDir,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        psi.ArgumentList.Add("-NoProfile");
        psi.ArgumentList.Add("-ExecutionPolicy");
        psi.ArgumentList.Add("Bypass");
        psi.ArgumentList.Add("-WindowStyle");
        psi.ArgumentList.Add("Hidden");
        psi.ArgumentList.Add("-File");
        psi.ArgumentList.Add(resolved);
        Process.Start(psi);
    }

    internal static WebView2 CreateBrowser() =>
        new() { DefaultBackgroundColor = System.Drawing.Color.FromArgb(0x32, 0x32, 0x37) };

    internal static Window CreateWindow(string title, WebView2 browser, bool maximize = false)
    {
        var area = SystemParameters.WorkArea;
        var width = area.Width * 0.7;
        var height = area.Height * 0.7;
        var window = new Window
        {
            Title = title, Width = width, Height = height,
            MinWidth = Math.Min(960, width), MinHeight = Math.Min(600, height),
            Left = area.Left + (area.Width - width) / 2, Top = area.Top + (area.Height - height) / 2,
            Icon = BitmapFrame.Create(new Uri("pack://application:,,,/Resources/nahidagia.ico")),
            Background = new SolidColorBrush(Color.FromRgb(0x32, 0x32, 0x37)), Content = browser
        };
        window.SourceInitialized += (_, _) =>
        {
            var handle = new WindowInteropHelper(window).Handle;
            int dark = 1, captionColor = 0x211d1d;
            DwmSetWindowAttribute(handle, 20, ref dark, sizeof(int));
            DwmSetWindowAttribute(handle, 35, ref captionColor, sizeof(int));
            if (maximize) window.WindowState = WindowState.Maximized;
        };
        window.Closed += (_, _) => browser.Dispose();
        return window;
    }

    internal static void Activate(Window window)
    {
        var handle = new WindowInteropHelper(window).Handle;
        if (window.WindowState == WindowState.Minimized) ShowWindow(handle, 9);
        window.Activate();
        SetForegroundWindow(handle);
    }

    [LibraryImport("dwmapi.dll")]
    private static partial int DwmSetWindowAttribute(nint window, int attribute, ref int value, int size);
    [LibraryImport("user32.dll")]
    private static partial int ShowWindow(nint window, int command);
    [LibraryImport("user32.dll")]
    private static partial int SetForegroundWindow(nint window);
    [LibraryImport("user32.dll")]
    private static partial int AllowSetForegroundWindow(int processId);
}
