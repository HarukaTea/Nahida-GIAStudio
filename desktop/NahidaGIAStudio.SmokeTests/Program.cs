using System.Diagnostics;
using System.IO.Compression;
using System.Net.Http;
using System.Net.Http.Json;
using System.Reflection;
using System.Reflection.PortableExecutable;
using System.Text;
using System.Text.Json;
using System.Windows.Automation;
using NahidaGIAStudio.Desktop;

namespace NahidaGIAStudio.SmokeTests;

internal static class Program
{
    private static readonly string[] AssetKeys =
        ["NAHIDAGIASTUDIO_ASSET_ROOT", "NAHIDAGIA_ASSET_ROOT"];

    private static void Check(bool condition, string requirement)
    {
        if (!condition) throw new InvalidOperationException(requirement);
    }

    private static int Main(string[] args)
    {
        if (args is ["--hold-server", var engine, var data])
        {
            using var owner = PythonBackend.Start(new(engine, data));
            File.WriteAllText(Path.Combine(data, "ready"), owner.Origin.AbsoluteUri);
            Thread.Sleep(Timeout.Infinite);
        }
        try
        {
            var repo = HostPaths.Resolve(null, AppContext.BaseDirectory, "dotnet.exe").DataDir;
            var package = Path.Combine(repo, "dist", "net11.0-windows");
            Layout(repo, package);
            var paths = HostPaths.Resolve(null, Path.Combine(package, "bin"), Path.Combine(package, "NahidaGIAStudio.exe"));
            Check(paths.DataDir == package && paths.EngineDir == Path.Combine(package, "bin"), "Published engine and workspace");
            var work = Directory.CreateDirectory(Path.Combine(repo, "artifacts", "smoke-" + Guid.NewGuid().ToString("N"))).FullName;
            var original = AssetKeys.Concat(["NAHIDAGIASTUDIO_PYTHON", "NAHIDAGIA_PYTHON"])
                .ToDictionary(key => key, key => Environment.GetEnvironmentVariable(key));
            var localAppData = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            try
            {
                Environment.SetEnvironmentVariable("LOCALAPPDATA", Path.Combine(work, "local"));
                foreach (var key in original.Keys) Environment.SetEnvironmentVariable(key, null);
                var bundled = Path.Combine(package, "runtime", "python", "python.exe");
                if (File.Exists(bundled))
                    Check(PythonInterpreter.Find(new(paths.EngineDir, work)).Executable == bundled,
                        "A separate --root should still use the bundled Python interpreter");
                Paths(work);
                NavigationRules();
                var library = Path.Combine(repo, "library");
                int? expectedCount = null;
                if (File.Exists(Path.Combine(library, "catalog.json")))
                {
                    using var catalog = JsonDocument.Parse(File.ReadAllText(Path.Combine(library, "catalog.json")));
                    expectedCount = catalog.RootElement.GetProperty("assets").GetArrayLength();
                }
                else if (File.Exists(Path.Combine(library, "inventory.json"))) expectedCount = 2996;
                if (expectedCount != null) Environment.SetEnvironmentVariable("NAHIDAGIASTUDIO_ASSET_ROOT", library);
                else Console.WriteLine("Repository library absent; full catalog count skipped.");
                Lifecycle(paths.EngineDir, Path.Combine(work, "user data"), expectedCount);
                DesktopFileOpen(repo, package, Path.Combine(work, "file open"));
                OpenFromHome(package, Path.Combine(work, "home open"));
                OpenFromHome(package, Path.Combine(work, "vfx open"), viaVfx: true);
                CrashCleanup(paths.EngineDir, Path.Combine(work, "crash"));
            }
            finally
            {
                foreach (var (key, value) in original) Environment.SetEnvironmentVariable(key, value);
                Environment.SetEnvironmentVariable("LOCALAPPDATA", localAppData);
                // The WebView2 browser releases its private profile after the WPF process exits.
                var cleanup = Stopwatch.StartNew();
                while (Directory.Exists(work))
                {
                    try { Directory.Delete(work, recursive: true); }
                    catch (Exception e) when (e is IOException or UnauthorizedAccessException &&
                        cleanup.Elapsed < TimeSpan.FromSeconds(45)) { Thread.Sleep(250); }
                }
            }
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }

    private static void Layout(string repo, string package)
    {
        foreach (var name in new[] { "NahidaGIAStudio.exe", "bin/NahidaGIAStudio.Desktop.dll", "bin/WebView2Loader.dll",
                     "bin/web/fonts/DreamHanSansSC-W17.ttf", "bin/web/fonts/DreamHanSans-OFL.txt",
                     "bin/web/favicon.png", "bin/web/guide.html", "bin/server.py", "bin/web/index.html", "bin/mcp_server.py", "bin/launch.py",
                     "bin/core/gia_import.py", "bin/web/scene-effects.js", "bin/web/assets/three-LICENSE.txt",
                     "bin/web/editor.html", "bin/web/vfx.html", "bin/core/vfx_library.py",
                     "bin/core/vfx_pack.py", "bin/core/gia_vfx.py" })
            Check(File.Exists(Path.Combine(package, name)), "Missing " + name);
        Check(!Directory.EnumerateFiles(package, "*.pdb", SearchOption.AllDirectories).Any(), "Unexpected symbols");
        var exe = Path.Combine(package, "NahidaGIAStudio.exe");
        var bytes = File.ReadAllBytes(exe);
        Check(bytes.AsSpan().IndexOf("bin\\NahidaGIAStudio.Desktop.dll\0"u8) >= 0 &&
              bytes.AsSpan().IndexOf("bin\\bin\\NahidaGIAStudio.Desktop.dll"u8) < 0, "Wrong embedded apphost path");
        var version = File.ReadAllText(Path.Combine(package, "bin/web/version.txt")).Trim();
        Check(System.Text.RegularExpressions.Regex.IsMatch(version, @"^v[0-9]{6}\+[0-9a-f]{6}$") &&
              FileVersionInfo.GetVersionInfo(exe).ProductVersion == version, "Launcher product version");
        var numericVersion = new Version(int.Parse(version[1..3]), int.Parse(version[3..5]), int.Parse(version[5..7]), 0);
        Check(AssemblyName.GetAssemblyName(Path.Combine(package, "bin/NahidaGIAStudio.Desktop.dll")).Version == numericVersion,
            "Desktop assembly version");

        using var pe = new PEReader(new MemoryStream(bytes));
        var resources = pe.GetSectionData(".rsrc").GetContent();
        var ico = File.ReadAllBytes(Path.Combine(repo, "desktop/NahidaGIAStudio.Desktop/Resources/nahidagia.ico"));
        Check(BitConverter.ToUInt16(ico, 4) == 4, "Icon frame count");
        var sizes = new[] { 16, 32, 48, 256 };
        for (var i = 0; i < sizes.Length; i++)
        {
            int entry = 6 + i * 16;
            int length = BitConverter.ToInt32(ico, entry + 8), offset = BitConverter.ToInt32(ico, entry + 12);
            var frame = ico.AsSpan(offset, length);
            Check(ico[entry] == sizes[i] % 256 && ico[entry + 1] == ico[entry] &&
                frame[1..4].SequenceEqual("PNG"u8) && resources.AsSpan().IndexOf(frame) >= 0, $"Embedded {sizes[i]}px PNG icon");
        }
        using var zip = ZipFile.OpenRead(package + ".zip");
        var entries = zip.Entries.Where(entry => entry.Name.Length > 0)
            .Select(entry => entry.FullName.Replace('\\','/')).ToHashSet(StringComparer.OrdinalIgnoreCase);
        foreach (var dir in new[] { "projects", "exports", "library", "vfx_library", ".runtime" })
            Check(!entries.Any(path => path.StartsWith("net11.0-windows/" + dir + "/", StringComparison.OrdinalIgnoreCase)),
                "Private data in ZIP: " + dir);
        foreach (var name in new[] { "config.local.json", "vfx_state.json", "vfx_gia_calibration.json" })
            Check(!entries.Contains("net11.0-windows/" + name), "Local data in ZIP: " + name);
        const string runtime = "net11.0-windows/runtime/";
        var runtimeFiles = entries.Where(path => path.StartsWith(runtime, StringComparison.OrdinalIgnoreCase)).ToArray();
        Check(runtimeFiles.All(path => path.StartsWith(runtime + "python/", StringComparison.OrdinalIgnoreCase)) &&
              (runtimeFiles.Length == 0 || entries.Contains(runtime + "python/python.exe")), "Unexpected runtime contents");
        Check(!entries.Any(path => path.Contains("/__pycache__/") || path.Contains("/.runtime/") ||
              path.EndsWith(".pdb") || path.EndsWith("/_remote_debugging.pyd")), "Build artifacts in ZIP");
        const string web = "net11.0-windows/bin/web/";
        Check(!entries.Any(path => path.StartsWith(web + "vendor/three/")), "Unexpected standalone Three.js files");
        Check(Directory.EnumerateFiles(Path.Combine(repo, "web/assets"))
            .All(file => entries.Contains(web + "assets/" + Path.GetFileName(file))), "Missing Vite assets in ZIP");
        Console.WriteLine("PASS release layout, launcher, icon frames, version and ZIP");
    }

    private static void Paths(string work)
    {
        var repo = Directory.CreateDirectory(Path.Combine(work, "repo")).FullName;
        File.WriteAllText(Path.Combine(repo, "server.py"), "");
        Directory.CreateDirectory(Path.Combine(repo, "desktop"));
        File.WriteAllText(Path.Combine(repo, "desktop", "NahidaGIAStudio.slnx"), "");
        var dev = Directory.CreateDirectory(Path.Combine(repo, "desktop/NahidaGIAStudio.Desktop/bin/Release/net11.0-windows")).FullName;
        var checkout = HostPaths.Resolve(null, dev, "dotnet.exe");
        Check(checkout.EngineDir == repo && checkout.DataDir == repo, "dotnet run paths");
        var data = Directory.CreateDirectory(Path.Combine(repo, "dist/net11.0-windows")).FullName;
        var engine = Directory.CreateDirectory(Path.Combine(data, "bin")).FullName;
        File.WriteAllText(Path.Combine(engine, "server.py"), "");
        var paths = HostPaths.Resolve(null, engine, Path.Combine(data, "NahidaGIAStudio.exe"));
        Check(!PythonBackend.EngineIntact(engine) && !PythonBackend.EngineIntact(Path.Combine(work, "missing")),
            "Engine without web files is treated as orphaned");
        Directory.CreateDirectory(Path.Combine(engine, "web"));
        File.WriteAllText(Path.Combine(engine, "web", "index.html"), "");
        Check(PythonBackend.EngineIntact(engine), "Complete engine is reusable");
        Check(HostPaths.Resolve(work, engine, Path.Combine(data, "NahidaGIAStudio.exe")).DataDir == work, "--root override");
        string Inventory(string directory)
        {
            directory = Directory.CreateDirectory(directory).FullName;
            File.WriteAllText(Path.Combine(directory, "inventory.json"), "[]");
            return directory;
        }
        var sibling = Inventory(Path.Combine(work, "Miliastra-Asset-Library"));
        Check(paths.AssetEnvironmentOverride() == sibling, "Repository sibling library");
        var repoLibrary = Inventory(Path.Combine(repo, "library"));
        Check(paths.AssetEnvironmentOverride() == repoLibrary, "Repository library");
        File.WriteAllText(Path.Combine(repo, "config.local.json"), """{"assetRoot":"custom"}""");
        Check(paths.AssetEnvironmentOverride() == Path.Combine(repo, "custom"), "Relative repository config");
        var nearby = Inventory(Path.Combine(repo, "dist/Miliastra-Asset-Library"));
        Check(paths.AssetEnvironmentOverride() == nearby, "Workspace sibling library");
        var portable = Inventory(Path.Combine(data, "library"));
        Check(paths.AssetEnvironmentOverride() == portable, "Portable library");
        var config = Path.Combine(data, "config.local.json");
        File.WriteAllText(config, """{"assetRoot":"workspace-assets"}""");
        Check(paths.AssetEnvironmentOverride() == null, "Respect workspace config");
        File.Delete(config);
        foreach (var key in AssetKeys)
        {
            Environment.SetEnvironmentVariable(key, "external");
            Check(paths.AssetEnvironmentOverride() == null, "Respect " + key);
            Environment.SetEnvironmentVariable(key, null);
        }
        Console.WriteLine("PASS development, portable, repository, config and environment paths");
    }

    private static void NavigationRules()
    {
        var origin = new Uri("http://127.0.0.1:8770/");
        foreach (var (address, target) in new[] {
            (origin.AbsoluteUri, Destination.Local), (origin + "guide", Destination.Guide),
            (origin + "tutorial/guide.md", Destination.Tutorial), ("about:blank", Destination.Blank),
            ("blob:" + origin + "export", Destination.Blob), ("https://github.com/", Destination.External),
            ("http://127.0.0.1:8771/", Destination.Blocked), ("https://127.0.0.1:8770/", Destination.Blocked),
            ("file:///C:/example", Destination.Blocked), ("unknown:example", Destination.Blocked) })
            Check(Navigation.Classify(origin, address) == target, "Navigation: " + address);
        Console.WriteLine("PASS local, guide, tutorial, blob, blank, external and blocked navigation");
    }

    private static int ServerPid(string data)
    {
        using var record = JsonDocument.Parse(File.ReadAllText(Path.Combine(data, ".runtime/server.json")));
        Check(record.RootElement.GetProperty("root").GetString() == data, "Runtime record workspace");
        return record.RootElement.GetProperty("pid").GetInt32();
    }

    private static void Lifecycle(string engine, string data, int? expectedCount)
    {
        using var client = new HttpClient(new SocketsHttpHandler { UseProxy = false });
        using var owner = PythonBackend.Start(new(engine, data));
        Check(owner.OwnedServer, "Expected owned Python server");
        using var process = Process.GetProcessById(ServerPid(data));
        _ = process.SafeHandle;
        using (var guest = PythonBackend.Start(new(engine, data)))
            Check(!guest.OwnedServer && guest.Origin == owner.Origin, "Reuse existing Python server");
        using var health = JsonDocument.Parse(client.GetStringAsync(new Uri(owner.Origin, "api/health")).Result);
        Check(health.RootElement.GetProperty("root").GetString() == data, "Reused server survived guest disposal");
        using var boot = JsonDocument.Parse(client.GetStringAsync(new Uri(owner.Origin, "api/boot")).Result);
        foreach (var doc in new[] { health, boot })
            Check(doc.RootElement.GetProperty("tool").GetString() == "NahidaGIAStudio" &&
                  doc.RootElement.GetProperty("displayName").GetString() == "NahidaGIAStudio", "Studio identity");
        var defaultProject = boot.RootElement.GetProperty("project");
        Check(defaultProject.GetProperty("name").GetString() == "未命名场景" &&
              defaultProject.GetProperty("nodes").GetArrayLength() == 0 &&
              !defaultProject.TryGetProperty("terrain", out _), "Clean empty startup scene");
        foreach (var sheet in new[] { "style.css", "guide.css" })
        {
            var css = client.GetStringAsync(new Uri(owner.Origin, sheet)).Result;
            Check(css.Contains("color-scheme: dark") && css.Contains("/fonts/DreamHanSansSC-W17.ttf"), "Packaged theme: " + sheet);
        }
        using var font = client.Send(new HttpRequestMessage(HttpMethod.Head, new Uri(owner.Origin, "fonts/DreamHanSansSC-W17.ttf")));
        Check(font.IsSuccessStatusCode && font.Content.Headers.ContentType?.MediaType == "font/ttf" &&
              font.Headers.CacheControl?.Public == true && font.Headers.CacheControl.MaxAge == TimeSpan.FromHours(1),
              "Served studio font and cache policy");
        PackagedMcp(engine, data, owner.Origin);
        var count = boot.RootElement.GetProperty("catalogStatus").GetProperty("total").GetInt32();
        if (expectedCount != null) Check(count == expectedCount, $"Full library expected {expectedCount} assets, found {count}");
        using var icon = client.GetAsync(new Uri(owner.Origin, "favicon.png")).Result;
        Check(icon.IsSuccessStatusCode && icon.Content.Headers.ContentType?.MediaType == "image/png", "Packaged PNG favicon");
        Check(Directory.Exists(Path.Combine(data, "projects")), "Workspace project directory");
        owner.Dispose();
        Check(process.WaitForExit(2000) && process.ExitCode == 0, "Owned server did not shut down cleanly");
        Check(File.ReadAllText(Path.Combine(data, ".runtime/server.log"), Encoding.UTF8).Contains("NahidaGIAStudio"), "Server log");
        Console.WriteLine($"PASS owned startup, {count} assets, external reuse, favicon and graceful shutdown");
    }

    private static void PackagedMcp(string engine, string data, Uri origin)
    {
        var python = PythonInterpreter.Find(new(engine, data));
        var info = new ProcessStartInfo(python.Executable)
        {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = engine,
            RedirectStandardInput = true, RedirectStandardOutput = true, StandardOutputEncoding = Encoding.UTF8
        };
        if (python.Launcher) info.ArgumentList.Add("-3");
        info.ArgumentList.Add(Path.Combine(engine, "mcp_server.py"));
        info.Environment["NAHIDAGIASTUDIO_URL"] = origin.AbsoluteUri.TrimEnd('/');
        info.Environment["NAHIDAGIA_URL"] = "http://127.0.0.1:1";
        static string Run(ProcessStartInfo start, string input)
        {
            using var child = Process.Start(start)!;
            var output = child.StandardOutput.ReadToEndAsync();
            var bytes = Encoding.UTF8.GetBytes(input);
            child.StandardInput.BaseStream.Write(bytes);
            child.StandardInput.Close();
            if (!child.WaitForExit(15000)) { child.Kill(true); throw new TimeoutException("Packaged MCP"); }
            Check(child.ExitCode == 0, "Packaged MCP exit code");
            return output.Result;
        }
        static JsonElement ToolResult(JsonElement envelope) =>
            JsonSerializer.Deserialize<JsonElement>(envelope.GetProperty("result").GetProperty("content")[0].GetProperty("text").GetString()!);

        var text = Run(info, """{"id":1,"method":"initialize"}""" + "\n" +
            """{"id":2,"method":"tools/call","params":{"name":"scene_get"}}""" + "\n");
        var lines = text.Split('\n', StringSplitOptions.RemoveEmptyEntries);
        Check(lines.Length == 2, "NDJSON handshake and project");
        var hello = JsonSerializer.Deserialize<JsonElement>(lines[0]).GetProperty("result");
        Check(hello.GetProperty("serverInfo").GetProperty("name").GetString() == "NahidaGIAStudio", "Packaged MCP identity");
        var revision = ToolResult(JsonSerializer.Deserialize<JsonElement>(lines[1])).GetProperty("revision").GetInt32();

        string FramedTool(string name, object args)
        {
            var request = JsonSerializer.Serialize(new { id = 3, method = "tools/call", @params = new { name, arguments = args } });
            var response = Run(info, $"Content-Length: {Encoding.UTF8.GetByteCount(request)}\r\n\r\n{request}");
            var parts = response.Split("\r\n\r\n", 2);
            Check(parts.Length == 2 && parts[0] == $"Content-Length: {Encoding.UTF8.GetByteCount(parts[1])}", "MCP response byte framing");
            return ToolResult(JsonSerializer.Deserialize<JsonElement>(parts[1])).GetRawText();
        }
        var patch = FramedTool("scene_patch", new { revision, ops = new { addNodes = new[] { new { assetId = "10009001" } } } });
        Check(JsonSerializer.Deserialize<JsonElement>(patch).GetProperty("revision").GetInt32() == revision + 1, "MCP atomic edit");
        var preflight = JsonSerializer.Deserialize<JsonElement>(FramedTool("scene_validate", new { }));
        Check(preflight.GetProperty("exportReady").GetBoolean(), "Packaged export preflight");

        info.ArgumentList.Add("--doctor");
        Check(JsonSerializer.Deserialize<JsonElement>(Run(info, "")).GetProperty("ok").GetBoolean(), "Packaged MCP doctor");
        using var http = new HttpClient(new SocketsHttpHandler { UseProxy = false }) { BaseAddress = origin };
        http.DefaultRequestHeaders.Add("X-NahidaGIAStudio", "1");
        using var body = new StringContent("{}", Encoding.UTF8, "application/json");
        using var response = http.PostAsync("api/mcp/selftest", body).Result;
        response.EnsureSuccessStatusCode();
        var test = response.Content.ReadFromJsonAsync<JsonElement>().Result;
        Check(test.GetProperty("ok").GetBoolean() && test.GetProperty("toolCount").GetInt32() == 18, "Live packaged stdio selftest");
        Check(http.GetStringAsync("guide").Result.Contains("NahidaGIAStudio"), "Packaged MCP guide");
        Console.WriteLine("PASS packaged NDJSON, Content-Length, patch, preflight, doctor, selftest and MCP guide");
    }

    private static ProcessStartInfo DesktopStart(string package, string data)
    {
        Directory.CreateDirectory(Path.Combine(data, "projects"));
        File.WriteAllText(Path.Combine(data, "projects", "update-settings.json"), """{"autoCheck":false}""");
        var info = new ProcessStartInfo(Path.Combine(package, "NahidaGIAStudio.exe"))
        {
            UseShellExecute = false, WorkingDirectory = data, WindowStyle = ProcessWindowStyle.Hidden
        };
        info.Environment["LOCALAPPDATA"] = data;
        info.Environment["WEBVIEW2_USER_DATA_FOLDER"] = Path.Combine(data, "profile");
        info.ArgumentList.Add("--root");
        info.ArgumentList.Add(data);
        return info;
    }

    private static void ForwardToDesktop(ProcessStartInfo info)
    {
        using var second = Process.Start(info)!;
        try
        {
            if (!second.WaitForExit(15000))
            {
                second.Refresh();
                string details = second.MainWindowHandle == 0 ? "no window" : string.Join(" ", AutomationElement
                    .FromHandle(second.MainWindowHandle).FindAll(TreeScope.Descendants, Condition.TrueCondition)
                    .Cast<AutomationElement>().Take(10).Select(e => e.Current.Name));
                throw new TimeoutException("File forwarding to running desktop: " + details);
            }
            Check(second.ExitCode == 0, $"File forwarding failed with exit code {second.ExitCode}");
        }
        finally { if (!second.HasExited) second.Kill(true); }
    }

    private static void WaitForField(AutomationElement window, string label, string? expected = null, string? change = null)
    {
        bool dismissed = false;
        Check(SpinWait.SpinUntil(() => {
            try
            {
                if (!dismissed)
                {
                    var skip = window.FindFirst(TreeScope.Descendants,
                        new PropertyCondition(AutomationElement.NameProperty, "暂时跳过"));
                    if (skip?.TryGetCurrentPattern(InvokePattern.Pattern, out var action) == true)
                    {
                        ((InvokePattern)action).Invoke();
                        dismissed = true;
                        return false;
                    }
                }
                var field = window.FindFirst(TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.NameProperty, label));
                if (field?.TryGetCurrentPattern(ValuePattern.Pattern, out var pattern) != true) return false;
                var value = (ValuePattern)pattern;
                if (expected != null && value.Current.Value != expected) return false;
                if (change != null)
                {
                    field.SetFocus();
                    value.SetValue(change);
                }
                return true;
            }
            // The WebView can replace its accessibility tree while the startup dialog closes.
            catch (ElementNotAvailableException) { return false; }
        }, 25000), $"Editor did not display {label} {expected}");
    }

