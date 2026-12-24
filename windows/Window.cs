using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("VRAM & Boot Switcher")]
[assembly: AssemblyProduct("VRAM & Boot Switcher")]
[assembly: AssemblyDescription("Choose the next boot entry, reserved VRAM and power action")]
[assembly: AssemblyCopyright("Copyright (c) 2026 MeditaterC. MITNC-1.0. See embedded LICENSE.")]
[assembly: AssemblyVersion("1.5.0.0")]
[assembly: AssemblyFileVersion("1.5.0.0")]

namespace UmaBoot {
    sealed class Selector : Form {
        readonly Menu menu;
        readonly Choice[] drafts;
        readonly int[] values;
        readonly ToolTip hint = new ToolTip { AutoPopDelay = 18000 };
        internal readonly Panel Sheet = new Panel { Dock = DockStyle.Fill, AutoScroll = true };
        internal readonly ChoiceList Target = new ChoiceList(), SizeBox = new ChoiceList();
        internal readonly RadioButton Restart = new PowerChoice(), Off = new PowerChoice();
        internal readonly Button Go = new ActionButton(true), Back = new ActionButton(false);
        internal readonly Label[] Headings = new Label[3];
        readonly Label warning = new Label { UseMnemonic=false, AutoSize=false };
        readonly Panel line = new Panel();
        int active = -1, dpi;
        Font uiFont;
        internal Choice Selection { get { return new Choice { Mib=values[SizeBox.SelectedIndex], Off=Off.Checked }; } }
        internal BootEntry Destination { get { return menu.Rows[active]; } }

