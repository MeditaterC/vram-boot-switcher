using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using Microsoft.Win32;

namespace UmaBoot {
    interface IPreferences {
        string Read(string name);
        void Write(string name, string value);
    }

    sealed class LocalPreferences : IPreferences {
        const string Key = @"Software\UmaBootSwitch";
        public string Read(string name) {
            using (var key = Registry.CurrentUser.OpenSubKey(Key))
                return key == null ? null : key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
        }
        public void Write(string name, string value) {
            using (var key = Registry.CurrentUser.CreateSubKey(Key)) {
                if (value == null) key.DeleteValue(name,false);
                else key.SetValue(name,value,RegistryValueKind.String);
            }
        }
    }

    struct Choice {
        internal int Mib;
        internal bool Off;
        internal string Encode() { return Mib.ToString(CultureInfo.InvariantCulture) + (Off ? "/off" : "/restart"); }
        internal static Choice Decode(string raw, Vram memory) {
            var c = new Choice();
            string[] parts = (raw ?? "").Split('/');
            int mib;
            if (parts.Length == 2 && (parts[1] == "off" || parts[1] == "restart") &&
                int.TryParse(parts[0],NumberStyles.None,CultureInfo.InvariantCulture,out mib)) {
                c.Off = parts[1] == "off";
                if (memory != null && memory.Sizes.ContainsValue(mib)) c.Mib = mib;
            }
            return c;
        }
    }

    sealed class Menu {
        internal readonly List<BootEntry> Rows = new List<BootEntry>();
        internal readonly Vram Memory;
        internal readonly ushort? Pending;
        internal readonly string Source;
        readonly byte[] order;
        readonly ushort? current;
        readonly IDevice device;

        static void Require(bool ok, string message) {
            if (!ok) throw new InvalidOperationException(message);
        }
        static ushort? Index(byte[] value) {
            if (value == null) return null;
            Require(value.Length == 2, "UEFI 启动编号格式异常。");
            return BitConverter.ToUInt16(value,0);
        }
        internal Menu(IDevice provider) {
            device = provider;
            order = device.Get("BootOrder");
            Require(order != null && order.Length > 0 && order.Length < 2048 && order.Length%2 == 0,
                    "无法确认 UEFI 启动顺序。");
            current = Index(device.Get("BootCurrent"));
            Pending = Index(device.Get("BootNext"));
            var ids = new List<ushort>();
            for (int i=0; i<order.Length; i+=2) ids.Add(BitConverter.ToUInt16(order,i));
            if (current.HasValue) ids.Add(current.Value);
            foreach (ushort id in ids.Distinct()) {
                var entry = BootEntry.Parse(id,device.Get(BootEntry.Name(id)),current);
                if (entry != null) Rows.Add(entry);
            }
            if (Rows.Any(e => e.Disk != null)) {
                var volumes = device.Partitions();
                Rows.RemoveAll(e => !e.Available(volumes));
            }
            Require(Rows.Count > 0,"没有可用的 UEFI 启动项，请检查磁盘和固件。");
            var origin = Rows.FirstOrDefault(e => e.Current);
            Source = "Last-" + (origin == null ? "Windows" : origin.Key);
            Memory = device.Probe();
        }
        internal int Default(IPreferences prefs) {
            string key = prefs.Read(Source);
            int found = Rows.FindIndex(r => r.Key == key);
            return found < 0 ? Rows.FindIndex(r => r.Current) : found;
        }
        internal Choice Load(IPreferences prefs, BootEntry entry) {
            return Choice.Decode(prefs.Read("Target-" + entry.Key),Memory);
        }
        void Verify(BootEntry target, ushort? expected) {
            Require(target.Disk == null || target.Available(device.Partitions()),"所选启动分区已断开或发生改变。");
            Require(order.SequenceEqual(device.Get("BootOrder") ?? new byte[0]) &&
                    Index(device.Get("BootCurrent")) == current &&
                    target.Record.SequenceEqual(device.Get(BootEntry.Name(target.Index)) ?? new byte[0]),
                    "设备、启动项或启动顺序已发生变化，请重新选择。");
            Require(Index(device.Get("BootNext")) == expected,"已有其他启动计划或一次性启动项回读不一致。");
        }
        int ReadVram() {
            var observed = device.Probe();
            Require(Memory.Compatible(observed), "显存档位表已变化或无法读取。");
            return observed.Current;
        }
        internal void Apply(BootEntry target, Choice choice, IPreferences prefs) {
            Require(target != null && Rows.Contains(target) && Pending == null,"没有选择有效入口或已有启动计划。");
            Require(choice.Mib == 0 || (Memory != null && Memory.Sizes.ContainsValue(choice.Mib)),
                    "未检测到所选显存档位。");
            int old = Memory == null ? 0 : Memory.Current;
            int goal = choice.Mib == 0 ? old : Memory.Sizes.Single(p => p.Value == choice.Mib).Key;
            bool change = goal != old, queued = false, attempted = false, saved = false;
            string targetName = "Target-" + target.Key;
            string last = prefs.Read(Source), previous = prefs.Read(targetName);
            Verify(target,null);
            if (choice.Mib != 0) Require(ReadVram() == old,"显存档位已变化，请重新选择。");
            try {
                queued = true;
                device.Next(target.Index);
                Verify(target,target.Index);
                bool seenNew = false;
                if (change) {
                    Require(ReadVram() == old, "写入前显存档位发生变化。");
                    attempted = true;
                    device.Select(goal);
                    // Some firmware only updates DSTS after a cold or warm boot.
                    for (int i=0; i<5; ++i) {
                        if (i != 0) Thread.Sleep(250);
                        int read = ReadVram();
                        if (read == goal) { seenNew = true; break; }
                        Require(read == old, "显存回读异常。");
                    }
                }
                Verify(target,target.Index);
                if (choice.Mib != 0) {
                    int final = ReadVram();
                    Require(final == goal || (!seenNew && final == old), "提交前显存已变化。");
                }
                saved = true;
                prefs.Write(targetName,choice.Encode());
                prefs.Write(Source,target.Key);
                device.Power(choice.Off);
            } catch (Exception failure) {
                var errors = new List<string>();
                if (attempted) {
                    try {
                        int observed = ReadVram();
                        Require(observed == goal || observed == old, "显存已被其他程序更改。");
                        device.Select(old);
                        Require(ReadVram() == old, "显存回退未确认。");
                    } catch (Exception ex) { errors.Add("显存回退失败。" + ex.Message); }
                }
                if (queued) {
                    try {
                        if (Index(device.Get("BootNext")) == target.Index) {
                            device.Next(null);
                            Require(device.Get("BootNext") == null, "启动计划回退未确认。");
                        }
                    } catch (Exception ex) { errors.Add("启动项回退失败。" + ex.Message); }
                }
                if (saved) {
                    try { prefs.Write(Source,last); prefs.Write(targetName,previous); }
                    catch (Exception ex) { errors.Add("偏好恢复失败。" + ex.Message); }
                }
                if (attempted) errors.Add("请检查当前显存，部分固件可能会在下次开机应用设置。");
                throw new InvalidOperationException(failure.Message + "\n" + String.Join("\n",errors),failure);
            }
        }
    }
}
