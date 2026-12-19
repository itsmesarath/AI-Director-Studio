using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.Diagnostics;
using System.Text.Json;

namespace DirectorDesktop;

static class Program
{
    [STAThread]
    static void Main()
    {
        ApplicationConfiguration.Initialize();
        using var single = new Mutex(true, @"Local\AIDirectorStudioDesktop"+Studio.Instance, out var first);
        if (!first)
        {
            if (Environment.GetCommandLineArgs().Contains("--verify"))
            {
                Console.Error.WriteLine("Close the running Studio before verifying the desktop build.");
                Environment.ExitCode = 1;
                return;
            }
            if (EventWaitHandle.TryOpenExisting(@"Local\AIDirectorStudioFocus"+Studio.Instance, out var signal))
                using (signal) signal.Set();
            return;
        }
        Application.Run(new Studio());
    }
}

sealed class Studio : Form
{
    readonly bool verify = Environment.GetCommandLineArgs().Contains("--verify");
    static readonly bool Managed = Environment.GetEnvironmentVariable("ADS_MANAGED")=="1";
    public static readonly string Instance = Managed ? "Installed" : "";
    static readonly string Service = Managed ? "http://127.0.0.1:18188" : "http://127.0.0.1:8188";
    static readonly string Assets = Service + "/ads/";
    static readonly string Root = AppContext.BaseDirectory;
    static readonly string Profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AI Director Studio"+Instance);
    readonly WebView2 browser = new() { Dock = DockStyle.Fill, Visible = false, DefaultBackgroundColor = Color.FromArgb(15, 17, 21) };
    readonly Label message = new() { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter,
        Font = new Font("Segoe UI", 13), ForeColor = Color.FromArgb(237, 204, 148) };
    readonly Button retry = new() { Dock = DockStyle.Bottom, Text = "Retry connection", Height = 48, Visible = false };
    readonly EventWaitHandle focus = new(false, EventResetMode.AutoReset, @"Local\AIDirectorStudioFocus"+Instance);
    readonly System.Windows.Forms.Timer timer = new() { Interval = 500 };
    readonly HttpClient http = new() { Timeout = TimeSpan.FromSeconds(4) };
    readonly CancellationTokenSource stop = new();
    public Studio()
    {
        Text = "AI Director Studio";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = browser.DefaultBackgroundColor;
        ForeColor = Color.White;
        MinimumSize = new Size(800, 600);
        Size = new Size(1500, 960);
        StartPosition = FormStartPosition.CenterScreen;
        if (verify) { Opacity = 0; ShowInTaskbar = false; }
        WindowState = FormWindowState.Maximized;
        Controls.AddRange([browser, message, retry]);
        retry.Click += async (_, _) => await LoadStudio();
        Shown += async (_, _) => await LoadStudio();
        timer.Tick += (_, _) => {
            if (focus.WaitOne(0)) {
                if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Maximized;
                Activate();
            }
        };
        timer.Start();
        FormClosed += (_, _) => { stop.Cancel(); timer.Dispose(); http.Dispose(); focus.Dispose(); };
    }
    async Task<bool> Ready()
    {
        try {
            var text = await http.GetStringAsync(Service + "/ads/api/engines", stop.Token);
            using var json = JsonDocument.Parse(text);
            return json.RootElement.GetProperty("ok").GetBoolean();
        } catch { return false; }
    }
    async Task LoadStudio()
    {
        retry.Visible = false;
        message.Text = "AI Director Studio\r\n\r\nOpening your local workspace…";
        try {
            var start = Path.GetFullPath(Path.Combine(Root, "..", "Start AI Director Studio.ps1"));
            bool online = await Ready();
            if (!Managed && File.Exists(start) && (!online || !await EngineListening())) {
                using var process = Process.Start(new ProcessStartInfo {
                    FileName = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
                    ArgumentList = { "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", start, "-NoBrowser" },
                    CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(start)!
                });
            }
            if (!online) {
                message.Text = "AI Director Studio\r\n\r\nStarting local production services…";
                var deadline = DateTime.UtcNow.AddMinutes(3);
                while (!await Ready()) {
                    if (DateTime.UtcNow > deadline) throw new Exception($"Local Studio service unavailable at {Service}. Check the ComfyUI logs and restart Studio.");
                    await Task.Delay(1500, stop.Token);
                }
            }
            if (browser.CoreWebView2 is null) {
                Directory.CreateDirectory(Profile);
                var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Profile,"WebView"));
                await browser.EnsureCoreWebView2Async(env);
                var web = browser.CoreWebView2!;
                if(verify) {
                    File.WriteAllText(Path.Combine(Root,"assets.log"),"");
                    await web.AddScriptToExecuteOnDocumentCreatedAsync("window.faults=[];window.addEventListener('error',e=>faults.push(e.message||e.target.src),true);window.addEventListener('unhandledrejection',e=>faults.push(String(e.reason)))");
                    web.WebResourceResponseReceived += (_,e)=>File.AppendAllText(Path.Combine(Root,"assets.log"), e.Response.StatusCode+" "+e.Request.Uri.Split('?')[0]+"\n");
                }
                web.Settings.AreDefaultContextMenusEnabled = false;
                web.Settings.IsStatusBarEnabled = false;
                web.Settings.IsSwipeNavigationEnabled = false;
                web.Settings.AreDevToolsEnabled = false;
                web.AddWebResourceRequestedFilter(Assets+"*", CoreWebView2WebResourceContext.All);
                web.WebResourceRequested += (_, e) => {
                    var path = new Uri(e.Request.Uri).AbsolutePath;
                    if (path.StartsWith("/ads/api/", StringComparison.Ordinal)) return;
                    var file = Path.GetFileName(path);
                    var mime = Path.GetExtension(file) switch {
                        ".html" => "text/html", ".js" or ".mjs" => "text/javascript", ".css" => "text/css", _ => null
                    };
                    var disk = Path.Combine(Root, "Studio", file);
                    if (mime == null || !File.Exists(disk) || path != "/ads/" + file) {
                        e.Response = env.CreateWebResourceResponse(null, 404, "Missing asset", "");
                        return;
                    }
                    e.Response = env.CreateWebResourceResponse(new MemoryStream(File.ReadAllBytes(disk)), 200, "OK",
                        "Content-Type: " + mime + "; charset=utf-8\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff");
                };
                web.NavigationStarting += (_, e) => { if (!e.Uri.StartsWith(Assets+"index.html?", StringComparison.Ordinal)) e.Cancel = true; };
                web.NewWindowRequested += (_, e) => {
                    e.Handled = true;
                    if (Uri.TryCreate(e.Uri, UriKind.Absolute, out var u) && (u.Scheme=="https" || e.Uri.StartsWith(Service + "/ads/api/media?")))
                        Process.Start(new ProcessStartInfo(u.AbsoluteUri) { UseShellExecute=true });
                };
                web.DocumentTitleChanged += (_, _) => Text = web.DocumentTitle;
                web.NavigationCompleted += (_, e) => {
                    browser.Visible = e.IsSuccess;
                    message.Visible = !e.IsSuccess;
                    retry.Visible = !e.IsSuccess;
                    if (!e.IsSuccess) {
                        message.Text = "Could not load the desktop interface. " + e.WebErrorStatus;
                        if (verify) {
                            Environment.ExitCode = 1;
                            try { File.WriteAllText(Path.Combine(Root,"verify.txt"), message.Text); }
                            catch (IOException) { }
                            catch (UnauthorizedAccessException) { }
                            finally { Close(); }
                        }
                    }
                    else { browser.Focus(); if (verify) _ = CheckWindow(); }
                };
            }
            browser.CoreWebView2!.Navigate(Assets+"index.html?desktop=1");
        } catch (Exception ex) when (!IsDisposed) {
            message.Text = "AI Director Studio could not open.\r\n\r\n" + ex.Message;
            retry.Visible = true;
            if (verify) { File.WriteAllText(Path.Combine(Root,"verify.txt"),ex.ToString()); Environment.ExitCode=1; Close(); }
        } catch (Exception) when (IsDisposed) { }
    }
    async Task<bool> EngineListening()
    {
        try { using var r=await http.GetAsync("http://127.0.0.1:8189/queue"); return r.IsSuccessStatusCode; }
        catch {return false;}
    }

    async Task CheckWindow()
    {
        try {
            var web=browser.CoreWebView2!;
            const string ready = "!!window.__ads && !!document.querySelector('.ds-room,.ads-page') && !document.querySelector('.cc-home[data-action=loading]')";
            var deadline=DateTime.UtcNow.AddSeconds(22);
            while (DateTime.UtcNow<deadline) {
                if (await web.ExecuteScriptAsync(ready)=="true") break;
                await Task.Delay(350);
            }
            await Task.Delay(1200);
            var info=await web.ExecuteScriptAsync("({title:document.title,shots:Object.keys(window.__ads?.S.data?.project?.shots||{}).length,action:document.querySelector('.cc-home')?.dataset.action,visible:document.querySelector('.cc-gallery img,.ds-frame img')?.naturalWidth,ready:(" + ready + "),faults:window.faults,assets:performance.getEntriesByType('resource').length})");
            File.WriteAllText(Path.Combine(Root,"verify.txt"),info);
            using var png=File.Create(Path.Combine(Root,"verify.png"));
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,png);
            using var report=JsonDocument.Parse(info);
            if (!report.RootElement.GetProperty("ready").GetBoolean() ||
                report.RootElement.GetProperty("faults").GetArrayLength() != 0) Environment.ExitCode=1;
        } catch(Exception ex) {
            File.WriteAllText(Path.Combine(Root,"verify.txt"),ex.ToString());
            Environment.ExitCode=1;
        } finally { Close(); }
    }
}
