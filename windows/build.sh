#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ -n "${MONO_PATH:-}" && -f "$MONO_PATH/mcs.exe" ]]; then
    compiler=(mono "$MONO_PATH/mcs.exe")
else
    compiler=(mcs)
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
python3 -I -B icon.py "$work/uma-boot-switch.ico"
x86_64-w64-mingw32-windres --preprocessor=cpp --preprocessor-arg=-P -I "$work" -O res app.rc "$work/app.res"
"${compiler[@]}" -win32res:"$work/app.res" -nologo -sdk:4.7.2 -warnaserror+ -optimize+ -platform:anycpu -target:winexe \
    -r:System.Windows.Forms -r:System.Drawing -r:System.Management \
    -resource:../LICENSE,LICENSE -out:../UMA-Boot-Switch.exe Ui.cs Firmware.cs Selection.cs Controls.cs Window.cs
