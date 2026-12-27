using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;
using Microsoft.Win32;

class Setup {
    const string title="DMGhostPT Autonomous Creator";
    [STAThread] static int Main(string[] args) {
        bool test=args.Length==2 && args[0]=="--extract";
        try {
            string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string root=test?Path.GetFullPath(args[1]):Path.Combine(local,"DMGhostPT","Creator-"+Guid.NewGuid().ToString("N").Substring(0,8));
            string py=Path.Combine(local,@"Programs\Python\Python312\pythonw.exe");
            if(!test){
                if(!File.Exists(py)) py=(string)Registry.GetValue(@"HKEY_LOCAL_MACHINE\Software\Python\PythonCore\3.12\InstallPath","WindowedExecutablePath","");
                if(!File.Exists(py)) throw new Exception("Instale o Python 3.12 x64 com Tcl/Tk.");
                if(MessageBox.Show("Instalar para este utilizador e criar atalhos no ambiente de trabalho e no menu Iniciar?\nRequer FFmpeg e FFprobe.",title,MessageBoxButtons.YesNo)!=DialogResult.Yes)return 0;
            }
            if(Directory.Exists(root))throw new IOException("Destino ocupado.");
            using(Stream s=Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
            using(var zip=new ZipArchive(s,ZipArchiveMode.Read)) zip.ExtractToDirectory(root);
            if(test)return 0;
            string host=Path.Combine(root,"DMGhostPT.exe");
            using(var install=Process.Start(new ProcessStartInfo(host,"--shortcuts"){UseShellExecute=false,WorkingDirectory=root})){
                install.WaitForExit();
                if(install.ExitCode!=0)throw new Exception("Falha ao criar os atalhos DMGhostPT.");
            }
            Process.Start(new ProcessStartInfo(host){WorkingDirectory=root});
            return 0;
        }catch(Exception e){if(!test)MessageBox.Show(e.Message,title);return 1;}
    }
}
