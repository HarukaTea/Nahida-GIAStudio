using System.Diagnostics;
using System.ComponentModel;
using System.IO;
using System.Windows;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
using Microsoft.Win32;

namespace NahidaGIAStudio.Desktop;

internal sealed class Workspace(Window main, WebView2 editor, Uri origin, string dataDir, bool development)
{
    private CoreWebView2Environment environment = null!;
    private Window? guide;
    private WebView2? guideBrowser;
    private string? guideAddress;
    private string? lastDownloadFolder;
    private bool flushing;
    private bool closeConfirmed;
    private bool scenePending;

    internal async void ShowOpenedScene()
    {
        var core = editor.CoreWebView2;
        // A second launch can finish importing while the first WebView is starting.
        scenePending = core == null || string.IsNullOrEmpty(core.Source) || core.Source == "about:blank";
        if (scenePending || core == null || flushing || closeConfirmed || !main.IsVisible) return;
        if (Navigation.Classify(origin, core.Source) != Destination.Local) return;
        var path = new Uri(core.Source).AbsolutePath;
        // The active editor synchronizes new tabs itself. Reloading it could discard local edits.
        if (path is not ("/" or "/index.html" or "/vfx" or "/vfx.html")) return;
        if (path is "/vfx" or "/vfx.html" && !await FlushEditsAsync(core))
        {
            MessageBox.Show(main,
                Locale.Pick(
                    "特效修改尚未保存。工程已打开，请保存特效修改后再进入场景编辑器。",
                    "VFX changes have not been saved yet. The project is open; save your VFX changes before switching to the Scene Editor."),
                Program.Title, MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        if (main.IsVisible) core.Navigate(new Uri(origin, "/editor").AbsoluteUri);
    }

    internal async void OnEditorClosing(object? sender, CancelEventArgs args)
    {
        var core = editor.CoreWebView2;
        if (closeConfirmed || core == null) return;
        args.Cancel = true;
        if (flushing) return;
        closeConfirmed = await FlushEditsAsync(core);
        if (!closeConfirmed)
            closeConfirmed = MessageBox.Show(main,
                Locale.Pick("部分修改尚未保存。仍要关闭编辑器吗？", "Some changes have not been saved. Close the editor anyway?"),
                Program.Title, MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No) == MessageBoxResult.Yes;
        if (closeConfirmed) await main.Dispatcher.InvokeAsync(main.Close);
    }

    private async Task<bool> FlushEditsAsync(CoreWebView2 core)
    {
        flushing = true;
        main.IsEnabled = false;
        var token = Guid.NewGuid().ToString("N");
        var reply = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        void OnMessage(object? _, CoreWebView2WebMessageReceivedEventArgs message)
        {
            if (message.Source != core.Source) return;
            if (message.WebMessageAsJson == $"\"{token}:saved\"") reply.TrySetResult(true);
            if (message.WebMessageAsJson == $"\"{token}:dirty\"") reply.TrySetResult(false);
        }
        core.WebMessageReceived += OnMessage;
        try
        {
            // ExecuteScriptAsync does not await JavaScript promises. Wait for the
            // editor's acknowledgement while its view and owned backend are alive.
            var started = await core.ExecuteScriptAsync($$"""
                (() => {
                  if (!window.flushStudioForClose) return false;
                  const done = ok => chrome.webview.postMessage('{{token}}:' + (ok ? 'saved' : 'dirty'));
                  window.flushStudioForClose().then(done, () => done(false));
                  return true;
                })()
                """).WaitAsync(TimeSpan.FromSeconds(10));
            return started == "false" ||
                (started == "true" && await reply.Task.WaitAsync(TimeSpan.FromSeconds(30)));
        }
        catch (Exception e) when (e is TimeoutException or InvalidOperationException or System.Runtime.InteropServices.COMException)
        {
            return false;
        }
        finally
        {
            core.WebMessageReceived -= OnMessage;
            main.IsEnabled = true;
            flushing = false;
        }
    }

    internal async Task OpenEditorAsync(string initialPath = "/")
    {
        var local = Environment.GetEnvironmentVariable("LOCALAPPDATA")
            ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var profile = Path.Combine(local, "NahidaGIAStudio", "WebView2");
        var envOptions = new CoreWebView2EnvironmentOptions { Language = Locale.WebViewLanguage };
        environment = await CoreWebView2Environment.CreateAsync(userDataFolder: profile, options: envOptions);
        var initialUri = new Uri(origin, initialPath).AbsoluteUri;
        if (main.IsVisible) await InitializeAsync(main, editor, initialUri);
    }

    private async Task InitializeAsync(Window window, WebView2 view, string address)
    {
        await view.EnsureCoreWebView2Async(environment);
        if (!window.IsVisible) return;
        var core = view.CoreWebView2;
        if (window == main)
            core.NavigationCompleted += (_, _) => { if (scenePending && main.IsVisible) ShowOpenedScene(); };
        core.Profile.PreferredColorScheme = CoreWebView2PreferredColorScheme.Dark;
        var settings = core.Settings;
        settings.AreHostObjectsAllowed = false;
        settings.AreDefaultContextMenusEnabled = false;
        settings.IsStatusBarEnabled = false;
        settings.IsZoomControlEnabled = false;
#if DEBUG
        settings.AreDevToolsEnabled = development;
        settings.AreBrowserAcceleratorKeysEnabled = development;
#else
        _ = development;
        settings.AreDevToolsEnabled = false;
        settings.AreBrowserAcceleratorKeysEnabled = false;
#endif
        core.NavigationStarting += (_, args) =>
        {
            var target = Navigation.Classify(origin, args.Uri);
            if (target is Destination.External or Destination.Blocked)
            {
                args.Cancel = true;
                if (target == Destination.External) OpenExternal(args.Uri);
            }
            else if (window != main && target == Destination.Local && new Uri(args.Uri).AbsolutePath is "/" or "/editor" or "/vfx")
            {
                args.Cancel = true;
                var targetAddress = args.Uri;
                window.Dispatcher.InvokeAsync(() => ReturnToEditor(window, targetAddress));
            }
        };
        core.FrameNavigationStarting += (_, args) =>
            args.Cancel = Navigation.Classify(origin, args.Uri) is Destination.External or Destination.Blocked;
        core.AddWebResourceRequestedFilter("http*://*", CoreWebView2WebResourceContext.All,
            CoreWebView2WebResourceRequestSourceKinds.All);
        core.WebResourceRequested += (_, args) =>
        {
            if (Navigation.Classify(origin, args.Request.Uri) is Destination.External or Destination.Blocked)
                args.Response = environment.CreateWebResourceResponse(null, 403, "Forbidden", "");
        };
        core.NewWindowRequested += (_, args) =>
        {
            args.Handled = true;
            var url = args.Uri;
            switch (Navigation.Classify(origin, url))
            {
                case Destination.Blocked: break;
                case Destination.External: OpenExternal(url); break;
                default: window.Dispatcher.InvokeAsync(() => OpenPopup(url)); break;
            }
        };
        core.DownloadStarting += (_, args) => SaveDownload(window, args, core.Profile.DefaultDownloadFolderPath);
        core.WindowCloseRequested += (_, _) =>
        {
            if (window == main) closeConfirmed = true;
            window.Dispatcher.InvokeAsync(window.Close);
        };
        core.Navigate(window == guide ? guideAddress ?? address : address);
    }

    private static void OpenExternal(string address)
    {
        try { Process.Start(new ProcessStartInfo(new Uri(address).AbsoluteUri) { UseShellExecute = true }); }
        catch (System.ComponentModel.Win32Exception error) { Program.ShowError(error); }
    }

    private void ReturnToEditor(Window from, string? address = null)
    {
        if (address != null && editor.CoreWebView2 != null &&
            !string.Equals(editor.CoreWebView2.Source, address, StringComparison.OrdinalIgnoreCase))
            editor.CoreWebView2.Navigate(address);
        Program.Activate(main);
        if (from != main && from.IsVisible) from.Close();
    }

    private async void OpenPopup(string address)
    {
        if (!main.IsVisible) return;
        var uri = new Uri(address);
        var kind = Navigation.Classify(origin, address);
        if (kind == Destination.Local && uri.AbsolutePath is "/" or "/editor" or "/vfx") { ReturnToEditor(main, address); return; }
        if (kind == Destination.Guide)
        {
            guideAddress = address;
            if (guide != null)
            {
                guideBrowser?.CoreWebView2?.Navigate(address);
                Program.Activate(guide);
                return;
            }
        }
        var browser = Program.CreateBrowser();
        var title = kind == Destination.Guide
            ? Locale.Pick("MCP 与地编教程", "MCP & Level Design Guide")
            : Uri.UnescapeDataString(uri.Segments.LastOrDefault() ?? "NahidaGIAStudio");
        var child = Program.CreateWindow(title + " - NahidaGIAStudio", browser);
        child.Owner = main;
        if (kind == Destination.Guide)
        {
            guide = child;
            guideBrowser = browser;
            child.Closed += (_, _) => { guide = null; guideBrowser = null; };
        }
        child.Show();
        try { await InitializeAsync(child, browser, address); }
        catch (Exception error) { if (child.IsVisible) { Program.ShowError(error); child.Close(); } }
    }

    private void SaveDownload(Window window, CoreWebView2DownloadStartingEventArgs args, string downloads)
    {
        var deferral = args.GetDeferral();
        window.Dispatcher.InvokeAsync(() =>
        {
            try
            {
                if (!window.IsVisible) { args.Cancel = true; return; }
                var name = Path.GetFileName(args.ResultFilePath);
                var extension = name.EndsWith(".nahidagia.json", StringComparison.OrdinalIgnoreCase)
                    ? ".nahidagia.json" : Path.GetExtension(name);
                var exports = Path.Combine(dataDir, "exports");
                var allFiles = Locale.Pick("所有文件 (*.*)|*.*", "All Files (*.*)|*.*");
                var dialog = new SaveFileDialog
                {
                    FileName = name, DefaultExt = extension,
                    Filter = extension.Length > 1 && extension.IndexOfAny(['|', '*', '?']) < 0
                        ? $"{extension} (*{extension})|*{extension}|{allFiles}" : allFiles,
                    InitialDirectory = lastDownloadFolder ?? (Directory.Exists(exports) ? exports : downloads)
                };
                if (dialog.ShowDialog(window) == true)
                {
                    args.ResultFilePath = dialog.FileName;
                    args.Handled = true;
                    lastDownloadFolder = Path.GetDirectoryName(dialog.FileName);
                }
                else args.Cancel = true;
            }
            catch (Exception error) { args.Cancel = true; Program.ShowError(error); }
            finally { deferral.Complete(); }
        });
    }
}
