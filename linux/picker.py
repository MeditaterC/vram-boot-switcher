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


def size_labels(mem):
    sizes = mem.labels
    if not mem.choices:
        sizes[0] = tr("Unavailable")
    elif mem.current is not None:
        sizes[0] += " · " + core.capacity(mem.current)
    return sizes


def linux_widgets(prefs, callback):
    system_packages = "/usr/lib/python3/dist-packages"
    if system_packages not in sys.path:
        sys.path.append(system_packages)
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk, GLib, Gdk, Pango

    # Associate Wayland windows with the installed launcher. Both editions share the icon.
    app_id = Path(__file__).resolve().parent.name
    if app_id in {"uma-boot-switch", "uma-boot-switch-asus", "px13-uma-switch"}:
        GLib.set_prgname(app_id)
    if not GLib.get_application_name():
        GLib.set_application_name(TITLE)
    Adw.init()
    menu = prefs.menu
    mem = menu.memory
    options = prefs.options.copy()
    window = Adw.Window(title=TITLE, default_width=470 if CHINESE else 508, resizable=False)
    window.set_icon_name("uma-boot-switch")
    window.add_css_class("uma-switch")
    style = Adw.StyleManager.get_default()
    if not style.get_high_contrast():
        # Scope the shared action colors to this selector. Honor native high contrast.
        window.add_css_class("night" if style.get_dark() else "day")
        css = Gtk.CssProvider()
        css.load_from_data(b"""
            .uma-switch .power-choices button { padding: 5px 12px; }
            .uma-switch.day .power-choices button:checked {
                color: #2256d2; background: #e6eeff; box-shadow: inset 0 0 0 1px #2256d2;
            }
            .uma-switch.night .power-choices button:checked {
                color: #9cc3ff; background: #2a3d62; box-shadow: inset 0 0 0 1px #9cc3ff;
            }
            .uma-switch button.suggested-action { background: #2256d2; color: white; }
            .uma-switch button.suggested-action:hover { background: #1746b5; }
            .uma-switch button.suggested-action:active { background: #113b9c; }
        """)
        display = window.get_display()
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window.connect("destroy", lambda *_: Gtk.StyleContext.remove_provider_for_display(display, css))
    layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.set_content(layout)
    bar = Adw.HeaderBar()
    bar.set_title_widget(Adw.WindowTitle(title=TITLE))
    layout.append(bar)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                   margin_start=20, margin_end=20, margin_top=18, margin_bottom=20)
    layout.append(body)

    group = Adw.PreferencesGroup()
    body.append(group)
    placeholder = int(prefs.default is None)
    labels = ([tr("Choose a boot entry")] if placeholder else []) + [row.title for row in menu.rows]
    boot = Adw.ComboRow(title=tr("Next boot"), use_markup=False,
                        model=Gtk.StringList.new(labels), selected=prefs.default or 0)
    # Keep the numeric ID for duplicate names. Show paths on hover, never as markup.
    rows = {r.title: r for r in menu.rows}
    names = [r.entry.label.casefold() for r in menu.rows]

    def factory(expanded):
        renderer = Gtk.SignalListItemFactory()

        def setup(_, item):
            parts = Gtk.Box(spacing=10)
            parts.append(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                   max_width_chars=32 if expanded else 23))
            tag = Gtk.Label()
            tag.add_css_class("dim-label")
            tag.add_css_class("caption")
            parts.append(tag)
            item.set_child(parts)

        def bind(_, item):
            parts = item.get_child()
            text = item.get_item().get_string()
            row = rows.get(text)
            label, tag = parts.get_first_child(), parts.get_last_child()
            label.set_text(row.entry.label if row else text)
            tags = []
            if row:
                if expanded or names.count(row.entry.label.casefold()) > 1:
                    tags.append(core.bootkey(row.plan.index))
                if row.current:
                    tags.append(tr("Current"))
            tag.set_text(" · ".join(tags))
            tag.set_visible(bool(tags))
            parts.set_tooltip_text(row.title + "\n" + row.detail if row else None)

        renderer.connect("setup", setup)
        renderer.connect("bind", bind)
        return renderer

    boot.set_list_factory(factory(True))
    boot.set_factory(factory(False))
    boot.add_prefix(Gtk.Image.new_from_icon_name("drive-harddisk-symbolic"))
    group.add(boot)
    size = Adw.ComboRow(title=tr("Reserved VRAM"), use_markup=False,
                        model=Gtk.StringList.new(size_labels(mem)), sensitive=bool(mem.choices))
    size.set_tooltip_text(mem.subtitle)
    size.add_prefix(Gtk.Image.new_from_icon_name("video-display-symbolic"))
    group.add(size)
    enroll = Adw.ActionRow(title=tr("ASUS WMI and MOK"))
    enroll.add_prefix(Gtk.Image.new_from_icon_name("dialog-password-symbolic"))
    register = Gtk.Button(label=tr("Set up…"), valign=Gtk.Align.CENTER)
    enroll.add_suffix(register)
    enroll.set_activatable_widget(register)
    group.add(enroll)
    action = Adw.ActionRow(title=tr("Power"))
    action.add_prefix(Gtk.Image.new_from_icon_name("system-shutdown-symbolic"))
    buttons = Gtk.Box(valign=Gtk.Align.CENTER, homogeneous=True, spacing=8)
    buttons.add_css_class("power-choices")

    def power_choice(title, first=None):
        button = Gtk.ToggleButton(width_request=104 if CHINESE else 126)
        if first is not None:
            button.set_group(first)
        face = Gtk.Box(halign=Gtk.Align.CENTER, spacing=6)
        tick = Gtk.Image.new_from_icon_name("object-select-symbolic")
        tick.set_visible(first is None)
        face.append(tick)
        face.append(Gtk.Label(label=title))
        button.set_child(face)
        button.set_active(first is None)
        button.connect("toggled", lambda widget: tick.set_visible(widget.get_active()))
        buttons.append(button)
        return button

    restart = power_choice(tr("Restart"))
    off = power_choice(tr("Shut down"), restart)
    action.add_suffix(buttons)
    group.add(action)
    note = Gtk.Label(wrap=True, max_width_chars=42, xalign=0, justify=Gtk.Justification.LEFT)
    note.add_css_class("caption")
    note.add_css_class("warning")
    body.append(note)
    foot = Gtk.Box(spacing=10, homogeneous=True)
    back = Gtk.Button(label=tr("Cancel"), height_request=40)
    go = Gtk.Button()
    go.add_css_class("suggested-action")
    foot.append(back)
    foot.append(go)
    body.append(foot)
    window.set_default_widget(back)
    go.set_tooltip_text(tr("Applies immediately after authorization."))
    active = None

    def refresh(*_):
        idx = size.get_selected()
        valid_size = 0 <= idx < len(mem.values)
        value = mem.values[idx] if valid_size else 0
        blocked = mem.via_wmi(value) and not mem.wmi.ready
        resume = bool(blocked and mem.wmi.can_enroll)
        enroll.set_visible(resume or bool(blocked and mem.wmi.can_prepare))
        enroll.set_subtitle(tr("Module signed. Submit the public key.") if resume
                            else tr("Build and sign the module, then submit its key"))
        register.set_label(tr("Resume…") if resume else tr("Set up…"))
        go.set_sensitive(bool(active is not None and valid_size and not blocked and menu.pending is None
                              and off.get_active() != restart.get_active()))
        go.set_label(tr("Shut down now") if off.get_active() else tr("Restart now"))
        text = ""
        if menu.pending is not None:
            target = next((r.title for r in menu.rows if r.plan.index == menu.pending),
                          core.bootkey(menu.pending))
            text = tr("Already scheduled to boot {}").format(target)
        if getattr(mem.wmi, "pending_mok", False) or (blocked and not enroll.get_visible()):
            text = "\n".join(filter(None, (text, mem.wmi.message)))
        register.set_tooltip_text(mem.wmi.message if blocked else None)
        note.set_text(text)
        note.set_visible(bool(text))

    def change(*_):
        nonlocal active
        if active is not None:
            options[active] = (size.get_selected(), off.get_active())
        pos = boot.get_selected() - placeholder
        active = pos if 0 <= pos < len(menu.rows) else None
        target = menu.rows[active] if active is not None else None
        boot.set_tooltip_text(target.title + "\n" + target.detail if target else None)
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
               "sizes": size_labels(menu.memory), "current": menu.memory.subtitle,
               "pending": "" if menu.pending is None else core.bootkey(menu.pending)}
    # Firmware strings are strictly data. They never appear in a PowerShell command line.
    script = (Path(__file__).resolve().parent / "picker.ps1").read_text(encoding="utf-8-sig")
    data = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    answer = core.powershell(script, data=data, timeout=None)
    if answer is None:
        return None
    core.require(isinstance(answer, dict), tr("The window did not return a valid selection."))
    return prefs.choose(answer.get("entry"), answer.get("size"), answer.get("off"))
