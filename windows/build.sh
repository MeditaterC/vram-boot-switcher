#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ -n "${MONO_PATH:-}" && -f "$MONO_PATH/mcs.exe" ]]; then
    compiler=(mono "$MONO_PATH/mcs.exe")
else
    compiler=(mcs)
fi
"${compiler[@]}" -nologo -sdk:4.7.2 -warnaserror+ -optimize+ -platform:anycpu -target:winexe \
    -r:System.Windows.Forms -r:System.Drawing -r:System.Management \
    -out:../UMA-Boot-Switch.exe Firmware.cs Selection.cs Window.cs