        internal Selector(Menu catalog, IPreferences prefs) {
            menu = catalog;
            drafts = menu.Rows.Select(e => menu.Load(prefs,e)).ToArray();
            values = menu.Memory == null ? new [] {0} : menu.Memory.Sizes.Values.OrderBy(n => n).ToArray();
            Text = Program.Title;
            // The manifest and Reflow own all scaling. A second WinForms scaling pass
            // would resize controls without resizing native combo-box text consistently.
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            StartPosition = FormStartPosition.CenterScreen;
            MaximizeBox = false;
            if (Native) Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            BackColor = SystemInformation.HighContrast ? SystemColors.Window : Look.Canvas;
            ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : Look.Ink;
            line.BackColor = SystemInformation.HighContrast ? SystemColors.WindowText : Look.Edge;
            Controls.Add(Sheet);
            var labels = new [] { Ui.Text("Next boot","下次启动"), Ui.Text("Reserved VRAM","预留显存"), Ui.Text("Power","电源操作") };
            for (int i=0; i<3; i++) {
                Headings[i] = new FieldLabel(i,labels[i]);
                Sheet.Controls.Add(Headings[i]);
            }
            Sheet.Controls.AddRange(new Control[] { Target, SizeBox, Restart, Off, line, warning, Back, Go });
            Target.AccessibleName = labels[0];
            SizeBox.AccessibleName = labels[1];
            Target.Caption = (i,closed) => menu.Rows[i].Label;
            Target.TagText = delegate(int i, bool closed) {
                var row = menu.Rows[i];
                bool number = !closed || menu.Rows.Count(e => String.Equals(e.Label,row.Label,StringComparison.OrdinalIgnoreCase)) > 1;
                string id = number ? BootEntry.Name(row.Index) : "";
                if (!row.Current) return id;
                return id + (number ? " · " : "") + Ui.Text("Current","当前");
            };
            Target.Items.AddRange(menu.Rows.Select(r => r.Title).ToArray());
            SizeBox.Caption = delegate(int i, bool closed) {
                if (menu.Memory == null) return Ui.Text("Unavailable","不可用");
                if (i != 0) return Vram.Format(values[i]);
                return Ui.Text("Keep current","保持不变") + " · " + Vram.Format(menu.Memory.Sizes[menu.Memory.Current]);
            };
            SizeBox.Items.AddRange(values.Select(n => n == 0 ? Ui.Text("Keep current", "保持不变") : Vram.Format(n)).ToArray());
            SizeBox.SelectedIndex = 0;
            SizeBox.Enabled = values.Length > 1;
            if (menu.Memory != null) {
                SizeBox.AccessibleDescription = Ui.Text("Current VRAM ", "当前显存 ") + Vram.Format(menu.Memory.Sizes[menu.Memory.Current]);
                hint.SetToolTip(SizeBox, SizeBox.AccessibleDescription);
            }
            Restart.Text = Ui.Text("Restart", "重启");
            Restart.Checked = true;
            Off.Text = Ui.Text("Shut down", "关机");
            Back.Text = Ui.Text("Cancel", "取消");
            hint.SetToolTip(Go, Ui.Text("Applies immediately.", "点击后立即执行。"));
            Back.DialogResult = DialogResult.Cancel;
            Go.DialogResult = DialogResult.OK;
            AcceptButton = CancelButton = Back;
            if (menu.Pending.HasValue) {
                warning.Text = Ui.Text("Already scheduled to boot ", "已有一次性启动计划 ") + BootEntry.Name(menu.Pending.Value);
                warning.ForeColor = SystemInformation.HighContrast ? ForeColor : Look.Dark ? Color.FromArgb(255,202,116) : Color.FromArgb(153,67,9);
            } else warning.Visible = false;
            Target.SelectedIndexChanged += delegate {
                if (active >= 0 && SizeBox.SelectedIndex >= 0) drafts[active] = Selection;
                active = Target.SelectedIndex;
                if (active >= 0) {
                    hint.SetToolTip(Target, Destination.Title + Environment.NewLine + Destination.Details);
                    Target.AccessibleDescription = Destination.Details;
                    SizeBox.SelectedIndex = Array.IndexOf(values,drafts[active].Mib);
                    if (drafts[active].Off) Off.Checked = true;
                    else Restart.Checked = true;
                }
                UpdateAction();
            };
            Restart.CheckedChanged += delegate { UpdateAction(); };
            Off.CheckedChanged += delegate { UpdateAction(); };
            SizeBox.SelectedIndexChanged += delegate { UpdateAction(); };
            Target.SelectedIndex = menu.Default(prefs);
            UpdateAction();
        }

        void UpdateAction() {
            Go.Text = Off.Checked ? Ui.Text("Shut down now", "立即关机") : Ui.Text("Restart now", "立即重启");
            Go.Enabled = active >= 0 && SizeBox.SelectedIndex >= 0 &&
                         Off.Checked != Restart.Checked && menu.Pending == null;
        }

        static bool Native { get { return Environment.OSVersion.Platform == PlatformID.Win32NT; } }
        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);
        [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr hwnd);
        int WindowDpi() {
            if (Native) {
                try {
                    uint d = GetDpiForWindow(Handle);
                    if (d > 0) return (int)d;
                } catch (EntryPointNotFoundException) { }
            }
            using (var g = CreateGraphics()) return (int)Math.Round(g.DpiX);
        }
        protected override void OnLoad(EventArgs e) {
            base.OnLoad(e);
            if (Native && Look.Dark) {
                int dark=1;
                try { DwmSetWindowAttribute(Handle,20,ref dark,sizeof(int)); }
                catch (DllNotFoundException) { }
                catch (EntryPointNotFoundException) { }
            }
            var area = Screen.FromControl(this).WorkingArea;
            Reflow(WindowDpi(),area.Size);
            Location = new Point(area.Left + (area.Width-Width)/2, area.Top + (area.Height-Height)/2);
        }

