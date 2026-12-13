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
        throw new FileNotFoundException("需要 Python 3.10 或更新版本。请设置 NAHIDAGIASTUDIO_PYTHON 或将 Python 放在 runtime\\python。");
    }

    private static IEnumerable<PythonInterpreter> Candidates(HostPaths paths)
    {
        var configured = Environment.GetEnvironmentVariable("NAHIDAGIASTUDIO_PYTHON")
            ?? Environment.GetEnvironmentVariable("NAHIDAGIA_PYTHON");
        if (!string.IsNullOrWhiteSpace(configured)) yield return new(Path.GetFullPath(configured));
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
