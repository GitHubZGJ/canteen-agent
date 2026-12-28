using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace CanteenDesk
{
    // 模型连接信息不经命令行或环境变量。每个工作区的凭据仅限当前 Windows 账户解密。
    internal sealed class LocalService
    {
        internal readonly string Profile;
        internal readonly string Folder;
        internal readonly string Key;
        internal string Origin { get; private set; }
        internal event Action Exited;
        private readonly Process worker = new Process();
        private readonly JavaScriptSerializer json = new JavaScriptSerializer();
        private readonly string credentials;
        private volatile bool stopping;
        private bool started;

        internal LocalService(string profile)
        {
            if (profile != "demo" && profile != "personal") throw new ArgumentException("profile");
            Profile = profile;
            Folder = Path.Combine(Program.Home, "Workspaces", profile);
            Directory.CreateDirectory(Folder);
            credentials = Path.Combine(Folder, "model.dat");
            var random = new byte[32];
            using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(random);
            Key = Convert.ToBase64String(random);
        }

        internal void Configure(string url, string name, string key)
        {
            Uri endpoint;
            if (!Uri.TryCreate(url, UriKind.Absolute, out endpoint) ||
                (endpoint.Scheme != "https" && !(endpoint.Scheme == "http" && endpoint.IsLoopback)) ||
                !String.IsNullOrEmpty(endpoint.UserInfo + endpoint.Query + endpoint.Fragment) ||
                endpoint.Port == 0 || url.Any(ch => Char.IsControl(ch) || Char.IsWhiteSpace(ch)) ||
                url.IndexOfAny(new[] { '?', '#', '\\' }) >= 0 || url.Contains("%00") ||
                url.Length > 1024 || name.Length > 160 || key.Length > 4096 ||
                String.IsNullOrWhiteSpace(name) || String.IsNullOrWhiteSpace(key) ||
                key.Any(ch => ch < '!' || ch > '~'))
                throw new ArgumentException("model");
            var data = Encoding.UTF8.GetBytes(json.Serialize(new { url = url.TrimEnd('/'), name, key }));
            Program.WriteAtomic(credentials, ProtectedData.Protect(data, null, DataProtectionScope.CurrentUser));
        }

        internal void ClearModel()
        {
            if (File.Exists(credentials)) File.Delete(credentials);
        }

        private Dictionary<string, string> ReadModel()
        {
            if (!File.Exists(credentials)) return null;
            try
            {
                byte[] bytes = ProtectedData.Unprotect(File.ReadAllBytes(credentials), null, DataProtectionScope.CurrentUser);
                return json.Deserialize<Dictionary<string, string>>(Encoding.UTF8.GetString(bytes))
                    ?? new Dictionary<string, string>();
            }
            catch (Exception ex)
            {
                if (!(ex is CryptographicException || ex is ArgumentException ||
                      ex is InvalidOperationException || ex is FormatException)) throw;
                Program.Log("model configuration unavailable; using local rules");
                return new Dictionary<string, string>();
            }
        }

        internal async Task Start()
        {
            string service = Path.Combine(Program.Root, "service");
            var info = new ProcessStartInfo
            {
                FileName = Path.Combine(service, "runtime", "python.exe"),
                Arguments = "-I -B -X utf8 -u desktop\\server.py",
                WorkingDirectory = service,
                UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            foreach (string name in new[] { "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "DATABASE_URL",
                "CANTEEN_ENV_FILE", "JWT_SECRET", "PYTHONPATH", "PYTHONHOME" })
                info.EnvironmentVariables.Remove(name);
            worker.StartInfo = info;
            var ready = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
            worker.EnableRaisingEvents = true;
            worker.Exited += (s, e) =>
            {
                ready.TrySetException(new InvalidOperationException("startup"));
                var callback = Exited;
                if (!stopping && callback != null) callback();
            };
            worker.OutputDataReceived += (s, e) =>
            {
                const string prefix = "READY 127.0.0.1:";
                ushort port;
                if (e.Data != null && e.Data.StartsWith(prefix, StringComparison.Ordinal)
                    && UInt16.TryParse(e.Data.Substring(prefix.Length), NumberStyles.None,
                        CultureInfo.InvariantCulture, out port) && port > 0)
                    ready.TrySetResult("http://127.0.0.1:" + port);
            };
            worker.ErrorDataReceived += (s, e) =>
            {
                // 不记录用户输入、访问路径、请求头、密钥或异常正文。
                if (e.Data == null) return;
                var i = e.Data.IndexOf(':');
                if (i > 0 && i < 80 && e.Data.Substring(0, i).EndsWith("Error", StringComparison.Ordinal))
                    Program.Log("service " + e.Data.Substring(0, i));
            };
            var request = json.Serialize(new { key = Key, home = Program.Home, profile = Profile, model = ReadModel() });
            worker.Start();
            started = true;
            worker.BeginOutputReadLine();
            worker.BeginErrorReadLine();
            // 使用 ASCII 外层编码，兼容 Windows 中文系统默认控制台编码。
            byte[] payload = Encoding.ASCII.GetBytes(Convert.ToBase64String(Encoding.UTF8.GetBytes(request)) + "\n");
            await worker.StandardInput.BaseStream.WriteAsync(payload, 0, payload.Length);
            await worker.StandardInput.BaseStream.FlushAsync();
            if (await Task.WhenAny(ready.Task, Task.Delay(90000)) != ready.Task)
                throw new TimeoutException();
            Origin = await ready.Task;
        }

        internal async Task Stop()
        {
            if (stopping) return;
            stopping = true;
            if (started)
            {
                try
                {
                    worker.StandardInput.Close();
                    await Task.Run(() =>
                    {
                        if (!worker.WaitForExit(50000)) worker.Kill();
                    });
                }
                catch (InvalidOperationException) { }
                catch (IOException) { }
            }
            worker.Dispose();
        }
    }
}
