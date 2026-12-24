"""Exercise native widgets without sending any requests or displaying a desktop window."""
from pathlib import Path
import sys
import tempfile

sys.path.append(str(Path(__file__).resolve().parent))
import os
import picker
import bootmenu as bm
import switch as core
import px13_wmi as wmi


chinese = os.environ.get("LANG") == "zh_CN.UTF-8" and not os.environ.get("LANGUAGE")


def widgets(widget):
    yield widget
    node = widget.get_first_child()
    while node:
        yield from widgets(node)
        node = node.get_next_sibling()


def verify(state, root, *, gpu=True, current=1, pending=None):
    mem = (bm.Memory(512, wmi.SIZES if state else wmi.SIZES[:-1], "amd", state) if gpu else bm.Memory())
    rows = [bm.Destination(core.Plan(n, bytes([n])), bm.Entry(title, "loader <&>"), n == current)
            for n, title in enumerate(("Windows Boot Manager", "Ubuntu", "Fedora & rescue <test>"))]
    menu = bm.Menu(rows, mem, (0, 1, 2), pending)
    prefs = bm.Preferences(menu, root / "test.json")
    result = []
    window, _, (boot, size, off, go, cancel, register, note) = picker.linux_widgets(prefs, result.append)
    try:
        from gi.repository import Gtk, GLib
        window.present()
        def verify_label(pos):
            while GLib.MainContext.default().iteration(False):
                pass
            labels = [w.get_text() for w in widgets(boot) if isinstance(w, Gtk.Label) and w.get_mapped()]
            assert rows[pos].entry.label in labels and core.bootkey(rows[pos].plan.index) in boot.get_tooltip_text(), labels
            assert not boot.get_subtitle() and not size.get_subtitle()
            assert boot.get_title() == ("下次启动" if chinese else "Next boot")
            if rows[pos].current:
                assert ("当前" if chinese else "Current") in labels, labels
        if current is not None:
            verify_label(current)
        assert window.get_title() == ("显存与系统切换" if chinese else "VRAM & Boot Switcher")
        assert cancel.get_label() == ("取消" if chinese else "Cancel")
        assert size.get_title() == ("预留显存" if chinese else "Reserved VRAM")
        assert window.get_icon_name() == "uma-boot-switch"
        assert size.get_model().get_string(0) == (("保持不变" if chinese else "Keep current") + " · 512 MiB"
                                                  if gpu else ("不可用" if chinese else "Unavailable"))
        assert note.get_visible() == (pending is not None)
        assert register.get_label() == ("登记…" if chinese else "Enroll…")
        assert window.get_default_widget() == cancel
        assert all("PX13" not in str(getattr(w, "get_label", lambda: "")()) for w in widgets(window))
        assert go.get_sensitive() == (current is not None and pending is None)
        assert boot.get_selected() == (current or 0)
        assert not off.get_active() and go.get_label() == ("立即重启" if chinese else "Restart now")
        if pending is not None:
            go.emit("clicked")
            assert not result and "Boot0004" in note.get_text()
            return
        if current is None:
            boot.set_selected(3)
            go.emit("clicked")
            assert result == [menu.request(2, 0, False)]
            return
        assert size.get_sensitive() == gpu and size.get_selected() == 0
        assert size.get_model().get_n_items() == len(mem.values)
        if state:
            size.set_selected(9)
            assert size.get_selected_item().get_string() == "96 GiB · WMI"
            assert go.get_sensitive() == state.ready
            if not state.ready:
                if state.can_prepare or state.can_enroll:
                    assert not note.get_visible() and register.get_tooltip_text() == state.message
                else:
                    assert note.get_visible() and note.get_text() == state.message
            if state.can_prepare:
                assert register.get_label() == ("准备…" if chinese else "Prepare…")
                titles = [w.get_title() for w in widgets(window) if hasattr(w, "get_title")]
                assert ("准备华硕 WMI 模块" if chinese else "Prepare ASUS WMI module") in titles
            register.emit("clicked")
            assert result == ([picker.ENROLL_MOK] if state.can_enroll or state.can_prepare else [])
            result.clear()
            go.emit("clicked")
            assert result == ([menu.request(1, 98304, False)] if state.ready else [])
            result.clear()
        if gpu:
            size.set_selected(8)
            assert not note.get_visible()
        off.set_active(True)
        assert go.get_label() == ("立即关机" if chinese else "Shut down now")
        boot.set_selected(2)
        verify_label(2)
        assert not off.get_active() and size.get_selected() == 0 and go.get_sensitive()
        boot.set_selected(0)
        verify_label(0)
        boot.set_selected(1)
        verify_label(1)
        assert off.get_active() and size.get_selected() == (8 if gpu else 0)
        go.emit("clicked")
        assert result == [menu.request(1, 65536 if gpu else 0, True)]
        cancel.emit("clicked")
        assert result[-1] is None
        if state and state.ready:
            prefs.remember(result[0])
            new = bm.Preferences(menu, prefs.path)
            assert new.default == 1 and new.options[1] == (8, True)
            prefs.path.unlink()
    finally:
        window.destroy()


with tempfile.TemporaryDirectory() as tmp:
    for status in [wmi.Capability(True, False, "准备模块" if chinese else "Prepare", can_prepare=True),
                   wmi.Capability(True, False, "需登记公钥。" if chinese else "Enroll the key.", True),
                   wmi.Capability(True, False, "待确认。" if chinese else "Pending."),
                   wmi.Capability(True, True, "已登记。" if chinese else "Enrolled."), None]:
        verify(status, Path(tmp))
    verify(None, Path(tmp), gpu=False)
    verify(None, Path(tmp), current=None)
    verify(None, Path(tmp), pending=4)
print("GTK OK, 8 configurations", os.environ.get("LANGUAGE") or os.environ.get("LANG"))
