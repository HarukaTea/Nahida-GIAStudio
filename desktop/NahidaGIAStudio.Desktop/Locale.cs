using System.Globalization;

namespace NahidaGIAStudio.Desktop;

internal static class Locale
{
    private static readonly string? EnvOverride =
        Environment.GetEnvironmentVariable("NAHIDAGIASTUDIO_LANG")
        ?? Environment.GetEnvironmentVariable("NAHIDAGIA_LANG");

    internal static bool IsChinese
    {
        get
        {
            if (!string.IsNullOrWhiteSpace(EnvOverride))
            {
                var tag = EnvOverride.Trim();
                return tag.Equals("zh", StringComparison.OrdinalIgnoreCase)
                    || tag.StartsWith("zh-", StringComparison.OrdinalIgnoreCase)
                    || tag.StartsWith("zh_", StringComparison.OrdinalIgnoreCase);
            }
            return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName
                .Equals("zh", StringComparison.OrdinalIgnoreCase);
        }
    }

    internal static string WebViewLanguage
    {
        get
        {
            if (!string.IsNullOrWhiteSpace(EnvOverride))
                return IsChinese ? "zh-CN" : "en-US";
            var name = CultureInfo.CurrentUICulture.Name;
            return string.IsNullOrWhiteSpace(name) ? (IsChinese ? "zh-CN" : "en-US") : name;
        }
    }

    internal static string Pick(string zh, string en) => IsChinese ? zh : en;
}
