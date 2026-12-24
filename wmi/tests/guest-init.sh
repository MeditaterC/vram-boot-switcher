#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# This is PID 1 inside the diskless QEMU test initramfs only.
[ "$$" = 1 ] && [ -f /px13-guest-release ] || exit 125
set -eu
export PATH=/bin

fail() {
    echo "PX13-VM-FAIL"
    exec /bin/busybox sleep 120
}
trap fail EXIT
mount -t proc proc /proc
mount -t sysfs sysfs /sys
[ "$(cat /sys/class/dmi/id/product_version)" = PX13-TEST ]
[ "$(uname -r)" = "$(cat /px13-guest-release)" ]
echo "PX13-VM kernel $(uname -r)"
insmod /wmi.ko
guid=97845ED0-4E6D-11DE-8A39-0800200C9A66
[ "$(cat /sys/bus/wmi/devices/$guid/object_id)" = NB ]
[ "$(cat /sys/bus/wmi/devices/$guid/instance_count)" = 1 ]
dir=/sys/kernel/px13_wmi_uma
profile="$(cat /sys/class/dmi/id/product_sku)"
[ ! -e "$dir" ]
full="512 1024 2048 4096 8192 16384 32768 65536 98304"

load_module() {
    insmod /px13_wmi_uma.ko
    [ "$(stat -c %a "$dir/status")" = 400 ]
    [ "$(stat -c %a "$dir/request")" = 200 ]
}
request() {
    printf '%s\n' "$1" | cat > "$dir/request"
}
refuse() {
    if request "$1" 2>/dev/null; then
        echo "Expected rejection of $1"
        fail
    fi
}
status() {
    [ "$(cat "$dir/status")" = "$1 $full" ]
}
case "$profile" in
    app|approllback|appreject|apppending)
        load_module
        LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu /usr/bin/python3 -I -S -B -X utf8 /guest-app.py
        ;;
    normal|reverse|deferred|other|subset)
        load_module
        if [ "$profile" = subset ]; then full="512 4096 98304"; fi
        first=512
        goal=98304
        if [ "$profile" = reverse ]; then first=98304; goal=512; fi
        status "$first"
        for bad in restore "0 98304" "512 192" "512 0" "512 65536" "512 99999" \
                   "512 98304 " "512 +98304" "512 0xc0" "512  98304" "512 098304" \
                   "1024 98304" "$first $first" "$goal $first"; do
            refuse "$bad"
        done
        if printf '%s' "$first $goal" | cat > "$dir/request" 2>/dev/null; then fail; fi
        if printf '512\00098304\n' | cat > "$dir/request" 2>/dev/null; then fail; fi
        status "$first"
        request "$first $goal"
        if [ "$profile" = deferred ]; then status "$first"; else status "$goal"; fi
        refuse "$first $goal"
        refuse "$goal $first"
        request restore
        status "$first"
        refuse restore
        refuse "$first $goal"
        echo "PX13-VM $profile $first -> $goal -> $first, malformed + repeated requests rejected"
        ;;
    rejected|badack)
        load_module
        status 512
        refuse "512 98304"
        refuse restore
        status 512
        ;;
    changed|stale|swap)
        load_module
        refuse "512 98304"
        refuse restore
        if [ "$profile" = stale ]; then status 1024; fi
        ;;
    truncated|integer|duplicate|missing96|auto|wronguid)
        if insmod /px13_wmi_uma.ko; then fail; fi
        [ ! -e "$dir" ]
        case "$profile" in
            wronguid) reason="expected ASUS ATK" ;;
            integer) reason="DSTS did not return" ;;
            *) reason="invalid or unsupported UMA" ;;
        esac
        dmesg | grep -Fq "px13_wmi_uma: $reason"
        ;;
    *) fail ;;
esac
if [ -d "$dir" ]; then rmmod px13_wmi_uma; fi
[ ! -e "$dir" ]
[ ! -e /sys/module/px13_wmi_uma ]
echo "PX13-VM-PASS-$profile"
exec /bin/busybox sleep 120
