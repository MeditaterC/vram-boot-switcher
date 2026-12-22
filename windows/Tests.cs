// Compile separately with the same source and -main:UmaBoot.Tests. No real device or power calls.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using System.Drawing;
using System.Globalization;
using System.Threading;

namespace UmaBoot {
    sealed class MockPrefs : IPreferences {
        readonly Dictionary<string,string> values = new Dictionary<string,string>();
        public string Read(string name) { return values.ContainsKey(name) ? values[name] : null; }
        public void Write(string name, string value) { values[name] = value; }
    }
    sealed class Fake : IDevice {
        internal Dictionary<string,byte[]> Data = new Dictionary<string,byte[]>();
        internal List<Volume> Parts = new List<Volume>();
        internal int? Active = 192;
        internal int PowerCount;
        internal bool Fail, Staged, Reject, Wrong, Disconnected, Off;
        internal List<int> Calls = new List<int>();
        internal Fake() {
            foreach (string k in new [] {"BootOrder","BootCurrent","Boot0000","Boot0001","Boot0005"})
                Data[k] = File.ReadAllBytes(k);
            foreach (string line in File.ReadAllLines("partitions")) {
                string[] v = line.Split(' ');
                Parts.Add(new Volume { Id=Guid.Parse(v[0]),Number=uint.Parse(v[1]),
                          Start=ulong.Parse(v[2]),Length=ulong.Parse(v[3]) });
            }
        }
        public byte[] Get(string name) { return Data.ContainsKey(name) ? Data[name] : null; }
        public void Next(ushort? index) {
            if (index == null) Data.Remove("BootNext");
            else Data["BootNext"] = BitConverter.GetBytes(index.Value);
        }
        public List<Volume> Partitions() { return Disconnected ? new List<Volume>() : Parts; }
        public Vram Probe() {
            if (!Active.HasValue) return null;
            byte[] data = new byte[26];
            Buffer.BlockCopy(new int[] {0x3000a, Active.Value},0,data,0,8);
            Buffer.BlockCopy(new short[] {1,2,4,8,16,32,64,128,192},0,data,8,18);
            return Vram.Parse(data);
        }
        public void Select(int code) {
            Calls.Add(code);
            if (Reject && Calls.Count == 1) throw new InvalidOperationException("rejected");
            if (!Staged) Active = Wrong ? 32 : code;
        }
        public void Power(bool off) {
            if (Fail) throw new InvalidOperationException("simulated power failure");
            Off = off;
            PowerCount++;
        }
    }
    static class Tests {
        static int count;
        static void Check(bool ok, string name) {
            if (!ok) throw new Exception("Check failed: "+name);
            ++count;
        }
        static void Reject(Action call) {
            try { call(); }
            catch (InvalidOperationException) { count++; return; }
            throw new Exception("Expected refusal");
        }
        [STAThread]
        static void Main(string[] args) {
            foreach (string id in new [] {"zh-CN", "zh-SG", "zh-Hans", "zh-Hans-HK", "zh-CHS"})
                Check(Ui.Simplified(id), "Simplified "+id);
            foreach (string id in new [] {"zh-TW", "zh-Hant-CN", "zh-HK", "zh-MO", "zh", "ja-JP", "en-US", ""})
                Check(!Ui.Simplified(id), "English fallback "+id);
            var p = new MockPrefs();
            var f = new Fake();
            var menu = new Menu(f);
            var rows = menu.Rows;
            Check(rows.Count == 3 && rows[0].Index == 0 && rows[1].Index == 1 && rows[2].Index == 5, "EFI layout");
            Check(rows[0].Label == rows[2].Label && rows[0].Key != rows[2].Key, "duplicates");
            Check(rows[1].Current && menu.Default(p) == 1, "current");
            Check(menu.Memory.Sizes[192] == 98304 && menu.Memory.Sizes[1] == 512, "ACPI table");
            Check(Vram.Parse(new byte[0]) == null && Vram.Parse(new byte[26]) == null, "bad table");
            Check(BootEntry.Parse(1,new byte[0],0) == null, "bad entry");
            Check(File.ReadAllLines("keys").SequenceEqual(rows.Select(r => r.Key)), "same identity as Linux");
            Choice chosen = new Choice { Mib=512, Off=true };
            menu.Apply(rows[1],chosen,p);
            Check(BitConverter.ToUInt16(f.Get("BootNext"),0)==1 && f.Active == 1 && f.Off, "explicit current");
            Check(f.PowerCount == 1 && f.Calls.SequenceEqual(new [] {1}), "one submission");
            Check(menu.Load(p,rows[1]).Off && menu.Load(p,rows[1]).Mib==512, "per target");
            Check(!menu.Load(p,rows[0]).Off && menu.Load(p,rows[0]).Mib==0, "no leaking");
            Reject(() => menu.Apply(rows[0],chosen,p));
            Check(f.PowerCount==1, "no double apply");
            f = new Fake { Active=null };
            menu = new Menu(f);
            menu.Apply(menu.Rows[2],new Choice(),p);
            Check(BitConverter.ToUInt16(f.Get("BootNext"),0)==5 && !f.Off && f.Calls.Count==0,"boot only");
            Check(menu.Default(p)==2 && menu.Load(p,menu.Rows[1]).Mib==0, "missing device");
            f = new Fake { Fail=true };
            menu = new Menu(f);
            Reject(() => menu.Apply(menu.Rows[0],chosen,p));
            Check(f.Get("BootNext")==null && f.Active==192 && f.Calls.SequenceEqual(new [] {1,192}),"rollback");
            Check(menu.Default(p)==2 && menu.Load(p,menu.Rows[0]).Mib==0, "restore preferences");
            foreach (string kind in new [] {"changed","disconnected","order","pending","size","wrong","rejected","table"}) {
                f = new Fake();
                menu = new Menu(f);
                if (kind=="changed") f.Data["Boot0000"] = new byte[8];
                if (kind=="disconnected") f.Disconnected=true;
                if (kind=="order") f.Data["BootOrder"]=new byte[] {0,0};
                if (kind=="pending") f.Next(5);
                if (kind=="size") f.Active=128;
                if (kind=="wrong") f.Wrong=true;
                if (kind=="rejected") f.Reject=true;
                if (kind=="table") f.Active=null;
                Reject(() => menu.Apply(menu.Rows[0],chosen,p));
                Check(f.PowerCount==0 && ((kind=="pending") == (f.Get("BootNext")!=null)),kind);
            }
            f = new Fake { Staged=true };
            menu = new Menu(f);
            menu.Apply(menu.Rows[0],chosen,p);
            Check(f.PowerCount==1 && f.Active==192 && f.Calls.Count==1, "staged");
            f = new Fake();
            f.Data["BootCurrent"] = BitConverter.GetBytes((ushort)0);
            menu = new Menu(f);
            menu.Apply(menu.Rows[1],new Choice { Mib=512 },p);
            Check(menu.Default(p)==1 && !menu.Load(p,menu.Rows[1]).Off,"Windows default");
            Console.WriteLine(count+" checks passed using static EFI data and simulated devices.");
            if (args.Length==0) return;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            f.Next(null);
            menu = new Menu(f);
            foreach (string culture in new [] {"en-US", "zh-CN", "zh-TW"}) {
                Thread.CurrentThread.CurrentUICulture = new CultureInfo(culture);
                bool zh = culture == "zh-CN";
                using (var form = new Selector(menu,p)) {
                    form.Show();
                    Check(form.Text==(zh ? "显存与系统切换" : "VRAM & Boot Switcher"), "window title");
                    Check(form.Restart.Text==(zh ? "重启" : "Restart"), "localized restart");
                    Check(form.SizeBox.Items[0].ToString()==(zh ? "保持不变" : "Keep current"), "unchanged");
                    Check(form.Target.Items[0].ToString().Contains(zh ? "当前" : "Current"), "current");
                    Application.DoEvents();
                    Check(form.Target.Items.Count==3 && form.Target.SelectedIndex==1, "initial target");
                    Check(form.SizeBox.SelectedIndex==1 && form.Restart.Checked && form.Go.Enabled, "initial selection");
                    Check(form.AcceptButton == form.Back && form.CancelButton == form.Back, "close safe");
                    form.Target.SelectedIndex=2;
                    form.SizeBox.SelectedIndex=9;
                    form.Off.Checked=true;
                    Check(form.Go.Text==(zh ? "立即关机" : "Shut down now") && form.Selection.Mib==98304 && form.Selection.Off,"off");
                    form.Target.SelectedIndex=1;
                    Check(!form.Off.Checked && form.SizeBox.SelectedIndex==1 && form.Go.Text==(zh ? "立即重启" : "Restart now"),"independent");
                    form.Target.SelectedIndex=2;
                    Check(form.Off.Checked && form.SizeBox.SelectedIndex==9 && form.Destination.Index==5,"drafts");
                    form.Target.SelectedIndex=1;
                    Application.DoEvents();
                    using (var bmp = new Bitmap(form.Width, form.Height)) {
                        form.DrawToBitmap(bmp,new Rectangle(0,0,bmp.Width,bmp.Height));
                        bmp.Save("windows-ui.png",System.Drawing.Imaging.ImageFormat.Png);
                    }
                    form.Close();
                }
            }
            f.Next(5);
            using (var form = new Selector(new Menu(f),p)) Check(!form.Go.Enabled,"preexisting");
            f.Next(null);
            f.Active=null;
            f.Data.Remove("BootCurrent");
            using (var form = new Selector(new Menu(f),p)) {
                Check(!form.SizeBox.Enabled && !form.Go.Enabled,"missing");
                form.Target.SelectedIndex=0;
                Check(form.Go.Enabled && form.Selection.Mib==0,"pure boot");
            }
            Console.WriteLine(count+" checks passed including WinForms.");
        }
    }
}
