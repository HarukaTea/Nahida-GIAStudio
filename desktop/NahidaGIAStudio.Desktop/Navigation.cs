namespace NahidaGIAStudio.Desktop;

internal enum Destination { Blocked, Local, Guide, Tutorial, Blob, Blank, External }

internal static class Navigation
{
    internal static Destination Classify(Uri origin, string address)
    {
        if (!Uri.TryCreate(address, UriKind.Absolute, out var uri)) return Destination.Blocked;
        if (uri.Scheme == "blob") return Destination.Blob;
        if (uri.AbsoluteUri == "about:blank") return Destination.Blank;
        if (uri.Scheme is not ("http" or "https") || uri.UserInfo.Length != 0) return Destination.Blocked;
        if (uri.Scheme != origin.Scheme || uri.Host != origin.Host || uri.Port != origin.Port)
            return uri.IsLoopback ? Destination.Blocked : Destination.External;
        return uri.AbsolutePath switch
        {
            "/guide" => Destination.Guide,
            var path when path.StartsWith("/tutorial/", StringComparison.Ordinal) => Destination.Tutorial,
            _ => Destination.Local
        };
    }
}
