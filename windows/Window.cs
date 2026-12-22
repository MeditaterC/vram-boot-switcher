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
[assembly: AssemblyVersion("1.4.0.0")]
[assembly: AssemblyFileVersion("1.4.0.0")]

namespace UmaBoot {
    sealed class Selector : Form {
        readonly Menu menu;
        readonly Choice[] drafts;
        readonly int[] values;
        int active = -1;
        internal readonly ComboBox Target = new ComboBox(), SizeBox = new ComboBox();
        internal readonly RadioButton Restart = new RadioButton(), Off = new RadioButton();
        internal readonly Button Go = new Button(), Back = new Button();
        readonly Label detail = new Label(), note = new Label();
        internal Choice Selection { get { return new Choice { Mib=values[SizeBox.SelectedIndex], Off=Off.Checked }; } }
        internal BootEntry Destination { get { return menu.Rows[active]; } }
        static readonly Color Quiet = Color.FromArgb(81,92,105);

        void Place(Control c, string text, int x, int y, int w, int h) {
            c.Text = text;
            c.SetBounds(x,y,w,h);
            var label = c as Label;
            if (label != null) {
                label.AutoEllipsis = true;
                label.UseMnemonic = false;
                label.TextAlign = ContentAlignment.MiddleLeft;
            }
            Controls.Add(c);
        }
        internal Selector(Menu catalog, IPreferences prefs) {
            menu = catalog;
            drafts = menu.Rows.Select(e => menu.Load(prefs,e)).ToArray();
            values = menu.Memory == null ? new [] {0} : menu.Memory.Sizes.Values.OrderBy(n => n).ToArray();
            SuspendLayout();
            Text = Program.Title;
            Font = new Font(Ui.Text("Segoe UI", "Microsoft YaHei UI"),10f);
            AutoScaleDimensions = new SizeF(96,96);
            AutoScaleMode = AutoScaleMode.Dpi;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            BackColor = Color.FromArgb(248,249,251);
            ForeColor = Color.FromArgb(30,37,48);
            StartPosition = FormStartPosition.CenterScreen;
            MaximizeBox = false;
            ClientSize = new Size(506,406);
            Place(new Label(), Ui.Text("Next boot", "下次启动"),24,14,458,28);
            Target.DropDownStyle = SizeBox.DropDownStyle = ComboBoxStyle.DropDownList;
            Place(Target,"",24,48,458,30);
            Target.Items.AddRange(menu.Rows.Select(r => r.Title).ToArray());
            Place(detail,"",24,80,458,42);
            detail.ForeColor = Quiet;
            detail.Font = new Font(Font.FontFamily,9f);
            Place(new Label(),Ui.Text("Reserved VRAM", "预留显存"),24,138,126,28);
            Place(SizeBox,"",162,138,320,30);
            SizeBox.Items.AddRange(values.Select(n => n == 0 ? Ui.Text("Keep current", "保持不变") : Vram.Format(n)).ToArray());
            SizeBox.SelectedIndex = 0;
            SizeBox.Enabled = values.Length > 1;
            var status = new Label { ForeColor=Quiet };
            string current = menu.Memory == null ? Ui.Text("VRAM control unavailable. You can still choose a boot entry.", "未检测到兼容显存接口，可单独选择启动项") :
                Ui.Text("Currently ", "当前档位为 ") + Vram.Format(menu.Memory.Sizes[menu.Memory.Current]);
            Place(status,current,24,174,458,28);
            Place(new Label(),Ui.Text("After applying", "完成设置后"),24,218,126,32);
            Place(Restart,Ui.Text("Restart", "重启"),162,218,125,32);
            Place(Off,Ui.Text("Shut down", "关机"),320,218,125,32);
            Restart.Checked = true;
            Place(note,"",24,263,458,64);
            note.ForeColor = Quiet;
            Place(Back,Ui.Text("Cancel", "取消"),24,342,220,40);
            Place(Go,Ui.Text("Restart now", "立即重启"),262,342,220,40);
            Go.FlatStyle = FlatStyle.Flat;
            Go.FlatAppearance.BorderSize = 0;
            Go.BackColor = Color.FromArgb(0,98,180);
            Go.ForeColor = Color.White;
            Back.DialogResult = DialogResult.Cancel;
            Go.DialogResult = DialogResult.OK;
            AcceptButton = CancelButton = Back;
            Target.SelectedIndexChanged += delegate {
                if (active >= 0) drafts[active] = Selection;
                active = Target.SelectedIndex;
                if (active >= 0) {
                    detail.Text = Destination.Details;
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
            ResumeLayout(true);
        }
        void UpdateAction() {
            Go.Text = Off.Checked ? Ui.Text("Shut down now", "立即关机") : Ui.Text("Restart now", "立即重启");
            Go.Enabled = active >= 0 && SizeBox.SelectedIndex >= 0 &&
                         Off.Checked != Restart.Checked && menu.Pending == null;
            if (menu.Pending.HasValue)
                note.Text = Ui.Text("A one-time boot to ", "已有一次性启动计划 ") + BootEntry.Name(menu.Pending.Value) + Ui.Text(" is already scheduled. It will stay in place.", "，本次不会覆盖。");
            else if (active < 0)
                note.Text = Ui.Text("Choose the system to start next.", "请选择下一次启动的系统。");
            else {
                note.Text = Ui.Text("The boot choice applies once. Save your work before continuing.", "启动项仅生效一次。点击后立即执行，请先保存工作。");
                if (SizeBox.SelectedIndex > 0)
                    note.Text += Ui.Text("\nThe firmware may delay the change. Check VRAM after boot.", "\n固件可能延迟应用设置，请在开机后核实显存。");
            }
        }
    }

    static class Program {
        internal static string Title { get { return Ui.Text("VRAM & Boot Switcher", "显存与系统切换"); } }
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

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
                SetProcessDPIAware();
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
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
