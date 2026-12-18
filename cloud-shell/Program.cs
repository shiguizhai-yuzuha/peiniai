using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class MainForm : Form
{
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool UnregisterHotKey(IntPtr hWnd, int id);
    const int WM_HOTKEY = 0x0312;
    const int HOTKEY_ID = 0x1001;
    const uint MOD_ALT = 0x0001;
    const uint MOD_NOREPEAT = 0x4000;
    const uint VK_RETURN = 0x0D;

    const string URL = "https://endfield.hypergryph.com/cloud";
    const string PROFILE = @"D:\游戏\云终末地\wv2-profile";

    WebView2 wv;
    bool fullscreen = false;
    Rectangle normalBounds;
    FormWindowState normalState;

    public MainForm()
    {
        Text = "云·终末地";
        Width = 1600;
        Height = 900;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(18, 18, 17);

        wv = new WebView2();
        wv.Dock = DockStyle.Fill;
        var props = new CoreWebView2CreationProperties();
        props.UserDataFolder = PROFILE;
        wv.CreationProperties = props;
        Controls.Add(wv);

        Load += async (s, e) =>
        {
            try
            {
                await wv.EnsureCoreWebView2Async(null);
                wv.CoreWebView2.Settings.IsStatusBarEnabled = false;
                wv.CoreWebView2.Navigate(URL);
            }
            catch (Exception ex)
            {
                MessageBox.Show("引擎启动失败：" + ex.Message);
            }
        };
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        RegisterHotKey(this.Handle, HOTKEY_ID, MOD_ALT | MOD_NOREPEAT, VK_RETURN);
    }

    protected override void OnHandleDestroyed(EventArgs e)
    {
        UnregisterHotKey(this.Handle, HOTKEY_ID);
        base.OnHandleDestroyed(e);
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == WM_HOTKEY && m.WParam.ToInt32() == HOTKEY_ID)
        {
            ToggleFullscreen();
            return;
        }
        base.WndProc(ref m);
    }

    void ToggleFullscreen()
    {
        if (!fullscreen)
        {
            normalBounds = Bounds;
            normalState = WindowState;
            WindowState = FormWindowState.Normal;
            FormBorderStyle = FormBorderStyle.None;
            Bounds = Screen.FromControl(this).Bounds;
            fullscreen = true;
        }
        else
        {
            FormBorderStyle = FormBorderStyle.Sizable;
            Bounds = normalBounds;
            WindowState = normalState;
            fullscreen = false;
        }
    }
}

static class Program
{
    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new MainForm());
    }
}
