// The Opensky ActiveWindow class is compiled without changes. Limit every
// request to the caller's original foreground HWND. Only probe the final point.
using System;
using System.Text;
using System.IO;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using System.Diagnostics;

public static class MiniBridge {
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr ctx);
    public class Request {
        public long hwnd;
        public string op, name, id, window;
        public int x, y;
    }
    static object Answer(Request q) {
        var h = new IntPtr(q.hwnd);
        if (h==IntPtr.Zero || GetForegroundWindow()!=h) return new {error="focus"};
        var view = new ActiveWindow(Process.GetCurrentProcess().Id);
        if (q.op=="probe" || q.op=="invoke") {
            if (q.window!=null && q.window!=view.window) return new {error="changed"};
            view.Probe(q.x,q.y);
            if (!view.Active() || GetForegroundWindow()!=h || view.controls.Count!=1) return new {error="blocked"};
            var item=view.controls[0];
            if (q.id!=null && item.id!=q.id) return new {error="changed"};
            if (q.op=="invoke") return new {ok=view.Press()};
            return new {item,view.window,view.pointerOnly};
        }
        if (q.op=="list") {
            view.Walk(false);
            if (!view.Active()) return new {error="focus"};
            return new {items=view.controls,view.window,view.truncated};
        }
        var root=AutomationElement.FromHandle(h);
        if (q.op=="focus") {
            var a=AutomationElement.FocusedElement;
            if (a==null) return new {ok=false};
            if (a.Current.IsPassword) return new {ok=false,secret=true};
            if (a.Current.ProcessId!=root.Current.ProcessId) return new {ok=false};
            string label=(a.Current.Name??"").ToLowerInvariant();
            return new {ok=true,role=a.Current.ControlType.ProgrammaticName,
                search=label.Contains("搜索") || label.Contains("search") || label.Contains("查找")};
        }
        var match=new PropertyCondition(AutomationElement.NameProperty,q.name,PropertyConditionFlags.IgnoreCase);
        var hits=root.FindAll(TreeScope.Descendants,match);
        var items=new List<object>();
        foreach(AutomationElement a in hits) {
            var c=a.Current;
            if (c.IsOffscreen || !c.IsEnabled || c.IsPassword) continue;
            var type=c.ControlType;
            if(type!=ControlType.Button && type!=ControlType.TabItem && type!=ControlType.CheckBox &&
               type!=ControlType.RadioButton && type!=ControlType.MenuItem && type!=ControlType.Hyperlink) continue;
            var r=c.BoundingRectangle;
            if(r.IsEmpty || r.Width<3 || r.Height<3) continue;
            items.Add(new {x=r.X,y=r.Y,width=r.Width,height=r.Height,name=q.name,role=c.ControlType.ProgrammaticName});
            if(items.Count>=3) break;
        }
        if (!view.Active()) return new {error="focus"};
        return new {items,view.window};
    }
    [MTAThread] public static void Main() {
        SetThreadDpiAwarenessContext(new IntPtr(-4));
        var reader=new StreamReader(Console.OpenStandardInput(),Encoding.UTF8);
        var writer=new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)){AutoFlush=true};
        var json=new JavaScriptSerializer();
        string line;
        while ((line=reader.ReadLine())!=null) {
            try { writer.WriteLine(json.Serialize(Answer(json.Deserialize<Request>(line)))); }
            catch(Exception) { writer.WriteLine("{\"error\":\"unavailable\"}"); }
        }
    }
}
