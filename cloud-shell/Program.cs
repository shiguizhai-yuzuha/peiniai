using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Reflection.AssemblyTitle("云·终末地 WebView2 壳")]
[assembly: System.Reflection.AssemblyProduct("云·终末地 WebView2 壳")]
[assembly: System.Reflection.AssemblyVersion("1.1.0.0")]
[assembly: System.Reflection.AssemblyFileVersion("1.1.0.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("1.1.0")]

class MainForm : Form
{
    const string APP_NAME = "云·终末地";
    const string APP_VERSION = "1.1.0";
    const string URL = "https://endfield.hypergryph.com/cloud";
    const int BASE_W = 1600;
    const int BASE_H = 900;

    [DllImport("kernel32.dll")]
    static extern uint SetThreadExecutionState(uint esFlags);
    const uint ES_CONTINUOUS = 0x80000000;
    const uint ES_SYSTEM_REQUIRED = 0x00000001;
    const uint ES_DISPLAY_REQUIRED = 0x00000002;

    readonly string baseDir;
    string profileDir;
    readonly string settingsPath;
    readonly string logPath;
    readonly object logLock = new object();
    readonly System.Windows.Forms.Timer autoRetryTimer;
    readonly System.Windows.Forms.Timer recoverTimer;
    readonly System.Windows.Forms.Timer altEnterTimer;

    WebView2 wv;
    bool closing = false;
    bool fullscreen = false;
    bool startFullscreen = false;
    bool startMaximized = false;
    bool altEnterHeld = false;
    bool showingError = false;
    bool navigatingErrorPage = false;
    bool hasLoadedOnce = false;
    bool awake = false;
    int autoRetryCount = 0;
    Rectangle normalBounds;
    FormWindowState normalState = FormWindowState.Normal;
    bool muted = false;
    bool stayAwake = true;
    bool topMostSetting = false;
    readonly List<DateTime> recoverTimes = new List<DateTime>();

    public MainForm()
    {
        baseDir = Path.GetDirectoryName(Application.ExecutablePath);
        profileDir = Path.Combine(baseDir, "wv2-profile");
        settingsPath = Path.Combine(baseDir, "settings.ini");
        logPath = Path.Combine(baseDir, "error.log");

        Text = APP_NAME + " v" + APP_VERSION;
        BackColor = Color.FromArgb(18, 18, 17);
        StartPosition = FormStartPosition.CenterScreen;
        Width = BASE_W;
        Height = BASE_H;

        autoRetryTimer = new System.Windows.Forms.Timer();
        autoRetryTimer.Interval = 3000;
        autoRetryTimer.Tick += delegate
        {
            autoRetryTimer.Stop();
            if (!closing && !showingError) NavigateHome();
        };

        recoverTimer = new System.Windows.Forms.Timer();
        recoverTimer.Interval = 1500;
        recoverTimer.Tick += delegate
        {
            recoverTimer.Stop();
            RecoverFromRenderExit();
        };

        altEnterTimer = new System.Windows.Forms.Timer();
        altEnterTimer.Interval = 800;
        altEnterTimer.Tick += delegate
        {
            altEnterTimer.Stop();
            altEnterHeld = false;
        };

        LoadSettings();

        Load += delegate { InitializeWebViewAsync(); };
        Shown += delegate { if (startFullscreen) SetFullscreen(true); };
    }

    void Log(string msg)
    {
        try
        {
            lock (logLock)
            {
                if (File.Exists(logPath))
                {
                    FileInfo fi = new FileInfo(logPath);
                    if (fi.Length > 1024 * 1024)
                    {
                        string old = logPath + ".old";
                        try
                        {
                            if (File.Exists(old)) File.Delete(old);
                            File.Move(logPath, old);
                        }
                        catch { }
                    }
                }
                File.AppendAllText(logPath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + msg + Environment.NewLine, new UTF8Encoding(false));
            }
        }
        catch { }
    }

    void LoadSettings()
    {
        int x = 0, y = 0, w = BASE_W, h = BASE_H;
        bool positionSaved = false;
        try
        {
            if (File.Exists(settingsPath))
            {
                foreach (string raw in File.ReadAllLines(settingsPath))
                {
                    string line = raw.Trim();
                    if (line.Length == 0 || line[0] == '#' || line[0] == ';') continue;
                    int eq = line.IndexOf('=');
                    if (eq <= 0) continue;
                    string k = line.Substring(0, eq).Trim().ToLowerInvariant();
                    string v = line.Substring(eq + 1).Trim();
                    int iv;
                    bool bv;
                    if (k == "x" && int.TryParse(v, out iv)) { x = iv; positionSaved = true; }
                    else if (k == "y" && int.TryParse(v, out iv)) { y = iv; }
                    else if (k == "width" && int.TryParse(v, out iv)) w = iv;
                    else if (k == "height" && int.TryParse(v, out iv)) h = iv;
                    else if (k == "maximized" && bool.TryParse(v, out bv)) startMaximized = bv;
                    else if (k == "fullscreen" && bool.TryParse(v, out bv)) startFullscreen = bv;
                    else if (k == "topmost" && bool.TryParse(v, out bv)) topMostSetting = bv;
                    else if (k == "muted" && bool.TryParse(v, out bv)) muted = bv;
                    else if (k == "stayawake" && bool.TryParse(v, out bv)) stayAwake = bv;
                }
            }
        }
        catch (Exception ex) { Log("LoadSettings: " + ex.Message); }

        if (w < 480) { w = BASE_W; positionSaved = false; }
        if (h < 320) { h = BASE_H; positionSaved = false; }

        Rectangle rect = new Rectangle(x, y, w, h);
        bool visible = false;
        foreach (Screen sc in Screen.AllScreens)
        {
            if (sc.WorkingArea.IntersectsWith(rect)) { visible = true; break; }
        }
        if (!positionSaved || !visible)
        {
            Rectangle wa = Screen.PrimaryScreen.WorkingArea;
            w = Math.Min(w, wa.Width);
            h = Math.Min(h, wa.Height);
            x = wa.Left + Math.Max(0, (wa.Width - w) / 2);
            y = wa.Top + Math.Max(0, (wa.Height - h) / 2);
        }

        Screen target = Screen.FromRectangle(new Rectangle(x, y, w, h));
        Rectangle tava = target.WorkingArea;
        if (w > tava.Width) w = tava.Width;
        if (h > tava.Height) h = tava.Height;
        if (x + w > tava.Right) x = tava.Right - w;
        if (y + h > tava.Bottom) y = tava.Bottom - h;
        if (x < tava.Left) x = tava.Left;
        if (y < tava.Top) y = tava.Top;

        StartPosition = FormStartPosition.Manual;
        Bounds = new Rectangle(x, y, w, h);
        TopMost = topMostSetting;
        if (startMaximized) WindowState = FormWindowState.Maximized;
    }

    void SaveSettings()
    {
        try
        {
            Rectangle r = Bounds;
            FormWindowState ws = WindowState;
            if (fullscreen)
            {
                r = normalBounds;
                ws = normalState;
            }
            else if (WindowState != FormWindowState.Normal)
            {
                r = RestoreBounds;
            }
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("# " + APP_NAME + " WebView2 壳 " + APP_VERSION);
            sb.AppendLine("X=" + r.X);
            sb.AppendLine("Y=" + r.Y);
            sb.AppendLine("Width=" + r.Width);
            sb.AppendLine("Height=" + r.Height);
            sb.AppendLine("Maximized=" + (ws == FormWindowState.Maximized ? "True" : "False"));
            sb.AppendLine("Fullscreen=" + (fullscreen ? "True" : "False"));
            sb.AppendLine("TopMost=" + (TopMost ? "True" : "False"));
            sb.AppendLine("Muted=" + (muted ? "True" : "False"));
            sb.AppendLine("StayAwake=" + (stayAwake ? "True" : "False"));
            File.WriteAllText(settingsPath, sb.ToString(), new UTF8Encoding(false));
        }
        catch (Exception ex) { Log("SaveSettings: " + ex.Message); }
    }

    string SafeRuntimeVersion()
    {
        try { return CoreWebView2Environment.GetAvailableBrowserVersionString(); }
        catch { return "unknown"; }
    }

    async void InitializeWebViewAsync()
    {
        if (closing) return;
        try
        {
            try { Directory.CreateDirectory(profileDir); }
            catch (Exception ex)
            {
                Log("Profile dir failed: " + ex.Message);
                string alt = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CloudEndfieldShell", "wv2-profile");
                try { Directory.CreateDirectory(alt); profileDir = alt; Log("Fallback profile: " + alt); }
                catch (Exception ex2) { Log("Fallback profile failed: " + ex2.Message); }
            }

            Stopwatch sw = Stopwatch.StartNew();
            wv = new WebView2();
            wv.Dock = DockStyle.Fill;
            try { wv.DefaultBackgroundColor = Color.FromArgb(18, 18, 17); } catch { }
            CoreWebView2CreationProperties props = new CoreWebView2CreationProperties();
            props.UserDataFolder = profileDir;
            wv.CreationProperties = props;
            wv.KeyDown += WvKeyDown;
            wv.KeyUp += WvKeyUp;
            Controls.Add(wv);
            wv.BringToFront();

            await wv.EnsureCoreWebView2Async(null);
            if (closing || IsDisposed || wv == null) return;
            CoreWebView2 core = wv.CoreWebView2;
            if (core == null) return;
            core.Settings.IsStatusBarEnabled = false;
            try { core.IsMuted = muted; } catch { }
            core.NavigationCompleted += OnNavigationCompleted;
            core.WebMessageReceived += OnWebMessageReceived;
            core.ProcessFailed += OnProcessFailed;
            Log("WebView2 ready in " + sw.ElapsedMilliseconds + " ms; runtime=" + SafeRuntimeVersion());
            NavigateHome();
        }
        catch (Exception ex)
        {
            Log("Init failed: " + ex.ToString());
            if (!closing)
            {
                MessageBox.Show("WebView2 启动失败。\n\n" + ex.Message + "\n\n如果未安装 WebView2 Runtime，请到：\nhttps://developer.microsoft.com/microsoft-edge/webview2/", APP_NAME, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }

    void NavigateHome()
    {
        try
        {
            if (wv == null || wv.CoreWebView2 == null) return;
            showingError = false;
            navigatingErrorPage = false;
            autoRetryCount = 0;
            wv.CoreWebView2.Navigate(URL);
        }
        catch (Exception ex) { Log("Navigate: " + ex.Message); }
    }

    void RetryOrReload()
    {
        try
        {
            if (showingError) { NavigateHome(); }
            else if (wv != null && wv.CoreWebView2 != null) { wv.CoreWebView2.Reload(); }
        }
        catch (Exception ex) { Log("Reload: " + ex.Message); }
    }

    void OnNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
    {
        if (closing) return;
        if (navigatingErrorPage)
        {
            navigatingErrorPage = false;
            showingError = true;
            return;
        }
        if (e.IsSuccess)
        {
            hasLoadedOnce = true;
            autoRetryCount = 0;
            showingError = false;
            return;
        }
        CoreWebView2WebErrorStatus st = e.WebErrorStatus;
        if (st == CoreWebView2WebErrorStatus.OperationCanceled) return;
        Log("Navigation failed: " + st + " http=" + e.HttpStatusCode);

        bool network = st == CoreWebView2WebErrorStatus.HostNameNotResolved
            || st == CoreWebView2WebErrorStatus.CannotConnect
            || st == CoreWebView2WebErrorStatus.Disconnected
            || st == CoreWebView2WebErrorStatus.ServerUnreachable
            || st == CoreWebView2WebErrorStatus.Timeout
            || st == CoreWebView2WebErrorStatus.ConnectionAborted
            || st == CoreWebView2WebErrorStatus.ConnectionReset;

        if (network && !hasLoadedOnce && autoRetryCount < 1)
        {
            autoRetryCount++;
            Log("auto-retry scheduled");
            autoRetryTimer.Stop();
            autoRetryTimer.Start();
            return;
        }
        ShowErrorPage(st.ToString());
    }

    void ShowErrorPage(string detail)
    {
        try
        {
            if (wv == null || wv.CoreWebView2 == null) return;
            showingError = true;
            navigatingErrorPage = true;
            string safe = System.Net.WebUtility.HtmlEncode(detail);
            string html = @"<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>加载失败</title><style>html,body{height:100%;margin:0;background:#121211;color:#e8e4d8;font-family:'Microsoft YaHei UI','Segoe UI',sans-serif}#wrap{height:100%;display:flex;align-items:center;justify-content:center;text-align:center}.tag{color:#f2f013;letter-spacing:.35em;font-size:12px;margin-bottom:18px}h1{font-size:22px;font-weight:600;margin:0 0 10px}p{color:#9a978d;font-size:13px;line-height:1.8;margin:0 0 22px}button{background:#f2f013;border:0;color:#121211;font-weight:700;padding:10px 26px;border-radius:2px;cursor:pointer;font-size:14px}button:hover{filter:brightness(1.1)}code{color:#b9b4a4}</style></head><body><div id='wrap'><div><div class='tag'>CONNECTION LOST</div><h1>云·终末地 加载失败</h1><p>网络没连上，或者服务器暂时不可用。<br>可以按 <code>F5</code> 重试，或点下面的按钮。</p><button id='retry'>重 试</button><p style='margin-top:18px;font-size:11px;color:#56534b'>" + safe + @"</p></div></div><script>document.getElementById('retry').addEventListener('click',function(){window.chrome.webview.postMessage('retry');});</script></body></html>";
            wv.CoreWebView2.NavigateToString(html);
        }
        catch (Exception ex) { Log("ShowErrorPage: " + ex.Message); }
    }

    void OnWebMessageReceived(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        try
        {
            string m = e.TryGetWebMessageAsString();
            if (m == "retry") NavigateHome();
        }
        catch { }
    }

    bool AllowRecovery()
    {
        DateTime now = DateTime.UtcNow;
        recoverTimes.RemoveAll(delegate(DateTime t) { return (now - t).TotalSeconds > 60.0; });
        if (recoverTimes.Count >= 2) return false;
        recoverTimes.Add(now);
        return true;
    }

    void OnProcessFailed(object sender, CoreWebView2ProcessFailedEventArgs e)
    {
        if (closing) return;
        Log("ProcessFailed: " + e.ProcessFailedKind);
        try
        {
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
            {
                if (AllowRecovery()) { recoverTimer.Stop(); recoverTimer.Start(); }
                else ShowErrorPage("渲染进程反复退出");
            }
            else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited)
            {
                if (AllowRecovery()) BeginInvoke(new Action(RebuildAfterBrowserExit));
                else ShowErrorPage("浏览器进程退出");
            }
            else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessUnresponsive)
            {
                Log("render unresponsive; waiting");
            }
            else
            {
                Log("other process failed: " + e.ProcessFailedKind);
            }
        }
        catch (Exception ex) { Log("ProcessFailed handler: " + ex.Message); }
    }

    void RecoverFromRenderExit()
    {
        if (closing) return;
        try
        {
            if (showingError) { NavigateHome(); }
            else if (wv != null && wv.CoreWebView2 != null)
            {
                Log("Reload after render exit");
                wv.CoreWebView2.Reload();
            }
        }
        catch (Exception ex) { Log("Recover: " + ex.Message); }
    }

    void RebuildAfterBrowserExit()
    {
        if (closing) return;
        try
        {
            Log("Rebuilding WebView2 after browser process exit");
            if (wv != null)
            {
                try { Controls.Remove(wv); } catch { }
                try { wv.Dispose(); } catch { }
                wv = null;
            }
        }
        catch { }
        InitializeWebViewAsync();
    }

    void WvKeyDown(object sender, KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Enter && e.Alt && !e.Control && !e.Shift)
        {
            e.Handled = true;
            e.SuppressKeyPress = true;
            if (!altEnterHeld)
            {
                altEnterHeld = true;
                altEnterTimer.Stop();
                altEnterTimer.Start();
                BeginInvoke(new Action(delegate { SetFullscreen(!fullscreen); }));
            }
            return;
        }
        if (e.KeyCode == Keys.F5)
        {
            e.Handled = true;
            e.SuppressKeyPress = true;
            BeginInvoke(new Action(RetryOrReload));
            return;
        }
        if (e.Control && e.Shift && e.KeyCode == Keys.M)
        {
            e.Handled = true;
            e.SuppressKeyPress = true;
            BeginInvoke(new Action(ToggleMute));
            return;
        }
        if (e.Control && e.Shift && e.KeyCode == Keys.T)
        {
            e.Handled = true;
            e.SuppressKeyPress = true;
            BeginInvoke(new Action(ToggleTopMost));
        }
    }

    void WvKeyUp(object sender, KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Enter || e.KeyCode == Keys.Menu)
        {
            altEnterHeld = false;
            altEnterTimer.Stop();
        }
    }

    void ToggleMute()
    {
        try
        {
            if (wv != null && wv.CoreWebView2 != null)
            {
                muted = !muted;
                wv.CoreWebView2.IsMuted = muted;
                Log("Muted=" + muted);
            }
        }
        catch (Exception ex) { Log("Mute: " + ex.Message); }
    }

    void ToggleTopMost()
    {
        try
        {
            TopMost = !TopMost;
            topMostSetting = TopMost;
            Log("TopMost=" + TopMost);
        }
        catch { }
    }

    void SetFullscreen(bool on)
    {
        if (on == fullscreen) return;
        try
        {
            if (on)
            {
                normalState = WindowState;
                normalBounds = (WindowState == FormWindowState.Normal) ? Bounds : RestoreBounds;
                Screen scr = Screen.FromRectangle(normalBounds);
                WindowState = FormWindowState.Normal;
                FormBorderStyle = FormBorderStyle.None;
                Bounds = scr.Bounds;
                fullscreen = true;
            }
            else
            {
                FormBorderStyle = FormBorderStyle.Sizable;
                WindowState = FormWindowState.Normal;
                Bounds = normalBounds;
                if (normalState == FormWindowState.Maximized) WindowState = FormWindowState.Maximized;
                fullscreen = false;
            }
            if (wv != null) { try { wv.Focus(); } catch { } }
        }
        catch (Exception ex) { Log("Fullscreen: " + ex.Message); }
    }

    void SetAwake(bool on)
    {
        try
        {
            if (on && !stayAwake) on = false;
            if (on == awake) return;
            awake = on;
            if (on) SetThreadExecutionState(ES_CONTINUOUS | ES_DISPLAY_REQUIRED | ES_SYSTEM_REQUIRED);
            else SetThreadExecutionState(ES_CONTINUOUS);
        }
        catch { }
    }

    protected override void OnActivated(EventArgs e)
    {
        base.OnActivated(e);
        SetAwake(true);
    }

    protected override void OnDeactivate(EventArgs e)
    {
        base.OnDeactivate(e);
        SetAwake(false);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        closing = true;
        try { autoRetryTimer.Stop(); recoverTimer.Stop(); altEnterTimer.Stop(); } catch { }
        SaveSettings();
        SetAwake(false);
        if (wv != null) { try { wv.Dispose(); } catch { } }
        base.OnFormClosing(e);
    }
}

static class Program
{
    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);

    [STAThread]
    static void Main()
    {
        bool created;
        Mutex mutex = new Mutex(true, "Local\\CloudEndfieldShell_v1", out created);
        if (!created)
        {
            ActivateExisting();
            return;
        }
        try
        {
            try { Environment.SetEnvironmentVariable("WEBVIEW2_DEFAULT_BACKGROUND_COLOR", "FF121211"); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
        }
        finally
        {
            try { mutex.ReleaseMutex(); } catch { }
            try { mutex.Dispose(); } catch { }
        }
    }

    static void ActivateExisting()
    {
        try
        {
            string name = Path.GetFileNameWithoutExtension(Application.ExecutablePath);
            Process[] procs = Process.GetProcessesByName(name);
            int self = Process.GetCurrentProcess().Id;
            foreach (Process p in procs)
            {
                if (p.Id == self) continue;
                try { p.Refresh(); } catch { }
                IntPtr h = p.MainWindowHandle;
                if (h != IntPtr.Zero)
                {
                    ShowWindow(h, 9);
                    SetForegroundWindow(h);
                    return;
                }
            }
        }
        catch { }
        MessageBox.Show("云·终末地 已在运行。", "云·终末地", MessageBoxButtons.OK, MessageBoxIcon.Information);
    }
}
