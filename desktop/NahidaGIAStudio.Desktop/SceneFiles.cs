using System.IO;
using System.Net.Http;
using System.Text.Encodings.Web;
using System.Text.Json;

namespace NahidaGIAStudio.Desktop;

internal sealed record LaunchOptions(string? Root, bool Development, List<string> Files)
{
    internal static LaunchOptions Parse(string[] args)
    {
        string? root = null;
        bool development = false;
        List<string> files = [];
        for (int i = 0; i < args.Length; i++)
        {
            var arg = args[i];
#if DEBUG
            if (arg == "--dev") development = true;
            else
#endif
            if (arg == "--root" && i + 1 < args.Length && !args[i + 1].StartsWith('-'))
                root = args[++i];
            else if (arg.StartsWith('-'))
#if DEBUG
                throw new ArgumentException(Locale.Pick(
                    $"无效参数 {arg}。用法：NahidaGIAStudio.exe [--root <工作目录>] [--dev] [场景文件...]",
                    $"Invalid argument {arg}. Usage: NahidaGIAStudio.exe [--root <workspace>] [--dev] [scene files...]"));
#else
                throw new ArgumentException(Locale.Pick(
                    $"无效参数 {arg}。用法：NahidaGIAStudio.exe [--root <工作目录>] [场景文件...]",
                    $"Invalid argument {arg}. Usage: NahidaGIAStudio.exe [--root <workspace>] [scene files...]"));
#endif
            else if (Path.GetExtension(arg).ToLowerInvariant() is ".gia" or ".zip" or ".json" or ".nahidagia" or ".maplemw")
                files.Add(Path.GetFullPath(arg));
            else throw new ArgumentException(Locale.Pick("不支持的场景文件：", "Unsupported scene file: ") + arg);
        }
        return new(root, development, files);
    }
}

internal static class SceneFiles
{
    private static readonly HttpClient Client = new(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false });
    private static readonly JsonSerializerOptions Json = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    internal static List<string> Open(Uri origin, IEnumerable<string> paths)
    {
        List<string> errors = [];
        foreach (var path in paths)
        {
            try
            {
                var binary = Path.GetExtension(path).ToLowerInvariant() is ".gia" or ".zip";
                var limit = binary ? 32 * 1024 * 1024 : 12_000_000;
                using var stream = File.OpenRead(path);
                if (stream.Length > (binary ? limit / 4 * 3 : limit))
                    throw new InvalidDataException(Locale.Pick("文件超过导入大小限制", "File exceeds the import size limit"));
                byte[] payload;
                if (binary)
                {
                    byte[] data = new byte[stream.Length];
                    stream.ReadExactly(data);
                    payload = JsonSerializer.SerializeToUtf8Bytes(new { filename = Path.GetFileName(path), dataBase64 = data }, Json);
                }
                else
                {
                    using var project = JsonDocument.Parse(stream, new JsonDocumentOptions { MaxDepth = 256 });
                    if (project.RootElement.ValueKind != JsonValueKind.Object)
                        throw new InvalidDataException(Locale.Pick("工程必须为 JSON 对象", "Project must be a JSON object"));
                    payload = JsonSerializer.SerializeToUtf8Bytes(new { project = project.RootElement, source = "desktop-open" }, Json);
                }
                if (payload.Length > limit)
                    throw new InvalidDataException(Locale.Pick("请求超过导入大小限制", "Request exceeds the import size limit"));
                var route = binary ? "api/import/gia" : "api/scenes/open";
                using var request = new HttpRequestMessage(HttpMethod.Post, new Uri(origin, route));
                request.Headers.Add("X-NahidaGIAStudio", "1");
                request.Headers.Add("X-NahidaGIAStudio-Lang", Locale.IsChinese ? "zh" : "en");
                request.Content = new ByteArrayContent(payload);
                request.Content.Headers.ContentType = new("application/json");
                using var response = Client.Send(request);
                if (!response.IsSuccessStatusCode)
                {
                    using var result = JsonDocument.Parse(response.Content.ReadAsStream());
                    throw new InvalidDataException(result.RootElement.GetProperty("error").GetString());
                }
            }
            catch (Exception e) when (e is IOException or InvalidDataException or JsonException or HttpRequestException
                or UnauthorizedAccessException or OperationCanceledException)
            {
                errors.Add(Path.GetFileName(path) + Locale.Pick("：", ": ") + e.Message);
            }
        }
        return errors;
    }
}
