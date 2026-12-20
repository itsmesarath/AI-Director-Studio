using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Drawing;
using System.Diagnostics;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Security.Cryptography;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("AI Director Studio Setup")]
[assembly: AssemblyProduct("AI Director Studio")]
[assembly: AssemblyVersion("1.63.0.0")]
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]

static class Install {
    internal const string Title="AI Director Studio";
#if QA
    internal const string Key=@"Software\AI Director Studio\Tests\Setup61";
#else
    internal const string Key=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\AIDirectorStudio61";
#endif
    internal static string Home, Cache;
    internal static string Installed => Registry.GetValue(@"HKEY_CURRENT_USER\"+Key,"InstallLocation",null) as string;
    internal static string Exe => Application.ExecutablePath;
    internal static string Runtime => Path.Combine(Home,"Runtime");
    internal static string Data => Path.Combine(Home,"Data");
    internal static string Boot => Path.Combine(Home,"Studio Setup.exe");
    internal static Action<string,int> Status=(s,n)=>{};
    internal static CancellationToken Cancel;
    internal static string Join(params string[] parts)=>Path.Combine(parts);
    internal static string Quote(string s)=>"\""+s+"\"";
    static Stream Resource(string name)=>Assembly.GetExecutingAssembly().GetManifestResourceStream(name) ?? throw new Exception("Missing resource "+name);
    static string Read(string name){using(var r=new StreamReader(Resource(name))) return r.ReadToEnd().Trim();}
    internal static string Digest(Stream input,bool wide=false) {
        using(HashAlgorithm hash=wide?(HashAlgorithm)SHA512.Create():SHA256.Create())
            return BitConverter.ToString(hash.ComputeHash(input)).Replace("-","").ToLowerInvariant();
    }
    static bool Valid(string file,string hash,long length) {
        if(!File.Exists(file) || new FileInfo(file).Length!=length)return false;
        using(var s=File.OpenRead(file))return Digest(s,hash.Length==128)==hash;
    }
    internal static void Verify() {
        using(var stream=Resource("payload.zip"))
            if(Digest(stream)!=Read("payload.sha256"))throw new Exception("Setup payload is damaged. Get a fresh installer.");
    }
    static readonly HttpClient Http=new HttpClient {Timeout=TimeSpan.FromMinutes(10)};
    static void Transfer(string url,string path,long size,string label,int progress) {
        long offset=File.Exists(path)?new FileInfo(path).Length:0;
        if(size==0||offset>=size)offset=0;
        using(var request=new HttpRequestMessage(HttpMethod.Get,url)){
            if(offset>0)request.Headers.Range=new RangeHeaderValue(offset,null);
            request.Headers.UserAgent.ParseAdd("AIDirectorStudioSetup/1.63.0");
            using(var response=Http.SendAsync(request,HttpCompletionOption.ResponseHeadersRead,Cancel).GetAwaiter().GetResult()){
                response.EnsureSuccessStatusCode();
                if(response.RequestMessage.RequestUri.Scheme!="https")throw new Exception("Expected HTTPS.");
                if(response.StatusCode!=HttpStatusCode.PartialContent)offset=0;
                else if(response.Content.Headers.ContentRange?.From!=offset)throw new IOException("Resume range changed.");
                long total=offset;
                var clock=Stopwatch.StartNew();
                byte[] buffer=new byte[262144];
                using(var input=response.Content.ReadAsStreamAsync().GetAwaiter().GetResult())
                using(var output=new FileStream(path,offset>0?FileMode.Append:FileMode.Create,FileAccess.Write,FileShare.None))
                using(Cancel.Register(()=>input.Dispose())){
                    if(input.CanTimeout)input.ReadTimeout=120000;
                    int count;
                    while((count=input.Read(buffer,0,buffer.Length))>0){
                        Cancel.ThrowIfCancellationRequested();
                        total+=count;
                        if(total>(size>0?size:150000000))throw new IOException("Download exceeds package size.");
                        output.Write(buffer,0,count);
                        if(clock.ElapsedMilliseconds>350){
                            Status(label+"   "+(total/1000000)+" MB"+(size>0?" of "+(size/1000000)+" MB":""),progress);
                            clock.Restart();
                        }
                    }
                }
            }
        }
    }
    static string Fetch(string[] row,int progress) {
        string label=row[1], hash=row[3], dest=Join(Cache,hash);
        long size=long.Parse(row[2]);
        Status("Checking "+label,progress);
        if(Valid(dest,hash,size))return dest;
        if(File.Exists(dest))throw new Exception("Damaged cached file. Remove "+dest+" and retry.");
        string part=dest+".part";
        for(int i=0;;i++){
            Cancel.ThrowIfCancellationRequested();
            try{
                Status("Downloading "+label,progress);
                Transfer(row[4],part,size,label,progress);
                Status("Verifying "+label,progress);
                if(!Valid(part,hash,size)){
                    if(new FileInfo(part).Length>=size)File.Delete(part);
                    throw new IOException("Incomplete or corrupt download.");
                }
                File.Move(part,dest);
                return dest;
            }catch(Exception e){
                Cancel.ThrowIfCancellationRequested();
                if(i==2)throw new IOException(label+" could not be verified. "+e.GetBaseException().Message+" Run setup again to resume.");
                Thread.Sleep(1500);
            }
        }
    }
    static void Unzip(Stream stream,string dir,bool node=false){
        string prefix=Path.GetFullPath(dir)+Path.DirectorySeparatorChar;
        using(var zip=new ZipArchive(stream,ZipArchiveMode.Read)){
            foreach(var entry in zip.Entries){
                Cancel.ThrowIfCancellationRequested();
                if(string.IsNullOrEmpty(entry.Name))continue;
                if(node && entry.FullName!="node-v24.20.0-win-x64/node.exe" && entry.FullName!="node-v24.20.0-win-x64/LICENSE")continue;
                string file=Path.GetFullPath(Join(dir,entry.FullName));
                if(!file.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)||entry.FullName.Contains(":"))throw new IOException("Unexpected archive path.");
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                using(var src=entry.Open())
                using(var dst=new FileStream(file,FileMode.Create,FileAccess.Write,FileShare.None))src.CopyTo(dst);
            }
        }
    }
    static void Unzip(string path,string dir,bool node=false){using(var f=File.OpenRead(path))Unzip(f,dir,node);}
    static int Run(string file,string args,string cwd,bool visible=false) {
        using(var p=Process.Start(new ProcessStartInfo(file,args){WorkingDirectory=cwd,UseShellExecute=visible,CreateNoWindow=!visible})){
            var elapsed=Stopwatch.StartNew();
            int updateAt=10;
            while(!p.WaitForExit(500)){
                if(!visible && Cancel.IsCancellationRequested){p.Kill();p.WaitForExit();Cancel.ThrowIfCancellationRequested();}
                if(file.EndsWith("7zr.exe")&&elapsed.Elapsed.TotalSeconds>=updateAt){
                    bool video=args.Contains(@"\video");
                    Status("Unpacking "+(video?"Studio":"Ideogram")+" engine   ·   "+updateAt+" seconds elapsed",video?17:25);
                    updateAt+=10;
                }
            }
            return p.ExitCode;
        }
    }
    internal static bool Webview() {
        const string k=@"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        return new[]{@"HKEY_CURRENT_USER\Software\",@"HKEY_LOCAL_MACHINE\Software\WOW6432Node\"}.Any(h=>{
            string v=Registry.GetValue(h+k,"pv","") as string;
            return !string.IsNullOrEmpty(v)&&v!="0.0.0.0";
        });
    }
    internal static bool HasVC()=>File.Exists(Join(Environment.SystemDirectory,"vcruntime140_1.dll")) && File.Exists(Join(Environment.SystemDirectory,"msvcp140.dll"));
    static void MicrosoftSetup(string label,string url,string args){
        Status("Installing Microsoft "+label,2);
        var path=Join(Cache,Guid.NewGuid().ToString("N")+".exe");
        try{
            Transfer(url,path,0,label,2);
            string check="$s=Get-AuthenticodeSignature -LiteralPath '"+path.Replace("'","''")+"'; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.GetNameInfo('SimpleName',$false) -ne 'Microsoft Corporation'){exit 1};exit 0";
            if(Run(Join(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe"),"-NoProfile -NonInteractive -EncodedCommand "+Convert.ToBase64String(Encoding.Unicode.GetBytes(check)),Cache)!=0)
                throw new Exception("Microsoft signature validation failed for "+label+".");
            int code=Run(path,args,Cache,true);
            if(code==3010)throw new Exception("Restart Windows and run setup again to continue.");
            if(code!=0)throw new Exception(label+" setup failed ("+code+").");
        }finally{if(File.Exists(path))File.Delete(path);}
    }
    internal static void CheckHome() {
        Home=Path.GetFullPath(Home.Trim()).TrimEnd('\\');
        if(Home.Length>90||Home.Length<4||Home[1]!=':'||Home.StartsWith(@"\\")||Home.IndexOfAny(new[]{';','"','%'})>=0)
            throw new Exception("Choose a short local folder, such as D:\\Studio.");
        if(Directory.Exists(Home)&&Directory.EnumerateFileSystemEntries(Home).Any()&&!File.Exists(Join(Home,".ads61-install")))
            throw new Exception("Choose an empty folder. This folder contains other files.");
        if(Directory.Exists(Runtime)&&!File.Exists(Join(Runtime,".ads-runtime")))throw new Exception("Existing Runtime folder is not owned by Studio.");
        var drive=new DriveInfo(Path.GetPathRoot(Home));
        if(drive.DriveType!=DriveType.Fixed || drive.AvailableFreeSpace<22500000000L)
            throw new Exception("Choose a local drive with 23 GB free for setup. Models need additional space.");
    }
    internal static void RemoveTree(string dir){
        var info=new DirectoryInfo(dir);
        if(!info.Exists)return;
        if((info.Attributes&FileAttributes.ReparsePoint)!=0)throw new IOException("Linked directory. Skipping cleanup of "+dir);
        foreach(var f in info.GetFiles()){
            if((f.Attributes&FileAttributes.ReparsePoint)==0&&f.IsReadOnly)f.IsReadOnly=false;
            f.Delete();
        }
        foreach(var sub in info.GetDirectories())RemoveTree(sub.FullName);
        info.Delete();
    }
    internal static void Execute(bool desktop,bool ollama,bool qa=false){
        CheckHome();
        Verify();
        Directory.CreateDirectory(Home);
        File.WriteAllText(Join(Home,".ads61-install"),"AI Director Studio 61");
        if(!qa)Cache=Join(Home,"Downloads");
        Directory.CreateDirectory(Cache);
        if(!qa){
            if(!HasVC())MicrosoftSetup("Visual C++","https://aka.ms/vc14/vc_redist.x64.exe","/install /passive /norestart");
            if(!Webview())MicrosoftSetup("WebView2","https://go.microsoft.com/fwlink/p/?LinkId=2124703","/silent /install");
            if(!HasVC()||!Webview())throw new Exception("Microsoft runtime setup needs attention. Restart Windows and retry.");
        }
        string stage=Join(Home,"Build-"+Guid.NewGuid().ToString("N").Substring(0,8));
        Directory.CreateDirectory(stage);
        string previous=Join(Home,"Previous-"+Guid.NewGuid().ToString("N").Substring(0,8));
        try{
            int step=0;
            var rows=Read("packages.lock").Split('\n').Select(l=>l.Trim().Split('|')).ToArray();
            foreach(var row in rows){
                Cancel.ThrowIfCancellationRequested();
                int progress=4+(step<9?step*8:72+(step-9)*9/13);
                step++;
                string id=row[0];
                if(id=="ollama"&&!ollama)continue;
                string archive=Fetch(row,progress);
                Status("Installing "+row[1],progress+5);
                switch(id){
                    case "7zr": File.Copy(archive,Join(stage,"7zr.exe"));break;
                    case "video":case "image":
                        string path=Join(stage,id);
                        int code=Run(Join(stage,"7zr.exe"),"x -y -bso0 -bsp0 -o"+Quote(path)+" "+Quote(archive),stage);
                        if(code!=0)throw new IOException(row[1]+" extraction stopped ("+code+"). Check disk space and available memory.");
                        string portable=Join(path,"ComfyUI_windows_portable");
                        foreach(string sub in new[]{"ComfyUI","python_embeded"})Directory.Move(Join(portable,sub),Join(path,sub));
                        RemoveTree(portable);
                        break;
                    case "desktop":case "core":Unzip(archive,Join(stage,"dotnet"));break;
                    case "triton":Unzip(archive,Join(stage,"video","python_embeded","Lib","site-packages"));break;
                    case "voice":Unzip(archive,Join(stage,@"video\ComfyUI\custom_nodes\ComfyUI-ContinuityStudio\audio_runners\voice-runtime"));break;
                    default:Unzip(archive,Join(stage,id),id=="node");break;
                }
            }
            File.Delete(Join(stage,"7zr.exe"));
            Status("Installing Studio and checking the local tools",89);
            using(var payload=Resource("payload.zip"))Unzip(payload,stage);
            string site=Join(stage,"video","python_embeded","Lib","site-packages");
            Unzip(Join(stage,"spark.whl"),site);
            File.Delete(Join(stage,"spark.whl"));
            foreach(var path in new[]{@"dotnet\dotnet.exe",@"Desktop\AI Director Studio.exe",@"video\ComfyUI\custom_nodes\ComfyUI-ContinuityStudio\ads\model_packs.json",@"image\ComfyUI\main.py",@"video\ComfyUI\main.py",@"ffmpeg\ffmpeg-9.0.2-essentials_build\bin\ffmpeg.exe",@"node\node-v24.20.0-win-x64\node.exe"})
                if(!File.Exists(Join(stage,path)))throw new Exception("Missing runtime file "+path);
            if(ollama&&!File.Exists(Join(stage,"ollama","ollama.exe")))throw new Exception("Ollama executable missing.");
            foreach(string role in new[]{"video","image"}){
                string py=Join(stage,role,"python_embeded","python.exe");
                if(Run(py,"-s -c \"import torch, transformers, requests, aiohttp, PIL, av, psutil\"",Join(stage,role))!=0)
                    throw new Exception("The "+role+" Python runtime failed its import check. Verify the Visual C++ runtime.");
            }
            string voice=Join(stage,@"video\ComfyUI\custom_nodes\ComfyUI-ContinuityStudio\audio_runners\voice-runtime");
            if(Run(Join(stage,@"video\python_embeded\python.exe"),"-s -c \"import sys,os;sys.path.insert(0,os.getcwd());from kokoro_onnx import Kokoro\"",voice)!=0)
                throw new Exception("Speech runtime failed its import check.");
            Cancel.ThrowIfCancellationRequested();
            File.WriteAllText(Join(stage,".ads-runtime"),"61");
            if(Directory.Exists(Runtime))Directory.Move(Runtime,previous);
            try{
                Directory.Move(stage,Runtime);
                Directory.CreateDirectory(Data);
                if(!qa)Register(desktop);
            }catch{
                if(Directory.Exists(Runtime))Directory.Move(Runtime,stage);
                if(Directory.Exists(previous))Directory.Move(previous,Runtime);
                throw;
            }
            if(Directory.Exists(previous)){
                Status("Finishing repair and clearing the previous runtime",98);
                RemoveTree(previous);
            }
            if(!qa)foreach(var row in rows){string path=Join(Cache,row[3]);if(File.Exists(path))File.Delete(path);}
            Status("Studio is installed",100);
        }finally{if(Directory.Exists(stage))RemoveTree(stage);}
    }


    static string Link(string folder,string label)=>Join(folder,label+".lnk");
#if QA
    static string Menu => Join(Home,"Test Start Menu");
    static string Desk => Join(Home,"Test Desktop");
#else
    static string Menu => Join(Environment.GetFolderPath(Environment.SpecialFolder.Programs),Title);
    static string Desk => Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
#endif
    static void Shortcut(string folder,string label,string args){
        Directory.CreateDirectory(folder);
        string file=Link(folder,label);
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(file);
        if(File.Exists(file)&&!string.Equals((string)link.TargetPath,Boot,StringComparison.OrdinalIgnoreCase)){
            if(folder==Desk&&label==Title){Shortcut(folder,Title+" 61",args);return;}
            throw new Exception("Shortcut already used by another app. "+file);
        }
        link.TargetPath=Boot;link.Arguments=args;link.WorkingDirectory=Home;link.IconLocation=Boot+",0";link.Save();
    }
    static void Register(bool desktop){
        if(!string.Equals(Exe,Boot,StringComparison.OrdinalIgnoreCase))File.Copy(Exe,Boot,true);
        Shortcut(Menu,Title,"--open");
        Shortcut(Menu,"Studio maintenance","--manage");
        if(desktop)Shortcut(Desk,Title,"--open");
        using(var key=Registry.CurrentUser.CreateSubKey(Key)){
            key.SetValue("DisplayName",Title);
            key.SetValue("DisplayVersion","1.63.0");
            key.SetValue("DisplayIcon",Boot);
            key.SetValue("InstallLocation",Home);
            key.SetValue("UninstallString",Quote(Boot)+" --remove");
            key.SetValue("ModifyPath",Quote(Boot)+" --manage");
        }
    }
    internal static void RequireOwned(){
        if(string.IsNullOrEmpty(Home)||!File.Exists(Join(Home,".ads61-install"))||!File.Exists(Join(Runtime,".ads-runtime"))||
           !string.Equals(Path.GetFullPath(Home),Installed,StringComparison.OrdinalIgnoreCase))
            throw new Exception("Installation not found. Run the original installer.");
    }
    static bool Listening(int port){
        try{using(var client=new TcpClient("127.0.0.1",port))return true;}catch(SocketException){return false;}
    }
    static string Python(string role)=>Join(Runtime,role,"python_embeded","python.exe");
    internal static Process[] Owned() {
        string[] paths={Python("image"),Python("video"),Join(Runtime,"ollama","ollama.exe"),Join(Runtime,"Desktop",Title+".exe")};
        return Process.GetProcesses().Where(p=>{
            try{
                if(!new[]{"python","ollama",Title}.Contains(p.ProcessName,StringComparer.OrdinalIgnoreCase))return false;
                return paths.Contains(p.MainModule.FileName,StringComparer.OrdinalIgnoreCase);
            }catch{return false;}
        }).ToArray();
    }
    internal static void Stop(){
        var procs=Owned();
        if(procs.Any(p=>p.ProcessName==Title))throw new Exception("Close the installed Studio window first.");
        if(procs.Length==0)return;
        if(MessageBox.Show("Stop this installation’s local services? Any unfinished renders, AI work or downloads will be interrupted. Finish them first.",Title,MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)
            throw new OperationCanceledException();
        foreach(var p in procs)if(!p.HasExited){p.Kill();p.WaitForExit(15000);}
    }
    internal static void Remove(){
        RequireOwned();
        string tmp=Join(Path.GetTempPath(),"Studio-remove-"+Guid.NewGuid().ToString("N")+".exe");
        File.Copy(Exe,tmp);
        Process.Start(new ProcessStartInfo(tmp,"--finish-remove "+Process.GetCurrentProcess().Id){UseShellExecute=false,CreateNoWindow=true});
    }
    internal static void FinishRemove(int pid){
        RequireOwned();
#if !QA
        if(!Path.GetFileName(Exe).StartsWith("Studio-remove-"))throw new Exception("Use Windows Installed apps to remove Studio.");
        try{Process.GetProcessById(pid).WaitForExit(10000);}catch(ArgumentException){}
        if(MessageBox.Show("Remove Studio and its private runtimes? Projects, models and preferences will be preserved.",Title,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
        Stop();
#endif
        if(Owned().Length>0)throw new IOException("Studio is in use.");
        RemoveTree(Runtime);
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        foreach(var file in new[]{Link(Menu,Title),Link(Menu,"Studio maintenance"),Link(Desk,Title),Link(Desk,Title+" 61")})
            if(File.Exists(file)&&string.Equals((string)shell.CreateShortcut(file).TargetPath,Boot,StringComparison.OrdinalIgnoreCase))File.Delete(file);
        if(Directory.Exists(Menu)&&!Directory.EnumerateFileSystemEntries(Menu).Any())Directory.Delete(Menu);
        if(File.Exists(Boot))File.Delete(Boot);
        Registry.CurrentUser.DeleteSubKeyTree(Key,false);
#if !QA
        MessageBox.Show("Studio was removed. Your data remains in "+Data,Title);
#endif
    }
    static Process Launch(string exe,string args,string cwd) => Process.Start(new ProcessStartInfo(exe,args){
        UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=cwd});
    internal static string GPU(){
        try{
            using(var p=Process.Start(new ProcessStartInfo(Join(Environment.SystemDirectory,"nvidia-smi.exe"),"--query-gpu=compute_cap --format=csv,noheader"){
                RedirectStandardOutput=true,UseShellExecute=false,CreateNoWindow=true})){
                if(p.WaitForExit(5000)&&p.ExitCode==0)return p.StandardOutput.ReadLine()??"";
            }
        }catch{}
        return "";
    }
    internal static int Open(bool qa=false){
        if(!qa)RequireOwned();
        string gpu=qa?"":GPU();
        Action<string,string> set=(name,value)=>Environment.SetEnvironmentVariable(name,value);
        string models=Join(Data,"video","models");
        set("ADS_MANAGED","1");
        set("ADS_H3_ATTENTION",gpu=="12.0"?"spark":"dense");
        set("ADS_IDEOGRAM_MODELS",Join(Data,"image","models"));
        set("ADS_VISION_MODELS",Join(models,"director_vision"));
        set("ADS_H3_PROMPTOR",Join(Runtime,"Promptor"));
        set("ADS_H3_PROFILES",Join(Data,"Profiles"));
        set("CS_IDEOGRAM_URL","http://127.0.0.1:18189");
        set("CS_AUDIO_ENV_ROOT",Join(Data,"audio_env"));
        set("CS_AUDIO_MODEL_ROOT",Join(Data,"audio_models"));
        set("CS_IMAGE_MODEL_ROOT",Join(Data,"image_models"));
        set("ADS_FFMPEG",Join(Runtime,"ffmpeg","ffmpeg-9.0.2-essentials_build","bin","ffmpeg.exe"));
        set("CS_VISION_HOME",Join(Data,"vision_models"));
        set("CS_VISION_PYTHON",Join(Data,@"vision_models\env\Scripts\python.exe"));
        set("DOTNET_ROOT_X64",Join(Runtime,"dotnet"));
        set("DOTNET_ROOT",Join(Runtime,"dotnet"));
        set("PYTHONPATH",null);set("PYTHONHOME",null);
        set("PATH",Join(Runtime,"ffmpeg","ffmpeg-9.0.2-essentials_build","bin")+";"+Join(Runtime,"node","node-v24.20.0-win-x64")+";"+Environment.GetEnvironmentVariable("PATH"));
        if(!qa&&File.Exists(Join(Runtime,"ollama","ollama.exe"))&&!Listening(11434)){
            set("OLLAMA_HOST","127.0.0.1:11434");
            Launch(Join(Runtime,"ollama","ollama.exe"),"serve",Join(Runtime,"ollama"));
        }
        foreach(string role in new[]{"image","video"}){
            int port=role=="image"?18189:18188;
            bool exists=Owned().Any(p=>string.Equals(p.MainModule.FileName,Python(role),StringComparison.OrdinalIgnoreCase));
            if(Listening(port)&&!exists)throw new Exception("Local port "+port+" is occupied by a different service. Close that service and try again.");
            if(exists)continue;
            string args="-s ComfyUI\\main.py --windows-standalone-build --disable-auto-launch --listen 127.0.0.1 --port "+port+" --cache-none --disable-pinned-memory";
            Directory.CreateDirectory(Join(Data,"logs"));
            args+=" --verbose INFO "+Quote(Join(Data,"logs",role+".log"));
            if(gpu.Length==0)args+=" --cpu";
            foreach(string k in new[]{"models","user","input","output","temp"}){
                string dir=Join(Data,role,k);
                Directory.CreateDirectory(dir);
                args+=" --"+k+"-directory "+Quote(dir);
            }
            Launch(Python(role),args,Join(Runtime,role));
        }
        var desktop=Launch(Join(Runtime,"Desktop",Title+".exe"),qa?"--verify":"",Join(Runtime,"Desktop"));
        if(!qa)return 0;
        if(!desktop.WaitForExit(240000))throw new Exception("Desktop startup timed out.");
        return desktop.ExitCode;
    }
    [STAThread] static int Main(string[] args){
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
        try{
            Home=Installed;
            string op=args.FirstOrDefault();
            if(op=="--verify"){Verify();return 0;}
#if QA
            if(op=="--qa-wizard"){
                var w=new Wizard{Opacity=0,ShowInTaskbar=false};
                w.Shown+=(s,e)=>{using(var b=new Bitmap(w.Width,w.Height)){w.DrawToBitmap(b,w.ClientRectangle);b.Save(args[1],System.Drawing.Imaging.ImageFormat.Png);}w.Close();};
                Application.Run(w);
                Console.WriteLine("WebView "+Webview()+" VC++ "+HasVC());
                return 0;
            }
            if(op=="--qa-http"){
                Cache=Path.GetFullPath(args[1]);Directory.CreateDirectory(Cache);
                Console.WriteLine(Fetch(Read("packages.lock").Split('\n')[0].Trim().Split('|'),1));
                return 0;
            }
            if(op=="--qa-register"){
                Home=Path.GetFullPath(args[1]);
                if(!File.Exists(Join(Runtime,".ads-runtime"))||Installed!=null)throw new Exception("QA root required");
                Register(true);
                RequireOwned();
                Console.WriteLine("QA registration and shortcut created.");
                return 0;
            }
            if(op=="--qa-remove"){
                if(Home!=Path.GetFullPath(args[1]))throw new Exception("Wrong test installation");
                FinishRemove(0);
                return 0;
            }
            if(op=="--qa"||op=="--qa-open"){
                Home=Path.GetFullPath(args[1]);Cache=Path.GetFullPath(args[2]);
                Status=(s,n)=>Console.WriteLine(DateTime.Now+" "+s);
                if(op=="--qa")Execute(false,true,true);
                else return Open(true);
                return 0;
            }
#endif
            if(op=="--finish-remove"){FinishRemove(int.Parse(args[1]));return 0;}
            using(var mutex=new Mutex(true,@"Local\AIStudio61Setup",out bool first)){
                if(!first){MessageBox.Show("Another Studio setup is already open.",Title);return 1;}
                if(op=="--remove"){Remove();return 0;}
                if(op=="--open")return Open();
                Application.Run(new Wizard());
            }
            return 0;
        }catch(OperationCanceledException){return 1;}
        catch(Exception e){
#if QA
            Console.WriteLine(e);
#else
            MessageBox.Show(e.Message,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
#endif
            return 1;
        }
    }
}

sealed class Wizard : Form {
    static float ScaleForScreen(){
        using(var g=Graphics.FromHwnd(IntPtr.Zero)){
            float dpi=g.DpiX/96f;
            var screen=Screen.PrimaryScreen.WorkingArea;
            return Math.Min(dpi,Math.Min((screen.Height-66*dpi)/645f,(screen.Width-36*dpi)/694f));
        }
    }
    readonly float factor=ScaleForScreen();
    int Px(int units)=>(int)Math.Round(units*factor);
    Font Face(int size,bool bold=false)=>new Font("Segoe UI",size*factor*4/3,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel);
    readonly Color gold=Color.FromArgb(240,202,132), ink=Color.FromArgb(21,23,29), dim=Color.FromArgb(184,189,201);
    TextBox location;
    CheckBox consent,desktop,ollama;
    Label detail,stage;
    Button next,close,browse,stop;
    ProgressBar bar;
    bool working,done;
    CancellationTokenSource cancellation;
    readonly bool repair=Install.Installed!=null;
    T Add<T>(T c,int x,int y,int w,int h) where T:Control{c.SetBounds(Px(x),Px(y),Px(w),Px(h));Controls.Add(c);return c;}
    Label TextAt(string s,int y,int h,int size,Color color,bool bold=false)=>Add(new Label{
        Text=s,Font=Face(size,bold),ForeColor=color},34,y,624,h);
    Button ActionAt(string text,int x,int y,int width,bool primary=false){
        var b=Add(new Button{Text=text,FlatStyle=FlatStyle.Flat,ForeColor=primary?ink:ForeColor,
            BackColor=primary?gold:Color.FromArgb(44,48,57),Cursor=Cursors.Hand},x,y,width,39);
        b.FlatAppearance.BorderSize=0;return b;
    }
    CheckBox Choice(string s,int y,bool value)=>Add(new CheckBox{Text=s,Checked=value,ForeColor=ForeColor},36,y,625,29);
    public Wizard(){
        Text=Install.Title+"  •  Setup";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode=AutoScaleMode.None;
        Font=Face(10);BackColor=ink;ForeColor=Color.White;
        FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;
        StartPosition=FormStartPosition.CenterScreen;ClientSize=new Size(Px(694),Px(645));
        TextAt("AI DIRECTOR STUDIO     /     WINDOWS   1.63.0",28,24,10,gold,true);
        TextAt(repair?"Manage your studio":"Set up your studio",61,53,25,ForeColor,true);
        TextAt("Install the desktop app, image and video services, Python, .NET, FFmpeg and Node.js. Setup checks WebView2 and Visual C++ and installs them if needed.",122,54,10,dim);
        string gpu=Install.GPU();
        TextAt(gpu.Length==0?"No NVIDIA driver detected. CPU mode is for editing and setup.":"NVIDIA compute "+gpu+"   ·   "+(gpu=="12.0"?"Spark-H3 acceleration":"Standard attention"),184,31,10,gold);
        TextAt("Install location",228,25,10,ForeColor,true);
        location=Add(new TextBox{Text=Install.Installed??Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"ADS61"),
            ReadOnly=repair,Font=Face(11),BackColor=Color.FromArgb(44,48,57),ForeColor=ForeColor,BorderStyle=BorderStyle.FixedSingle},36,263,498,30);
        browse=ActionAt("Browse…",548,256,108);browse.Enabled=!repair;
        browse.Click+=(s,e)=>{using(var d=new FolderBrowserDialog{Description="Choose a drive or parent folder for Studio"}){
            if(d.ShowDialog()==DialogResult.OK)location.Text=Path.Combine(d.SelectedPath,"ADS61");}};
        desktop=Choice("Create a desktop shortcut",312,true);
        ollama=Choice("Include Ollama for local AI",346,true);
        detail=TextAt("",388,54,10,dim);
        ollama.CheckedChanged+=(s,e)=>SizeInfo();SizeInfo();
        consent=Choice("I agree to download and install these components on this PC.",449,false);
        stage=TextAt(repair?"Repair replaces the runtime and preserves your films and models.":"Models are separate. Review each download in Model Center.",497,52,10,dim);
        bar=Add(new ProgressBar(),36,551,620,6);
        stop=ActionAt("Stop services",36,580,139);stop.Visible=repair;
        stop.Click+=(s,e)=>{try{Install.RequireOwned();Install.Stop();stage.Text="Local services stopped.";}catch(OperationCanceledException){}catch(Exception ex){stage.Text=ex.Message;}};
        close=ActionAt("Cancel",363,580,118);
        close.Click+=(s,e)=>{if(working){cancellation.Cancel();stage.Text="Stopping safely…";}else Close();};
        next=ActionAt(repair?"Repair":"Install",494,580,162,true);
        next.EnabledChanged+=(s,e)=>next.BackColor=next.Enabled?gold:Color.FromArgb(62,64,69);
        next.Enabled=false;consent.CheckedChanged+=(s,e)=>next.Enabled=consent.Checked;
        ActiveControl=consent;
        next.Click+=async(s,e)=>await Go();
        FormClosing+=(s,e)=>{if(working){e.Cancel=true;cancellation.Cancel();}};
    }
    void SizeInfo(){detail.Text=(ollama.Checked?"6.21":"4.47")+" GB of runtime downloads  ·  Allow 23 GB free during setup.\r\nPlan additional space for models. Windows may ask for permission.";}
    async Task Go(){
        try{
            if(done){Install.Open();Close();return;}
            if(!consent.Checked)return;
            Install.Home=location.Text;
            if(repair){Install.RequireOwned();Install.Stop();}
            Install.CheckHome();
            working=true;next.Enabled=stop.Enabled=location.Enabled=desktop.Enabled=ollama.Enabled=browse.Enabled=consent.Enabled=false;
            cancellation=new CancellationTokenSource();
            Install.Cancel=cancellation.Token;
            Install.Status=(s,n)=>BeginInvoke(new Action(()=>{stage.Text=s;bar.Value=n;}));
            bool shortcut=desktop.Checked,local=ollama.Checked;
            await Task.Run(()=>Install.Execute(shortcut,local));
            done=true;next.Text="Open Studio";close.Text="Finish";
            stage.Text="Ready. Open Model Center in Studio to choose models for this PC.";
        }catch(Exception e){
            stage.Text=cancellation?.IsCancellationRequested==true?"Setup stopped. Reopen setup to resume.":e.Message;
            if(!done)next.Text="Retry";
            if(!(e is OperationCanceledException)&&cancellation?.IsCancellationRequested!=true)
                MessageBox.Show(this,e.Message,Text,MessageBoxButtons.OK,MessageBoxIcon.Warning);
        }finally{
            working=false;
            if(!done){
                location.Enabled=desktop.Enabled=ollama.Enabled=consent.Enabled=stop.Enabled=true;
                browse.Enabled=!repair;
            }
            next.Enabled=true;
        }
    }
}
