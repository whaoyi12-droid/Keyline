// Isolated WinForms exercise. There is no file or network action.
using System;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;
public static class WindowTest {
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [STAThread] public static void Main(string[] args) {
        SetThreadDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        if(Array.IndexOf(args,"/chat")>=0){ Application.Run(new PaintedChat()); return; }
        var f=new Form {Text="MiniSkydive · 本机练习",ClientSize=new Size(950,550),
            BackColor=Color.White,StartPosition=FormStartPosition.CenterScreen,Font=new Font("Microsoft YaHei UI", 14)};
        var title=new Label {Text="波形查看器",Bounds=new Rectangle(58,45,810,65),Font=new Font(f.Font,FontStyle.Bold)};
        var sub=new Label {Text="选择一个通道和显示方式，然后查看结果。",Bounds=new Rectangle(58,122,860,60)};
        var one=new RadioButton {Text="通道一",Checked=true,Bounds=new Rectangle(60,205,210,70)};
        var two=new RadioButton {Text="通道二",Bounds=new Rectangle(318,205,210,70)};
        var three=new RadioButton {Text="通道三",Bounds=new Rectangle(590,205,210,70)};
        var option=new CheckBox {Text="显示网格",Bounds=new Rectangle(60,310,280,66)};
        var preview=new Button {Text="查看结果",Bounds=new Rectangle(60,420,225,74)};
        var state=new Label {Bounds=new Rectangle(325,436,590,65)};
        preview.Click+=delegate {
            state.Text=(one.Checked?one.Text:two.Checked?two.Text:three.Text)+(option.Checked?" · 网格开启":" · 网格关闭");
            f.Text="MiniSkydive · "+state.Text;
        };
        f.Controls.AddRange(new Control[]{title,sub,one,two,three,option,preview,state});
        Application.Run(f);
    }
}

// No Edit control, no clipboard, no send handler. Exercise Unicode input on a canvas.
sealed class PaintedChat : Form {
    readonly Rectangle draft = new Rectangle(293,408,654,137);
    bool editing;
    string text="";
    public PaintedChat(){
        Text="MiniSkydive · 草稿练习";
        ClientSize=new Size(970,570);
        StartPosition=FormStartPosition.CenterScreen;
        Font=new Font("Microsoft YaHei UI",14);
        BackColor=Color.White;
        DoubleBuffered=true;
    }
    protected override void OnPaint(PaintEventArgs e){
        var g=e.Graphics;
        g.Clear(Color.White);
        g.FillRectangle(Brushes.AliceBlue,0,0,265,570);
        g.DrawString("模拟聊天",Font,Brushes.SlateGray,26,23);
        g.FillRectangle(Brushes.LightSteelBlue,0,84,265,74);
        g.DrawString("小林",Font,Brushes.Black,35,103);
        g.DrawString("小林",Font,Brushes.Black,300,20);
        g.DrawLine(Pens.LightGray,265,71,970,71);
        g.DrawString("明天见。",Font,Brushes.DarkSlateGray,300,145);
        g.DrawRectangle(editing?Pens.CornflowerBlue:Pens.LightGray,draft);
        g.DrawString(text.Length==0?"输入消息":text,Font,text.Length==0?Brushes.Gray:Brushes.Black,309,423);
    }
    protected override void OnMouseMove(MouseEventArgs e){
        Cursor=draft.Contains(e.Location)?Cursors.IBeam:Cursors.Default;
    }
    protected override void OnMouseDown(MouseEventArgs e){
        editing=draft.Contains(e.Location);
        Invalidate();
    }
    protected override void OnKeyPress(KeyPressEventArgs e){
        if(editing && !char.IsControl(e.KeyChar)){
            text+=e.KeyChar;
            Text="MiniSkydive · 草稿练习 · "+text;
            Invalidate();
        }
    }
}
