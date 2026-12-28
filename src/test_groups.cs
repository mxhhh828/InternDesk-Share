// This harness only touches its own hidden synthetic forms.
using System;
using System.Collections.Generic;
using System.Threading;
using System.Windows.Forms;
using System.Windows.Automation;

internal class TestGroups {
    sealed class PrivateForm : Form {
        protected override bool ShowWithoutActivation { get { return true; } }
    }
    static readonly ManualResetEvent shown = new ManualResetEvent(false);
    static IntPtr handle;
    static PrivateForm form;
    static PrivateForm duplicate;
    static ListBox chat;
    static ListBox contacts;
    const string Group="模拟投研组";
    const string Example="证券研究所实习生 请投递至 apply@example.org";
    const string Article="https://mp.weixin.qq.com/s/FakeExample123";
    static void Ui() {
        form=new PrivateForm{Text=Group,ShowInTaskbar=false,Opacity=0,Width=560,Height=300};
        var list=new ListBox{AccessibleName="消息列表",Dock=DockStyle.Fill};
        chat=list;
        list.Items.Add("今天中午一起出去吃饭吧");
        list.Items.Add(Example);
        list.Items.Add(Example);
        list.Items.Add("这是没有岗位的普通聊天内容");
        form.Controls.Add(list);
        form.Controls.Add(new TextBox{Text="投研实习，编辑框消息不应选中",Dock=DockStyle.Top});
        var other=new ListBox{AccessibleName="联系人",Dock=DockStyle.Right,Width=100};
        contacts=other;
        other.Items.Add("行研实习，非消息列表不应选中");
        form.Controls.Add(other);
        form.Shown += delegate {handle=form.Handle;shown.Set();};
        Application.Run(form);
    }
    static void Require(bool pass,string label) {
        if(!pass)throw new Exception("FAIL "+label);
        Console.WriteLine("OK "+label);
    }
    [MTAThread]
    public static int Main() {
        Require(!VisibleGroups.IsGroup("微信") && !VisibleGroups.IsGroup("") &&
            !VisibleGroups.IsGroup("Weixin") && !VisibleGroups.IsGroup("test\nname") &&
            VisibleGroups.IsGroup(Group),"title allowlist");
        Require(!VisibleGroups.IsGroup("[3条]微信") && !VisibleGroups.IsGroup("WeChat (38)") &&
            !VisibleGroups.IsGroup("订阅号消息（2）") && !VisibleGroups.IsGroup("test\u202ename")
            && VisibleGroups.IsGroup("模拟投研组（45）"),"reject generic, aggregate and misleading window titles");
        Require(VisibleGroups.MatchesRole("聊天消息列表","","") &&
            VisibleGroups.MatchesRole("Message List","","") &&
            VisibleGroups.MatchesRole("","chat_message_list","") &&
            VisibleGroups.MatchesRole("","","mmui::ChatMessageListView") &&
            !VisibleGroups.MatchesRole("","","") &&
            !VisibleGroups.MatchesRole("联系人","chat_message_list",""),
            "unnamed list requires a positive chat role");
        Require(VisibleGroups.PublicAddress(Article)==Article &&
            VisibleGroups.PublicAddress("https://mp.weixin.qq.com.evil.invalid/s/FakeExample123")=="" &&
            VisibleGroups.PublicAddress("https://example.invalid/https://mp.weixin.qq.com/s/FakeExample123")=="" &&
            VisibleGroups.PublicAddress("file:///C:/invalid")=="" &&
            VisibleGroups.PublicAddress("https://mp.weixin.qq.com/s/x")=="",
            "read-only article addresses limited to public account links");
        const string longLink="https://mp.weixin.qq.com/s?__biz=AAAA%3D%3D&mid=9876&idx=1&sn=abcdef1234";
        Require(VisibleGroups.PublicAddress(Article+"?scene=2#caption")==Article &&
                VisibleGroups.PublicAddress(longLink+"&scene=2#caption")==longLink &&
                VisibleGroups.PublicAddress(longLink+"&sn=abcdef1234")=="" &&
                VisibleGroups.PublicAddress("https://mp.weixin.qq.com/s?__biz=synthetic&sn=abcd")=="",
            "public link strips private and tracking fields and rejects ambiguous IDs");
        var card=new List<string>{"寒假行研内推", Article};
        Require(VisibleGroups.Merge("[链接]",card)=="寒假行研内推\n"+Article &&
            VisibleGroups.Merge("寒假行研内推",card)=="寒假行研内推\n"+Article &&
            VisibleGroups.Merge("模拟发言人",card)=="寒假行研内推\n"+Article &&
            VisibleGroups.Merge(Example,new List<string>{Example})==Example,
            "card title and URL stay in one message");
        Require(VisibleGroups.Merge("模拟证券研究所",new List<string>{"岗位职责：跟踪财报"})==
                "模拟证券研究所\n岗位职责：跟踪财报","financial institution header survives split cards");
        var res=new GroupView {title=Group};
        VisibleGroups.AddJob(res,"今天中午一起出去吃饭吧");
        VisibleGroups.AddJob(res,Example);
        VisibleGroups.AddJob(res,Example);
        VisibleGroups.AddJob(res,new String('a',40001)+"招聘");
        Require(res.messages.Count==1 && res.messages[0]==Example,"job filters");
        Thread thread=new Thread(Ui);
        thread.IsBackground=true;
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        try {
            Require(shown.WaitOne(4000),"isolated test form");
            var w=AutomationElement.FromHandle(handle);
            var different=new GroupView {title=Group+"2"};
            VisibleGroups.ReadList(w,different);
            Require(different.status=="name" && different.messages.Count==0,"reject other titles");
            res=new GroupView {title=Group};
            VisibleGroups.ReadList(w,res);
            Require(res.status=="ok" && res.messages.Count==1 && res.messages[0]==Example,
                    "read own visible list / ignore non-job, edit box and contact list: "+res.status+" count="+res.messages.Count);
#if GROUP_TEST
            var report=VisibleGroups.InspectFixture();
            Require(report.running && report.names.Count==1 && report.names[0]==Group,
                "discover single standalone chat on this process only");
            Require(!new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(report).Contains("example.org"),
                "discovery has no message body");
            res=VisibleGroups.ReadFixture(Group);
            Require(res.status=="ok" && res.messages.Count==1 && res.messages[0]==Example,
                "native title verified before and after reading");
            form.Invoke(new Action(delegate {
                duplicate=new PrivateForm {Text=Group,ShowInTaskbar=false,Opacity=0};
                duplicate.Show();
            }));
            report=VisibleGroups.InspectFixture();
            res=VisibleGroups.ReadFixture(Group);
            Require(report.ambiguous==1 && report.names.Count==0 && res.status=="ambiguous" && res.messages.Count==0,
                "do not guess between duplicate titles");
            form.Invoke(new Action(delegate {
                duplicate.Close();
                form.Text=Group+"（57）";
                chat.AccessibleName="聊天消息列表";
                chat.Items.Clear();
                chat.Items.Add(Article);
            }));
            report=VisibleGroups.InspectFixture();
            res=VisibleGroups.ReadFixture(Group+"（56）");
            Require(report.names.Contains(Group+"（57）") && res.status=="count_changed" && res.messages.Count==0,
                "membership suffix change requires reselection");
            res=VisibleGroups.ReadFixture(Group+"（57）");
            Require(res.status=="ok" && res.messages.Count==1 && res.messages[0]==Article,
                "explicitly selected article link");
            form.Invoke(new Action(delegate {
                chat.Items.Clear();
                chat.Items.Add("[链接]");
                chat.Items.Add("[图片]");
            }));
            res=VisibleGroups.ReadFixture(Group+"（57）");
            Require(res.status=="media_only" && res.messages.Count==0,"image-only cards ask for a link or screenshot");
            form.Invoke(new Action(delegate {
                chat.Items.Add(Example);
                contacts.AccessibleName="会话列表";
            }));
            report=VisibleGroups.InspectFixture();
            res=VisibleGroups.ReadFixture(Group+"（57）");
            Require(report.names.Count==0 && report.unsupported==1 && res.status=="unsupported" && res.messages.Count==0,
                "main chat sidebar rejected despite standalone-looking title");
            form.Invoke(new Action(delegate { contacts.AccessibleName="消息"; }));
            report=VisibleGroups.InspectFixture();
            res=VisibleGroups.ReadFixture(Group+"（57）");
            Require(report.ambiguous==1 && report.names.Count==0 && res.status=="ambiguous" && res.messages.Count==0,
                "multiple chat lists fail closed");
            form.Invoke(new Action(delegate {contacts.AccessibleName="联系人";chat.AccessibleName="";}));
            report=VisibleGroups.InspectFixture();
            res=VisibleGroups.ReadFixture(Group+"（57）");
            Require(report.names.Count==0 && report.unsupported==1 && res.status=="unsupported" && res.messages.Count==0,
                "unlabelled generic list never exposes text");
            form.Invoke(new Action(delegate {form.Text="微信";chat.AccessibleName="消息";}));
            report=VisibleGroups.InspectFixture();
            Require(report.names.Count==0 && VisibleGroups.ReadFixture("微信").status=="name",
                "main window excluded even with a visible message list");
#endif
            return 0;
        } catch(Exception e){Console.WriteLine(e.Message); return 1;}
        finally {
            if(form!=null && form.IsHandleCreated)form.BeginInvoke(new Action(form.Close));
            thread.Join(3000);
        }
    }
}
