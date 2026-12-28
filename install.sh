#!/bin/bash
# Install clipscrub for this user, on Linux. Windows and macOS have a packaged app instead.
#
#   ./install.sh            program, on-screen window and login entry
#   ./install.sh --panel    the same, plus the Xfce panel button (restarts the panel)
#   ./install.sh --remove   undo all of it
set -euo pipefail
cd "$(dirname "$0")"

exe=$HOME/.local/bin/clipscrub
lib=${XDG_DATA_HOME:-$HOME/.local/share}/clipscrub
config=${XDG_CONFIG_HOME:-$HOME/.config}
settings=$config/clipscrub
entry=$config/autostart/clipscrub.desktop
menu=${XDG_DATA_HOME:-$HOME/.local/share}/applications/clipscrub.desktop
pidfile=${XDG_RUNTIME_DIR:-$settings/run}/clipscrub/pid

panel_ids() { xfconf-query -c xfce4-panel -p /panels/panel-1/plugin-ids | grep -E '^[0-9]+$' || true; }

set_panel_ids() {
    local args=() id
    for id in "$@"; do args+=(-t int -s "$id"); done
    xfconf-query -c xfce4-panel -p /panels/panel-1/plugin-ids --create --force-array "${args[@]}"
}

stop_watcher() {
    local pid
    pid=$(cat "$pidfile" 2>/dev/null || true)
    if [ -n "$pid" ] && [ "$(cat "/proc/$pid/comm" 2>/dev/null)" = clipscrub ]; then kill "$pid"; fi
}

add_panel_button() {
    if [ -s "$settings/panel" ]; then echo "panel button already there"; return; fi
    local last id ids=() placed=0 tray
    last=$(xfconf-query -c xfce4-panel -l | sed -nE 's|^/plugins/plugin-([0-9]+)$|\1|p' | sort -n | tail -1)
    local new=$(( ${last:-0} + 1 ))
    # Next to the notification area when there is one, otherwise at the end.
    for id in $(panel_ids); do
        ids+=("$id")
        tray=$(xfconf-query -c xfce4-panel -p "/plugins/plugin-$id" 2>/dev/null || true)
        if [ "$tray" = systray ]; then ids+=("$new"); placed=1; fi
    done
    [ "$placed" = 1 ] || ids+=("$new")
    mkdir -p "$config/xfce4/panel" "$settings"
    printf 'Command=%s panel\nUseLabel=0\nText=\nUpdatePeriod=5000\n' "$exe" > "$config/xfce4/panel/genmon-$new.rc"
    xfconf-query -c xfce4-panel -p "/plugins/plugin-$new" --create -t string -s genmon
    set_panel_ids "${ids[@]}"
    echo "genmon-$new" > "$settings/panel"
    xfce4-panel -r
    echo "panel button added"
}

remove() {
    stop_watcher
    if [ -s "$settings/panel" ]; then
        local name id ids=()
        name=$(cat "$settings/panel")
        for id in $(panel_ids); do [ "$id" = "${name#genmon-}" ] || ids+=("$id"); done
        set_panel_ids "${ids[@]}"
        xfconf-query -c xfce4-panel -p "/plugins/plugin-${name#genmon-}" --reset
        rm -f "$config/xfce4/panel/$name.rc"
        xfce4-panel -r
    fi
    rm -f "$exe" "$exe-ui" "$entry" "$menu" "$settings/auto" "$settings/panel" "$settings/ui.json"
    rm -f "$pidfile" "$lib/clipscrub_ui.py" "$lib/desktop.py"
    rmdir "$lib" 2>/dev/null || true
    rmdir "$(dirname "$pidfile")" "$settings/run" "$settings" 2>/dev/null || true
    echo "removed"
}

case "${1:-}" in
    --remove) remove; exit ;;
    ''|--panel) ;;
    *) sed -n '2,6p' "$0"; exit 2 ;;
esac

for tool in xclip notify-send setsid; do
    command -v "$tool" > /dev/null || { echo "missing: $tool" >&2; exit 1; }
done
/usr/bin/python3 -c 'from PySide6 import QtNetwork, QtWidgets' 2> /dev/null ||
    { echo "missing: python3-pyside6.qtwidgets and python3-pyside6.qtnetwork" >&2; exit 1; }
if [ "${1:-}" = --panel ] && ! compgen -G '/usr/lib*/*/xfce4/panel/plugins/libgenmon.so' > /dev/null &&
    ! compgen -G '/usr/lib*/xfce4/panel/plugins/libgenmon.so' > /dev/null; then
    echo "missing: xfce4-genmon-plugin" >&2
    exit 1
fi
if [ ! -x build/clipscrub ]; then
    mkdir -p build
    PATH=$HOME/.blood/bin:$PATH blood build -o build/clipscrub
fi

stop_watcher
mkdir -p "$lib" "$(dirname "$exe")" "$(dirname "$entry")" "$(dirname "$menu")"
install -m 755 build/clipscrub "$exe"
install -m 644 ui/clipscrub_ui.py ui/desktop.py "$lib/"
cat > "$exe-ui" <<D
#!/bin/sh
exec /usr/bin/python3 -B "$lib/clipscrub_ui.py" "\$@"
D
chmod 755 "$exe-ui"
cat > "$entry" <<D
[Desktop Entry]
Type=Application
Name=clipscrub
Comment=Takes secrets out of the clipboard as you copy
Exec=$exe watch
OnlyShowIn=XFCE;
D
cat > "$menu" <<D
[Desktop Entry]
Type=Application
Name=clipscrub
Comment=Take secrets out of the clipboard
Exec=$exe-ui
Icon=edit-clear-all
Categories=Utility;
D
echo "installed $exe and $exe-ui"
# Bring auto mode back if it was on before an upgrade.
if [ "$(cat "$settings/auto" 2>/dev/null)" = on ]; then "$exe" on; fi
if [ "${1:-}" = --panel ]; then add_panel_button; fi
