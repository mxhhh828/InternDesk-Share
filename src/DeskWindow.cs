// 本机桌面视图。只有打包的主文档能通过父子进程私有管道调用投递台。
// 不启动 HTTP 服务。不允许在此窗口里导航到来源页面或运行外部脚本。
using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed partial class DeskWindow : Form {
    const string PublicName = "intern-desk.example";
    const string Origin = "https://" + PublicName + "/";
    const string MainDoc = Origin + "index.html";
    readonly WebView2 browser = new WebView2();
    double deskScale = 1.0;
    readonly StreamWriter output;
    readonly StreamReader input;
    readonly string baseDir = AppDomain.CurrentDomain.BaseDirectory;
    bool ending, ready;
    readonly bool displayTest = Array.IndexOf(Environment.GetCommandLineArgs(), "--display-test") >= 0;
    bool startTray = Array.IndexOf(Environment.GetCommandLineArgs(), "--tray") >= 0;
#if !DESIGN
    protected override bool ShowWithoutActivation { get { return displayTest || startTray; } }
#endif
    string countLabel="投递台 · 正在后台运行";
    string recentPing="reply";
    NotifyIcon tray;
    readonly System.Windows.Forms.Timer watchdog = new System.Windows.Forms.Timer();
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr which);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int code);
    [DllImport("kernel32.dll")] static extern bool GetNamedPipeServerProcessId(IntPtr pipe,out uint id);
    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(uint pid);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    void HandOff() {
        // Only pass the current foreground right to the parent that owns our
        // private stdin pipe. Nothing in a page can choose a process ID.
        try {
            uint parent;
            if(GetForegroundWindow()==Handle && GetNamedPipeServerProcessId(GetStdHandle(-10),out parent)
                && parent>0 && parent!=UInt32.MaxValue) AllowSetForegroundWindow(parent);
        } catch (EntryPointNotFoundException) {}
    }
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int k, ref int v, int bytes);

    [STAThread] static int Main() {
        try {
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { SetProcessDPIAware(); }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
            using (var window = new DeskWindow()) {
                Application.ThreadException += (s,e) => window.Stop(3);
                Application.Run(window);
            }
            return Environment.ExitCode;
        } catch { return 4; }
    }

    DeskWindow() {
        input = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
        output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
        Text = "投递台     ·     金融实习";
        BackColor = Color.FromArgb(246,246,248);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.None;
        var work = Screen.FromPoint(Cursor.Position).WorkingArea;
        float scale;
        using (var g = Graphics.FromHwnd(Handle)) scale = g.DpiX / 96.0f;
        Size = new Size(Math.Min((int)(1430*scale),work.Width),Math.Min((int)(924*scale),work.Height));
        MinimumSize = new Size(Math.Min((int)(870*scale),work.Width),Math.Min((int)(535*scale),work.Height));
        StartPosition=FormStartPosition.Manual;
        Location=new Point(work.X+(work.Width-Width)/2,work.Y+(work.Height-Height)/2);
        browser.Dock = DockStyle.Fill;
        browser.DefaultBackgroundColor = BackColor;
        browser.AllowExternalDrop = false;
        Controls.Add(browser);
#if DESIGN
        PreviewWindow();
#else
        if (displayTest) {
            ShowInTaskbar=false;
            Location=new Point(-26000,-26000);
            Opacity=0;
        } else if (work.Width/scale < 1320 || work.Height/scale < 840) WindowState = FormWindowState.Maximized;
        if(startTray && !displayTest) { ShowInTaskbar=false; Opacity=0; }
        int color = ColorTranslator.ToWin32(BackColor);
        try { DwmSetWindowAttribute(Handle,35,ref color,4); } catch {}
#endif
        watchdog.Interval = 24000;
        if (!displayTest) {
            try { Microsoft.Win32.SystemEvents.SessionSwitch += SessionChanged; } catch {}
        }
        watchdog.Tick += (s,e) => Stop(5);
        Shown += async (s,e) => await LoadDesk();
        FormClosing += (s,e) => {
            if (ending) return;
            if (e.CloseReason == CloseReason.WindowsShutDown || e.CloseReason == CloseReason.TaskManagerClosing) {
                Write("{\"system\":\"shutdown\"}");
                return;
            }
            e.Cancel = true;
            if (ready) Push("{\"event\":\"close-request\"}");
            else Write("{\"system\":\"close\"}");
        };
        FormClosed += (s,e) => {
            ending=true;
            try { Microsoft.Win32.SystemEvents.SessionSwitch -= SessionChanged; } catch {}
            watchdog.Dispose();
            if(tray!=null) { tray.Visible=false; tray.Dispose(); }
            browser.Dispose();
        };
    }

    void Stop(int code) {
        if (ending || IsDisposed) return;
        ending=true;
        Environment.ExitCode = code;
        Close();
    }

    void Write(string line) {
        if (ending) return;
        try { output.WriteLine(line); } catch { Stop(7); }
    }

    void RestoreDesk() {
        startTray=false;
        if(!displayTest) Opacity=1;
        Show();
        ShowInTaskbar = true;
        if(WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Normal;
        BringToFront(); Activate(); browser.Focus();
        if(tray!=null) tray.Visible=false;
    }

    void SessionChanged(object sender,Microsoft.Win32.SessionSwitchEventArgs e) {
        if(e.Reason == Microsoft.Win32.SessionSwitchReason.SessionLock ||
           e.Reason == Microsoft.Win32.SessionSwitchReason.ConsoleDisconnect ||
           e.Reason == Microsoft.Win32.SessionSwitchReason.RemoteDisconnect) {
            try { BeginInvoke(new Action(()=>Write("{\"system\":\"ai-lock\"}"))); } catch {}
        }
    }
    void ToTray() {
        Write("{\"system\":\"ai-lock\"}");
        EnsureTray();
        tray.Visible=true;
        Hide();
    }

    void MenuAction(string key) {
        RestoreDesk();
        Push("{\"event\":\"tray-action\",\"key\":\""+key+"\"}");
    }

    // 缩放用引擎的视口单位，媒体查询、滚动区域和按钮位置一起更新。
    void ApplyScale(string value) {
        switch(value) {
            case "\"scale-90\"": deskScale=.90; break;
            case "\"scale-95\"": deskScale=.95; break;
            case "\"scale-100\"": deskScale=1; break;
            case "\"scale-105\"": deskScale=1.05; break;
            case "\"scale-110\"": deskScale=1.10; break;
            case "\"scale-120\"": deskScale=1.20; break;
            default: return;
        }
        if (Math.Abs(browser.ZoomFactor-deskScale)>.0001) browser.ZoomFactor=deskScale;
    }

    void SetCount(string text) {
        var a=text.Split(' ');
        if (a.Length!=3) return;
        countLabel="投递台 · 回信 "+a[0]+" · 跟进 "+a[1]+(a[2]=="1"?" · 已暂停投递":"");
        if(countLabel.Length>62) countLabel="投递台 · 查看最新进度";
        if(tray!=null)tray.Text=countLabel;
    }

    void InspectionReady() {
#if !DESIGN
        // Only for a check started from this window. No roster names, count
        // or message snippets on the lock screen, no stealing user focus.
        if (displayTest || ending || (Visible && ContainsFocus && WindowState!=FormWindowState.Minimized)) return;
        EnsureTray();
        recentPing="wx";
        tray.Visible=true;
        tray.ShowBalloonTip(6500,"投递台","本次微信检查已结束，点击返回投递台查看结果。",ToolTipIcon.Info);
#endif
    }

    void Pop(string text) {
        var a=text.Split(' ');
        if(a.Length!=2) return;
        int n=0;
        if(!int.TryParse(a[1],out n) || n<=0)return;
        recentPing=a[0]=="agenda"?"agenda":"reply";
#if !DESIGN
        if(Visible && ContainsFocus && WindowState!=FormWindowState.Minimized)return;
        EnsureTray();
        tray.Visible=true;
        var hint=recentPing=="agenda"?" 项跟进已到提醒时间，点击查看日程。":" 条新回信线索，点击查看。";
        tray.ShowBalloonTip(7000,"投递台",n.ToString()+hint,ToolTipIcon.Info);
#endif
    }

    void EnsureTray() {
        if(tray==null) {
            var menu=new ContextMenuStrip();
            menu.Items.Add("打开投递台",null,(s,e)=>RestoreDesk());
            menu.Items.Add("今日安排",null,(s,e)=>MenuAction("workday"));
            menu.Items.Add("AI 助手",null,(s,e)=>MenuAction("assistant"));
            menu.Items.Add("微信收件台",null,(s,e)=>MenuAction("wx"));
            menu.Items.Add("补充 JD",null,(s,e)=>MenuAction("add"));
            menu.Items.Add("回信待办",null,(s,e)=>MenuAction("reply"));
            menu.Items.Add("跟进日程",null,(s,e)=>MenuAction("agenda"));
            menu.Items.Add("投递安排",null,(s,e)=>MenuAction("plan"));
            menu.Items.Add("今日交接",null,(s,e)=>MenuAction("handover"));
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("准备退出",null,(s,e)=>{RestoreDesk();Push("{\"event\":\"close-request\"}");});
            tray=new NotifyIcon {Icon=Icon,Text=countLabel,ContextMenuStrip=menu};
            tray.BalloonTipClicked+=(s,e)=>{ if(recentPing=="wx")RestoreDesk(); else MenuAction(recentPing); };
            tray.MouseClick+=(s,e)=>{if(e.Button==MouseButtons.Left)RestoreDesk();};
        }
    }

    void Push(string line) {
        if (ending || !ready || browser.CoreWebView2.Source != MainDoc) return;
        try { browser.CoreWebView2.PostWebMessageAsJson(line); } catch { Stop(8); }
    }

    void ReadPipe() {
        try {
            string raw;
            while ((raw=input.ReadLine())!=null && !ending) {
                var message = raw;
                BeginInvoke(new Action(()=> {
                    if (ending) return;
                    if (message=="!exit") Stop(0);
                    else if (message=="!focus") RestoreDesk();
                    else if (message=="!tray") ToTray();
                    else if (message.StartsWith("!badge ")) SetCount(message.Substring(7));
                    else if (message.StartsWith("!ping ")) Pop(message.Substring(6));
                    else if (message=="!wx-ready") InspectionReady();
                    else if (message=="!loaded") {
                        watchdog.Stop();
                        if(startTray) { startTray=false; ToTray(); }
                    }
                    else if (message=="!classic") Stop(9);
#if DESIGN
                    else if (message.StartsWith("!preview ")) TakePreview(message.Substring(9));
#endif
                    else Push(message);
                }));
            }
        } catch {}
        try { BeginInvoke(new Action(()=>Stop(0))); } catch {}
    }

    async Task LoadDesk() {
        watchdog.Start();
        try {
            string assets = Path.GetFullPath(Path.Combine(baseDir, @"..\studio"));
            string profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"InternDesk","Display");
#if DESIGN
            assets=Path.GetFullPath(Path.Combine(baseDir, @"..\..\src\studio"));
            profile=Path.Combine(baseDir,"..","design-profile");
#endif
            if (!File.Exists(Path.Combine(assets,"index.html"))) { Stop(6); return; }
            var env=await CoreWebView2Environment.CreateAsync(null,profile);
            var options=env.CreateCoreWebView2ControllerOptions();
            options.IsInPrivateModeEnabled=true;
            await browser.EnsureCoreWebView2Async(env,options);
            var core=browser.CoreWebView2;
            var settings=core.Settings;
            settings.IsWebMessageEnabled=true;
            settings.AreHostObjectsAllowed=false;
            settings.IsStatusBarEnabled=false;
            settings.AreDevToolsEnabled=false;
            settings.AreDefaultContextMenusEnabled=false;
            settings.IsBuiltInErrorPageEnabled=false;
            settings.AreBrowserAcceleratorKeysEnabled=false;
            settings.AreDefaultScriptDialogsEnabled=false;
            settings.IsGeneralAutofillEnabled=false;
            settings.IsPasswordAutosaveEnabled=false;
            settings.IsSwipeNavigationEnabled=false;
            core.SetVirtualHostNameToFolderMapping(PublicName,assets,CoreWebView2HostResourceAccessKind.Deny);
            core.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
            core.WebResourceRequested+=(s,e)=>{
                if(!e.Request.Uri.StartsWith(Origin,StringComparison.Ordinal))
                    e.Response=env.CreateWebResourceResponse(null,403,"Unavailable","Content-Length: 0");
            };
            core.NavigationStarting+=(s,e)=>{ if(e.Uri!=MainDoc || ready) e.Cancel=true; };
            core.FrameNavigationStarting+=(s,e)=>{ e.Cancel=true; };
            core.NavigationCompleted+=(s,e)=>{
                if(!e.IsSuccess && !ready) { Stop(10); return; }
                if(core.Source==MainDoc) ready=true;
            };
            core.NewWindowRequested+=(s,e)=>{ e.Handled=true; };
            core.DownloadStarting+=(s,e)=>{ e.Cancel=true; };
            core.PermissionRequested+=(s,e)=>{ e.State=CoreWebView2PermissionState.Deny; };
            core.ProcessFailed+=(s,e)=>{
                if(e.ProcessFailedKind==CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                   e.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited)
                     Stop(11);
            };
            core.WebMessageReceived+=(s,e)=>{
                if(e.Source!=MainDoc || core.Source!=MainDoc || ending) return;
                var line=e.WebMessageAsJson;
                if(displayTest) {
                    BeginInvoke(new Action(()=>Stop(line.Contains("\"op\":\"view\"") ? 0 : 15)));
                    return;
                }
                if(line.StartsWith("\"scale-",StringComparison.Ordinal)) { ApplyScale(line); return; }
                if(line.Length>16777216 || line.IndexOfAny(new[]{'\n','\r'})>=0 || !line.StartsWith("{")) return;
                if(line.Length<640 && line.Contains("\"op\":\"wx-watch-run\"") &&
                    (line.Contains("\"mode\":\"all\"")||line.Contains("\"mode\":\"one\"")||line.Contains("\"mode\":\"discover\""))) HandOff();
                ready=true;
                Write(line);
            };
            if(!displayTest) new Thread(ReadPipe) { IsBackground=true }.Start();
            core.Navigate(MainDoc);
        } catch(Exception e) {
#if DESIGN
            Write("{\"failure\":\""+e.GetType().Name+"\"}");
#else
            GC.KeepAlive(e);
#endif
            Stop(12);
        }
    }
}
