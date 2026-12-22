"""Compile the WinForms test harness on Linux and feed it artificial firmware records."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import test_switch as fixtures
import bootmenu as menu
import switch as core


def main():
    if sys.argv[1:] not in ([], ["--gui"]):
        raise SystemExit("Usage: python3 -I -B windows/test.py [--gui]")
    gui = sys.argv[1:] == ["--gui"]
    compiler = Path(os.environ.get("MONO_PATH",".")) / "mcs.exe"
    command = ["mono", str(compiler)] if compiler.is_file() else ["mcs"]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sample = fixtures.Firmware().values
        rows = []
        for idx, record in [(0,sample["Boot0001"]), (1,sample["Boot0002"]), (5,fixtures.record(active=9))]:
            (folder / core.bootkey(idx)).write_bytes(record)
            rows.append(menu.Destination(core.Plan(idx,record),menu.parse_entry(record),idx == 1))
        (folder / "BootCurrent").write_bytes(b"\1\0")
        (folder / "BootOrder").write_bytes(b"\0\0\1\0\5\0")
        (folder / "partitions").write_text("".join(" ".join(map(str, p))+"\n" for p in fixtures.PARTS))
        (folder / "keys").write_text("".join(r.key+"\n" for r in rows))
        subprocess.run(command + ["-sdk:4.7.2", "-warnaserror+", "-target:exe", "-main:UmaBoot.Tests",
            "-r:System.Windows.Forms", "-r:System.Drawing", "-r:System.Management",
            "-out:"+str(folder/"Tests.exe"), *sorted(HERE.glob("*.cs"))], check=True)
        subprocess.run(["mono", "Tests.exe"] + (["ui"] if gui else []), cwd=folder, check=True,timeout=30)


if __name__ == "__main__":
    main()