        protected override void WndProc(ref Message m) {
            const int WM_DPICHANGED = 0x02E0;
            if (m.Msg == WM_DPICHANGED && m.LParam != IntPtr.Zero && dpi != 0) {
                var suggested = Rectangle.FromLTRB(Marshal.ReadInt32(m.LParam), Marshal.ReadInt32(m.LParam,4),
                    Marshal.ReadInt32(m.LParam,8), Marshal.ReadInt32(m.LParam,12));
                var area = Screen.FromRectangle(suggested).WorkingArea;
                Reflow((int)(m.WParam.ToInt64() & 0xffff),area.Size);
                Location = new Point(Math.Max(area.Left, Math.Min(suggested.Left, area.Right-Width)),
                                     Math.Max(area.Top, Math.Min(suggested.Top, area.Bottom-Height)));
                m.Result = IntPtr.Zero;
                return;
            }
            base.WndProc(ref m);
        }

        int Px(int logical) { return (logical*dpi+48)/96; }
        int TextWidth(string s) { return TextRenderer.MeasureText(s,Font,Size.Empty,Look.Text).Width; }

        // Always derive dimensions from the new DPI and the active font, never the last pixel bounds.
        internal void Reflow(int nextDpi, Size work) {
            if (nextDpi <= 0) return;
            SuspendLayout();
            Sheet.SuspendLayout();
            try {
                Sheet.AutoScrollPosition = Point.Empty;
                if (dpi != nextDpi || uiFont == null) {
                    dpi = nextDpi;
                    var old = uiFont;
                    float em = Math.Max(14f, SystemFonts.MessageBoxFont.SizeInPoints * 96f / 72f);
                    Font = uiFont = new Font(Ui.Text("Segoe UI","Microsoft YaHei UI"), em*dpi/96f, GraphicsUnit.Pixel);
                    if (old != null) old.Dispose();
                }
                int textH = Math.Max(Font.Height, TextRenderer.MeasureText("Ag国",Font).Height);
                int pad = Px(22), gap = Px(10);
                int maxWidth = Math.Max(1,work.Width - (Width-ClientSize.Width) - Px(12));
                int maxHeight = Math.Max(1,work.Height - (Height-ClientSize.Height) - Px(12));
                int labelWidth = Headings.Max(l => TextWidth(l.Text)) + Font.Height*3/2 + Px(22);
                int half = Math.Max(Math.Max(TextWidth(Restart.Text), TextWidth(Off.Text)) + 2*textH,
                    Math.Max(TextWidth(Ui.Text("Shut down now","立即关机")),TextWidth(Ui.Text("Restart now","立即重启"))) + Px(18));
                int minimum = Math.Max(half*2 + gap, TextWidth(SizeBox.Caption(0,true)) + Px(52));
                int width = Math.Min(maxWidth, 2*pad + labelWidth + Math.Max(Px(300),minimum));
                int row = Math.Max(Px(38),textH+Px(14));
                foreach (var box in new [] { Target, SizeBox }) {
                    box.ItemHeight = Math.Max(textH+Px(14),Px(34));
                    row = Math.Max(row,box.Height);
                    box.DropDownHeight = Math.Min(maxHeight/2, box.ItemHeight*8+Px(6));
                }
                int buttonH = Math.Max(Px(43),row);
                int warningH = menu.Pending.HasValue ? textH+gap : 0;
                int contentWidth = width-2*pad;
                bool stack = width < Px(410) || contentWidth < minimum+labelWidth;
                int height = 0;
                for (int pass=0; pass<2; pass++) {
                    int labelH = stack ? textH+Px(7) : 0;
                    height = 2*pad + 3*(row+labelH) + 2*Px(14) + 2*Px(19) + warningH + buttonH;
                    if (height <= maxHeight || pass>0) break;
                    contentWidth -= Math.Max(SystemInformation.VerticalScrollBarWidth,Px(18));
                    stack = width < Px(410) || contentWidth < minimum+labelWidth;
                }
                contentWidth = Math.Max(contentWidth,minimum);
                int left = pad+(stack ? 0 : labelWidth), fieldW = contentWidth-(left-pad);
                int y = pad;
                for (int i=0;i<3;i++) {
                    Headings[i].SetBounds(pad,y,stack ? contentWidth : labelWidth, stack ? textH : row);
                    if (stack) y += textH+Px(7);
                    if (i<2) {
                        var box = i==0 ? Target : SizeBox;
                        box.SetBounds(left,y+(row-box.Height)/2,fieldW,box.Height);
                        int widest = box.Items.Cast<string>().Max(TextWidth)+Px(60);
                        box.DropDownWidth = Math.Max(fieldW, Math.Min(work.Width-Px(16),widest));
                    } else {
                        int split = (fieldW-gap)/2;
                        Restart.SetBounds(left,y,split,row);
                        Off.SetBounds(left+split+gap,y,fieldW-split-gap,row);
                    }
                    y += row + (i<2 ? Px(14) : Px(19));
                }
                line.SetBounds(pad,y,contentWidth,Math.Max(1,Px(1)));
                y += Px(19);
                if (menu.Pending.HasValue) {
                    warning.SetBounds(pad,y,contentWidth,textH);
                    y += warningH;
                }
                int w = (contentWidth-gap)/2;
                Back.SetBounds(pad,y,w,buttonH);
                Go.SetBounds(pad+w+gap,y,contentWidth-w-gap,buttonH);
                Sheet.AutoScrollMinSize = new Size(contentWidth+2*pad,height);
                ClientSize = new Size(width,Math.Min(height,maxHeight));
            } finally {
                Sheet.ResumeLayout(true);
                ResumeLayout(true);
            }
        }

