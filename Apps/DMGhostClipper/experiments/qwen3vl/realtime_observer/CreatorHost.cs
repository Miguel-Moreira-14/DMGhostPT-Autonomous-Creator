using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("DMGhostPT")]
[assembly: AssemblyProduct("DMGhostPT")]
[assembly: AssemblyCompany("DMGhostPT")]
[assembly: AssemblyDescription("DMGhostPT Autonomous Creator")]
[assembly: AssemblyVersion("1.2.0.0")]

internal class CreatorHost {
    const string Id = "DMGhostPT.AutonomousCreator";
    const string Title = "DMGhostPT Autonomous Creator";

    [DllImport("shell32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern int SetCurrentProcessExplicitAppUserModelID(string id);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr LoadLibraryEx(string name, IntPtr reserved, uint flags);
    [DllImport("python312.dll",CallingConvention=CallingConvention.Cdecl)]
    static extern int Py_Main(int argc,IntPtr argv);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr hwnd,int cmd);

    [StructLayout(LayoutKind.Sequential, Pack=4)]
    struct Key { public Guid fmt; public uint pid; }
    [StructLayout(LayoutKind.Explicit, Size=24)]
    struct Value { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr ptr; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface Store {
        void GetCount(out uint count);
        void GetAt(uint n,out Key key);
        void GetValue(ref Key key,out Value value);
        void SetValue(ref Key key,ref Value value);
        void Commit();
    }
    static void Shortcut(string folder,string name) {
        string path=Path.Combine(folder,name+".lnk");
        string exe=Assembly.GetExecutingAssembly().Location;
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(path);
        link.TargetPath=exe;
        link.WorkingDirectory=Path.GetDirectoryName(exe);
        link.Arguments="";
        link.IconLocation=exe+",0";
        link.Description=Title;
        link.Save();
        object obj=Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046")));
        IPersistFile file=(IPersistFile)obj;
        file.Load(path,2);
        Store store=(Store)obj;
        Key key=new Key {fmt=new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"),pid=5};
        Value val=new Value {vt=31,ptr=Marshal.StringToCoTaskMemUni(Id)};
        try { store.SetValue(ref key,ref val); store.Commit(); file.Save(path,true); }
        finally { Marshal.FreeCoTaskMem(val.ptr); }
    }

    static int Run(string[] args) {
        IntPtr[] ptrs=Array.ConvertAll(args,Marshal.StringToHGlobalUni);
        IntPtr list=Marshal.AllocHGlobal((args.Length+1)*IntPtr.Size);
        try {
            Marshal.Copy(ptrs,0,list,args.Length);
            Marshal.WriteIntPtr(list,args.Length*IntPtr.Size,IntPtr.Zero);
            return Py_Main(args.Length,list);
        } finally {
            Marshal.FreeHGlobal(list);
            foreach(IntPtr p in ptrs) Marshal.FreeHGlobal(p);
        }
    }

    [STAThread] static int Main(string[] args) {
        try {
            Marshal.ThrowExceptionForHR(SetCurrentProcessExplicitAppUserModelID(Id));
            if(args.Length==1 && args[0]=="--shortcuts") {
                Shortcut(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"DMGhostPT");
                Shortcut(Environment.GetFolderPath(Environment.SpecialFolder.Programs),Title);
                return 0;
            }
            foreach(Process p in Process.GetProcessesByName("DMGhostPT")) {
                if(p.Id==Process.GetCurrentProcess().Id || p.MainWindowTitle!=Title)continue;
                if(IsIconic(p.MainWindowHandle))ShowWindowAsync(p.MainWindowHandle,9);
                SetForegroundWindow(p.MainWindowHandle);
                return 0;
            }
            string root=AppDomain.CurrentDomain.BaseDirectory;
            string script=Path.Combine(root,@"experiments\qwen3vl\realtime_observer\creator.py");
            if(!File.Exists(script))throw new FileNotFoundException("Ficheiros do Creator em falta.");
            string python=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\Python\Python312\pythonw.exe");
            if(!File.Exists(python))python=(string)Registry.GetValue(@"HKEY_LOCAL_MACHINE\Software\Python\PythonCore\3.12\InstallPath","WindowedExecutablePath","");
            if(!File.Exists(python))throw new FileNotFoundException("É necessário o runtime Python 3.12 x64 com Tcl/Tk.");
            string dll=Path.Combine(Path.GetDirectoryName(python),"python312.dll");
            if(LoadLibraryEx(dll,IntPtr.Zero,0x1100)==IntPtr.Zero)throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            Environment.CurrentDirectory=root;
            int code=Run(new string[]{python,"-I","-S","-B","-c",
              "import sys,os,runpy; sys.argv=sys.argv[1:]; sys.path.insert(0,os.path.dirname(sys.argv[0])); runpy.run_path(sys.argv[0],run_name='__main__')",script});
            if(code!=0)throw new Exception("O Creator não iniciou corretamente. Verifica a instalação e os modelos locais.");
            return 0;
        }catch(Exception e){MessageBox.Show(e.Message,Title);return 1;}
    }
}
