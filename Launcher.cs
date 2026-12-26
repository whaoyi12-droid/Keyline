using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
using System.Reflection;

[assembly: AssemblyTitle("Keyline")]
[assembly: AssemblyVersion("1.0.0.0")]
static class Launcher {
    [STAThread]
    static void Main(){
        var dir=AppDomain.CurrentDomain.BaseDirectory;
        var python=Environment.GetEnvironmentVariable("KEYLINE_PYTHON");
        if(String.IsNullOrEmpty(python)) python=Environment.GetEnvironmentVariable("MINISKYDIVE_PYTHON");
        var venv=Path.Combine(dir,@".venv\Scripts\pythonw.exe");
        if(String.IsNullOrEmpty(python)) python=File.Exists(venv)?venv:"pythonw.exe";
        try {
            if(!File.Exists(Path.Combine(dir,"controls.exe")) || !File.Exists(Path.Combine(dir,"island.py")))
                throw new FileNotFoundException("请从包含 island.py 和 controls.exe 的项目文件夹运行。");
            var psi=new ProcessStartInfo(python,"-B -X utf8 island.py");
            psi.WorkingDirectory=dir;
            psi.UseShellExecute=false;
            psi.CreateNoWindow=true;
            Process.Start(psi);
        } catch (Exception e) {
            MessageBox.Show(e.Message,"Keyline",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        }
    }
}
