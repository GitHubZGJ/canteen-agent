using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace CanteenDesk
{
    internal static class Program
    {
        internal const string Title = "膳见 · 食堂助手";
        internal const string Version = "1.0.1";
        internal static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
        internal static string Home;
        internal static int ActivateMessage;

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern int RegisterWindowMessage(string name);
        [DllImport("user32.dll")]
        static extern bool PostMessage(IntPtr window, int message, IntPtr w, IntPtr l);
        [DllImport("user32.dll")]
        static extern bool SetProcessDpiAwarenessContext(IntPtr mode);

        [STAThread]
        static void Main(string[] args)
        {
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); }
            catch (EntryPointNotFoundException) { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            bool portable = args.Length == 1 && args[0] == "--portable" &&
                !File.Exists(Path.Combine(Root, "Uninstall.exe"));
            Home = portable ? Path.Combine(Root, "PortableData") : Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CanteenDesk");
            try
            {
                Directory.CreateDirectory(Home);
                string id;
                using (var hash = SHA256.Create())
                    id = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(Home.ToUpperInvariant()))).Replace("-", "");
                string name = "CanteenDesk_" + id;
                ActivateMessage = RegisterWindowMessage(name + "_activate");
                bool first;
                using (var mutex = new Mutex(true, @"Local\" + name, out first))
                {
                    if (!first)
                    {
                        PostMessage(new IntPtr(0xffff), ActivateMessage, IntPtr.Zero, IntPtr.Zero);
                        return;
                    }
                    try { Application.Run(new DeskWindow()); }
                    finally { mutex.ReleaseMutex(); }
                }
            }
            catch (Exception ex)
            {
                Log("start " + ex.GetType().Name);
                MessageBox.Show("无法打开桌面工作区。请检查当前账户的可写空间和 WebView2 运行时。\n" + Home,
                    Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        internal static void Log(string message)
        {
            try
            {
                var path = Path.Combine(Home, "desktop.log");
                if (File.Exists(path) && new FileInfo(path).Length > 512000)
                    File.WriteAllText(path, "");
                File.AppendAllText(path, DateTime.Now.ToString("s") + " " + message + Environment.NewLine);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        internal static void WriteAtomic(string path, byte[] data)
        {
            string temp = path + "." + Guid.NewGuid().ToString("N") + ".part";
            try
            {
                File.WriteAllBytes(temp, data);
                if (File.Exists(path)) File.Replace(temp, path, null);
                else File.Move(temp, path);
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }

        internal static void Reveal(string path)
        {
            Process.Start(new ProcessStartInfo("explorer.exe", "\"" + path + "\"") { UseShellExecute = false });
        }
    }
}
