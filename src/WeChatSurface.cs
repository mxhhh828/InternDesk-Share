// One-shot adapter for verified subscription articles and returning from a
// just-opened recruitment tab in the foreground WeChat reader. No keyboard,
// mouse, clipboard, messaging or generic element invocation interface.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;
#if WGC
using System.Runtime.InteropServices.WindowsRuntime;
using Windows.Graphics.Capture;
using Windows.Graphics.DirectX;
using Windows.Graphics.DirectX.Direct3D11;
using Windows.Graphics.Imaging;
#endif

public static class WeChatSurface {
#if SURFACE_TEST
    internal static IntPtr[] FixtureHandles=new IntPtr[0];
    internal static readonly HashSet<IntPtr> FixtureReaders=new HashSet<IntPtr>();
#endif
    [StructLayout(LayoutKind.Sequential)] private struct Rect { public int left,top,right,bottom; }
    [StructLayout(LayoutKind.Sequential)] private struct Pt { public int x,y; }
    [StructLayout(LayoutKind.Sequential)] private struct LastInput { public uint size,tick; }
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    private struct TrustFile {
        public uint size;
        [MarshalAs(UnmanagedType.LPWStr)] public string path;
        public IntPtr file,subject;
    }
    [StructLayout(LayoutKind.Sequential)] private struct TrustData {
        public uint size;
        public IntPtr policy,sip;
        public uint ui,revoke,choice;
        public IntPtr file;
        public uint action;
        public IntPtr state,url;
        public uint flags,context;
        public IntPtr signature;
    }
    private delegate bool EnumFn(IntPtr h,IntPtr p);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumFn callback, IntPtr data);
    [DllImport("user32.dll")] private static extern IntPtr GetShellWindow();
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern IntPtr FindWindow(string cls,string name);
    [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent,EnumFn callback, IntPtr data);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] private static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] private static extern IntPtr OpenInputDesktop(uint flags,bool inherit,uint access);
    [DllImport("user32.dll")] private static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    private static extern bool GetUserObjectInformation(IntPtr h,int index,StringBuilder data,int bytes,out int needed);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr h,uint cmd);
    [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr h,uint flag);
    [DllImport("user32.dll",EntryPoint="GetWindowLongW")] private static extern int GetWindowLong(IntPtr h,int n);
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr h,out Rect r);
    [DllImport("user32.dll")] private static extern bool ClientToScreen(IntPtr h,ref Pt point);
    [DllImport("user32.dll")] private static extern bool GetLastInputInfo(ref LastInput data);
    [DllImport("user32.dll")] private static extern bool SetProcessDpiAwarenessContext(IntPtr mode);
    [DllImport("user32.dll")] private static extern bool SetProcessDPIAware();
    [DllImport("shcore.dll")] private static extern int SetProcessDpiAwareness(int mode);
    [DllImport("user32.dll")] private static extern uint GetDpiForWindow(IntPtr h);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr h,StringBuilder text,int cap);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetWindowTextLength(IntPtr h);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetWindowText(IntPtr h,StringBuilder text,int cap);
    [DllImport("user32.dll")] private static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
    [DllImport("dwmapi.dll")] private static extern int DwmGetWindowAttribute(IntPtr h,uint n,out int value,int bytes);
    [DllImport("kernel32.dll")] private static extern IntPtr OpenProcess(uint access,bool inherit,uint pid);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] private static extern bool QueryFullProcessImageName(IntPtr p,uint flags,StringBuilder name,ref int size);
    [DllImport("wintrust.dll",ExactSpelling=true)] private static extern int WinVerifyTrust(IntPtr owner,ref Guid action,ref TrustData data);

    public sealed class Surface {
        public long hwnd;
        public int pid,x,y,width,height,dpi;
        public double zoom;
        public bool foreground,minimized;
        public string className;
        internal bool reader,feed;
        internal Surface searchOwner;
        internal IntPtr H { get { return new IntPtr(hwnd); } }
    }
    public sealed class Status {
        public bool ok;
        public string reason;
        public Surface main;
        public List<Surface> readers=new List<Surface>();
        public List<Surface> feeds=new List<Surface>();
        public List<Surface> searches=new List<Surface>();
        public long idleMs;
    }
    private sealed class Rejected : Exception {
        internal readonly string reason;
        internal Rejected(string code):base(code){reason=code;}
    }
    private static object Failure(string reason){return new {ok=false,reason=reason};}
    private static readonly Regex MainClasses=new Regex(
        @"^(?:mmui::[A-Za-z0-9_:]*Main[A-Za-z0-9_:]*|(?:MMUI)?RenderSubWindow(?:HW|HWND)?|(?:WeChat|Weixin)Main(?:Window|Wnd)(?:ForPC)?)$",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex Auxiliary=new Regex(
        @"login|popup|tooltip|dialog|toast|shadow|menu|history|floating|chatwindow|chatwnd|searchwindow|preview|screenlock|^#",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex Renderer=new Regex(
        @"RenderSubWindow|RenderWidgetHost|Intermediate D3D Window",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex QtClass=new Regex(
        @"^Qt[0-9]{1,10}QWindow[A-Za-z0-9_]*$",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    internal static void DpiAware(){
        try {if(SetProcessDpiAwarenessContext(new IntPtr(-4)))return;} catch(EntryPointNotFoundException){}
        try {if(SetProcessDpiAwareness(2)==0)return;}catch(EntryPointNotFoundException){}catch(DllNotFoundException){}
        SetProcessDPIAware();
    }
    private static long Idle(){
#if SURFACE_TEST
        return -1;
#else
        var data=new LastInput{size=(uint)Marshal.SizeOf(typeof(LastInput))};
        return GetLastInputInfo(ref data)?(long)unchecked((uint)Environment.TickCount-data.tick):-1;
#endif
    }
    private static bool Foreground(IntPtr h){
#if SURFACE_TEST
        return false;
#else
        return GetForegroundWindow()==h;
#endif
    }
    private static string ClassName(IntPtr h){
        var b=new StringBuilder(256);
        return GetClassName(h,b,b.Capacity)>0?b.ToString():"";
    }
    private static bool MainTitle(IntPtr h){
        int n=GetWindowTextLength(h);
        if(n!=2 && n!=6)return false;
        var b=new StringBuilder(8);
        if(GetWindowText(h,b,b.Capacity)!=n)return false;
        string title=b.ToString();
        return title=="微信"||title=="WeChat"||title=="Weixin";
    }
    private static bool FeedTitle(IntPtr h){
        int n=GetWindowTextLength(h);
        if(n!=3&&n!=5)return false;
        var b=new StringBuilder(8);
        if(GetWindowText(h,b,b.Capacity)!=n)return false;
        return b.ToString()=="公众号"||b.ToString()=="订阅号消息";
    }
    private static bool VisibleTop(IntPtr h){
        int hidden;
        return IsWindowVisible(h)&&GetAncestor(h,2)==h&&(GetWindowLong(h,-16)&0x40000000)==0&&
            (DwmGetWindowAttribute(h,14,out hidden,4)!=0||hidden==0);
    }
    private static bool Independent(IntPtr h){
        return GetWindow(h,4)==IntPtr.Zero&&(GetWindowLong(h,-20)&0x80)==0;
    }
    private static bool SameProcessOwner(IntPtr h,uint pid){
        IntPtr owner=GetWindow(h,4);
        uint ownerPid;
        return owner==IntPtr.Zero||(GetWindowThreadProcessId(owner,out ownerPid)!=0&&ownerPid==pid);
    }
    internal static bool SearchShape(Surface main,Surface item){
        if(main==null||main.minimized||item.minimized||item.hwnd==main.hwnd||item.pid!=main.pid||
            main.zoom<=0||String.IsNullOrEmpty(item.className)||!QtClass.IsMatch(item.className)||
            Regex.IsMatch(item.className,@"shadow|tooltip|menu|dialog",RegexOptions.IgnoreCase))return false;
        double x=(item.x-main.x)/main.zoom,y=(item.y-main.y)/main.zoom;
        double width=item.width/main.zoom,height=item.height/main.zoom;
        if(x<37||x>88||y<36||y>89||width<300||width>386||height<64||height>740)return false;
        double pad=Math.Max(0,(width-320)/2.0);
        return Math.Abs(x+pad-72)<=16&&Math.Min(Math.Abs(y+pad-70),Math.Abs(y-70))<=12&&
            x+width<=main.width/main.zoom+32&&y+height<=main.height/main.zoom+38;
    }
    private static bool SearchTarget(Surface main,Surface item){
        if(!SearchShape(main,item))return false;
        IntPtr h=item.H;
        if(GetWindowTextLength(h)!=0&&!MainTitle(h))return false;
        if(GetWindow(h,4)==main.H||GetAncestor(h,3)==main.H)return true;
        // A few Qt builds create a separate WS_POPUP without an owner. Only
        // accept it while the corresponding client or popup is foreground.
        return GetWindow(h,4)==IntPtr.Zero&&(GetWindowLong(h,-16)&unchecked((int)0x80000000))!=0&&
            (Foreground(main.H)||Foreground(h));
    }
    internal static bool MainShape(string cls,int width,int height,bool minimized){
        if(String.IsNullOrEmpty(cls)||Auxiliary.IsMatch(cls)||Regex.IsMatch(cls,"browser|reader|miniapp",RegexOptions.IgnoreCase))return false;
        if(MainClasses.IsMatch(cls))return minimized||(width>=380&&height>=300);
        return minimized||(width>=560&&height>=390);
    }
    // WinTrust verifies the embedded Authenticode signature using local caches
    // only. A renamed executable, lookalike title or a foreign session is insufficient.
    private static bool Trusted(uint pid,string expected){
        IntPtr process=OpenProcess(0x1000,false,pid);
        if(process==IntPtr.Zero)return false;
        try{
            int size=32768;
            var path=new StringBuilder(size);
            if(!QueryFullProcessImageName(process,0,path,ref size))return false;
            string image=path.ToString();
            if(!String.Equals(Path.GetFileName(image),expected+".exe",StringComparison.OrdinalIgnoreCase))return false;
            var file=new TrustFile{size=(uint)Marshal.SizeOf(typeof(TrustFile)),path=image};
            var data=new TrustData{size=(uint)Marshal.SizeOf(typeof(TrustData)),ui=2,choice=1,flags=0x1010};
            Guid verify=new Guid("00AAC56B-CD44-11d0-8CC2-00C04FC295EE");
            data.file=Marshal.AllocHGlobal((int)file.size);
            try {
                Marshal.StructureToPtr(file,data.file,false);
                if(WinVerifyTrust(new IntPtr(-1),ref verify,ref data)!=0)return false;
            } finally {
                Marshal.DestroyStructure(data.file,typeof(TrustFile));
                Marshal.FreeHGlobal(data.file);
            }
            using(var cert=new X509Certificate2(X509Certificate.CreateFromSignedFile(image))){
                return Regex.IsMatch(cert.GetNameInfo(X509NameType.SimpleName,false),
                    @"\bTencent\b|腾讯",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
            }
        } catch(Exception){return false;} finally{CloseHandle(process);}
    }
    private static Surface Describe(IntPtr h,uint pid,bool reader){
        Rect client;var point=new Pt();
        if(!GetClientRect(h,out client)||!ClientToScreen(h,ref point))return null;
        int dpi=96;
        try{int n=(int)GetDpiForWindow(h);if(n>=48&&n<=960)dpi=n;}catch(EntryPointNotFoundException){}
        return new Surface{hwnd=h.ToInt64(),pid=(int)pid,x=point.x,y=point.y,width=client.right-client.left,
            height=client.bottom-client.top,dpi=dpi,zoom=dpi/96.0,className=ClassName(h),reader=reader,
            foreground=Foreground(h),minimized=IsIconic(h)};
    }
    private static Dictionary<uint,string> Processes(){
        var pids=new Dictionary<uint,string>();
#if SURFACE_TEST
        using(var self=Process.GetCurrentProcess())pids[(uint)self.Id]="Fixture";
#else
        int session;
        using(var self=Process.GetCurrentProcess())session=self.SessionId;
        foreach(string name in new[]{"Weixin","WeChat","WeChatAppEx"}){
            foreach(Process p in Process.GetProcessesByName(name))using(p){
                try{
                    if(p.SessionId==session&&String.Equals(p.ProcessName,name,StringComparison.OrdinalIgnoreCase))
                        pids[(uint)p.Id]=name;
                }catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
            }
        }
#endif
        return pids;
    }
    internal static Status Pick(List<Surface> mains,List<Surface> readers,bool running,bool untrusted,long idle){
        var result=new Status{readers=readers,idleMs=idle};
        if(mains.Count>1)result.reason="ambiguous";
        else if(mains.Count==0)result.reason=untrusted?"untrusted":running?"not_found":"not_running";
        else{
            result.main=mains[0];
            result.ok=!result.main.minimized;
            result.reason=result.ok?"ok":"minimized";
        }
        return result;
    }
    // Separate, read-only receipt for a signed main window hidden in the tray.
    // Never include such a window in regular discovery, screen capture or readers.
    private static bool TrayMain(IntPtr h){
        int cloaked;
        if(IsWindowVisible(h)||GetAncestor(h,2)!=h||(GetWindowLong(h,-16)&0x40000000)!=0||
           !Independent(h)||IsIconic(h)||!MainTitle(h)||
           DwmGetWindowAttribute(h,14,out cloaked,4)!=0||cloaked!=0)return false;
        string cls=ClassName(h);
        return (QtClass.IsMatch(cls)||MainClasses.IsMatch(cls))&&!Auxiliary.IsMatch(cls);
    }
    internal static Status Inspect(bool tray=false){
        var names=Processes();
        var trust=new Dictionary<uint,bool>();
        var mains=new List<Surface>();var readers=new List<Surface>();var feeds=new List<Surface>();
        var possibleSearches=new List<Surface>();
        bool untrusted=false,running=false;
        foreach(var p in names)if(p.Value!="WeChatAppEx")running=true;
        EnumFn examine=delegate(IntPtr h,IntPtr unused){
            uint pid;string name;
            if(GetWindowThreadProcessId(h,out pid)==0||!names.TryGetValue(pid,out name))return true;
            if(tray?(name=="WeChatAppEx"||!TrayMain(h)):!VisibleTop(h))return true;
            bool reader=name=="WeChatAppEx";
#if SURFACE_TEST
            reader=FixtureReaders.Contains(h);
#endif
            bool feed=!reader&&FeedTitle(h);
            if(!reader&&!feed&&QtClass.IsMatch(ClassName(h))&&!IsIconic(h)){
                Surface candidate=Describe(h,pid,false);
                if(candidate!=null)possibleSearches.Add(candidate);
            }
            if(!feed&&!Independent(h))return true;
            if(!reader&&!feed&&!MainTitle(h))return true;
            Surface item=Describe(h,pid,reader);
            if(item==null||Auxiliary.IsMatch(item.className))return true;
            item.feed=feed;
            if(feed){
                if((!Renderer.IsMatch(item.className)&&!QtClass.IsMatch(item.className))||
                    !SameProcessOwner(h,pid)||(!item.minimized&&(item.width<300||item.height<260)))return true;
            }else if(reader){
                if(String.IsNullOrEmpty(item.className)||(!item.minimized&&(item.width<300||item.height<240)))return true;
            }else if(!MainShape(item.className,(int)(item.width/item.zoom),(int)(item.height/item.zoom),item.minimized))return true;
            bool verified;
            if(!trust.TryGetValue(pid,out verified)){
#if SURFACE_TEST
                verified=name=="Fixture";
#else
                verified=Trusted(pid,name);
#endif
                trust[pid]=verified;
            }
            if(!verified){if(!reader)untrusted=true;return true;}
            if(reader)readers.Add(item);else if(feed)feeds.Add(item);else mains.Add(item);
            return true;
        };
#if SURFACE_TEST
        foreach(IntPtr fixture in FixtureHandles)examine(fixture,IntPtr.Zero);
#else
        if(names.Count>0&&!EnumWindows(examine,IntPtr.Zero))throw new Rejected("unavailable");
#endif
        Status status=Pick(mains,readers,running,untrusted,Idle());
        status.feeds=feeds;
        if(status.ok){
            foreach(Surface candidate in possibleSearches)if(SearchTarget(status.main,candidate)){
                candidate.searchOwner=status.main;
                status.searches.Add(candidate);
            }
        }
        return status;
    }
    private static Surface Target(Status status,long handle,int pid){
        Surface target=status.main!=null&&status.main.hwnd==handle?status.main:null;
        foreach(Surface reader in status.readers)if(reader.hwnd==handle)target=reader;
        foreach(Surface feed in status.feeds)if(feed.hwnd==handle)target=feed;
        foreach(Surface search in status.searches)if(search.hwnd==handle)target=search;
        if(target==null)throw new Rejected(status.reason=="ambiguous"||status.reason=="untrusted"?status.reason:"not_found");
        if(target.pid!=pid)throw new Rejected("changed");
        if(target.minimized)throw new Rejected("minimized");
        return target;
    }
    private static void Check(Surface target){
        uint pid;IntPtr h=target.H;
        if(GetWindowThreadProcessId(h,out pid)==0||pid!=target.pid||!VisibleTop(h)||IsIconic(h))
            throw new Rejected("changed");
        if(target.searchOwner!=null){
            Check(target.searchOwner);
            if(!SearchTarget(target.searchOwner,target))throw new Rejected("changed");
        }else if(target.feed){
            if(!FeedTitle(h)||!SameProcessOwner(h,pid))throw new Rejected("changed");
        }else if(!Independent(h)||(!target.reader&&!MainTitle(h)))throw new Rejected("changed");
        Surface now=Describe(h,pid,target.reader);
        if(now==null||now.x!=target.x||now.y!=target.y||now.width!=target.width||now.height!=target.height||
            now.className!=target.className||now.dpi!=target.dpi)throw new Rejected("changed");
        target.foreground=now.foreground;
    }
    private static void SizeGuard(int width,int height){
        if(width<100||height<100||width>8192||height>8192||(long)width*height>16777216)
            throw new Rejected("invalid_size");
    }
    internal static bool HasPicture(Bitmap image){
        int low=255,high=0,changes=0,previous=-1;
        int dx=Math.Max(1,image.Width/168),dy=Math.Max(1,image.Height/112);
        for(int y=3;y<image.Height-3;y+=dy){
            for(int x=3;x<image.Width-3;x+=dx){
                Color p=image.GetPixel(x,y);
                int luma=(p.R*3+p.G*6+p.B)/10;
                if(luma<low)low=luma;
                if(luma>high)high=luma;
                if(previous>=0&&Math.Abs(previous-luma)>10)changes++;
                previous=luma;
            }
        }
        return changes>=12&&high-low>=18&&high>20;
    }
    private static Bitmap PrintClient(Surface target,uint mode){
        SizeGuard(target.width,target.height);
        var image=new Bitmap(target.width,target.height,PixelFormat.Format32bppRgb);
        try{
            using(Graphics g=Graphics.FromImage(image)){
                g.Clear(Color.Black);
                IntPtr dc=g.GetHdc();
                try{
                    if(!PrintWindow(target.H,dc,mode|1u))throw new Rejected("capture_failed");
                }finally{g.ReleaseHdc(dc);}
            }
            return image;
        }catch{image.Dispose();throw;}
    }
    private static Surface RenderChild(Surface parent){
        var children=new List<Surface>();
        EnumChildWindows(parent.H,delegate(IntPtr h,IntPtr unused){
            uint pid;
            if(GetWindowThreadProcessId(h,out pid)==0||pid!=parent.pid||!IsWindowVisible(h)||
                GetAncestor(h,2)!=parent.H||!Renderer.IsMatch(ClassName(h)))return true;
            Surface s=Describe(h,pid,parent.reader);
            if(s!=null&&s.width>=parent.width*0.70 && s.height>=parent.height*0.60 &&
                s.x>=parent.x-4&&s.y>=parent.y-4&&s.x+s.width<=parent.x+parent.width+4&&
                s.y+s.height<=parent.y+parent.height+4)children.Add(s);
            return true;
        },IntPtr.Zero);
        return children.Count==1?children[0]:null;
    }
    private static Bitmap RenderChildOrClient(Surface target){
        Surface child=RenderChild(target);
        if(child==null)return PrintClient(target,0);
        Bitmap image=PrintClient(target,2);
        try{
            using(Bitmap fragment=PrintClient(child,2)){
                uint pid;
                if(GetWindowThreadProcessId(child.H,out pid)==0||pid!=target.pid||
                    GetAncestor(child.H,2)!=target.H||!IsWindowVisible(child.H))throw new Rejected("changed");
                if(!HasPicture(fragment))throw new Rejected("blank");
                using(Graphics g=Graphics.FromImage(image))g.DrawImageUnscaled(fragment,child.x-target.x,child.y-target.y);
            }
            return image;
        }catch{image.Dispose();throw;}
    }
#if WGC
    // Windows Graphics Capture on one HWND. No display identifier, desktop DC,
    // cursor capture, border suppression or change to window state is used.
    [ComImport,Guid("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface ICaptureItemInterop {
        [PreserveSig] int CreateForWindow(IntPtr hwnd,ref Guid iid,out IntPtr result);
    }
    [DllImport("d3d11.dll",ExactSpelling=true)]
    private static extern int D3D11CreateDevice(IntPtr adapter,uint driver,IntPtr software,uint flags,
        IntPtr levels,uint count,uint sdk,out IntPtr device,out uint level,out IntPtr context);
    [DllImport("d3d11.dll",ExactSpelling=true)]
    private static extern int CreateDirect3D11DeviceFromDXGIDevice(IntPtr device,out IntPtr projected);
    [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr h,out Rect rect);
    [DllImport("dwmapi.dll",EntryPoint="DwmGetWindowAttribute")]
    private static extern int FrameBounds(IntPtr h,uint n,out Rect rect,int bytes);
    private static IDirect3DDevice Device(){
        IntPtr device=IntPtr.Zero,context=IntPtr.Zero,dxgi=IntPtr.Zero,wrapped=IntPtr.Zero;
        try{
            uint level;
            int hr=D3D11CreateDevice(IntPtr.Zero,1,IntPtr.Zero,0x20,IntPtr.Zero,0,7,out device,out level,out context);
            if(hr<0)hr=D3D11CreateDevice(IntPtr.Zero,5,IntPtr.Zero,0x20,IntPtr.Zero,0,7,out device,out level,out context);
            Marshal.ThrowExceptionForHR(hr);
            Guid iid=new Guid("54EC77FA-1377-44E6-8C32-88FD5F44C84C");
            Marshal.ThrowExceptionForHR(Marshal.QueryInterface(device,ref iid,out dxgi));
            Marshal.ThrowExceptionForHR(CreateDirect3D11DeviceFromDXGIDevice(dxgi,out wrapped));
            return (IDirect3DDevice)Marshal.GetObjectForIUnknown(wrapped);
        }finally{
            if(wrapped!=IntPtr.Zero)Marshal.Release(wrapped);
            if(dxgi!=IntPtr.Zero)Marshal.Release(dxgi);
            if(context!=IntPtr.Zero)Marshal.Release(context);
            if(device!=IntPtr.Zero)Marshal.Release(device);
        }
    }
    private static GraphicsCaptureItem Item(IntPtr h){
        var factory=(ICaptureItemInterop)WindowsRuntimeMarshal.GetActivationFactory(typeof(GraphicsCaptureItem));
        Guid iid=new Guid("79C3F95B-31F7-4EC2-A464-632EF5D30760");
        IntPtr obj=IntPtr.Zero;
        try{
            Marshal.ThrowExceptionForHR(factory.CreateForWindow(h,ref iid,out obj));
            return (GraphicsCaptureItem)Marshal.GetObjectForIUnknown(obj);
        }finally{if(obj!=IntPtr.Zero)Marshal.Release(obj);}
    }
    private static Point Crop(Surface target,int width,int height){
        if(width==target.width&&height==target.height)return Point.Empty;
        Rect rect;
        if(FrameBounds(target.H,9,out rect,16)!=0||rect.right-rect.left!=width||rect.bottom-rect.top!=height){
            if(!GetWindowRect(target.H,out rect)||rect.right-rect.left!=width||rect.bottom-rect.top!=height)
                throw new Rejected("changed");
        }
        int x=target.x-rect.left,y=target.y-rect.top;
        if(x<0||y<0||x+target.width>width||y+target.height>height)throw new Rejected("changed");
        return new Point(x,y);
    }
    private static Bitmap CopyFrame(Surface target,Direct3D11CaptureFrame frame,Stopwatch clock){
        Check(target);
        var size=frame.ContentSize;
        Point offset=Crop(target,size.Width,size.Height);
        var operation=SoftwareBitmap.CreateCopyFromSurfaceAsync(frame.Surface);
        while(operation.Status==Windows.Foundation.AsyncStatus.Started){
            if(clock.ElapsedMilliseconds>2600){operation.Cancel();throw new Rejected("timeout");}
            Thread.Sleep(8);
        }
        using(SoftwareBitmap source=operation.GetResults()){
            SizeGuard(source.PixelWidth,source.PixelHeight);
            if(source.BitmapPixelFormat!=BitmapPixelFormat.Bgra8||size.Width!=source.PixelWidth||size.Height!=source.PixelHeight)
                throw new Rejected("changed");
            int stride=source.PixelWidth*4;
            byte[] pixels=new byte[stride*source.PixelHeight];
            var buffer=new Windows.Storage.Streams.Buffer((uint)pixels.Length);
            source.CopyToBuffer(buffer);
            using(var reader=Windows.Storage.Streams.DataReader.FromBuffer(buffer))reader.ReadBytes(pixels);
            Bitmap result=new Bitmap(target.width,target.height,PixelFormat.Format32bppRgb);
            try{
                var bits=result.LockBits(new Rectangle(0,0,result.Width,result.Height),ImageLockMode.WriteOnly,PixelFormat.Format32bppRgb);
                try{
                    for(int row=0;row<target.height;row++)
                        Marshal.Copy(pixels,(offset.Y+row)*stride+offset.X*4,IntPtr.Add(bits.Scan0,row*bits.Stride),target.width*4);
                }finally{result.UnlockBits(bits);}
                return result;
            }catch{result.Dispose();throw;}
        }
    }
    internal static Bitmap GraphicsFrame(Surface target){
        Check(target);
        if(!GraphicsCaptureSession.IsSupported())throw new Rejected("unsupported");
        var clock=Stopwatch.StartNew();
        var item=Item(target.H);
        SizeGuard(item.Size.Width,item.Size.Height);
        using(IDirect3DDevice device=Device())
        using(var pool=Direct3D11CaptureFramePool.CreateFreeThreaded(device,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,item.Size))
        using(var session=pool.CreateCaptureSession(item)){
            try{session.IsCursorCaptureEnabled=false;}catch(Exception){}
            session.StartCapture();
            while(clock.ElapsedMilliseconds<1900){
                using(var frame=pool.TryGetNextFrame()){
                    if(frame!=null){
                        Bitmap result=CopyFrame(target,frame,clock);
                        if(HasPicture(result))return result;
                        result.Dispose();
                    }
                }
                Thread.Sleep(16);
            }
            throw new Rejected("blank");
        }
    }
#endif
    private static Bitmap RenderClient(Surface target){
#if WGC
        try{return GraphicsFrame(target);}
        catch(Rejected ex){if(ex.reason=="changed")throw;}
        catch(Exception){}
        Check(target);
#endif
        return RenderChildOrClient(target);
    }
    private static Bitmap CaptureClient(Surface target,string mode){
        if(mode=="--render")return RenderClient(target);
        if(mode=="--frame")return PrintClient(target,2);
        try{
            Bitmap primary=PrintClient(target,2);
            if(HasPicture(primary))return primary;
            primary.Dispose();
        }catch(Rejected ex){if(ex.reason!="capture_failed")throw;}
        Check(target);
        return RenderClient(target);
    }
    private static object Frame(Surface target,string mode){
        Check(target);
        SizeGuard(target.width,target.height);
        string url=target.reader?DocumentUrl(target):"";
        using(Bitmap image=CaptureClient(target,mode)){
            Check(target);
            if(!HasPicture(image))throw new Rejected("blank");
            if(target.reader&&url!=DocumentUrl(target))throw new Rejected("changed");
            using(var data=new MemoryStream()){
                image.Save(data,ImageFormat.Png);
                if(data.Length>24000000)throw new Rejected("invalid_size");
                Check(target);
                return new {ok=true,reason="ok",target.hwnd,target.pid,target.width,target.height,
                    target.x,target.y,target.dpi,target.zoom,target.foreground,png=Convert.ToBase64String(data.GetBuffer(),0,(int)data.Length)};
            }
        }
    }
    private const string MpBase="https://mp.weixin.qq.com";
    private static readonly Regex BadUrl=new Regex(@"[\x00-\x20\x7f\\]|%(?:0[0-9a-f]|1[0-9a-f]|7f|5c)",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex MpAddress=new Regex(@"^https?://mp\.weixin\.qq\.com(?::443)?(/s(?:/[^?#]+)?)(?:\?([^#]*))?(?:#.*)?$",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex MpMention=new Regex(
        @"(?:https?(?::|%3a)(?://|%2f%2f)|//)?mp\.weixin\.qq\.com(?::443)?(?:/|%2f)[a-z0-9_.~!%$&*+/:=?#\-;]*",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly string[] PublicKeys={"__biz","mid","idx","sn"};
    private static readonly string[] PublicValues={@"[A-Za-z0-9_+/\-]{1,176}={0,2}",@"[0-9]{1,24}",@"[0-9]{1,6}",@"[a-zA-Z0-9_-]{1,180}"};
    internal static string PublicUrl(string input){
        if(String.IsNullOrWhiteSpace(input)||input.Length>8192)return "";
        string value=input.Trim().Replace("&amp;","&");
        if(BadUrl.IsMatch(value))return "";
        Match match=MpAddress.Match(value);
        if(!match.Success)return "";
        string path=Uri.UnescapeDataString(match.Groups[1].Value);
        if(Regex.IsMatch(path,@"\A/s/[a-zA-Z0-9_-]{6,128}\z"))return MpBase+path;
        if(path!="/s")return "";
        var values=new string[PublicKeys.Length];
        foreach(string pair in match.Groups[2].Value.Split('&')){
            int eq=pair.IndexOf('=');
            if(eq<1){
                if(Array.IndexOf(PublicKeys,Uri.UnescapeDataString(pair))>=0)return "";
                continue;
            }
            int field=Array.IndexOf(PublicKeys,Uri.UnescapeDataString(pair.Substring(0,eq)));
            if(field<0)continue;
            string part=Uri.UnescapeDataString(pair.Substring(eq+1));
            if(values[field]!=null||!Regex.IsMatch(part,@"\A"+PublicValues[field]+@"\z"))return "";
            values[field]=PublicKeys[field]+"="+Uri.EscapeDataString(part);
        }
        foreach(string v in values)if(v==null)return "";
        return MpBase+"/s?"+String.Join("&",values);
    }
    private static string CleanContent(string value){
        if(String.IsNullOrEmpty(value))return "";
        value=Regex.Replace(value.Replace("\r\n","\n").Replace('\r','\n').Replace('＠','@'),
            @"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]","").Trim();
        value=MpMention.Replace(value,delegate(Match m){
            string link=m.Value;
            if(link.StartsWith("mp.",StringComparison.OrdinalIgnoreCase))link="https://"+link;
            string safe=PublicUrl(link);
            return safe.Length>0?safe:"[公众号链接已省略]";
        });
        // A line break inside a tracking query can split the credentials from
        // the public link. Strip those fragments even across accessibility runs.
        return Regex.Replace(value,@"(^|[?&;\s])(?:uin|pass_ticket|sessionid|exportkey|key|appmsg_token|access_token|wxtoken|chksm)=[^&#\s]*",
            "$1[分享参数已省略]",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    }
    internal sealed class Fragment {
        internal string text;
        internal double left,top,width,height;
        internal Fragment(string t){text=t;}
    }
    private static bool SameLine(Fragment a,Fragment b){
        if(a==null||b==null||a.width<=0||b.width<=0||a.height<=0||b.height<=0)return false;
        double gap=b.left-a.left-a.width;
        return Math.Abs(a.top+a.height/2-b.top-b.height/2)<Math.Min(a.height,b.height)*0.45&&
               gap>=-3&&gap<=Math.Max(a.height,b.height)*1.5;
    }
    private static bool MailBoundary(string left,string right){
        if(String.IsNullOrWhiteSpace(left)||String.IsNullOrWhiteSpace(right))return false;
        string end=left.Substring(Math.Max(0,left.Length-150)).TrimEnd();
        string start=right.Substring(0,Math.Min(150,right.Length)).TrimStart();
        if(Regex.IsMatch(end,@"[a-zA-Z0-9_%+\-]$")&&Regex.IsMatch(start,@"^@[a-zA-Z0-9\-]*"))return true;
        if(Regex.IsMatch(end,@"[a-zA-Z0-9_%+\-]@$")&&Regex.IsMatch(start,@"^[a-zA-Z0-9]"))return true;
        if(Regex.IsMatch(end,@"[a-zA-Z0-9_%+\-][.．]$")&&Regex.IsMatch(start,@"^[a-zA-Z0-9]"))return true;
        if(Regex.IsMatch(end,@"[a-zA-Z0-9]$")&&Regex.IsMatch(start,@"^[.．][a-zA-Z0-9]"))return true;
        return Regex.IsMatch(end,@"@[a-zA-Z0-9\-]+$")&&Regex.IsMatch(start,@"^[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}");
    }
    internal static string Deduplicate(string text){
        // Chromium can expose both an aggregate accessible text and its
        // individual inline boxes. Collapse adjacent identical content only.
        // No global line set: multiple vacancies may share locations or fields.
        if(text.Length<36)return text;
        var compact=new StringBuilder(text.Length);
        var index=new List<int>();
        for(int n=0;n<text.Length;n++)if(!Char.IsWhiteSpace(text[n])){
            compact.Append(text[n]);index.Add(n);
        }
        string plain=compact.ToString();
        var seen=new Dictionary<string,int>(StringComparer.Ordinal);
        var kept=new StringBuilder();
        int start=0;
        for(int i=0;i+18<=plain.Length;i++){
            string key=plain.Substring(i,18);
            int prior;
            if(seen.TryGetValue(key,out prior)){
                int len=i-prior;
                if(len>=18&&i+len<=plain.Length&&String.CompareOrdinal(plain,prior,plain,i,len)==0){
                    kept.Append(text,start,index[i]-start);
                    start=index[i+len-1]+1;
                    i+=len-1;
                    seen.Clear();
                    continue;
                }
            }
            seen[key]=i;
        }
        kept.Append(text,start,text.Length-start);
        return kept.ToString().Trim();
    }
    internal static void AddSection(List<string> content,string section){
        section=Deduplicate(section).Trim();
        if(section.Length==0)return;
        string candidate=Regex.Replace(section,@"\s+","");
        for(int i=content.Count-1;i>=0;i--){
            string previous=Regex.Replace(content[i],@"\s+","");
            if(previous==candidate||(candidate.Length>=18&&previous.Contains(candidate)))return;
            if(previous.Length>=18&&candidate.Contains(previous))content.RemoveAt(i);
        }
        content.Add(section);
    }
    internal static string JoinText(List<Fragment> parts){
        var merged=new StringBuilder();Fragment last=null;
        foreach(Fragment part in parts){
            string text=Regex.Replace((part.text??"").Trim().Replace('＠','@'),@"[\u200b-\u200d\ufeff\u2060]","");
            if(text.Length==0)continue;
            if(merged.Length+text.Length>135000)throw new Rejected("too_long");
            if(last!=null&&last.text==part.text&&(text.Length>=4||
                (last.width>0&&last.left==part.left&&last.top==part.top)))continue;
            if(merged.Length>0){
                string before=merged.ToString(Math.Max(0,merged.Length-150),Math.Min(150,merged.Length));
                if(!MailBoundary(before,text)){
                    if(!SameLine(last,part))merged.Append('\n');
                    else if(part.left-last.left-last.width>3&&Regex.IsMatch(before,@"[a-zA-Z0-9]$")&&
                        Regex.IsMatch(text,@"^[a-zA-Z0-9]")&&!text.Contains("@")&&!before.Contains("@"))merged.Append(' ');
                }
            }
            merged.Append(text);
            last=part;
        }
        string content=merged.ToString();
        content=Regex.Replace(content,@"(?<=[a-zA-Z0-9_%+\-])\s*@\s*(?=[a-zA-Z0-9])","@");
        content=Regex.Replace(content,@"(?<=[a-zA-Z0-9_\-])\s*[.．]\s*(?=[a-zA-Z0-9])",".");
        return Deduplicate(CleanContent(content));
    }
    private sealed class DocumentView{
        internal AutomationElement root;
        internal string url,account;
    }
    private static bool IsInScope(AutomationElement item,AutomationElement root){
        var walker=TreeWalker.RawViewWalker;
        for(int i=0;i<50;i++){
            item=walker.GetParent(item);
            if(item==null)return false;
            if(Automation.Compare(item,root))return true;
            var type=item.Current.ControlType;
            if(type==ControlType.Document||type==ControlType.Edit||item.Current.IsPassword)return false;
        }
        return false;
    }
    private static DocumentView CurrentDocument(Surface target,bool profile=false){
        if(!target.reader)throw new Rejected("not_reader");
        Check(target);
        AutomationElement root=AutomationElement.FromHandle(target.H);
        if(root==null||root.Current.ProcessId!=target.pid)throw new Rejected("changed");
        var filter=new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Document),
            new PropertyCondition(AutomationElement.IsOffscreenProperty,false),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false));
        AutomationElement doc=null;
        foreach(AutomationElement item in root.FindAll(TreeScope.Descendants,filter)){
            var bounds=item.Current.BoundingRectangle;
            if(bounds.IsEmpty||bounds.Width<96||bounds.Height<96||bounds.Right<=target.x||
                bounds.Bottom<=target.y||bounds.Left>=target.x+target.width||bounds.Top>=target.y+target.height)continue;
            // Count only peer documents. Embedded media players, comments
            // and recommendations have their own document and are excluded.
            if(!IsInScope(item,root))continue;
            if(doc!=null)throw new Rejected("ambiguous_document");
            doc=item;
        }
        if(doc==null)throw new Rejected("no_document");
        object value;
        if(!doc.TryGetCurrentPattern(ValuePattern.Pattern,out value))throw new Rejected("no_url");
        string raw=((ValuePattern)value).Current.Value;
        if(profile){
            if(!ProfileAddress(raw))throw new Rejected("not_profile");
            string author=doc.Current.Name;
            if(!ProfileAccount(author))throw new Rejected("not_profile");
            return new DocumentView{root=doc,url=Digest(raw),account=author};
        }
        string url=PublicUrl(raw);
        if(url.Length==0)throw new Rejected("not_article");
        return new DocumentView{root=doc,url=url};
    }
    private static string DocumentUrl(Surface target){return CurrentDocument(target).url;}
    private static string TextWithin(AutomationElement group){
        var parts=new List<Fragment>();
        var cache=new CacheRequest();
        cache.Add(AutomationElement.NameProperty);
        cache.Add(AutomationElement.BoundingRectangleProperty);
        var filter=new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Text),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false));
        using(cache.Activate()){
            AutomationElementCollection items=group.FindAll(TreeScope.Descendants,filter);
            if(items.Count>6000)throw new Rejected("too_long");
            bool embeds=group.FindFirst(TreeScope.Descendants,Role(ControlType.Document))!=null;
            foreach(AutomationElement node in items){
                if(embeds&&!IsInScope(node,group))continue;
                var r=node.Cached.BoundingRectangle;
                parts.Add(new Fragment(node.Cached.Name){left=r.Left,top=r.Top,width=r.Width,height=r.Height});
            }
        }
        if(parts.Count==0&&!group.Current.IsPassword)parts.Add(new Fragment(group.Current.Name));
        return JoinText(parts);
    }
    private static string ShortText(AutomationElement element,int limit){
        string value=element.Current.Name;
        if(String.IsNullOrWhiteSpace(value))value=TextWithin(element);
        value=CleanContent(value);
        return value.Length<=limit?Regex.Replace(value,@"\s+"," "):"";
    }
    private static readonly string[] AccountIds={
        "js_name","js_nickname","js_profile_nickname","profile_nickname","js_wx_follow_nickname"
    };
    private static readonly string[] AuthorIds={"js_author_name","js_author"};
    internal static string AccountName(string text){
        string name=CleanContent(text);
        if(name.Length==0||name.Length>64||name.IndexOf('\n')>=0||
            Regex.IsMatch(name,@"https?://|@|扫码|二维码|点击关注|长按识别|关注公众号|阅读原文|查看原文|^\s*(关注|已关注|原创|微信|微信公众平台|公众号|订阅号|作者|点赞|在看|分享|转发|推荐|收藏|留言|写留言|阅读\s*[0-9.万+]*|更多|[0-9.\/月日年: -]+)\s*$",
                RegexOptions.IgnoreCase|RegexOptions.CultureInvariant))return "";
        return name;
    }
    private static bool OutsideBody(AutomationElement node,AutomationElement doc,bool headerOnly=false){
        var walker=TreeWalker.RawViewWalker;
        for(int depth=0;depth<24;depth++){
            node=walker.GetParent(node);
            if(node==null)return false;
            if(Automation.Compare(node,doc))return true;
            string id=node.Current.AutomationId;
            if(id=="js_content"||id=="js_image_desc"||id=="rich_media_content"||
                node.Current.ControlType==ControlType.Document||node.Current.ControlType==ControlType.Edit)return false;
            if(headerOnly&&(node.Current.IsPassword||NotHeader(id)))return false;
        }
        return false;
    }
    private static bool NotHeader(string id){
        // The image-post outer layout is also the parent of the separate
        // official-account bar. The inner js_content remains blocked.
        if(id=="js_content_container")return false;
        return !String.IsNullOrEmpty(id)&&Regex.IsMatch(id,
            @"^(?:js_content|js_image_desc|rich_media_content|js_comment|js_read_comment|js_reply|js_recommend|js_ad_|js_bottom_ad)",
            RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    }
    private static readonly string[] Headings={"heading","标题","標題","heading level 1","一级标题"};
    // This path only asks selected metadata controls for their accessible name.
    // No text-pattern, descendant text, clipboard, image or article-body fallback.
    internal sealed class Header {
        internal readonly string url;
        private string title="",heading="";
        private readonly Dictionary<string,string> accounts=new Dictionary<string,string>(StringComparer.Ordinal);
        internal Header(string value){
            url=PublicUrl(value);
            if(url.Length==0)throw new Rejected("not_article");
        }
        internal void Add(string id,bool isHeading,bool outside,Func<string> name){
            // A writer's display name never authorizes an official account.
            if(!outside||NotHeader(id)||Array.IndexOf(AuthorIds,id)>=0)return;
            bool account=Array.IndexOf(AccountIds,id)>=0;
            if(!account&&id!="activity-name"&&(!isHeading||heading.Length!=0||title.Length!=0))return;
            string raw=name()??"";
            if(raw.Length==0||raw.Length>500)return;
            if(account){
                string value=AccountName(raw);
                if(value.Length==0)return;
                if(!accounts.ContainsKey(value)||id=="js_name")accounts[value]=id;
                return;
            }
            string label=Regex.Replace(CleanContent(raw),@"\s+"," ");
            if(label.Length==0||label.Length>220)return;
            if(id=="activity-name"){
                if(title.Length!=0&&title!=label)throw new Rejected("ambiguous_document");
                title=label;
            }else heading=label;
        }
        internal string Title{get{return title.Length>0?title:heading;}}
        internal string Author{
            get{
                if(accounts.Count==1)foreach(var pair in accounts)return pair.Key;
                return "";
            }
        }
        private static bool Same(Dictionary<string,string> left,Dictionary<string,string> right){
            if(left.Count!=right.Count)return false;
            foreach(var pair in left){
                string value;
                if(!right.TryGetValue(pair.Key,out value)||value!=pair.Value)return false;
            }
            return true;
        }
        internal object Verified(Header other,bool sameDocument,long hwnd,int pid){
            if(!sameDocument||other==null||url!=other.url||Title!=other.Title||
                !Same(accounts,other.accounts))throw new Rejected("changed");
            return new {ok=true,reason="ok",title=Title,author=Author,url=url,hwnd=hwnd,pid=pid};
        }
    }
    private static Header ReadHeader(DocumentView doc){
        var header=new Header(doc.url);
        // Image-rich posts put their visible heading inside the article body.
        // The title of the already validated Document is accessible without
        // ever opening js_content. Prefer it to section headings like 留言.
        var documentTitle=doc.root.Current.Name;
        if(!String.IsNullOrWhiteSpace(documentTitle)&&documentTitle.Length<=220&&
              !Regex.IsMatch(documentTitle,@"^(微信|微信公众平台|公众号|WeChat)$|https?://|[?&]key="))
            header.Add("",true,true,delegate{return documentTitle;});
        var ids=new List<Condition>{new PropertyCondition(AutomationElement.AutomationIdProperty,"activity-name")};
        foreach(string id in AccountIds)ids.Add(new PropertyCondition(AutomationElement.AutomationIdProperty,id));
        foreach(string label in Headings)
            ids.Add(new PropertyCondition(AutomationElement.LocalizedControlTypeProperty,label,PropertyConditionFlags.IgnoreCase));
        var filter=new AndCondition(new OrCondition(ids.ToArray()),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false));
        foreach(AutomationElement node in doc.root.FindAll(TreeScope.Descendants,filter)){
            if(node.Current.ControlType==ControlType.Edit||node.Current.ControlType==ControlType.Document)continue;
            string id=node.Current.AutomationId??"";
            if(NotHeader(id)||!OutsideBody(node,doc.root,true))continue;
            string role=node.Current.LocalizedControlType;
            bool heading=Array.Exists(Headings,delegate(string h){
                return String.Equals(h,role,StringComparison.OrdinalIgnoreCase);
            });
            header.Add(id,heading,true,delegate{
                var text=node.Current.Name;
                if(!String.IsNullOrWhiteSpace(text))return text;
                if(id!="activity-name"&&Array.IndexOf(AccountIds,id)<0)return "";
                // A single metadata label can be nested under the hyperlink.
                // Never traverse general article or comment text.
                var texts=node.FindAll(TreeScope.Children,new AndCondition(Role(ControlType.Text),
                    new PropertyCondition(AutomationElement.IsPasswordProperty,false)));
                if(texts.Count!=1||NotHeader(texts[0].Current.AutomationId))return "";
                return texts[0].Current.Name;
            });
        }
        return header;
    }
    private static object Byline(Surface target){
        DocumentView first=CurrentDocument(target);
        Header initial=ReadHeader(first);
        DocumentView middle=CurrentDocument(target);
        if(first.url!=middle.url||!Automation.Compare(first.root,middle.root))throw new Rejected("changed");
        Header final=ReadHeader(middle);
        DocumentView after=CurrentDocument(target);
        Check(target);
        return initial.Verified(final,first.url==after.url&&Automation.Compare(first.root,after.root),target.hwnd,target.pid);
    }
    private static object Article(Surface target){
        DocumentView initial=CurrentDocument(target);
        string title="",author="",heading="",authorSource="";
        var accounts=new Dictionary<string,string>(StringComparer.Ordinal);
        var bylines=new Dictionary<string,string>(StringComparer.Ordinal);
        var content=new List<string>();
        var ids=new List<Condition>();
        foreach(string id in new[]{"js_content","js_image_desc","rich_media_content","activity-name"})
            ids.Add(new PropertyCondition(AutomationElement.AutomationIdProperty,id));
        foreach(string id in AccountIds)ids.Add(new PropertyCondition(AutomationElement.AutomationIdProperty,id));
        foreach(string id in AuthorIds)ids.Add(new PropertyCondition(AutomationElement.AutomationIdProperty,id));
        foreach(string name in Headings)
            ids.Add(new PropertyCondition(AutomationElement.LocalizedControlTypeProperty,name,PropertyConditionFlags.IgnoreCase));
        var filter=new AndCondition(new OrCondition(ids.ToArray()),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false));
        foreach(AutomationElement node in initial.root.FindAll(TreeScope.Descendants,filter)){
            if(node.Current.ControlType==ControlType.Edit)continue;
            string id=node.Current.AutomationId??"";
            if(id=="js_content"||id=="js_image_desc"||id=="rich_media_content"){
                if(IsInScope(node,initial.root))AddSection(content,TextWithin(node));
            }else if(id=="activity-name")title=ShortText(node,220);
            else if(Array.IndexOf(AccountIds,id)>=0||Array.IndexOf(AuthorIds,id)>=0){
                if(!OutsideBody(node,initial.root))continue;
                string name=AccountName(ShortText(node,64));
                if(name.Length==0)continue;
                var names=Array.IndexOf(AccountIds,id)>=0?accounts:bylines;
                if(!names.ContainsKey(name)||id=="js_name")names[name]=id;
            }
            else if(heading.Length==0)heading=ShortText(node,220);
        }
        if(title.Length==0)title=heading;
        var available=accounts.Count>0?accounts:bylines;
        if(available.Count==1)foreach(var pair in available){author=pair.Key;authorSource=pair.Value;}
        string body=Deduplicate(String.Join("\n",content).Trim());
        if(body.Length>135000)throw new Rejected("too_long");
        DocumentView after=CurrentDocument(target);
        if(initial.url!=after.url||!Automation.Compare(initial.root,after.root))throw new Rejected("changed");
        Check(target);
        return new {ok=body.Length>0,reason=body.Length>0?"ok":"no_body",title=title,author=author,
            authorSource=authorSource,body=body,url=initial.url,target.hwnd,target.pid};
    }
    private const string ProfilePage="weixin://resourceid/SubscriptionProfile/profile.html";
    private static readonly Regex PostCaption=new Regex(
        @"\A(?<title>[^\r\n]{3,220}?)\s+阅读\s*[0-9]{1,9}(?:[,.][0-9]{1,3})*(?:万|亿)?\+?\z",
        RegexOptions.CultureInvariant);
    private static readonly Regex DateCaption=new Regex(
        @"\A(?:(?:今天|昨天|前天|刚刚|(?:星期|周)[一二三四五六日天]|(?:20[0-9]{2}年)?[0-9]{1,2}月[0-9]{1,2}日|(?:20[0-9]{2}[-/.])?[0-9]{1,2}[-/.][0-9]{1,2}|[0-9]{1,3}(?:分钟|小时|天)前)(?:\s+(?:上午|下午|晚上)?[0-9]{1,2}:[0-9]{2})?|(?:上午|下午|晚上)?[0-9]{1,2}:[0-9]{2})\z",
        RegexOptions.CultureInvariant);
    private static readonly Regex UnsafeLabel=new Regex(
        @"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff@＠]|://|https?:|weixin:|(?:key|token|pass_ticket|sessionid|uin)=|(?:^|\D)1[3-9][0-9]{9}(?:\D|$)|…|\.\.\.",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex FinanceWords=new Regex(
        @"证券|券商|行研|投研|投行|银行|基金|资产管理|资管|量化|金融|信托|私募|公募|股权投资|创投|股权研究|固定收益|固收|行业研究|投资研究|研究所|保险资管|债券|期货|资本市场|财富管理|投资管理|投资部|并购|股债|保荐|交易员|(?:^|[^A-Za-z])(?:IPO|FICC|PE|VC|IBD|M&A|CICC)(?:[^A-Za-z]|$)",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex JobWords=new Regex(
        @"实习|招聘|内推|招募|招收|校招|招新|寒招|暑招|招人|研究助理|分析师助理|(?<![A-Za-z])intern(?:ship)?(?![A-Za-z])",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    private static readonly Regex NotPost=new Regex(
        @"关注|头像|私信|发消息|发送消息|取消订阅|更多操作|举报|投诉|搜索|转发|登录|二维码|加群|扫码|付费|课程|培训|面经|简历模板|美团|互联网",
        RegexOptions.CultureInvariant);
    private static string Digest(string value){
        using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(value))).Replace("-","").ToLowerInvariant();
    }
    internal static bool ProfileAddress(string raw){
        if(String.IsNullOrEmpty(raw)||raw.Length>8192||!raw.StartsWith(ProfilePage,StringComparison.Ordinal))return false;
        if(raw.Length==ProfilePage.Length)return true;
        string query=raw.Substring(ProfilePage.Length);
        if(query[0]!='?'&&query[0]!='#')return false;
        for(int i=0;i<3;i++){
            // The official client passes an inert avatar field to its built-in
            // profile page. Do not fetch, follow or expose the avatar URL.
            query=Regex.Replace(query,@"([?&]headUrl=)https://wx\.qlogo\.cn/[A-Za-z0-9_.%~+/\-]{1,1500}(?=&|#|$)","$1image");
            if(Regex.IsMatch(query,@"[\x00-\x1f\x7f\\]|//|(?:https?|file|data|javascript|weixin):|(?:^|[?#&])(?:url|redirect|target|next)=",
                    RegexOptions.IgnoreCase|RegexOptions.CultureInvariant))return false;
            string next=Uri.UnescapeDataString(query);
            if(next==query)return true;
            query=next;
        }
        return false;
    }
    internal static bool ProfileAccount(string author){
        return !String.IsNullOrEmpty(author)&&author.Length>=2&&author.Length<=64&&
            !UnsafeLabel.IsMatch(author)&&AccountName(author)==author&&author!="订阅号消息"&&author!="服务通知";
    }
    internal static string PostTitle(string caption){
        if(String.IsNullOrWhiteSpace(caption)||caption.Length>275)return "";
        // Weixin 4.2 uses U+2006 around counts and U+2004/U+2005 at the end.
        // Only discard recognised read-counter decorations, never title text.
        var value=Regex.Replace(caption.TrimEnd(),@"(?<=\d)\s+\d{1,5}\s*个朋友看过\z","");
        value=Regex.Replace(value,@"(?<=\d)\s+赞\s*[0-9]{1,8}(?:\.\d)?万?\+?\z","");
        var match=PostCaption.Match(value);
        if(!match.Success)return "";
        string title=match.Groups["title"].Value.Trim();
        return title.Length>=3&&!UnsafeLabel.IsMatch(title)&&!title.Contains(" 阅读 ")?title:"";
    }
    internal static bool Recruitment(string title){
        if(String.IsNullOrWhiteSpace(title)||title.Length>220||UnsafeLabel.IsMatch(title)||NotPost.IsMatch(title))return false;
        string joined=Regex.Replace(title,@"\s+","");
        return (JobWords.IsMatch(joined)||JobWords.IsMatch(title))&&
            (FinanceWords.IsMatch(joined)||FinanceWords.IsMatch(title))&&!NotPost.IsMatch(joined);
    }
    internal sealed class ProfileControl {
        internal string role,name,description,child;
        internal bool enabled,visible;
        internal AutomationElement element;
    }
    public sealed class ProfilePost {
        public string title,when,token;
        internal ProfileControl control;
        internal int number;
    }
    private sealed class ProfileView {
        internal DocumentView document;
        internal AutomationElement app;
        internal List<ProfilePost> posts;
    }
    private static string PostToken(Surface owner,string account,string title,int ordinal,string date){
        // Caption counters change continuously. Identify the post by its logical
        // position in this window, independent of its reading count or scroll Y.
        return Digest(String.Join("\n","wx-post-v1",owner.hwnd.ToString(CultureInfo.InvariantCulture),
            owner.pid.ToString(CultureInfo.InvariantCulture),account,title,ordinal.ToString(CultureInfo.InvariantCulture),date));
    }
    internal static List<ProfilePost> ProfileRows(Surface owner,string account,List<ProfileControl> controls,
        string requestedToken=null,Func<ProfileControl,string,bool> verifyChild=null){
        if(!ProfileAccount(account)||controls==null||controls.Count>3500)throw new Rejected("not_profile");
        int followed=0,visibleName=0,ordinal=0;
        bool avatar=false,tab=false,articleTab=false,hasList=false;
        string when="";
        var result=new List<ProfilePost>();
        foreach(ProfileControl item in controls){
            string label=item.name??"";
            if(item.role=="text"){
                if(!hasList&&label==account)visibleName++;
                if(tab&&label.Length<=48&&DateCaption.IsMatch(label))when=label;
                continue;
            }
            if(!hasList&&item.role=="tab"){tab=true;continue;}
            if(!hasList&&tab&&item.role=="tabitem"&&label=="文章"){articleTab=true;continue;}
            if(item.role!="button")continue;
            if(!hasList&&label=="查看头像")avatar=true;
            if(label=="已关注"){
                if(hasList||!item.enabled||(!String.IsNullOrWhiteSpace(item.description)&&item.description.Trim()!="取消关注"))
                    throw new Rejected("not_profile");
                followed++;continue;
            }
            if(label=="关注"||label=="关注公众号")throw new Rejected("not_profile");
            string title=PostTitle(label);
            if(title.Length==0)continue;
            hasList=true;
            int index=ordinal++;
            if(!item.enabled||index>=55)continue;
            if(followed!=1||visibleName==0||!avatar||!tab||!articleTab)throw new Rejected("not_profile");
            string token=PostToken(owner,account,title,index,when);
            if(requestedToken!=null&&!String.Equals(requestedToken,token,StringComparison.OrdinalIgnoreCase))continue;
            if(verifyChild!=null)item.child=verifyChild(item,title)?title:null;
            if(item.child!=title)continue;
            result.Add(new ProfilePost{title=title,when=when,number=index,control=item,token=token});
        }
        if(followed!=1||visibleName==0||!avatar||!tab||!articleTab)throw new Rejected("not_profile");
        return result;
    }
    internal static ProfilePost MatchedPost(List<ProfilePost> posts,string token){
        ProfilePost hit=null;
        foreach(ProfilePost p in posts){
            if(!String.Equals(p.token,token,StringComparison.OrdinalIgnoreCase))continue;
            if(hit!=null||!Recruitment(p.title)||p.control.role!="button"||!p.control.enabled||
                p.control.child!=p.title||PostTitle(p.control.name)!=p.title)throw new Rejected("no_post");
            hit=p;
        }
        if(hit==null)throw new Rejected("no_post");
        return hit;
    }
    private static Condition Role(ControlType type){return new PropertyCondition(AutomationElement.ControlTypeProperty,type);}
    private static bool DirectPostTitle(AutomationElement button,string title){
        if(String.IsNullOrWhiteSpace(title))return false;
        var filter=new AndCondition(Role(ControlType.Text),new PropertyCondition(AutomationElement.NameProperty,title),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false));
        var child=button.FindFirst(TreeScope.Descendants,filter);
        if(child==null)return false;
        for(int i=0;i<8;i++){
            child=TreeWalker.RawViewWalker.GetParent(child);
            if(child==null)return false;
            if(Automation.Compare(child,button))return true;
            var type=child.Current.ControlType;
            if(type!=ControlType.Group&&type!=ControlType.Pane&&type!=ControlType.Custom)return false;
        }
        return false;
    }
    private static ProfileView ReadProfile(Surface target,string requestedToken=null){
        var doc=CurrentDocument(target,true);
        var apps=doc.root.FindAll(TreeScope.Descendants,new AndCondition(Role(ControlType.Group),
            new PropertyCondition(AutomationElement.AutomationIdProperty,"app"),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false)));
        if(apps.Count!=1)throw new Rejected("not_profile");
        var app=apps[0];
        if(app.FindFirst(TreeScope.Descendants,new OrCondition(Role(ControlType.Document),Role(ControlType.Edit)))!=null)
            throw new Rejected("not_profile");
        var filter=new AndCondition(new OrCondition(Role(ControlType.Text),Role(ControlType.Button),
            Role(ControlType.Tab),Role(ControlType.TabItem)),new PropertyCondition(AutomationElement.IsPasswordProperty,false));
        var cache=new CacheRequest();
        cache.Add(AutomationElement.NameProperty);
        cache.Add(AutomationElement.ControlTypeProperty);
        cache.Add(AutomationElement.IsEnabledProperty);
        cache.Add(AutomationElement.IsOffscreenProperty);
        var rows=new List<ProfileControl>();
        AutomationElementCollection nodes;
        using(cache.Activate())nodes=app.FindAll(TreeScope.Descendants,filter);
        if(nodes.Count>3500)throw new Rejected("not_profile");
        foreach(AutomationElement node in nodes){
            var type=node.Cached.ControlType;
            string name=node.Cached.Name??"";
            var row=new ProfileControl{element=node,name=name,enabled=node.Cached.IsEnabled,
                visible=!node.Cached.IsOffscreen,role=type==ControlType.Button?"button":
                    type==ControlType.Text?"text":type==ControlType.Tab?"tab":"tabitem"};
            if(row.role=="button"&&name=="已关注")row.description=node.Current.HelpText;
            rows.Add(row);
        }
        // Recheck only the selected button's descendant when resolving a token.
        // Enumerate the full header and all positions so a stale index still fails.
        var result=new ProfileView{document=doc,app=app,posts=ProfileRows(target,doc.account,rows,
            requestedToken,(row,title)=>DirectPostTitle(row.element,title))};
        AssertProfile(target,result);
        return result;
    }
    private static void AssertProfile(Surface target,ProfileView view){
        var current=CurrentDocument(target,true);
        if(current.url!=view.document.url||current.account!=view.document.account||
            !Automation.Compare(current.root,view.document.root))throw new Rejected("changed");
        Check(target);
    }
    private static object Profile(Surface target){
        var view=ReadProfile(target);
        return new {ok=true,reason="ok",target.hwnd,target.pid,author=view.document.account,items=view.posts};
    }
    private static bool UnlockedDesktop(){
        IntPtr desktop=OpenInputDesktop(0,false,1);
        if(desktop==IntPtr.Zero)return false;
        try{
            int bytes;
            var text=new StringBuilder(80);
            return GetUserObjectInformation(desktop,2,text,text.Capacity*2,out bytes)&&
                String.Equals(text.ToString(),"Default",StringComparison.OrdinalIgnoreCase);
        }finally{CloseDesktop(desktop);}
    }
    internal static void ValidateInput(bool unlocked,bool active,bool inputAvailable,uint expected,uint actual,long elapsed){
        if(!unlocked)throw new Rejected("locked");
        if(!active)throw new Rejected("inactive");
        if(!inputAvailable||expected!=actual)throw new Rejected("interrupted");
        if(elapsed>6250)throw new Rejected("timeout");
    }
    private static void GuardPost(Surface target,uint tick,Stopwatch clock){
        if(!target.reader)throw new Rejected("not_profile");
        Check(target);
        var current=new LastInput{size=(uint)Marshal.SizeOf(typeof(LastInput))};
        bool unlocked=UnlockedDesktop();
        bool active=IsWindowEnabled(target.H)&&GetForegroundWindow()==target.H;
        bool readable=GetLastInputInfo(ref current);
        ValidateInput(unlocked,active,readable,tick,current.tick,clock.ElapsedMilliseconds);
    }
    internal static void ComparePost(ProfilePost expected,ProfilePost actual,bool sameDocument){
        if(!sameDocument||actual==null||expected==null||expected.number!=actual.number||
            expected.title!=actual.title||expected.when!=actual.when||expected.token!=actual.token)
            throw new Rejected("changed");
    }
    private static ProfilePost ResolveAgain(Surface target,ProfileView original,ProfilePost chosen,
        string token,uint tick,Stopwatch clock,out ProfileView current){
        GuardPost(target,tick,clock);
        current=ReadProfile(target,token);
        var post=MatchedPost(current.posts,token);
        ComparePost(chosen,post,current.document.url==original.document.url&&
            current.document.account==original.document.account&&
            Automation.Compare(current.document.root,original.document.root)&&
            Automation.Compare(current.app,original.app));
        GuardPost(target,tick,clock);
        return post;
    }
    private static bool ValidatePostButton(Surface target,ProfileView current,ProfilePost post){
        var node=post.control.element;
        if(node==null||node.Current.ControlType!=ControlType.Button||node.Current.IsPassword||
           !node.Current.IsEnabled||PostTitle(node.Current.Name)!=post.title||!Recruitment(post.title)||
           !DirectPostTitle(node,post.title))throw new Rejected("no_post");
        var walker=TreeWalker.RawViewWalker;
        var path=node;
        bool member=false;
        for(int depth=0;depth<28;depth++){
            path=walker.GetParent(path);
            if(path==null)break;
            if(Automation.Compare(path,current.app)){member=true;break;}
            var type=path.Current.ControlType;
            if(type==ControlType.Menu||type==ControlType.MenuItem||type==ControlType.MenuBar||
                type==ControlType.Edit||type==ControlType.Button||type==ControlType.Hyperlink||
                type==ControlType.ToolBar||type==ControlType.Document||path.Current.IsPassword)break;
        }
        if(!member||current.app.Current.AutomationId!="app")throw new Rejected("changed");
        var follows=current.app.FindAll(TreeScope.Descendants,new AndCondition(Role(ControlType.Button),
            new PropertyCondition(AutomationElement.NameProperty,"已关注")));
        if(follows.Count!=1||!follows[0].Current.IsEnabled||follows[0].Current.IsPassword||
            current.app.FindFirst(TreeScope.Descendants,new AndCondition(Role(ControlType.Text),
                new PropertyCondition(AutomationElement.NameProperty,current.document.account)))==null)
            throw new Rejected("not_profile");
        string description=follows[0].Current.HelpText;
        if(!String.IsNullOrWhiteSpace(description)&&description.Trim()!="取消关注")throw new Rejected("not_profile");
        AssertProfile(target,current);
        var rect=node.Current.BoundingRectangle;
        if(node.Current.IsOffscreen||rect.IsEmpty||rect.Width<8||rect.Height<8)return false;
        double x=rect.Left+rect.Width/2.0,y=rect.Top+rect.Height/2.0;
        return x>=target.x&&y>=target.y&&x<target.x+target.width&&y<target.y+target.height&&
            current.document.root.Current.BoundingRectangle.Contains(x,y);
    }
    // Only a new, verified recruitment tab may be returned to its opener.
    // No window Close action, key combination, screen coordinate, document
    // button or "last tab" may serve as a fallback.
    private sealed class Strip {
        internal string all="";
        internal string remainder="";
        internal AutomationElement button=null;
    }
    internal static string TabProof(string key,List<string> ids,int omit){
        if(ids==null||ids.Count>160||omit < -1||omit>=ids.Count)return "";
        var seen=new HashSet<string>(StringComparer.Ordinal);
        var bytes=new StringBuilder("v14-strip:");
        bytes.Append(key);
        for(int i=0;i<ids.Count;i++){
            if(String.IsNullOrEmpty(ids[i])||!seen.Add(ids[i]))return "";
            if(i==omit)continue;
            bytes.Append("\n").Append(ids[i]);
        }
        return ids.Count<=(omit==-1?0:1)?"":Digest(bytes.ToString());
    }
    private static bool Tool(AutomationElement node,string label,int pid){
        return node.Current.ControlType==ControlType.Button && node.Current.ProcessId==pid &&
            !node.Current.IsPassword && node.Current.Name==label;
    }
    private static Strip TabStrip(Surface target){
        if(!target.reader)throw new Rejected("not_reader");
        Check(target);
        var root=AutomationElement.FromHandle(target.H);
        if(root==null||root.Current.ProcessId!=target.pid)throw new Rejected("changed");
        var tracks=root.FindAll(TreeScope.Descendants,new PropertyCondition(AutomationElement.AutomationIdProperty,"view_22"));
        if(tracks.Count!=1||!IsInScope(tracks[0],root))throw new Rejected("no_post");
        var track=tracks[0];
        var box=track.Current.BoundingRectangle;
        double k=target.dpi/96.0;
        if(track.Current.ProcessId!=target.pid||track.Current.IsOffscreen||box.IsEmpty||
            box.Y<target.y-1||box.Y>target.y+42*k||box.Height>52*k||
            box.Right>target.x+target.width-36*k)throw new Rejected("no_post");
        var closers=track.FindAll(TreeScope.Descendants,new AndCondition(Role(ControlType.Button),
            new PropertyCondition(AutomationElement.NameProperty,"关闭")));
        if(closers.Count!=1)throw new Rejected("no_post");
        var button=closers[0];
        var rect=button.Current.BoundingRectangle;
        if(!Tool(button,"关闭",target.pid)||button.Current.IsOffscreen||!button.Current.IsEnabled||
            rect.IsEmpty||rect.Width>40*k||rect.Height>40*k||rect.Height<9*k||rect.Width<9*k||
            !box.Contains(rect))throw new Rejected("no_post");
        var walker=TreeWalker.RawViewWalker;
        var current=walker.GetParent(button);
        var bar=walker.GetParent(current);
        if(current.Current.ControlType!=ControlType.Pane||bar.Current.ControlType!=ControlType.Pane||
            !Automation.Compare(walker.GetParent(bar),track))throw new Rejected("no_post");
        var tools=current.FindAll(TreeScope.Children,Condition.TrueCondition);
        // Compact strips and the subscription home omit the reload control.
        if((tools.Count!=2&&tools.Count!=3)||(tools.Count==3&&!Tool(tools[0],"重新加载",target.pid))||
            !Tool(tools[tools.Count-2],"更多",target.pid)||
            !Automation.Compare(tools[tools.Count-1],button))throw new Rejected("no_post");
        var ids=new List<string>();
        int active=-1;
        foreach(AutomationElement item in bar.FindAll(TreeScope.Children,Condition.TrueCondition)){
            if(item.Current.ProcessId!=target.pid||item.Current.ControlType!=ControlType.Pane||
                ids.Count>=160)throw new Rejected("no_post");
            if(Automation.Compare(item,current))active=ids.Count;
            ids.Add(String.Join(",",item.GetRuntimeId()));
        }
        if(active<0)throw new Rejected("no_post");
        string key=String.Join(",",bar.GetRuntimeId())+":"+target.hwnd+":"+target.pid;
        return new Strip {all=TabProof(key,ids,-1), remainder=TabProof(key,ids,active),button=button};
    }
    private static string BeforeTabs(Surface target){
        try{return TabStrip(target).all;}
        catch(Exception){return "";}
    }
    private static string CheckedTab(Surface target,bool profile){
        if(profile){
            var p=ReadProfile(target);
            AssertProfile(target,p);
            return Digest("profile\n"+p.document.account);
        }
        var doc=CurrentDocument(target);
        var header=ReadHeader(doc);
        if(header.Author.Length==0||!Recruitment(header.Title))throw new Rejected("no_post");
        return Digest("post\n"+doc.url+"\n"+header.Author);
    }
    private static object ReturnTab(Surface target,string before,string page,bool profile,uint tick,Stopwatch clock){
#if SURFACE_TEST
        throw new Rejected("no_post");
#else
        GuardPost(target,tick,clock);
        var a=TabStrip(target);
        if(String.IsNullOrEmpty(before)||a.remainder!=before||
            CheckedTab(target,profile)!=page)throw new Rejected("no_post");
        GuardPost(target,tick,clock);
        if(!Trusted((uint)target.pid,"WeChatAppEx")||CheckedTab(target,profile)!=page)
            throw new Rejected("no_post");
        var b=TabStrip(target);
        object invoke;
        if(b.all!=a.all||b.remainder!=before||!Automation.Compare(a.button,b.button)||
            !b.button.TryGetCurrentPattern(InvokePattern.Pattern,out invoke)||
            !(invoke is InvokePattern))throw new Rejected("no_post");
        GuardPost(target,tick,clock);
        ((InvokePattern)invoke).Invoke();
        return new {ok=true,reason="ok",target.hwnd,target.pid};
#endif
    }
    private static object SelectPost(Surface target,string token,uint tick,Stopwatch clock){
#if SURFACE_TEST
        // Test assemblies can only exercise the pure decision functions.
        throw new Rejected("no_post");
#else
        GuardPost(target,tick,clock);
        ProfileView original=ReadProfile(target,token),current;
        var chosen=MatchedPost(original.posts,token);
        var post=ResolveAgain(target,original,chosen,token,tick,clock,out current);
        object pattern;
        if(!ValidatePostButton(target,current,post)){
            if(!post.control.element.TryGetCurrentPattern(ScrollItemPattern.Pattern,out pattern)||
                !(pattern is ScrollItemPattern))throw new Rejected("no_post");
            GuardPost(target,tick,clock);
            ((ScrollItemPattern)pattern).ScrollIntoView();
            Thread.Sleep(125);
            GuardPost(target,tick,clock);
            post=ResolveAgain(target,original,chosen,token,tick,clock,out current);
        }
        if(!post.control.element.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)||
            !(pattern is InvokePattern))throw new Rejected("no_post");
        if(!Trusted((uint)target.pid,"WeChatAppEx"))throw new Rejected("untrusted");
        if(!ValidatePostButton(target,current,post))throw new Rejected("no_post");
        string before=BeforeTabs(target);
        GuardPost(target,tick,clock);
        // Exactly the validated article button. No fallback mouse, keyboard,
        // arbitrary automation ID or message operation is available.
        ((InvokePattern)pattern).Invoke();
        return new {ok=true,reason="ok",target.hwnd,target.pid,before=before};
#endif
    }
    // Search only the current desktop shell's notification area. Do not
    // enumerate other top-level app content or expose any icon names.
    private sealed class TrayIcons {
        internal List<AutomationElement> apps=new List<AutomationElement>();
        internal List<AutomationElement> more=new List<AutomationElement>();
        internal int overflow;
    }
    private static bool WeixinIcon(string label){
        return !String.IsNullOrEmpty(label)&&Regex.IsMatch(label.Trim(),
            @"\A(?:微信|Weixin|WeChat)(?:\s*[\(（]\d{1,4}\+?[\)）])?\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    }
    private static TrayIcons NotificationIcons(){
        uint shell;
        var items=new TrayIcons();
        if(GetWindowThreadProcessId(GetShellWindow(),out shell)==0)return items;
        foreach(string kind in new[]{"Shell_TrayWnd","TopLevelWindowForOverflowXamlIsland","NotifyIconOverflowWindow"}){
            IntPtr h=FindWindow(kind,null);
            uint pid;
            if(h==IntPtr.Zero||!VisibleTop(h)||GetWindowThreadProcessId(h,out pid)==0||pid!=shell)continue;
            if(kind!="Shell_TrayWnd")items.overflow++;
            var root=AutomationElement.FromHandle(h);
            var filter=new OrCondition(
                new PropertyCondition(AutomationElement.ClassNameProperty,"SystemTray.NormalButton"),
                new PropertyCondition(AutomationElement.ClassNameProperty,"SystemTray.NormalIconView"),
                new PropertyCondition(AutomationElement.ClassNameProperty,"SystemTray.NotifyIconView"),
                new PropertyCondition(AutomationElement.ClassNameProperty,"SystemTray.ChevronIconView"));
            if(kind=="NotifyIconOverflowWindow")filter=new OrCondition(filter,Role(ControlType.Button));
            foreach(AutomationElement node in root.FindAll(TreeScope.Descendants,filter)){
                string cls=node.Current.ClassName;
                if(node.Current.ProcessId!=(int)shell||node.Current.IsOffscreen||!node.Current.IsEnabled)continue;
                string label=node.Current.Name??"";
                if((cls=="SystemTray.ChevronIconView"||cls=="SystemTray.NormalButton")&&kind=="Shell_TrayWnd"&&
                    Regex.IsMatch(label,@"^(?:显示隐藏的?图标|Show hidden icons)$",RegexOptions.IgnoreCase))items.more.Add(node);
                if((cls=="SystemTray.NormalIconView"||cls=="SystemTray.NormalButton"||cls=="SystemTray.NotifyIconView"||kind=="NotifyIconOverflowWindow")&&
                    WeixinIcon(node.Current.Name))items.apps.Add(node);
            }
        }
        return items;
    }
    private static bool Invokable(List<AutomationElement> nodes){
        object action;
        return nodes.Count==1&&nodes[0].TryGetCurrentPattern(InvokePattern.Pattern,out action)&&action is InvokePattern;
    }
    private static void TrayGuard(uint tick){
        var input=new LastInput{size=(uint)Marshal.SizeOf(typeof(LastInput))};
        if(!UnlockedDesktop())throw new Rejected("locked");
        if(!GetLastInputInfo(ref input)||tick!=input.tick)throw new Rejected("interrupted");
    }
    private static void TrayInvoke(List<AutomationElement> nodes,uint tick,bool client){
        if(!Invokable(nodes))throw new Rejected(nodes.Count>1?"ambiguous":"not_found");
        AutomationElement node=nodes[0];
        uint shell;
        if(GetWindowThreadProcessId(GetShellWindow(),out shell)==0||node.Current.ProcessId!=(int)shell||
            node.Current.IsOffscreen||!node.Current.IsEnabled||client&&!WeixinIcon(node.Current.Name))
            throw new Rejected("changed");
        var action=(InvokePattern)node.GetCurrentPattern(InvokePattern.Pattern);
        TrayGuard(tick);
        action.Invoke();
    }
    private static object ResumeTray(long hwnd,int pid,uint tick){
#if SURFACE_TEST
        return Failure("unavailable");
#else
        TrayGuard(tick);
        if(Inspect().reason!="not_found")return Failure("changed");
        var receipt=Inspect(true);
        var target=receipt.main;
        if(!receipt.ok||target==null||target.hwnd!=hwnd||target.pid!=pid)return Failure("changed");
        var found=NotificationIcons();
        bool expanded=false;
        try{
            if(found.apps.Count==0&&found.overflow==0){
                TrayInvoke(found.more,tick,false);
                expanded=true;
                for(int i=0;i<4;i++){
                    Thread.Sleep(150);
                    TrayGuard(tick);
                    found=NotificationIcons();
                    if(found.overflow>0&&found.apps.Count>0)break;
                }
            }
            if(found.apps.Count!=1||!Invokable(found.apps))
                return Failure(found.apps.Count>1?"ambiguous":"not_found");
            uint previous;
            if(!TrayMain(target.H)||GetWindowThreadProcessId(target.H,out previous)==0||
                previous!=(uint)pid||!IsWindowEnabled(target.H))return Failure("changed");
            uint activated=unchecked((uint)Environment.TickCount);
            TrayInvoke(found.apps,tick,true);
            Thread.Sleep(260);
            return new {ok=true,hwnd=hwnd,pid=pid,activated=activated};
        }finally{
            var input=new LastInput{size=(uint)Marshal.SizeOf(typeof(LastInput))};
            if(expanded&&UnlockedDesktop()&&GetLastInputInfo(ref input)&&input.tick==tick){
                var last=NotificationIcons();
                if(last.overflow>0&&last.more.Count==1)TrayInvoke(last.more,tick,false);
            }
        }
#endif
    }
    // A signed Weixin client and its article reader run in different processes.
    // Only let the client switch between those two windows. Never focus an
    // arbitrary HWND, a search popup or a reader showing an unrelated page.
    private static object SwitchPane(long hwnd,int pid,long fromHwnd,int fromPid,string page,uint tick,Stopwatch clock){
#if SURFACE_TEST
        return Failure("unavailable");
#else
        var state=Inspect();
        if(!state.ok||state.main==null||state.readers.Count!=1||state.searches.Count!=0)
            return Failure("inactive");
        var a=Target(state,fromHwnd,fromPid);
        var b=Target(state,hwnd,pid);
        bool chat=page=="main";
        if(chat?(a!=state.readers[0]||b!=state.main):(a!=state.main||b!=state.readers[0]))
            return Failure("changed");
        var element=AutomationElement.FromHandle(b.H);
        if(element==null||element.Current.ProcessId!=pid||element.Current.NativeWindowHandle!=(int)hwnd||
            element.Current.IsOffscreen||!element.Current.IsEnabled)return Failure("inactive");
        if(!chat&&CheckedTab(b,true)!=page)return Failure("not_profile");
        Check(a);Check(b);
        if(!IsWindowEnabled(a.H)||!IsWindowEnabled(b.H))return Failure("changed");
        var input=new LastInput{size=(uint)Marshal.SizeOf(typeof(LastInput))};
        ValidateInput(UnlockedDesktop(),Foreground(a.H),GetLastInputInfo(ref input),tick,input.tick,clock.ElapsedMilliseconds);
        uint activated=unchecked((uint)Environment.TickCount);
        try{element.SetFocus();}
        catch(ElementNotEnabledException){return Failure("inactive");}
        catch(InvalidOperationException){return Failure("inactive");}
        // Some providers advance the input clock inside SetFocus. Capture the
        // exact receipt now. A later event, even in the same app, cancels it.
        if(!GetLastInputInfo(ref input))return Failure("interrupted");
        uint observed=input.tick;
        if(observed!=tick&&unchecked(observed-activated)>500)return Failure("interrupted");
        for(int i=0;i<8&&!Foreground(b.H);i++)Thread.Sleep(75);
        Check(a);Check(b);
        ValidateInput(UnlockedDesktop(),Foreground(b.H),GetLastInputInfo(ref input),observed,input.tick,clock.ElapsedMilliseconds);
        return new {ok=true,b.hwnd,b.pid,activated=activated,observed=observed};
#endif
    }
    internal static object Command(string[] args){
        if(args.Length==1&&args[0]=="--status")return Inspect();
        if(args.Length==1&&args[0]=="--tray"){
            var normal=Inspect();
            if(normal.reason!="not_found"||normal.main!=null)return Failure("changed");
            return Inspect(true);
        }
        var clock=Stopwatch.StartNew();
        bool select=args.Length>0&&args[0]=="--select-post";
        long hwnd;int pid;uint tick=0;
        if(args.Length==7&&args[0]=="--switch-pane"){
            long from;int owner;
            if(!long.TryParse(args[1],NumberStyles.None,CultureInfo.InvariantCulture,out hwnd)||hwnd<=0||
                !int.TryParse(args[2],NumberStyles.None,CultureInfo.InvariantCulture,out pid)||pid<=0||
                !long.TryParse(args[3],NumberStyles.None,CultureInfo.InvariantCulture,out from)||from<=0||
                !int.TryParse(args[4],NumberStyles.None,CultureInfo.InvariantCulture,out owner)||owner<=0||
                from==hwnd||(args[5]!="main"&&!Regex.IsMatch(args[5],@"\A[a-f0-9]{64}\z"))||
                !uint.TryParse(args[6],NumberStyles.None,CultureInfo.InvariantCulture,out tick))return Failure("invalid_args");
            return SwitchPane(hwnd,pid,from,owner,args[5],tick,clock);
        }
        if(args.Length==4&&args[0]=="--resume-tray"){
            if(!long.TryParse(args[1],NumberStyles.None,CultureInfo.InvariantCulture,out hwnd)||hwnd<=0||
                !int.TryParse(args[2],NumberStyles.None,CultureInfo.InvariantCulture,out pid)||pid<=0||
                !uint.TryParse(args[3],NumberStyles.None,CultureInfo.InvariantCulture,out tick))return Failure("invalid_args");
            return ResumeTray(hwnd,pid,tick);
        }
        bool back=args.Length>0&&(args[0]=="--return-post"||args[0]=="--return-profile");
        if(args.Length!=(select?5:back?6:3)||(!select&&!back&&args[0]!="--tabs"&&args[0]!="--frame"&&args[0]!="--render"&&args[0]!="--capture"&&args[0]!="--article"&&args[0]!="--byline"&&args[0]!="--profile")||
            !long.TryParse(args[1],NumberStyles.None,CultureInfo.InvariantCulture,out hwnd)||hwnd<=0||
            !int.TryParse(args[2],NumberStyles.None,CultureInfo.InvariantCulture,out pid)||pid<=0)return Failure("invalid_args");
        if(select&&(!Regex.IsMatch(args[3],@"\A[a-fA-F0-9]{64}\z")||
            !uint.TryParse(args[4],NumberStyles.None,CultureInfo.InvariantCulture,out tick)))return Failure("invalid_args");
        if(back&&(!Regex.IsMatch(args[3],@"\A[a-f0-9]{64}\z")||!Regex.IsMatch(args[4],@"\A[a-f0-9]{64}\z")||
            !uint.TryParse(args[5],NumberStyles.None,CultureInfo.InvariantCulture,out tick)))return Failure("invalid_args");
        Surface target=Target(Inspect(),hwnd,pid);
        if(back)return ReturnTab(target,args[3],args[4],args[0]=="--return-profile",tick,clock);
        if(args[0]=="--tabs"&&target.reader)return new {ok=true,target.hwnd,target.pid,before=BeforeTabs(target)};
        if(select)return SelectPost(target,args[3],tick,clock);
        if(args[0]=="--profile")return target.reader?Profile(target):Failure("not_profile");
        if(args[0]=="--byline")return target.reader?Byline(target):Failure("not_reader");
        if(args[0]=="--article")return target.reader?Article(target):Failure("not_reader");
        return Frame(target,args[0]);
    }
    [MTAThread]
    public static int Main(string[] args){
        object result=null;
        Console.OutputEncoding=new UTF8Encoding(false);
        try{
            DpiAware();
            var thread=new Thread(delegate(){
                try{result=Command(args);}
                catch(Rejected ex){result=Failure(ex.reason);}
                catch(ElementNotAvailableException){result=Failure("changed");}
                catch(UnauthorizedAccessException){result=Failure("access_denied");}
                catch(Exception){result=Failure("unavailable");}
            });
            thread.IsBackground=true;
            thread.SetApartmentState(ApartmentState.MTA);
            thread.Start();
            int timeout=args.Length>0&&(args[0]=="--article"||args[0]=="--byline"||
                args[0]=="--profile"||args[0]=="--select-post")?7500:5000;
            bool finished=thread.Join(timeout);
            var serializer=new JavaScriptSerializer{MaxJsonLength=36000000};
            Console.Write(serializer.Serialize(finished?result:Failure("timeout")));
            return 0;
        }catch(Exception){Console.Write("{\"ok\":false,\"reason\":\"unavailable\"}");return 0;}
    }
}