        protected override void Dispose(bool disposing) {
            if (disposing) hint.Dispose();
            base.Dispose(disposing);
            if (disposing && uiFont != null) { uiFont.Dispose(); uiFont = null; }
        }
    }

    static class Program {
        internal static string Title { get { return Ui.Text("VRAM & Boot Switcher", "显存与系统切换"); } }

        [STAThread]
        static int Main(string[] args) {
            if (Environment.OSVersion.Platform != PlatformID.Win32NT) return 2;
            try {
                if (args.Length != 0 && (args.Length != 1 || args[0] != "--elevated")) return 2;
                if (!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator)) {
                    if (args.Length != 0) throw new InvalidOperationException(Ui.Text("Administrator access was not granted.", "未取得管理员权限。"));
                    var start = new ProcessStartInfo(Application.ExecutablePath,"--elevated");
                    start.Verb = "runas";
                    start.UseShellExecute = true;
                    try { Process.Start(start); } catch (Win32Exception ex) { if (ex.NativeErrorCode != 1223) throw; }
                    return 0;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                if (!SystemInformation.HighContrast) {
                    try {
                        var theme = Microsoft.Win32.Registry.GetValue(
                            @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                            "AppsUseLightTheme",1);
                        Look.Dark = theme is int && (int)theme == 0;
                    } catch (System.Security.SecurityException) { }
                    catch (UnauthorizedAccessException) { }
                    catch (System.IO.IOException) { }
                }
                bool own;
                using (var mutex = new Mutex(true,@"Local\UMA-Boot-Switch",out own)) {
                    if (!own) throw new InvalidOperationException(Ui.Text("Another switch window is open.", "已经打开一个切换窗口。"));
                    var menu = new Menu(new WindowsDevice());
                    var prefs = new LocalPreferences();
                    using (var form = new Selector(menu,prefs)) {
                        if (form.ShowDialog() == DialogResult.OK && form.Go.Enabled)
                            menu.Apply(form.Destination,form.Selection,prefs);
                    }
                    GC.KeepAlive(mutex);
                }
                return 0;
            } catch (Exception e) {
                MessageBox.Show(Ui.Text("Could not complete the switch.\n\n", "切换未完成。\n\n") + e.Message,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
                return 2;
            }
        }
    }
}
