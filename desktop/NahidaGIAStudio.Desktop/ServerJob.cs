using System.Collections;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace NahidaGIAStudio.Desktop;

// Assign the job at CreateProcess time. The Python launcher and all its descendants
// are covered even if the desktop is terminated between process creation and startup.
internal sealed unsafe partial class ServerJob : IDisposable
{
    private readonly SafeFileHandle job = CreateJobObjectW(0, null);

    internal Process Start(PythonInterpreter python, HostPaths paths, int port, string logPath, string? assets)
    {
        if (job.IsInvalid) throw new Win32Exception();
        var limits = new ExtendedLimits();
        // KILL_ON_JOB_CLOSE (0x2000) keeps orphan Python processes from lingering on crash/exit,
        // while BREAKAWAY_OK (0x0800) allows the detached self-updater script to survive shutdown.
        limits.Basic.Flags = 0x2000 | 0x0800;
        Check(SetInformationJobObject(job, 9, &limits, sizeof(ExtendedLimits)));

        var inherit = new SecurityAttributes { Length = sizeof(SecurityAttributes), Inherit = 1 };
        using var output = CreateFileW(logPath, 4 /* FILE_APPEND_DATA */, 3, &inherit, 4 /* OPEN_ALWAYS */, 0, 0);
        if (output.IsInvalid) throw new Win32Exception();
        using var input = CreateFileW("NUL", 0x80000000, 3, &inherit, 3, 0, 0);
        if (input.IsInvalid) throw new Win32Exception();

        nuint size = 0;
        InitializeProcThreadAttributeList(0, 2, 0, ref size);
        nint attributes = (nint)NativeMemory.Alloc(size);
        try
        {
            Check(InitializeProcThreadAttributeList(attributes, 2, 0, ref size));
            try
            {
                var jobHandle = job.DangerousGetHandle();
                nint* handles = stackalloc nint[] { input.DangerousGetHandle(), output.DangerousGetHandle() };
                Check(UpdateProcThreadAttribute(attributes, 0, 0x2000D /* JOB_LIST */, &jobHandle, (nuint)sizeof(nint), 0, 0));
                Check(UpdateProcThreadAttribute(attributes, 0, 0x20002 /* HANDLE_LIST */, handles, (nuint)(2 * sizeof(nint)), 0, 0));
                var startup = new StartupInfoEx { Size = sizeof(StartupInfoEx), Flags = 0x100,
                    StdInput = handles[0], StdOutput = handles[1], StdError = handles[1], Attributes = attributes };
                // All interpolated arguments are Windows paths. Backslashes before a closing quote must be doubled.
                static string Quote(string path) => "\"" + path + new string('\\', path.Length - path.TrimEnd('\\').Length) + "\"";
                var command = Quote(python.Executable) + (python.Launcher ? " -3 " : " ") +
                    Quote(Path.Combine(paths.EngineDir, "server.py")) + " --port " + port + " --data-dir " + Quote(paths.DataDir);
                var environment = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                foreach (DictionaryEntry pair in Environment.GetEnvironmentVariables())
                    environment[(string)pair.Key] = (string)pair.Value!;
                environment["PYTHONUTF8"] = "1";
                environment["PYTHONDONTWRITEBYTECODE"] = "1";
                environment["NAHIDAGIASTUDIO_DESKTOP_HOST"] = "1";
                if (assets != null) environment["NAHIDAGIASTUDIO_ASSET_ROOT"] = assets;
                var block = string.Join('\0', environment.Select(pair => pair.Key + "=" + pair.Value)) + "\0\0";
                // CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT
                fixed (char* cmd = (command + "\0").ToCharArray(), env = block)
                {
                    Check(CreateProcessW(python.Executable, cmd, 0, 0, 1, 0x08080400, env, paths.EngineDir,
                        ref startup, out var child));
                    using var processHandle = new SafeProcessHandle(child.Process, true);
                    using var threadHandle = new SafeFileHandle(child.Thread, true);
                    var process = Process.GetProcessById(child.ProcessId);
                    _ = process.SafeHandle; // Retain this process identity after it exits.
                    return process;
                }
            }
            finally { DeleteProcThreadAttributeList(attributes); }
        }
        finally { NativeMemory.Free((void*)attributes); }
    }

    internal bool Contains(int pid)
    {
        try
        {
            using var process = Process.GetProcessById(pid);
            return IsProcessInJob(process.SafeHandle, job, out var member) != 0 && member != 0;
        }
        catch (ArgumentException) { return false; }
        catch (Win32Exception) { return false; }
    }

    public void Dispose() => job.Dispose();
    private static void Check(int result) { if (result == 0) throw new Win32Exception(Marshal.GetLastWin32Error()); }

    [StructLayout(LayoutKind.Sequential)]
    private struct BasicLimits
    {
        public long ProcessTime, JobTime;
        public uint Flags;
        public nuint MinWorkingSet, MaxWorkingSet;
        public uint ActiveProcesses;
        public nuint Affinity;
        public uint Priority, SchedulingClass;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct ExtendedLimits
    {
        public BasicLimits Basic;
        public fixed ulong IoCounters[6];
        public nuint ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct SecurityAttributes { public int Length; public nint Descriptor; public int Inherit; }
    [StructLayout(LayoutKind.Sequential)]
    private struct StartupInfoEx
    {
        public int Size;
        public nint Reserved, Desktop, Title;
        public uint X, Y, Width, Height, ConsoleWidth, ConsoleHeight, Fill, Flags;
        public ushort Show, ReservedBytes;
        public nint ReservedData, StdInput, StdOutput, StdError, Attributes;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInfo { public nint Process, Thread; public int ProcessId, ThreadId; }

    [LibraryImport("kernel32.dll", SetLastError = true, StringMarshalling = StringMarshalling.Utf16)]
    private static partial SafeFileHandle CreateJobObjectW(nint attributes, string? name);
    [LibraryImport("kernel32.dll", SetLastError = true)]
    private static partial int SetInformationJobObject(SafeFileHandle job, int infoClass, ExtendedLimits* info, int size);
    [LibraryImport("kernel32.dll", SetLastError = true)]
    private static partial int IsProcessInJob(SafeProcessHandle process, SafeFileHandle job, out int member);
    [LibraryImport("kernel32.dll", SetLastError = true, StringMarshalling = StringMarshalling.Utf16)]
    private static partial SafeFileHandle CreateFileW(string path, uint access, uint share, SecurityAttributes* security, uint creation, uint flags, nint template);
    [LibraryImport("kernel32.dll", SetLastError = true)]
    private static partial int InitializeProcThreadAttributeList(nint list, int count, int flags, ref nuint size);
    [LibraryImport("kernel32.dll", SetLastError = true)]
    private static partial int UpdateProcThreadAttribute(nint list, uint flags, nuint attribute, void* value, nuint size, nint previous, nint previousSize);
    [LibraryImport("kernel32.dll")]
    private static partial void DeleteProcThreadAttributeList(nint list);
    [LibraryImport("kernel32.dll", SetLastError = true, StringMarshalling = StringMarshalling.Utf16)]
    private static partial int CreateProcessW(string app, char* cmd, nint processAttributes, nint threadAttributes, int inherit,
        uint flags, char* environment, string cwd, ref StartupInfoEx startup, out ProcessInfo child);
}
