// Read-only, exact-title WeChat companion. Discovery returns window titles and
// aggregate states, never rows. No interaction, history navigation or screen capture.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Automation;
using System.Web.Script.Serialization;

public sealed class GroupView {
    public string title;
    public string status;
    public List<string> messages = new List<string>();
}

public sealed class WindowReport {
    public bool running;
    public List<string> names = new List<string>();
    public int ambiguous;
    public int unsupported;
    public int minimized;
    public int overflow;
}

public static class VisibleGroups {
    private static readonly HashSet<string> Rejected =
        new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
            "微信","微信电脑版","WeChat","Weixin","文件传输助手","订阅号消息","联系人","通讯录","公众号",
            "服务通知","聊天记录","聊天","会话","订阅号","看一看","朋友圈","小程序","搜一搜","频道",
            "WeChat for Windows","File Transfer","File Transfer Assistant","Subscriptions",
            "Official Accounts","Contacts","Chat History","Service Notifications","Chats","Moments"
        };
    private static readonly string[] Lists = {
        "消息","消息列表","消息记录","聊天消息","聊天记录","聊天消息列表","消息区","聊天内容",
        "會話訊息","訊息","訊息列表","聊天記錄","聊天訊息","Messages","Message list","Chat messages",
        "Chat history","Chat message list","Messages list","Message history"
    };
    // No generic "first list" fallback. Unnamed lists need an explicit chat
    // role on their accessibility ID or class, never an inference from row text.
    private static readonly string[] ListRoles = {
        "MessageList", "MessageListView", "MessagesList", "ChatMessages", "ChatMessageList",
        "ChatMessageListView", "ChatMsgList", "MsgList", "message_list", "chat_messages",
        "chat_message_list", "chat_msg_list", "msg_list", "mmui::ChatMessageListView",
        "mmui::ChatMessageList", "mmui::MessageListView", "mmui::ChatMsgListView"
    };
    private static readonly HashSet<string> MessageRows = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "MessageItem","MessageCell","ChatMessage","ChatMessageItem","ChatMsgItem","ChatBubble",
        "message_item","chat_message_item","chat_msg_item","mmui::ChatMessageItem",
        "mmui::ChatTextItem","mmui::ChatLinkItem","mmui::ChatMsgItem"
    };
    private static readonly HashSet<string> AllowedListNames=new HashSet<string>(Lists,StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> AllowedListRoles=new HashSet<string>(ListRoles,StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> Navigation=new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "会话","会话列表","聊天列表","最近会话","聊天会话","會話列表","對話列表","Chats","Chat List",
        "Conversations","Conversation List","Session List","Sessions","Recent Chats","Recent Conversations"
    };
    private static readonly HashSet<string> ViewportRoles=new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "viewport","qt_scrollarea_viewport","ItemsPresenter","ScrollContentPresenter","message_viewport"
    };
    private static readonly Regex MediaOnly = new Regex(
        @"^\s*\[?(?:链接|連結|图片|圖片|视频|語音|语音|文件|公众号文章|图文消息|Link|Image|Photo|Video)\]?\s*$",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    private static readonly Regex JobWords = new Regex(
        @"实习|招聘|行研|投研|研究助理|投递邮箱|投递方式|网申入口|岗位职责|职位描述|简历|内推|招募|暑期生|寒假生|mp\.weixin\.qq\.com(?::443)?(?:/s[/?]|%2fs%(?:2f|3f))",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    private static readonly Regex EmployerTitle = new Regex(
        @"(?:证券|研究所|资产管理|银行|基金|保险|信托|资管|投行|私募|资本|投资管理).{0,26}$",
        RegexOptions.CultureInvariant);
    private static readonly Regex ZeroWidth = new Regex(@"[\u200b-\u200d\u2060\ufeff]", RegexOptions.CultureInvariant);
    private static readonly Regex PublicLink = new Regex(
        @"^https://mp\.weixin\.qq\.com/(?:s/[a-zA-Z0-9_-]{6,128}(?:[?#][^ \r\n\t]{0,2000})?|s\?[a-zA-Z0-9_.~&=%+#\-]{5,2000})$",
        RegexOptions.CultureInvariant);
    private static readonly Regex MemberSuffix = new Regex(
        @"\s*(?:\([0-9]{1,5}人?\)|（[0-9]{1,5}人?）)$", RegexOptions.CultureInvariant);
    private static readonly Regex MainClass = new Regex(
        @"(?:MainWindow|MainWnd|LoginWindow|LoginWnd|BrowserWindow|ChatHistoryWindow)",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    internal static string BaseTitle(string title) {
        return MemberSuffix.Replace(title,"").Trim();
    }
    internal static bool IsGroup(string title) {
        if (String.IsNullOrWhiteSpace(title) || title.Length>100 || title!=title.Trim() ||
            Regex.IsMatch(title,@"[\x00-\x1f\x7f\u0085\u2028-\u202e\u2066-\u2069]")) return false;
        string core = BaseTitle(title);
        if (core.Length==0 || Rejected.Contains(core)) return false;
        return !Regex.IsMatch(core,
            @"^(?:\[[0-9]+(?:条|條)?\]\s*)?(?:微信|WeChat|Weixin)(?:\s+[0-9.]+|\s*[-·]\s*Windows)?$",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    }

    // Only obtain window labels after confirming that the owning process belongs
    // to the current Windows session and is WeChat. No personal profile access.
    private delegate bool EnumCallback(IntPtr hwnd, IntPtr data);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumCallback callback,IntPtr data);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr hwnd,StringBuilder text,int length);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetWindowText(IntPtr hwnd,StringBuilder text,int length);
    [DllImport("dwmapi.dll")] private static extern int DwmGetWindowAttribute(IntPtr hwnd,int attribute,out int value,int length);
    private sealed class HandleInfo {
        internal IntPtr handle;
        internal uint pid;
        internal string title;
    }
    private static HashSet<uint> WeChatProcesses() {
        var ids=new HashSet<uint>();
        int session;
        using (var current=Process.GetCurrentProcess()) session=current.SessionId;
        foreach (string name in new string[]{"Weixin","WeChat"}) {
            foreach (Process p in Process.GetProcessesByName(name)) using(p) {
                try {
                    if (p.SessionId==session && String.Equals(p.ProcessName,name,StringComparison.OrdinalIgnoreCase))
                        ids.Add((uint)p.Id);
                } catch(InvalidOperationException) {} catch(System.ComponentModel.Win32Exception) {}
            }
        }
        return ids;
    }
    private static string WindowTitle(IntPtr hwnd) {
        var text=new StringBuilder(102);
        return GetWindowText(hwnd,text,text.Capacity)>0 ? text.ToString() : "";
    }
    private static bool Cloaked(IntPtr hwnd) {
        int value;
        return DwmGetWindowAttribute(hwnd,14,out value,sizeof(int))==0 && value!=0;
    }
    private static List<HandleInfo> Windows(HashSet<uint> ids) {
        var all=new List<HandleInfo>();
        if (ids.Count==0) return all;
        bool success=EnumWindows(delegate(IntPtr hwnd, IntPtr data) {
            uint pid;
            if (GetWindowThreadProcessId(hwnd,out pid)==0 || !ids.Contains(pid) ||
                !IsWindowVisible(hwnd) || Cloaked(hwnd)) return true;
            var cls=new StringBuilder(256);
            if (GetClassName(hwnd,cls,cls.Capacity)==0 || MainClass.IsMatch(cls.ToString())) return true;
            string title=WindowTitle(hwnd);
            if (IsGroup(title)) all.Add(new HandleInfo{handle=hwnd,pid=pid,title=title});
            return true;
        }, IntPtr.Zero);
        if (!success) throw new InvalidOperationException();
        return all;
    }
    private static bool Unchanged(HandleInfo info) {
        uint pid;
        return GetWindowThreadProcessId(info.handle,out pid)!=0 && pid==info.pid &&
            !IsIconic(info.handle) && IsWindowVisible(info.handle) && !Cloaked(info.handle)
            && String.Equals(WindowTitle(info.handle),info.title,StringComparison.Ordinal);
    }

    private static Condition Type(ControlType type) {
        return new PropertyCondition(AutomationElement.ControlTypeProperty,type);
    }
    private static Condition Shown(Condition type) {
        return new AndCondition(type,
            new PropertyCondition(AutomationElement.IsOffscreenProperty,false),
            new PropertyCondition(AutomationElement.IsPasswordProperty,false));
    }
    private static Condition OneOf(AutomationProperty property,string[] values) {
        var options=new List<Condition>();
        foreach (var value in values) options.Add(new PropertyCondition(property,value,PropertyConditionFlags.IgnoreCase));
        return new OrCondition(options.ToArray());
    }
    private static Condition ListCondition() {
        // The discovery query does not evaluate the Name property against any
        // message, edit control, contact or ordinary text descendant.
        var list=new OrCondition(Type(ControlType.List),Type(ControlType.DataGrid));
        var wrappers=new OrCondition(Type(ControlType.Pane),Type(ControlType.Group),Type(ControlType.Custom));
        var namedRole=new OrCondition(OneOf(AutomationElement.AutomationIdProperty,ListRoles),
                                      OneOf(AutomationElement.ClassNameProperty,ListRoles));
        return Shown(new OrCondition(list,new AndCondition(wrappers,namedRole)));
    }
    internal static bool MatchesRole(string name,string id,string cls) {
        if(!String.IsNullOrWhiteSpace(name)) return AllowedListNames.Contains(name.Trim());
        return AllowedListRoles.Contains(id) || AllowedListRoles.Contains(cls);
    }
    private static bool SameTitle(AutomationElement window,string title) {
        string name=window.Current.Name;
        if(!String.IsNullOrWhiteSpace(name))return String.Equals(name,title,StringComparison.Ordinal);
        // Some client builds provide the exact title on the native top-level
        // handle only. An accessible name that conflicts always wins rejection.
        int native=window.Current.NativeWindowHandle;
        return native!=0 && String.Equals(WindowTitle(new IntPtr(native)),title,StringComparison.Ordinal);
    }
    internal static string Inspect(AutomationElement window,string title,out AutomationElement list) {
        list=null;
        if (!IsGroup(title) || !SameTitle(window,title)) return "name";
        if (window.Current.IsOffscreen) return "minimized";
        if (window.Current.IsPassword || window.Current.ControlType!=ControlType.Window ||
            MainClass.IsMatch(window.Current.ClassName ?? "")) return "unsupported";
        // Only list metadata is matched. Discovery ends here without reading rows.
        var lists=window.FindAll(TreeScope.Descendants,ListCondition());
        foreach(AutomationElement candidate in lists) {
            string name=candidate.Current.Name ?? "";
            // A multi-conversation sidebar indicates a main client window,
            // even on clients whose title is the currently selected chat.
            if(Navigation.Contains(name.Trim()))return "unsupported";
            if(!MatchesRole(name,candidate.Current.AutomationId,candidate.Current.ClassName)) continue;
            if(list!=null) return "ambiguous";
            list=candidate;
        }
        return list==null?"unsupported":"ok";
    }
    private static string InspectWindow(HandleInfo info) {
        if(IsIconic(info.handle)) return "minimized";
        if(!Unchanged(info)) return "changed";
        var window=AutomationElement.FromHandle(info.handle);
        if(window==null || window.Current.ProcessId!=(int)info.pid) return "unavailable";
        AutomationElement list;
        string status=Inspect(window,info.title,out list);
        return Unchanged(info)?status:"changed";
    }
    private static WindowReport Discover(HashSet<uint> ids) {
        var result=new WindowReport{running=ids.Count>0};
        var byName=new Dictionary<string,List<HandleInfo>>(StringComparer.Ordinal);
        foreach (var info in Windows(ids)) {
            if(!byName.ContainsKey(info.title)) byName[info.title]=new List<HandleInfo>();
            byName[info.title].Add(info);
        }
        foreach (var pair in byName) {
            if(pair.Value.Count!=1){result.ambiguous++;continue;}
            if(result.names.Count>=64){result.overflow++;continue;}
            string state;
            try { state=InspectWindow(pair.Value[0]); } catch(Exception) { state="unavailable"; }
            if(state=="ok")result.names.Add(pair.Key);
            else if(state=="minimized")result.minimized++;
            else if(state=="ambiguous")result.ambiguous++;
            else result.unsupported++;
        }
        return result;
    }

    internal static void AddJob(GroupView result,string body) {
        if (String.IsNullOrWhiteSpace(body) || body.Length>40000 || body.Length<9) return;
        if (JobWords.IsMatch(ZeroWidth.Replace(body,"")) && !result.messages.Contains(body)) result.messages.Add(body);
    }
    internal static string PublicAddress(string value) {
        if (String.IsNullOrWhiteSpace(value) || value.Length>2048) return "";
        value=value.Trim();
        if(!PublicLink.IsMatch(value))return "";
        int query=value.IndexOf('?');
        const string prefix="https://mp.weixin.qq.com/s?";
        if(!value.StartsWith(prefix,StringComparison.Ordinal))
            return value.Split('?', '#')[0];
        // Do not carry account, share, or tracking parameters into an article.
        var fields=new Dictionary<string,string>(StringComparer.Ordinal);
        string[] allowed=new string[]{"__biz","mid","idx","sn","chksm"};
        foreach(string pair in value.Substring(query+1).Split('#')[0].Replace("&amp;","&").Split('&')) {
            int pos=pair.IndexOf('=');
            if(pos<1)continue;
            string key=pair.Substring(0,pos);
            if(Array.IndexOf(allowed,key)<0)continue;
            if(fields.ContainsKey(key)) return "";
            string v=Uri.UnescapeDataString(pair.Substring(pos+1));
            if(!Regex.IsMatch(v,@"\A[A-Za-z0-9_+=/\-]{1,180}\z")) return "";
            fields[key]=Uri.EscapeDataString(v);
        }
        var keep=new List<string>();
        foreach(string key in allowed) {
            if(fields.ContainsKey(key))keep.Add(key+"="+fields[key]);
            else if(key!="chksm")return "";
        }
        return prefix+String.Join("&",keep.ToArray());
    }
    // A visible card may put the title on the row and the body or article URL
    // on a child. Never activate a link and never ask for an editable value.
    private static string HyperlinkAddress(AutomationElement link) {
        if (link.Current.ControlType!=ControlType.Hyperlink || link.Current.IsOffscreen ||
            link.Current.IsPassword) return "";
        object raw;
        if(!link.TryGetCurrentPattern(ValuePattern.Pattern,out raw)) return "";
        var value=((ValuePattern)raw).Current;
        return value.IsReadOnly?PublicAddress(value.Value):"";
    }
    private static readonly Condition Parts=Shown(new OrCondition(
        Type(ControlType.Text),Type(ControlType.Hyperlink),Type(ControlType.Group),
        Type(ControlType.Pane),Type(ControlType.Custom)));
    private static void AppendPart(List<string> parts,string text) {
        if (String.IsNullOrWhiteSpace(text)) return;
        text=text.Trim();
        if (text=="[链接]" || text=="[連結]" || text=="[Link]" || text=="链接") return;
        if(!parts.Contains(text))parts.Add(text);
    }
    internal static string Merge(string row,List<string> children) {
        row=(row??"").Trim();
        var parts=new List<string>();
        // Prefer the complete body when both a container and its child repeat it.
        // Avoid prepending a standalone sender name to a complete card.
        string childBody=String.Join("\n",children.ToArray());
        bool header=row.Length<=85 && EmployerTitle.IsMatch(row) && JobWords.IsMatch(childBody);
        if ((JobWords.IsMatch(row) || header) && !childBody.Contains(row)) AppendPart(parts,row);
        foreach (string text in children) {
            if(parts.Count!=0 && parts[0].Contains(text)) continue;
            AppendPart(parts,text);
        }
        if(parts.Count==0) return row;
        return String.Join("\n",parts.ToArray());
    }
    private static void ReadParts(AutomationElement item,List<string> parts,int depth,ref int left) {
        if(depth>5 || left<=0)return;
        foreach(AutomationElement child in item.FindAll(TreeScope.Children,Parts)) {
            if(--left<0)return;
            ControlType type=child.Current.ControlType;
            if(type==ControlType.Text || type==ControlType.Hyperlink) {
                AppendPart(parts,child.Current.Name);
                if(type==ControlType.Hyperlink)AppendPart(parts,HyperlinkAddress(child));
            } else ReadParts(child,parts,depth+1,ref left);
        }
    }
    private static string Body(AutomationElement row,out bool media) {
        media=false;
        if(row.Current.IsOffscreen || row.Current.IsPassword)return "";
        string label=row.Current.Name;
        if(label!=null && label.Length>40000)return "";
        var parts=new List<string>();
        int left=96;
        ReadParts(row,parts,0,ref left);
        if(left<0 || !String.Equals(row.Current.Name,label,StringComparison.Ordinal)
            || row.Current.IsOffscreen || row.Current.IsPassword) return "";
        string body=Merge(label,parts);
        media=MediaOnly.IsMatch(body) || (MediaOnly.IsMatch(label??"") &&
            !body.Contains("mp.weixin.qq.com/s") && !body.Contains("@") && !body.Contains("＠") &&
            !body.Contains("https://") && body.Length<110);
        return body;
    }
    private static bool IsRow(AutomationElement item) {
        ControlType kind=item.Current.ControlType;
        if(kind==ControlType.ListItem || kind==ControlType.DataItem)return true;
        if(kind!=ControlType.Custom && kind!=ControlType.Group && kind!=ControlType.Pane)return false;
        return MessageRows.Contains(item.Current.AutomationId) || MessageRows.Contains(item.Current.ClassName);
    }
    private static List<AutomationElement> Rows(AutomationElement container,int depth) {
        var found=new List<AutomationElement>();
        var children=container.FindAll(TreeScope.Children,Shown(new OrCondition(
            Type(ControlType.ListItem),Type(ControlType.DataItem),Type(ControlType.Custom),
            Type(ControlType.Group),Type(ControlType.Pane))));
        for(int i=children.Count-1; i>=0 && found.Count<30 && i>=children.Count-120; i--)
            if(IsRow(children[i]))found.Add(children[i]);
        if(found.Count==0 && depth==0 && children.Count==1) {
            var viewport=children[0];
            if(ViewportRoles.Contains(viewport.Current.AutomationId) || ViewportRoles.Contains(viewport.Current.ClassName))
                return Rows(viewport,depth+1);
        }
        found.Reverse();
        return found;
    }
    internal static void ReadList(AutomationElement window, GroupView result) {
        AutomationElement list;
        result.status=Inspect(window,result.title,out list);
        if (result.status!="ok") return;
        var rows=Rows(list,0);
        int available=0, mediaOnly=0;
        foreach (var row in rows) {
            bool media;
            string body=Body(row,out media);
            if(media){mediaOnly++;continue;}
            if (!String.IsNullOrWhiteSpace(body)) available++;
            AddJob(result,body);
        }
        if (!SameTitle(window,result.title) ||
            window.Current.IsOffscreen || list.Current.IsOffscreen || list.Current.IsPassword) {
            result.messages.Clear();result.status="changed";return;
        }
        result.status=result.messages.Count==0 && mediaOnly>0 ? "media_only" : available==0 ? "no_text" : "ok";
    }
    internal static bool MemberCountChanged(string target,string other) {
        // A change is only a hint to reselect, never a grant of access.
        return !String.Equals(target,other,StringComparison.Ordinal) &&
               String.Equals(BaseTitle(target),BaseTitle(other),StringComparison.Ordinal);
    }
    private static GroupView Read(string title,List<HandleInfo> windows) {
        var r=new GroupView {title=title,status="not_open"};
        if (!IsGroup(title)){r.status="name";return r;}
        HandleInfo selected=null;
        foreach (var info in windows) {
            if(!String.Equals(info.title,title,StringComparison.Ordinal)) {
                if(MemberCountChanged(title,info.title))r.status="count_changed";
                continue;
            }
            if(selected!=null){r.status="ambiguous";return r;}
            selected=info;
        }
        if(selected==null)return r;
        if(IsIconic(selected.handle)) {r.status="minimized";return r;}
        if(!Unchanged(selected)) {r.status="changed";return r;}
        var window=AutomationElement.FromHandle(selected.handle);
        if(window==null || window.Current.ProcessId!=(int)selected.pid){r.status="unavailable";return r;}
        ReadList(window,r);
        if(!Unchanged(selected)){r.status="changed";r.messages.Clear();}
        return r;
    }
#if GROUP_TEST
    // Synthetic hidden test windows belong to this process. This path is never
    // compiled into the packaged reader, whose only inputs are the names above.
    private static HashSet<uint> FixtureProcess() {
        using(var self=Process.GetCurrentProcess())return new HashSet<uint>{(uint)self.Id};
    }
    internal static WindowReport InspectFixture() {
        return Discover(FixtureProcess());
    }
    internal static GroupView ReadFixture(string title) {
        return Read(title,Windows(FixtureProcess()));
    }
#endif
    [MTAThread]
    public static int Main(string[] args) {
        try {
            Console.InputEncoding=new UTF8Encoding(false);
            Console.OutputEncoding=new UTF8Encoding(false);
            var ser=new JavaScriptSerializer {MaxJsonLength=4000000};
            if(args.Length!=0) {
                if(args.Length!=1)return 2;
                if(args[0]=="--running")Console.Write(ser.Serialize(new {running=WeChatProcesses().Count>0}));
                else if(args[0]=="--discover")Console.Write(ser.Serialize(Discover(WeChatProcesses())));
                else return 2;
                return 0;
            }
            var names=ser.Deserialize<string[]>(Console.In.ReadToEnd());
            if (names==null || names.Length>12)return 2;
            // The shipped self-test supplies an empty array: no process or window queries.
            if(names.Length==0){Console.Write("[]");return 0;}
            foreach (var title in names) if(!IsGroup(title))return 2;
            var windows=Windows(WeChatProcesses());
            var results=new List<GroupView>();
            foreach(string title in names) {
                try {results.Add(Read(title,windows));}
                catch(Exception) {results.Add(new GroupView{title=title,status="unavailable"});}
            }
            Console.Write(ser.Serialize(results));
            return 0;
        } catch(Exception) {return 1;}
    }
}
