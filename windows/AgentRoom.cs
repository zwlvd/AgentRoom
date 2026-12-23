using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class AgentRoom : Form
{
    const string Origin = "https://agentroom.local/";
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly string user = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AgentRoom");
    readonly WebView2 view = new WebView2();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly bool check;
    readonly System.Windows.Forms.Timer watchdog = new System.Windows.Forms.Timer();
    Process worker;
    bool busy, closing, ready;
    string checkFile { get { return Path.Combine(user, "startup-check.json"); } }

    AgentRoom(bool test) {
        check = test;
        Text = "AgentRoom · 本机协作";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(810, 585);
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(1460,(int)(area.Width*.9)), Math.Min(1020,(int)(area.Height*.92)));
        BackColor = Color.FromArgb(245,246,250);
        if (check) { Opacity=0; ShowInTaskbar=false; }
        view.Dock = DockStyle.Fill;
        Controls.Add(view);
        Directory.CreateDirectory(user);
        watchdog.Interval = 35000;
        watchdog.Tick += delegate { Fail("窗口启动超时，请检查 WebView2 运行环境。"); };
        Shown += Start;
    }
    protected override bool ShowWithoutActivation { get { return check; } }

    async void Start(object sender, EventArgs args) {
        try {
            watchdog.Start();
            string profile = Path.Combine(user, check ? "TestWebView" : "WebView");
            var env = await CoreWebView2Environment.CreateAsync(null, profile);
            if (closing) return;
            await view.EnsureCoreWebView2Async(env);
            if (closing) return;
            var core=view.CoreWebView2;
            core.Settings.AreDevToolsEnabled=false;
            core.Settings.AreDefaultContextMenusEnabled=false;
            core.Settings.IsStatusBarEnabled=false;
            core.Settings.AreHostObjectsAllowed=false;
            core.Settings.IsPasswordAutosaveEnabled=false;
            core.Settings.IsGeneralAutofillEnabled=false;
            core.SetVirtualHostNameToFolderMapping("agentroom.local",Path.Combine(root,"ui"),CoreWebView2HostResourceAccessKind.Deny);
            core.NavigationStarting += (s,e) => { e.Cancel = e.Uri != Origin+"index.html"; };
            core.NewWindowRequested += (s,e) => { e.Handled=true; };
            core.PermissionRequested += (s,e) => { e.State=CoreWebView2PermissionState.Deny; };
            core.DownloadStarting += (s,e) => { e.Cancel=true; };
            core.WebMessageReceived += Receive;
            core.Navigate(Origin+"index.html");
        } catch (Exception e) { Fail("无法启动本地窗口。请确认安装了 Microsoft Edge WebView2。\n"+e.Message); }
    }

    void Launch() {
        if (worker!=null && !worker.HasExited) return;
        if (worker!=null) worker.Dispose();
        var info=new ProcessStartInfo(Path.Combine(root,"runtime","python.exe"));
        info.Arguments="-I -B -X utf8 worker.py \""+Path.Combine(user,"catalog.json")+"\"";
        info.WorkingDirectory=Path.Combine(root,"engine");
        info.CreateNoWindow=true;
        info.WindowStyle=ProcessWindowStyle.Hidden;
        info.UseShellExecute=false;
        info.RedirectStandardInput=true;
        info.RedirectStandardOutput=true;
        info.RedirectStandardError=true;
        info.StandardOutputEncoding=new UTF8Encoding(false);
        worker=Process.Start(info);
        worker.ErrorDataReceived += (s,e) => {};
        worker.BeginErrorReadLine();
    }

    async void Receive(object sender, CoreWebView2WebMessageReceivedEventArgs ev) {
        if(closing || ev.Source != Origin+"index.html") return;
        try {
            var request=json.Deserialize<Dictionary<string,string>>(ev.WebMessageAsJson);
            string action=request["action"];
            if(action=="ready") {
                ready=true;
                watchdog.Stop();
                if(check) {
                    var summary = await view.CoreWebView2.ExecuteScriptAsync(
                     "(()=>{const links=document.querySelectorAll('#projects .linked');"+
                     "const info={ready:!!document.querySelector('#hubHome'),projects:document.querySelectorAll('#projects [data-project]').length,"+
                     "connected:links.length, version:document.getElementById('version').textContent};"+
                     "if(links.length){links[0].click();info.topics=document.querySelectorAll('.discussion').length;"+
                     "info.members=document.querySelectorAll('#people button').length;document.querySelector('[data-home]').click();"+
                     "info.ready=info.ready&&!!info.members&&!!document.querySelector('#hubHome')}return info})()");
                    File.WriteAllText(checkFile,summary,new UTF8Encoding(false));
                    Environment.ExitCode=summary.Contains("\"ready\":true") ? 0 : 2;
                    Close();
                }
                return;
            }
            if(busy) return;
            busy=true;
            try {
                string payload;
                if(action=="picker" || action=="states") {
                    using (var chooser=new FolderBrowserDialog()) {
                        chooser.Description=action=="picker" ? "登记目录 · 仅记录项目路径，不配对、不授权、不改项目文件" : "查找旧库 · 选择 AgentRoom 状态目录，只读查看，不连接 Agent 或迁移数据";
                        chooser.ShowNewFolderButton=false;
                        if(chooser.ShowDialog(this)!=DialogResult.OK) {
                            view.CoreWebView2.PostWebMessageAsJson("{\"cancelled\":true}");
                            return;
                        }
                        payload=json.Serialize(new {action=action=="picker"?"folder":"home",folder=chooser.SelectedPath});
                    }
                } else if(action=="view") {
                    payload=json.Serialize(new {action="view",id=request["id"],name=request["name"],generation=request["generation"]});
                } else if(action=="refresh") {
                    payload="{\"action\":\"refresh\"}";
                } else return;
                Launch();
                byte[] packet=Encoding.UTF8.GetBytes(payload+"\n");
                await worker.StandardInput.BaseStream.WriteAsync(packet,0,packet.Length);
                await worker.StandardInput.BaseStream.FlushAsync();
                var reading=worker.StandardOutput.ReadLineAsync();
                if(await Task.WhenAny(reading,Task.Delay(25000))!=reading) {
                    StopWorker();
                    throw new IOException("读取超时");
                }
                string result=await reading;
                if(result==null) throw new IOException("数据进程已退出");
                if(!closing) view.CoreWebView2.PostWebMessageAsJson(result);
            } finally { busy=false; }
        } catch(Exception e) {
            if(closing) return;
            if(!ready) Fail("无法打开本地项目目录。\n"+e.Message);
            else view.CoreWebView2.PostWebMessageAsJson("{\"error\":\"读取暂停，请检查本地目录并重试。\"}");
        }
    }

    void Fail(string message) {
        if(closing) return;
        watchdog.Stop();
        Environment.ExitCode=1;
        if(check) File.WriteAllText(checkFile,json.Serialize(new {ready=false,error=message}),new UTF8Encoding(false));
        else MessageBox.Show(this,message,"AgentRoom",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        Close();
    }
    void StopWorker() {
        if(worker==null) return;
        try {
            worker.StandardInput.Close();
            if(!worker.WaitForExit(1200)) worker.Kill();
            worker.WaitForExit(1500);
        } catch(InvalidOperationException) {}
        worker.Dispose();
        worker=null;
    }
    protected override void OnFormClosed(FormClosedEventArgs e) {
        closing=true;
        watchdog.Dispose();
        StopWorker();
        base.OnFormClosed(e);
    }
    [STAThread]
    static void Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool test=Array.IndexOf(args,"--check")>=0 || Environment.GetEnvironmentVariable("AGENTROOM_STARTUP_CHECK")=="1";
        bool first;
        using (var signal=new EventWaitHandle(false,EventResetMode.AutoReset,
                @"Local\AgentRoom.Desktop."+Environment.UserName+(test?".check":""),out first)) {
            if(!first) { signal.Set(); return; }
            using (var window=new AgentRoom(test)) {
                var handle=window.Handle;
                var registration=ThreadPool.RegisterWaitForSingleObject(signal,(s,timeout)=>{
                    if(!window.IsDisposed) window.BeginInvoke(new Action(()=>{
                        if(window.WindowState==FormWindowState.Minimized) window.WindowState=FormWindowState.Normal;
                        window.Activate();
                    }));
                },null,-1,false);
                Application.Run(window);
                registration.Unregister(null);
            }
        }
    }
}
