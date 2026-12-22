using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace CanteenDesk
{
    internal sealed class DeskWindow : Form
    {
        private readonly string preference = Path.Combine(Program.Home, "workspace.txt");
        private readonly string placement = Path.Combine(Program.Home, "window.txt");
        private readonly Label status = new Label();
        private readonly FlowLayoutPanel actions = new FlowLayoutPanel();
        private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 12000 };
        private LocalService service;
        private WebView2 view;
        private bool loading, closing, done;
        private string requestedProfile;

        internal DeskWindow()
        {
            Text = Program.Title;
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(250, 250, 249);
            Font = new Font("Microsoft YaHei UI", 10);
            AutoScaleMode = AutoScaleMode.Dpi;
            var screen = Screen.PrimaryScreen.WorkingArea;
            float scale;
            using (var graphics = Graphics.FromHwnd(IntPtr.Zero)) scale = graphics.DpiX / 96f;
            MinimumSize = new Size(Math.Min((int)(840 * scale), screen.Width),
                Math.Min((int)(575 * scale), screen.Height));
            Size = new Size(Math.Min((int)(1280 * scale), screen.Width * 94 / 100),
                Math.Min((int)(830 * scale), screen.Height * 94 / 100));
            if (File.Exists(placement))
            {
                var saved = File.ReadAllText(placement).Split(',');
                int w, h;
                if (saved.Length == 3 && Int32.TryParse(saved[0], out w) && Int32.TryParse(saved[1], out h))
                {
                    Size = new Size(Math.Min(w, Screen.PrimaryScreen.WorkingArea.Width),
                        Math.Min(h, Screen.PrimaryScreen.WorkingArea.Height));
                    if (saved[2] == "1") WindowState = FormWindowState.Maximized;
                }
            }
            status.TextAlign = ContentAlignment.MiddleCenter;
            status.ForeColor = Color.FromArgb(45, 68, 59);
            status.Font = new Font("Microsoft YaHei UI", 12);
            status.AutoSize = false;
            status.Size = new Size(690, 100);
            status.Text = "正在打开膳见…";
            var image = new PictureBox { Size = new Size(58, 58), SizeMode = PictureBoxSizeMode.Zoom };
            image.Image = new Icon(Icon, 64, 64).ToBitmap();
            actions.AutoSize = true;
            var retry = new Button { Text = "重新启动", AutoSize = true };
            retry.Click += async (s, e) => await Open(requestedProfile);
            var alternate = new Button { Text = "打开另一个工作区", AutoSize = true };
            alternate.Click += async (s, e) => await Open(requestedProfile == "demo" ? "personal" : "demo");
            var folder = new Button { Text = "打开数据目录", AutoSize = true };
            folder.Click += (s, e) => Program.Reveal(Program.Home);
            actions.Controls.AddRange(new Control[] { retry, alternate, folder });
            actions.Visible = false;
            Controls.AddRange(new Control[] { status, image, actions });
            EventHandler arrange = (s, e) =>
            {
                image.Location = new Point((ClientSize.Width - image.Width) / 2, ClientSize.Height / 2 - 86);
                status.Location = new Point((ClientSize.Width - status.Width) / 2, ClientSize.Height / 2 - 25);
                actions.Location = new Point((ClientSize.Width - actions.Width) / 2, ClientSize.Height / 2 + 72);
            };
            Resize += arrange;
            actions.SizeChanged += arrange;
            arrange(null, EventArgs.Empty);
            Shown += async (s, e) => await Open(Profile());
            FormClosing += WhenClosing;
        }

        private string Profile()
        {
            return File.Exists(preference) && File.ReadAllText(preference).Trim() == "personal" ? "personal" : "demo";
        }

        protected override void WndProc(ref Message message)
        {
            if (message.Msg == Program.ActivateMessage && Program.ActivateMessage != 0)
            {
                if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                Show();
                Activate();
                return;
            }
            base.WndProc(ref message);
        }

        private void Failure(string text)
        {
            if (closing) return;
            if (view != null) view.Visible = false;
            status.Text = text;
            actions.Visible = true;
        }

        private async Task CloseWorkspace()
        {
            if (view != null)
            {
                Controls.Remove(view);
                view.Dispose();
                view = null;
            }
            LocalService old = service;
            service = null;
            if (old != null) await old.Stop();
        }

        private async Task Open(string profile)
        {
            if (loading || closing) return;
            loading = true;
            requestedProfile = profile;
            actions.Visible = false;
            status.Text = profile == "demo" ? "正在打开示例食堂…" : "正在打开我的食堂…";
            Exception failure = null;
            try { await StartWorkspace(profile); }
            catch (Exception ex) { failure = ex; }
            if (failure != null)
            {
                Program.Log("open " + failure.GetType().Name);
                await CloseWorkspace();
                Failure(failure is WebView2RuntimeNotFoundException
                    ? "此电脑缺少 Microsoft Edge WebView2 运行时。\n请安装该运行时，再重新启动膳见。"
                    : "工作区未能启动。请检查磁盘空间和程序文件是否完整。\n原有数据不会被重建。");
            }
            loading = false;
            if (closing) await Finish();
        }

        private async Task StartWorkspace(string profile)
        {
            await CloseWorkspace();
            if (closing) return;
            LocalService active = new LocalService(profile);
            service = active;
            active.Exited += () =>
            {
                if (!IsDisposed && IsHandleCreated && !closing)
                    BeginInvoke(new Action(() =>
                    {
                        if (service == active && !loading) Failure("本机服务已退出。可以重新启动，已保存的数据会保留。");
                    }));
            };
            view = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = BackColor,
                AllowExternalDrop = false, Visible = false };
            Controls.Add(view);
            view.BringToFront();
            await Task.WhenAll(active.Start(), InitEngine(view));
            if (closing) return;
            Bind(view.CoreWebView2, active);
            Program.WriteAtomic(preference, Encoding.UTF8.GetBytes(profile));
            view.Source = new Uri(active.Origin + "/agent");
            Program.Log("opened " + profile);
        }

        private static async Task InitEngine(WebView2 browser)
        {
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Program.Home, "WebView"));
            await browser.EnsureCoreWebView2Async(environment);
        }

        private static bool Trusted(string url, LocalService active)
        {
            Uri parsed;
            return Uri.TryCreate(url, UriKind.Absolute, out parsed) && parsed.UserInfo.Length == 0 &&
                parsed.GetLeftPart(UriPartial.Authority) == active.Origin;
        }

        private void Bind(CoreWebView2 core, LocalService active)
        {
            var settings = core.Settings;
            settings.AreHostObjectsAllowed = false;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreDevToolsEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsPasswordAutosaveEnabled = false;
            settings.IsGeneralAutofillEnabled = false;
            core.NavigationStarting += (s, e) => { e.Cancel = !Trusted(e.Uri, active); };
            core.NewWindowRequested += (s, e) => { e.Handled = true; };
            core.PermissionRequested += (s, e) =>
            {
                e.State = CoreWebView2PermissionState.Deny;
                e.SavesInProfile = false;
            };
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
            core.WebResourceRequested += (s, e) =>
            {
                var url = e.Request.Uri;
                if (Trusted(url, active)) e.Request.Headers.SetHeader("X-Canteen-Desktop", active.Key);
                else if (url.StartsWith("http:", StringComparison.OrdinalIgnoreCase) ||
                         url.StartsWith("https:", StringComparison.OrdinalIgnoreCase))
                    e.Response = core.Environment.CreateWebResourceResponse(null, 403, "Forbidden", "");
            };
            core.NavigationCompleted += (s, e) =>
            {
                if (service != active || closing) return;
                if (e.IsSuccess) { actions.Visible = false; view.Visible = true; view.Focus(); }
                else if (e.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
                    Failure("页面未能加载，请重新启动工作区。");
            };
            core.ProcessFailed += (s, e) =>
            {
                if (service == active && (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited
                    || e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited))
                    Failure("显示进程已退出。请重新打开工作区。");
            };
            core.WebMessageReceived += (s, e) =>
            {
                if (service != active || !Trusted(e.Source, active) || !Trusted(core.Source, active)) return;
                string raw;
                try { raw = e.TryGetWebMessageAsString(); }
                catch (ArgumentException) { return; }
                BeginInvoke(new Action(() => HandleCommand(active, raw)));
            };
            core.DownloadStarting += SaveDownload;
        }

        private async void HandleCommand(LocalService active, string raw)
        {
            if (closing || loading || service != active || String.IsNullOrEmpty(raw)) return;
            try
            {
                var data = json.Deserialize<Dictionary<string, string>>(raw);
                switch (data["action"])
                {
                    case "dataFolder": Program.Reveal(active.Folder); return;
                    case "switch":
                        string name = data["profile"];
                        if (name != "demo" && name != "personal") return;
                        if (name != active.Profile) await Open(name);
                        return;
                    case "saveModel":
                        active.Configure(data["url"], data["model"], data["key"]);
                        break;
                    case "clearModel": active.ClearModel(); break;
                    default: return;
                }
                await Open(active.Profile);
            }
            catch (Exception ex)
            {
                Program.Log("command " + ex.GetType().Name);
                if (view != null && service == active)
                    view.CoreWebView2.PostWebMessageAsString("command-error");
            }
        }

        private void SaveDownload(object sender, CoreWebView2DownloadStartingEventArgs e)
        {
            var pending = e.GetDeferral();
            e.Handled = true;
            BeginInvoke(new Action(() =>
            {
                try
                {
                    string name = Path.GetFileName(e.ResultFilePath);
                    string ext = Path.GetExtension(name).ToLowerInvariant();
                    if (closing || (ext != ".md" && ext != ".csv" && ext != ".db"))
                    {
                        e.Cancel = true;
                        return;
                    }
                    using (var dialog = new SaveFileDialog { FileName = name, DefaultExt = ext.Substring(1),
                        Filter = "导出文件 (*" + ext + ")|*" + ext, OverwritePrompt = true,
                        InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments) })
                    {
                        dialog.FileOk += (s, args) =>
                        {
                            string file = Path.GetFullPath(dialog.FileName);
                            if (!String.Equals(Path.GetExtension(file), ext, StringComparison.OrdinalIgnoreCase)
                                || file.StartsWith(Program.Home + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)
                                || file.StartsWith(Program.Root, StringComparison.OrdinalIgnoreCase))
                            {
                                args.Cancel = true;
                                MessageBox.Show("请选择应用数据目录之外的文件，并保留原扩展名。", Program.Title);
                            }
                        };
                        if (dialog.ShowDialog(this) == DialogResult.OK) e.ResultFilePath = dialog.FileName;
                        else e.Cancel = true;
                    }
                }
                catch (Exception) { e.Cancel = true; }
                finally { pending.Complete(); }
            }));
        }

        private async void WhenClosing(object sender, FormClosingEventArgs e)
        {
            if (done) return;
            e.Cancel = true;
            if (closing) return;
            closing = true;
            try
            {
                Size size = WindowState == FormWindowState.Normal ? Size : RestoreBounds.Size;
                Program.WriteAtomic(placement, Encoding.ASCII.GetBytes(size.Width + "," + size.Height + "," +
                    (WindowState == FormWindowState.Maximized ? "1" : "0")));
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            Hide();
            if (!loading) await Finish();
        }

        private async Task Finish()
        {
            await CloseWorkspace();
            done = true;
            BeginInvoke(new Action(Close));
        }
    }
}
