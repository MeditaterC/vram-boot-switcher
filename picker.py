"""Unprivileged GTK dialog and Windows Forms adapter. No firmware or power operations."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import switch as core
from ui_language import CHINESE, tr

TITLE = tr("VRAM & Boot Switcher")
ENROLL_MOK = object()


def linux_widgets(prefs, callback):
    system_packages = "/usr/lib/python3/dist-packages"
    if system_packages not in sys.path:
        sys.path.append(system_packages)
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk, GLib, Gdk, Pango

    if not GLib.get_application_name():
        GLib.set_application_name(TITLE)
    Adw.init()
    menu = prefs.menu
    mem = menu.memory
    options = prefs.options.copy()
    window = Adw.Window(title=TITLE, default_width=492 if CHINESE else 530, resizable=False)
    layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.set_content(layout)
    bar = Adw.HeaderBar()
    bar.set_title_widget(Adw.WindowTitle(title=TITLE))
    layout.append(bar)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                   margin_start=24, margin_end=24, margin_top=18, margin_bottom=22)
    layout.append(body)

    group = Adw.PreferencesGroup(title=tr("Next boot"))
    placeholder = int(prefs.default is None)
    labels = ([tr("Choose a boot entry")] if placeholder else []) + [row.title for row in menu.rows]
    boot = Adw.ComboRow(title=tr("Boot entry"), use_subtitle=False, use_markup=False,
                        model=Gtk.StringList.new(labels), selected=prefs.default or 0)
    # Keep the ID visible even when firmware entries have identical long titles.
    numbers = {r.title: core.bootkey(r.plan.index) for r in menu.rows}
    def factory(expanded):
        renderer = Gtk.SignalListItemFactory()
        def setup(_, item):
            item.set_child(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                     max_width_chars=56 if expanded else 16))
        def bind(_, item):
            label = item.get_item().get_string()
            if not expanded:
                label = numbers.get(label, "")
            item.get_child().set_text(label)
        renderer.connect("setup", setup)
        renderer.connect("bind", bind)
        return renderer
    boot.set_list_factory(factory(True))
    boot.set_factory(factory(False))
    group.add(boot)
    body.append(group)
    detail = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=56,
                       margin_top=0, use_markup=False)
    detail.add_css_class("caption")
    detail.add_css_class("dim-label")
    body.append(detail)
    settings = Adw.PreferencesGroup(title=tr("Boot settings"))
    size = Adw.ComboRow(title=tr("Reserved VRAM"), subtitle=mem.subtitle, use_markup=False,
                        model=Gtk.StringList.new(mem.labels), sensitive=bool(mem.choices))
    settings.add(size)
    enroll = Adw.ActionRow(title=tr("Enroll MOK certificate"), subtitle=tr("Submit the public key now. Restart when ready."))
    register = Gtk.Button(label=tr("Enroll…"), valign=Gtk.Align.CENTER)
    enroll.add_suffix(register)
    enroll.set_activatable_widget(register)
    settings.add(enroll)
    action = Adw.ActionRow(title=tr("After applying"))
    buttons = Gtk.Box(valign=Gtk.Align.CENTER)
    buttons.add_css_class("linked")
    restart = Gtk.ToggleButton(label=tr("Restart"), active=True, width_request=76)
    off = Gtk.ToggleButton(label=tr("Shut down"), width_request=76)
    off.set_group(restart)
    buttons.append(restart)
    buttons.append(off)
    action.add_suffix(buttons)
    settings.add(action)
    body.append(settings)
    note = Gtk.Label(wrap=True, max_width_chars=44, xalign=0, justify=Gtk.Justification.LEFT)
    note.add_css_class("dim-label")
    note.add_css_class("caption")
    body.append(note)
    foot = Gtk.Box(spacing=12, homogeneous=True)
    back = Gtk.Button(label=tr("Cancel"), height_request=38)
    go = Gtk.Button()
    go.add_css_class("suggested-action")
    foot.append(back)
    foot.append(go)
    body.append(foot)
    window.set_default_widget(back)
    active = None

    def refresh(*_):
        idx = size.get_selected()
        valid_size = 0 <= idx < len(mem.values)
        value = mem.values[idx] if valid_size else 0
        via_wmi = mem.via_wmi(value)
        blocked = via_wmi and not mem.wmi.ready
        prepare = bool(blocked and mem.wmi.can_prepare)
        enroll.set_visible(prepare or bool(blocked and mem.wmi.can_enroll))
        enroll.set_title(tr("Prepare ASUS WMI") if prepare else tr("Enroll MOK certificate"))
        enroll.set_subtitle(tr("Build and sign locally for this kernel") if prepare else tr("Submit the public key now. Restart when ready."))
        register.set_label(tr("Prepare…") if prepare else tr("Enroll…"))
        go.set_sensitive(bool(active is not None and valid_size and not blocked and menu.pending is None
                              and off.get_active() != restart.get_active()))
        action_name = tr("shut down") if off.get_active() else tr("restart")
        go.set_label(tr("Authorize and shut down") if off.get_active() else tr("Authorize and restart"))
        if menu.pending is not None:
            text = tr("A one-time boot to {} is already scheduled. It will be left in place.").format(core.bootkey(menu.pending))
        elif blocked:
            text = mem.wmi.message
        elif active is None:
            text = tr("Could not identify the current boot entry. Choose the system to start next.")
        else:
            text = tr("This boot choice applies once. Save your work now.\nYour computer will {} as soon as you authorize.").format(action_name)
            if via_wmi:
                text += tr("\nThe app will check the WMI settings. If the firmware delays the change, verify VRAM after boot.")
        note.set_text(text)

    def change(*_):
        nonlocal active
        if active is not None:
            options[active] = (size.get_selected(), off.get_active())
        pos = boot.get_selected() - placeholder
        active = pos if 0 <= pos < len(menu.rows) else None
        target = menu.rows[active] if active is not None else None
        boot.set_title(target.entry.label if target else tr("Choose a boot entry"))
        boot.set_subtitle(tr("Current boot entry") if target and target.current else "")
        line = menu.rows[active].detail if active is not None else tr("Only enabled and available UEFI entries are shown")
        detail.set_text(line)
        detail.set_tooltip_text(line)
        idx, poweroff = options[active] if active is not None else (0, False)
        size.set_selected(idx)
        (off if poweroff else restart).set_active(True)
        refresh()

    def choose(_):
        if go.get_sensitive() and active is not None:
            callback(prefs.choose(active, size.get_selected(), off.get_active()))

    boot.connect("notify::selected", change)
    size.connect("notify::selected", refresh)
    restart.connect("toggled", refresh)
    off.connect("toggled", refresh)
    change()
    register.connect("clicked", lambda *_: callback(ENROLL_MOK) if enroll.get_visible() else None)
    back.connect("clicked", lambda *_: callback(None))
    window.connect("close-request", lambda *_: callback(None) or True)
    go.connect("clicked", choose)
    keys = Gtk.EventControllerKey()

    def escape(controller, key, code, state):
        if key == Gdk.KEY_Escape:
            callback(None)
            return True
        return False
    keys.connect("key-pressed", escape)
    window.add_controller(keys)
    return window, GLib.MainLoop(), (boot, size, off, go, back, register, note)


def linux(prefs):
    result = None

    def done(value):
        nonlocal result
        result = value
        loop.quit()

    window, loop, _ = linux_widgets(prefs, done)
    window.present()
    try:
        loop.run()
    finally:
        window.destroy()
    return result


def windows(prefs):
    menu = prefs.menu
    payload = {"chinese": CHINESE,
               "entries": [{"title": row.title, "detail": row.detail, "size": size, "off": off}
                           for row, (size, off) in zip(menu.rows, prefs.options)],
               "default": prefs.default if prefs.default is not None else -1,
               "sizes": menu.memory.labels, "current": menu.memory.subtitle,
               "pending": "" if menu.pending is None else core.bootkey(menu.pending)}
    # Firmware strings are strictly data. They never appear in a PowerShell command line.
    script = (Path(__file__).resolve().parent / "picker.ps1").read_text(encoding="utf-8-sig")
    data = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    answer = core.powershell(script, data=data, timeout=None)
    if answer is None:
        return None
    core.require(isinstance(answer, dict), tr("The window did not return a valid selection."))
    return prefs.choose(answer.get("entry"), answer.get("size"), answer.get("off"))
