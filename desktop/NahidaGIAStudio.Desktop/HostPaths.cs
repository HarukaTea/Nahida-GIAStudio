using System.IO;
using System.Text.Json;

namespace NahidaGIAStudio.Desktop;

internal sealed record HostPaths(string EngineDir, string DataDir)
{
    internal static string Normalize(string path) =>
        Path.TrimEndingDirectorySeparator(Path.GetFullPath(path));

    internal static bool SameDirectory(string first, string second) =>
        Normalize(first).Equals(Normalize(second), StringComparison.OrdinalIgnoreCase);

    internal static HostPaths Resolve(string? root, string baseDirectory, string processPath)
    {
        var ancestors = new List<string>();
        for (var dir = new DirectoryInfo(baseDirectory); dir != null; dir = dir.Parent)
            ancestors.Add(dir.FullName);
        var engine = ancestors
            .SelectMany(dir => new[] { dir, Path.Combine(dir, "backend") })
            .FirstOrDefault(dir => File.Exists(Path.Combine(dir, "server.py")))
            ?? throw new FileNotFoundException(Locale.Pick(
                "找不到 NahidaGIAStudio 后端 server.py。请完整解压发行包。",
                "Could not find NahidaGIAStudio backend server.py. Please extract the full release archive."));
        var data = root;
        if (data == null)
        {
            // dotnet run can use dotnet.exe or the SDK-generated NahidaGIAStudio.Desktop.exe.
            data = Path.GetFileName(processPath).Equals("NahidaGIAStudio.exe", StringComparison.OrdinalIgnoreCase)
                ? Path.GetDirectoryName(processPath)!
                : ancestors.First(dir => File.Exists(Path.Combine(dir, "desktop", "NahidaGIAStudio.slnx")) &&
                                         (File.Exists(Path.Combine(dir, "server.py")) ||
                                          File.Exists(Path.Combine(dir, "backend", "server.py"))));
        }
        return new(Normalize(engine), Normalize(data));
    }

    internal string? DistributionRepo
    {
        get
        {
            var parent = Directory.GetParent(DataDir);
            var repo = parent?.Parent?.FullName;
            return repo != null && parent!.Name.Equals("dist", StringComparison.OrdinalIgnoreCase)
                && (File.Exists(Path.Combine(repo, "server.py")) ||
                    File.Exists(Path.Combine(repo, "backend", "server.py"))) ? repo : null;
        }
    }

    private static string? ConfiguredLibrary(string dir)
    {
        var config = Path.Combine(dir, "config.local.json");
        if (!File.Exists(config)) return null;
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        return doc.RootElement.TryGetProperty("assetRoot", out var value)
            ? value.GetString() : null;
    }

    private static string? FindInventory(string dir)
    {
        foreach (var relative in new[] { "library", @"..\Miliastra-Asset-Library" })
        {
            var path = Path.GetFullPath(relative, dir);
            if (File.Exists(Path.Combine(path, "catalog.json")) || File.Exists(Path.Combine(path, "inventory.json")))
                return path;
        }
        return null;
    }

    // Null leaves the child's inherited environment and Catalog's workspace config in charge.
    internal string? AssetEnvironmentOverride()
    {
        if (Environment.GetEnvironmentVariable("NAHIDAGIASTUDIO_ASSET_ROOT") != null ||
            Environment.GetEnvironmentVariable("NAHIDAGIA_ASSET_ROOT") != null ||
            !string.IsNullOrEmpty(ConfiguredLibrary(DataDir))) return null;
        var local = FindInventory(DataDir);
        if (local != null || DistributionRepo is not string repo) return local;
        var configured = ConfiguredLibrary(repo);
        return string.IsNullOrEmpty(configured) ? FindInventory(repo) : Path.GetFullPath(configured, repo);
    }
}
