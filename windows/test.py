"""Compile the WinForms test harness on Linux and feed it artificial firmware records."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "linux"), str(HERE.parent)]
from tests import test_switch as fixtures
import bootmenu as menu
import switch as core
import picker
import ui_language as ui


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--gui", action="store_true", help="Also run WinForms layout tests on the current display")
    gui = parser.parse_args().gui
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
        # Feed both languages from the GTK model to the C# test, including the current capacity.
        for chinese in (False, True):
            ui.CHINESE = chinese
            headings = ["VRAM & Boot Switcher", "Next boot", "Reserved VRAM", "Power",
                        "Restart", "Shut down", "Cancel", "Restart now", "Shut down now"]
            sizes = picker.size_labels(menu.Memory(512, (512,1024,2048,4096,8192,16384,32768,65536,98304)))
            lines = [ui.tr(text) for text in headings] + sizes
            (folder / ("ui-zh" if chinese else "ui-en")).write_text("\n".join(lines), encoding="utf-8")
        subprocess.run(command + ["-sdk:4.7.2", "-warnaserror+", "-target:exe", "-main:UmaBoot.Tests",
            "-r:System.Windows.Forms", "-r:System.Drawing", "-r:System.Management",
            "-out:"+str(folder/"Tests.exe"), *sorted(HERE.glob("*.cs"))], check=True)
        subprocess.run(["mono", "Tests.exe"] + (["ui"] if gui else []), cwd=folder, check=True,timeout=30)


if __name__ == "__main__":
    main()
