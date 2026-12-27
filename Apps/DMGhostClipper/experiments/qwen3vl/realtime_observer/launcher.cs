using System;
using System.Diagnostics;

public class Launcher {
    [STAThread]
    public static void Main() {
        var home = AppDomain.CurrentDomain.BaseDirectory;
        Process.Start(new ProcessStartInfo {
            FileName = System.IO.Path.Combine(home, @".venv\Scripts\pythonw.exe"),
            Arguments = "dashboard.py",
            WorkingDirectory = home,
            UseShellExecute = false
        });
    }
}
