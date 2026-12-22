using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace UmaBoot {
    sealed class Volume {
        internal Guid Id;
        internal uint Number;
        internal ulong Start, Length;

        internal static List<Volume> Online() {
            const string scope = @"\\.\root\Microsoft\Windows\Storage";
            var disks = new Dictionary<uint,uint>();
            using (var q = new ManagementObjectSearcher(scope, "SELECT Number,LogicalSectorSize,IsOffline FROM MSFT_Disk"))
            using (var results = q.Get())
                foreach (ManagementObject disk in results)
                    if (!Convert.ToBoolean(disk["IsOffline"]))
                        disks[Convert.ToUInt32(disk["Number"])] = Convert.ToUInt32(disk["LogicalSectorSize"]);
            var list = new List<Volume>();
            using (var q = new ManagementObjectSearcher(scope,
                      "SELECT DiskNumber,PartitionNumber,Guid,Offset,Size,IsOffline FROM MSFT_Partition"))
            using (var results = q.Get())
                foreach (ManagementObject p in results) {
                    Guid id;
                    uint sector;
                    if (!Guid.TryParse(Convert.ToString(p["Guid"]), out id) || Convert.ToBoolean(p["IsOffline"]) ||
                        !disks.TryGetValue(Convert.ToUInt32(p["DiskNumber"]), out sector) || sector == 0) continue;
                    list.Add(new Volume { Id=id, Number=Convert.ToUInt32(p["PartitionNumber"]),
                        Start=Convert.ToUInt64(p["Offset"])/sector, Length=Convert.ToUInt64(p["Size"])/sector });
                }
            return list;
        }
    }

    sealed class BootEntry {
        internal ushort Index;
        internal string Label, Loader, Key;
        internal byte[] Record;
        internal Volume Disk;
        internal bool Current;
        internal string Title { get { return Label + "   ·   " + Name(Index) + (Current ? Ui.Text("   ·   Current", "   ·   当前") : ""); } }
        internal string Details { get {
            string path = String.IsNullOrEmpty(Loader) ? Ui.Text("Firmware boot entry", "固件启动项") : Loader;
            return Disk == null ? path : (Ui.Text("Partition ", "分区 ") + Disk.Id.ToString().Substring(0,8) + "    " + path);
        } }
        internal static string Name(ushort index) { return "Boot" + index.ToString("X4"); }
        internal bool Available(List<Volume> disks) {
            if (Disk == null) return true;
            var matches = disks.Where(v => v.Id == Disk.Id).ToList();
            return matches.Count == 1 && matches[0].Number == Disk.Number &&
                   matches[0].Start == Disk.Start && matches[0].Length == Disk.Length;
        }
        static string Clean(string text, int length) {
            var result = new StringBuilder();
            foreach (char c in text) {
                if (Char.IsControl(c) || Char.GetUnicodeCategory(c) == UnicodeCategory.Format) continue;
                if (result.Length >= length && !Char.IsLowSurrogate(c)) { result.Append("…"); break; }
                result.Append(c);
            }
            return result.ToString().Trim();
        }
        static readonly UnicodeEncoding Utf16 = new UnicodeEncoding(false,false,true);
        internal static BootEntry Parse(ushort number, byte[] data, ushort? current) {
            if (data == null || data.Length < 10 || data.Length > 65536) return null;
            if ((BitConverter.ToUInt32(data,0) & 0x1f01) != 1) return null;
            try {
                int pos = 6;
                while (pos+1 < data.Length && BitConverter.ToUInt16(data,pos) != 0) pos += 2;
                if (pos+1 >= data.Length) return null;
                string label = Clean(Utf16.GetString(data,6,pos-6),56);
                pos += 2;
                int end = pos + BitConverter.ToUInt16(data,4);
                if (end > data.Length) return null;
                var path = new StringBuilder();
                Volume volume = null;
                bool hasDisk = false, node = false;
                while (pos + 4 <= end) {
                    int type = data[pos], sub = data[pos+1], size = BitConverter.ToUInt16(data,pos+2);
                    if (size < 4 || pos + size > end) return null;
                    if (type == 127) {
                        if (!node || sub != 255 || size != 4 || pos+size != end) return null;
                        string hash;
                        using (var sha = SHA256.Create())
                            hash = BitConverter.ToString(sha.ComputeHash(data)).Replace("-","").ToLowerInvariant();
                        return new BootEntry { Index=number, Record=data, Current=number==current, Disk=volume,
                            Key=Name(number)+"-"+hash, Label=label.Length==0 ? Ui.Text("Unnamed boot entry", "未命名启动项") : label,
                            Loader=Clean(path.ToString(),100) };
                    }
                    if (type < 1 || type > 6) return null;
                    node = true;
                    if (type == 4 && sub == 1) {
                        if (size != 42 || hasDisk || path.Length != 0) return null;
                        hasDisk = true;
                        uint part = BitConverter.ToUInt32(data,pos+4);
                        ulong first = BitConverter.ToUInt64(data,pos+8), len = BitConverter.ToUInt64(data,pos+16);
                        if (part == 0 || first == 0 || len == 0) return null;
                        if (data[pos+40] == 2 && data[pos+41] == 2) {
                            var guid = new Guid(data.Skip(pos+24).Take(16).ToArray());
                            if (guid == Guid.Empty) return null;
                            volume = new Volume { Id=guid, Number=part, Start=first, Length=len };
                        } else if (data[pos+40] != 1 || data[pos+41] > 1) return null;
                    } else if (type == 4 && sub == 4) {
                        if (size < 8 || size%2 != 0 || BitConverter.ToUInt16(data,pos+size-2) != 0) return null;
                        string component = Utf16.GetString(data,pos+4,size-6);
                        if (component.Contains("\0")) return null;
                        path.Append(component);
                    }
                    pos += size;
                }
            } catch (DecoderFallbackException) { return null; }
            return null;
        }
    }

    sealed class Vram {
        internal int Current;
        internal Dictionary<int,int> Sizes = new Dictionary<int,int>();
        internal static Vram Parse(byte[] data) {
            if (data == null || data.Length < 8) return null;
            int status = BitConverter.ToInt32(data,0), count = status & 65535;
            if ((status & 0x90000) != 0x10000 || count < 2 || count > (data.Length-6)/2) return null;
            var vram = new Vram { Current=BitConverter.ToInt32(data,4) };
            vram.Sizes[0] = 0;
            for (int i=1; i<count; ++i) {
                int code = BitConverter.ToUInt16(data,6+2*i);
                if (vram.Sizes.ContainsKey(code)) return null;
                vram.Sizes.Add(code, code * ((status & 0x20000) == 0 ? 1 : 512));
            }
            return vram.Sizes.ContainsKey(vram.Current) ? vram : null;
        }
        internal bool Compatible(Vram other) {
            return other != null && other.Sizes.Count == Sizes.Count &&
                Sizes.All(kv => other.Sizes.ContainsKey(kv.Key) && other.Sizes[kv.Key] == kv.Value);
        }
        internal static string Format(int mib) {
            return mib == 0 ? Ui.Text("Auto", "自动") : (mib%1024 == 0 ? (mib/1024)+" GiB" : mib+" MiB");
        }
    }

    interface IDevice {
        byte[] Get(string name);
        void Next(ushort? index);
        List<Volume> Partitions();
        Vram Probe();
        void Select(int index);
        void Power(bool off);
    }

    sealed class WindowsDevice : IDevice {
        const string Efi = "{8be4df61-93ca-11d2-aa0d-00e098032b8c}";
        [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint GetFirmwareEnvironmentVariableExW(string name, string guid, [Out] byte[] data, uint length, out uint flags);
        [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern bool SetFirmwareEnvironmentVariableExW(string name, string guid, byte[] data, uint length, uint flags);
        [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
        [DllImport("advapi32.dll", SetLastError=true)]
        static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
        [StructLayout(LayoutKind.Sequential, Pack=4)]
        struct Privilege { public uint Count; public long Luid; public uint Attributes; }
        [DllImport("advapi32.dll", SetLastError=true, CharSet=CharSet.Unicode)]
        static extern bool LookupPrivilegeValue(string system, string name, out long luid);
        [DllImport("advapi32.dll", SetLastError=true)]
        static extern bool AdjustTokenPrivileges(IntPtr token, bool disableAll, ref Privilege priv,
                                                uint length, IntPtr previous, IntPtr size);
        [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern SafeFileHandle CreateFileW(string path, uint access, uint share, IntPtr security,
                                                uint disposition, uint flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool DeviceIoControl(SafeFileHandle handle, uint code, byte[] input, int inSize,
                                          [Out] byte[] output, int outSize, out int count, IntPtr overlapped);

        internal WindowsDevice() {
            IntPtr token;
            if (!OpenProcessToken(GetCurrentProcess(),0x28,out token)) throw new Win32Exception();
            try {
                var priv = new Privilege { Count=1, Attributes=2 };
                if (!LookupPrivilegeValue(null,"SeSystemEnvironmentPrivilege",out priv.Luid) ||
                    !AdjustTokenPrivileges(token,false,ref priv,0,IntPtr.Zero,IntPtr.Zero) ||
                    Marshal.GetLastWin32Error() != 0)
                    throw new Win32Exception(Marshal.GetLastWin32Error(), Ui.Text("Could not obtain permission to access UEFI.", "无法取得 UEFI 访问权限。"));
            } finally { CloseHandle(token); }
        }
        public byte[] Get(string name) {
            byte[] data = new byte[65536];
            uint flags;
            uint n = GetFirmwareEnvironmentVariableExW(name,Efi,data,(uint)data.Length,out flags);
            if (n != 0) return data.Take((int)n).ToArray();
            int error = Marshal.GetLastWin32Error();
            if (error == 203) return null;
            if (error == 1) throw new InvalidOperationException(Ui.Text("This system cannot access UEFI variables.", "当前系统无法访问 UEFI 变量。"));
            throw new Win32Exception(error);
        }
        public void Next(ushort? index) {
            if (index.HasValue && Get("BootNext") != null)
                throw new InvalidOperationException(Ui.Text("Another one-time boot is already scheduled.", "已有其他一次性启动计划。"));
            byte[] data = index.HasValue ? BitConverter.GetBytes(index.Value) : null;
            if (!SetFirmwareEnvironmentVariableExW("BootNext",Efi,data,index.HasValue ? 2u : 0u,7))
                throw new Win32Exception();
        }
        public List<Volume> Partitions() { return Volume.Online(); }

        // Only the vendor's VRAM_MEM query and explicit setting operation are supported.
        static byte[] Request(int? value) {
            bool write = value.HasValue;
            using (var h = CreateFileW(@"\\.\ATKACPI", write ? 0xc0000000u : 0u,3,IntPtr.Zero,3,128,IntPtr.Zero)) {
                if (h.IsInvalid) throw new Win32Exception();
                int[] words = write ? new [] {0x53564544,8,0x600c4,value.Value} :
                                      new [] {0x53545344,12,0x600c4,0,0};
                byte[] input = new byte[words.Length*4], result = new byte[write ? 16 : 64];
                Buffer.BlockCopy(words,0,input,0,input.Length);
                int count;
                if (!DeviceIoControl(h,0x0022240C,input,input.Length,result,result.Length,out count,IntPtr.Zero))
                    throw new Win32Exception();
                return result.Take(count).ToArray();
            }
        }
        public Vram Probe() {
            try { return Vram.Parse(Request(null)); }
            catch (Win32Exception) { return null; }
        }
        public void Select(int index) {
            byte[] result = Request(index);
            if (result.Length < 4 || BitConverter.ToInt32(result,0) != 1)
                throw new InvalidOperationException(Ui.Text("The firmware did not confirm the VRAM setting.", "固件没有确认显存设置。"));
        }
        public void Power(bool off) {
            var info = new System.Diagnostics.ProcessStartInfo(
                System.IO.Path.Combine(Environment.SystemDirectory, "shutdown.exe"), off ? "/s /t 0" : "/r /t 0");
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            using (var child = System.Diagnostics.Process.Start(info)) {
                child.WaitForExit();
                if (child.ExitCode != 0) throw new InvalidOperationException(Ui.Text("The system rejected the power request.", "系统拒绝了电源请求。"));
            }
        }
    }
}
