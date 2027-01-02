using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

namespace NahidaGIAStudio.Desktop;

internal sealed class PythonBackend : IDisposable
{
    private static readonly HttpClient Client = new(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromSeconds(2) };
    private readonly string recordPath;
    private ServerJob? job;
    private Process? process;
    internal Uri Origin { get; private set; }
    internal bool OwnedServer => job != null;

    private PythonBackend(Uri origin, string recordPath) => (Origin, this.recordPath) = (origin, recordPath);

    private static (Uri Origin, int Pid)? ReadServer(string recordPath)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(recordPath));
            var record = doc.RootElement;
            if (Uri.TryCreate(record.GetProperty("url").GetString(), UriKind.Absolute, out var uri) &&
                uri.Scheme == "http" && uri.Host is "127.0.0.1" or "localhost" && uri.PathAndQuery == "/" &&
                uri.UserInfo.Length == 0 && uri.Fragment.Length == 0 && uri.Port > 0)
            {
                int pid = record.TryGetProperty("pid", out var value) && value.TryGetInt32(out var id) ? id : 0;
                return (new Uri($"http://127.0.0.1:{uri.Port}/"), pid);
            }
        }
        catch (Exception error) when (error is IOException or JsonException or InvalidOperationException or KeyNotFoundException) { }
        return null;
    }

    private static bool Healthy(Uri origin, string dataDir)
    {
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, new Uri(origin, "api/health"));
            request.Headers.Add("X-NahidaGIAStudio", "1");
            using var response = Client.Send(request);
            if (!response.IsSuccessStatusCode) return false;
            using var doc = JsonDocument.Parse(response.Content.ReadAsStream());
            var health = doc.RootElement;
            return health.GetProperty("tool").GetString() == "NahidaGIAStudio"
                && health.GetProperty("root").GetString() is string root && HostPaths.SameDirectory(root, dataDir);
        }
        catch (Exception error) when (error is HttpRequestException or OperationCanceledException or IOException
            or JsonException or InvalidOperationException or KeyNotFoundException or ArgumentException) { return false; }
    }

    internal static Uri WaitForExisting(string dataDir)
    {
        var record = Path.Combine(dataDir, ".runtime", "server.json");
        var elapsed = Stopwatch.StartNew();
        do
        {
            if (ReadServer(record) is { } server && Healthy(server.Origin, dataDir)) return server.Origin;
            Thread.Sleep(100);
        } while (elapsed.Elapsed < TimeSpan.FromSeconds(20));
        throw new IOException(Locale.Pick("无法连接到此工作区的编辑器。", "Could not connect to the editor for this workspace."));
    }

    private static string? RecordedEngine(string recordPath)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(recordPath));
            return doc.RootElement.TryGetProperty("engine", out var value) ? value.GetString() : null;
        }
        catch (Exception error) when (error is IOException or JsonException or InvalidOperationException) { return null; }
    }

    // A server keeps running from memory after its program files are deleted or replaced by
    // another layout (for example the browser package unpacked over by the desktop package).
    // It still answers /api/health but returns 404 for every page.
    internal static bool EngineIntact(string? engine) =>
        !string.IsNullOrEmpty(engine) && File.Exists(Path.Combine(engine, "server.py")) &&
        (File.Exists(Path.Combine(engine, "web", "index.html")) ||
         (Path.GetFileName(HostPaths.Normalize(engine)).Equals("backend", StringComparison.OrdinalIgnoreCase) &&
          File.Exists(Path.Combine(engine, "..", "web", "index.html"))));

    private static void StopOrphan(Uri origin, string dataDir)
    {
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Post, new Uri(origin, "api/shutdown"));
            request.Headers.Add("X-NahidaGIAStudio", "1");
            request.Content = new StringContent("{}", Encoding.UTF8, "application/json");
            using var response = Client.Send(request);
        }
        catch (Exception error) when (error is HttpRequestException or OperationCanceledException or IOException) { }
        var elapsed = Stopwatch.StartNew();
        while (Healthy(origin, dataDir))
        {
            if (elapsed.Elapsed > TimeSpan.FromSeconds(5))
                throw new IOException(Locale.Pick(
                    "此工作区有一个旧的后台服务还在运行，但它的程序文件已经不在了。请先结束对应的 python.exe 进程，再重新打开 NahidaGIAStudio。",
                    "An old background server is still running for this workspace, but its program files are missing. Terminate the python.exe process and reopen NahidaGIAStudio."));
            Thread.Sleep(100);
        }
    }

    internal static PythonBackend Start(HostPaths paths)
    {
        var runtime = Directory.CreateDirectory(Path.Combine(paths.DataDir, ".runtime"));
        var record = Path.Combine(runtime.FullName, "server.json");
        if (ReadServer(record) is { } existing && Healthy(existing.Origin, paths.DataDir))
        {
            // Records from older servers may lack the engine field; keep reusing those.
            if (RecordedEngine(record) is not string engine || EngineIntact(engine))
                return new(existing.Origin, record);
            StopOrphan(existing.Origin, paths.DataDir);
        }

        var python = PythonInterpreter.Find(paths);
        var assets = paths.AssetEnvironmentOverride();
        var log = Path.Combine(runtime.FullName, "server.log");
        var deadline = Stopwatch.StartNew();
        for (var port = 8770; port <= 8790; port++)
        {
            if (!PortAvailable(port)) continue;
            var backend = new PythonBackend(new Uri($"http://127.0.0.1:{port}/"), record) { job = new ServerJob() };
            try
            {
                backend.process = backend.job.Start(python, paths, port, log, assets);
                while (!backend.process.HasExited && deadline.Elapsed < TimeSpan.FromSeconds(15))
                {
                    if (ReadServer(record) is { } live && live.Origin == backend.Origin &&
                        backend.job.Contains(live.Pid) && Healthy(live.Origin, paths.DataDir))
                        return backend;
                    Thread.Sleep(100);
                }
                if (backend.process.HasExited && !PortAvailable(port))
                {
                    backend.Dispose(); // Another workspace won the bind race.
                    continue;
                }
                throw new InvalidOperationException(Locale.Pick(
                    $"Python 服务未能启动，请查看 {log}",
                    $"Failed to start Python backend. Check {log}"));
            }
            catch { backend.Dispose(); throw; }
        }
        throw new IOException(Locale.Pick("本机端口 8770-8790 均已占用。", "Local ports 8770-8790 are all in use."));
    }

    private static bool PortAvailable(int port)
    {
        using var listener = new TcpListener(IPAddress.Loopback, port);
        listener.ExclusiveAddressUse = true;
        try { listener.Start(); return true; }
        catch (SocketException) { return false; }
    }

    public void Dispose()
    {
        if (job == null) return;
        try
        {
            if (process != null && !process.HasExited && ReadServer(recordPath) is { } live &&
                live.Origin == Origin && job.Contains(live.Pid))
            {
                using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(1.5));
                var elapsed = Stopwatch.StartNew();
                using var request = new HttpRequestMessage(HttpMethod.Post, new Uri(Origin, "api/shutdown"));
                request.Headers.Add("X-NahidaGIAStudio", "1");
                request.Content = new StringContent("{}", Encoding.UTF8, "application/json");
                using var response = Client.Send(request, deadline.Token);
                process.WaitForExit(Math.Max(0, 1500 - (int)elapsed.ElapsedMilliseconds));
            }
        }
        catch (Exception error) when (error is HttpRequestException or OperationCanceledException or IOException) { }
        finally
        {
            job.Dispose(); // Closing the last job handle terminates any surviving processes.
            job = null;
            process?.WaitForExit(1500);
            process?.Dispose();
        }
    }
}
