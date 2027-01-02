using System.Diagnostics;
using System.IO;

namespace NahidaGIAStudio.Desktop;

internal sealed record PythonInterpreter(string Executable, bool Launcher = false)
{
    internal static PythonInterpreter Find(HostPaths paths)
    {
        foreach (var candidate in Candidates(paths))
        {
            if (!File.Exists(candidate.Executable)) continue;
            var probe = new ProcessStartInfo(candidate.Executable)
            {
                UseShellExecute = false, CreateNoWindow = true,
                WorkingDirectory = paths.EngineDir
            };
            if (candidate.Launcher) probe.ArgumentList.Add("-3");
            probe.ArgumentList.Add("-c");
            probe.ArgumentList.Add("import sys; sys.exit(sys.version_info < (3, 10))");
            try
            {
                using var process = Process.Start(probe)!;
                if (process.WaitForExit(3000))
                {
                    if (process.ExitCode == 0) return candidate;
                }
                else process.Kill(entireProcessTree: true);
            }
            catch (System.ComponentModel.Win32Exception) { }
        }
        throw new FileNotFoundException(Locale.Pick(
            "需要 Python 3.10 或更新版本。请设置 NAHIDAGIASTUDIO_PYTHON 或将 Python 放在 runtime\\python。",
            "Python 3.10 or newer is required. Set NAHIDAGIASTUDIO_PYTHON or place Python in runtime\\python."));
    }

    private static IEnumerable<PythonInterpreter> Candidates(HostPaths paths)
    {
        var configured = Environment.GetEnvironmentVariable("NAHIDAGIASTUDIO_PYTHON")
            ?? Environment.GetEnvironmentVariable("NAHIDAGIA_PYTHON");
        if (!string.IsNullOrWhiteSpace(configured)) yield return new(Path.GetFullPath(configured));
        // --root relocates the workspace, but the bundled interpreter stays beside the launcher.
        var engine = new DirectoryInfo(paths.EngineDir);
        if (engine.Name.Equals("bin", StringComparison.OrdinalIgnoreCase) && engine.Parent is { } package &&
            !HostPaths.SameDirectory(package.FullName, paths.DataDir) &&
            File.Exists(Path.Combine(package.FullName, "NahidaGIAStudio.exe")))
            yield return new(Path.Combine(package.FullName, @"runtime\python\python.exe"));
        yield return new(Path.Combine(paths.DataDir, @"runtime\python\python.exe"));
        if (paths.DistributionRepo is string repo)
            yield return new(Path.Combine(repo, @"runtime\python\python.exe"));
        yield return new(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            @".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"));
        var directories = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';');
        foreach (var name in new[] { "py.exe", "python.exe" })
            foreach (var entry in directories)
            {
                var dir = entry.Trim().Trim('"');
                if (!Path.IsPathFullyQualified(dir)) continue;
                if (name == "python.exe" && dir.Contains(@"\WindowsApps", StringComparison.OrdinalIgnoreCase)) continue;
                yield return new(Path.Combine(dir, name), name == "py.exe");
            }
    }
}