    private static void OpenFromHome(string package, string data, bool viaVfx = false)
    {
        var info = DesktopStart(package, data);
        using var first = Process.Start(info)!;
        try
        {
            Check(SpinWait.SpinUntil(() => { first.Refresh(); return first.MainWindowHandle != 0; }, 15000), "Home window");
            var window = AutomationElement.FromHandle(first.MainWindowHandle);
            var prompt = new PropertyCondition(AutomationElement.NameProperty, "选择你要进入的功能");
            Check(SpinWait.SpinUntil(() => window.FindFirst(TreeScope.Descendants, prompt) != null, 20000), "Home screen");
            ForwardToDesktop(info);
            Check(window.FindFirst(TreeScope.Descendants, prompt) != null, "Plain activation should stay on home");
            if (viaVfx)
            {
                var link = window.FindAll(TreeScope.Descendants, new PropertyCondition(AutomationElement.ControlTypeProperty,
                    ControlType.Hyperlink)).Cast<AutomationElement>().Single(e => e.Current.Name.Contains("VFX 特效预览"));
                ((InvokePattern)link.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
                WaitForField(window, "导出包名称");
            }
            var file = Path.Combine(data, "首页转发.json");
            File.WriteAllText(file, """{"schema":"nahidagia/1","name":"首页转发测试","nodes":[]}""", Encoding.UTF8);
            info.ArgumentList.Add(file);
            ForwardToDesktop(info);
            WaitForField(window, "工程名称", "首页转发测试");
            Check(first.CloseMainWindow() && first.WaitForExit(45000) && first.ExitCode == 0, "Close after opening from home");
            Console.WriteLine(viaVfx ? "PASS opening files from the VFX viewer" : "PASS home activation and file open");
        }
        finally { if (!first.HasExited) { first.Kill(true); first.WaitForExit(); } }
    }

    private static void DesktopFileOpen(string repo, string package, string data)
    {
        foreach (string[] invalid in new[] { new[] { "--bogus" }, ["--root", "--dev"], ["note.txt"] })
        {
            try { LaunchOptions.Parse(invalid); throw new InvalidOperationException("Accepted invalid CLI arguments"); }
            catch (ArgumentException) { }
        }
        Directory.CreateDirectory(data);
        using (var invalid = Process.Start(new ProcessStartInfo(Path.Combine(package, "NahidaGIAStudio.exe"), "--unknown")
        {
            UseShellExecute = false, RedirectStandardError = true, StandardErrorEncoding = Encoding.UTF8
        })!)
        {
            try { Check(invalid.WaitForExit(5000) && invalid.ExitCode != 0 &&
                invalid.StandardError.ReadToEnd().Contains("--unknown"), "Unknown CLI flag was not diagnosed"); }
            finally { if (!invalid.HasExited) invalid.Kill(true); }
        }
        var json = Path.Combine(data, "工程 一.json");
        File.WriteAllText(json, """{"schema":"nahidagia/1","name":"命令行工程","nodes":[]}""", Encoding.UTF8);
        var scene = Path.ChangeExtension(json, ".nahidagia.json");
        File.Copy(json, scene);
        var zip = Path.Combine(data, "场景 包.zip");
        using (var archive = ZipFile.Open(zip, ZipArchiveMode.Create)) archive.CreateEntryFromFile(scene, "copy.nahidagia.json");
        var pond = Path.Combine(repo, "tests", "fixtures", "pond.gia");
        var info = DesktopStart(package, data);
        foreach (var arg in new[] { Path.GetFileName(json), scene, zip, pond }) info.ArgumentList.Add(arg);
        using var first = Process.Start(info)!;
        try
        {
            var origin = PythonBackend.WaitForExisting(data);
            using var client = new HttpClient(new SocketsHttpHandler { UseProxy = false }) { BaseAddress = origin };
            JsonElement State() => JsonSerializer.Deserialize<JsonElement>(client.GetStringAsync("api/scenes").Result);
            Check(SpinWait.SpinUntil(() => State().GetProperty("scenes").GetArrayLength() == 5, 15000), "Cold launch did not open four files");
            ForwardToDesktop(info);
            var state = State();
            var tabs = state.GetProperty("scenes").EnumerateArray().ToArray();
            Check(tabs.Length == 9 && tabs.Skip(1).Select(t => t.GetProperty("name").GetString()).SequenceEqual(
                Enumerable.Repeat(new[] { "命令行工程", "命令行工程", "命令行工程", "池畔测试" }, 2).SelectMany(names => names)),
                "Cold and warm CLI file order or names");
            Check(tabs[^1].GetProperty("hasTerrain").GetBoolean() &&
                tabs[^1].GetProperty("id").GetString() == state.GetProperty("activeSceneId").GetString(), "Last file is active");
            using var python = Process.GetProcessById(ServerPid(data));
            Check(SpinWait.SpinUntil(() => { first.Refresh(); return first.MainWindowHandle != 0; }, 10000), "Desktop window did not open");
            var window = AutomationElement.FromHandle(first.MainWindowHandle);
            WaitForField(window, "工程名称", "池畔测试", "退出前最后修改");
            Check(first.CloseMainWindow() && first.WaitForExit(45000) && first.ExitCode == 0 &&
                python.WaitForExit(2000), "Window close and owned backend shutdown");
            using var saved = JsonDocument.Parse(File.ReadAllText(Path.Combine(data, "projects/current.nahidagia.json")));
            Check(saved.RootElement.GetProperty("name").GetString() == "退出前最后修改" &&
                saved.RootElement.TryGetProperty("terrain", out _), "Dirty WebView2 edit lost on native close");
            var profileLock = Path.Combine(data, "profile", "EBWebView", "lockfile");
            Check(SpinWait.SpinUntil(() => !File.Exists(profileLock), 45000), "WebView2 did not release its test profile");
            Console.WriteLine("PASS cold/warm EXE file open, active tab, argument errors and window shutdown");
        }
        finally { if (!first.HasExited) { first.Kill(true); first.WaitForExit(); } }
    }

    private static void CrashCleanup(string engine, string data)
    {
        Directory.CreateDirectory(data);
        var info = new ProcessStartInfo(Environment.ProcessPath!) { UseShellExecute = false, CreateNoWindow = true };
        if (Path.GetFileNameWithoutExtension(info.FileName).Equals("dotnet", StringComparison.OrdinalIgnoreCase))
            info.ArgumentList.Add(typeof(Program).Assembly.Location);
        foreach (var arg in new[] { "--hold-server", engine, data }) info.ArgumentList.Add(arg);
        using var host = Process.Start(info)!;
        try
        {
            Check(SpinWait.SpinUntil(() => File.Exists(Path.Combine(data, "ready")) || host.HasExited, 25000) &&
                !host.HasExited, "Crash-test host startup");
            using var python = Process.GetProcessById(ServerPid(data));
            host.Kill(); // Only terminate the host. The job must terminate its own child.
            Check(host.WaitForExit(3000) && python.WaitForExit(3000), "Orphan Python process after host termination");
        }
        finally { if (!host.HasExited) { host.Kill(); host.WaitForExit(); } }
        Console.WriteLine("PASS abrupt host exit terminated the Python process");
    }
}
