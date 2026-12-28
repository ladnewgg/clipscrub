#!/bin/bash
# End-to-end test on a real X server. It uses the SECONDARY selection, temporary settings and a
# stand-in for notify-send, so the real clipboard and desktop are not touched.
set -u
bin=$(realpath "${1:-build/clipscrub}")
tmp=$(mktemp -d)
mkdir "$tmp/bin" "$tmp/run" "$tmp/config"
export CLIPSCRUB_SELECTION=SECONDARY XDG_RUNTIME_DIR=$tmp/run XDG_CONFIG_HOME=$tmp/config PATH=$tmp/bin:$PATH
cat > "$tmp/bin/notify-send" <<S
#!/bin/sh
printf '%s\n' "\$*" >> "$tmp/notes"
cat "$tmp/press" 2>/dev/null
S
chmod +x "$tmp/bin/notify-send"

fails=0
cleanup() {
    [ -s "$tmp/run/clipscrub/pid" ] && kill "$(cat "$tmp/run/clipscrub/pid")" 2>/dev/null
    printf '' | xclip -selection secondary -i
    rm -rf "$tmp"
}
trap cleanup EXIT
copy() { printf '%s' "$1" | xclip -selection secondary -i "${@:2}"; }
paste() { timeout 3 xclip -selection secondary -o 2>/dev/null; }
is() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got '$2', want '$3'"; fails=$((fails + 1)); fi; }

secret="DB_PASSWORD=hunter2!"
clean="DB_PASSWORD=[REDACTED:password]"

is "filter" "$(printf '%s' "$secret" | "$bin" filter)" "$clean"

copy "$secret"; "$bin" clean > "$tmp/out"; sleep 0.5
is "click cleans" "$(paste)" "$clean"
is "click reports" "$(cat "$tmp/out")" "removed: password"
is "notice never holds the secret" "$(grep -c hunter2 "$tmp/notes")" "0"

echo go > "$tmp/press"
copy "$secret"; "$bin" clean > /dev/null; sleep 0.7
is "undo restores" "$(paste)" "$secret"
copy "nothing here"; "$bin" clean > /dev/null; sleep 0.7
is "clear anyway" "$(paste)" ""
rm "$tmp/press"

"$bin" on > /dev/null; sleep 0.7
is "status auto" "$("$bin" status)" "auto"
copy "$secret"; sleep 1
is "auto cleans" "$(paste)" "$clean"
copy "plain text"; sleep 0.7
is "auto leaves plain text" "$(paste)" "plain text"
copy "Tr0ub4dor&3"; sleep 0.7
is "auto does not guess" "$(paste)" "Tr0ub4dor&3"
copy "$secret" -t image/png; sleep 0.7
is "auto leaves images" "$(timeout 3 xclip -selection secondary -o -t image/png)" "$secret"
echo go > "$tmp/press"; copy "$secret"; sleep 1.5
is "undo survives auto" "$(paste)" "$secret"
rm "$tmp/press"
copy "$secret"; sleep 1
is "auto works after undo" "$(paste)" "$clean"
"$bin" on > /dev/null; sleep 0.5
is "one watcher only" "$(pgrep -fc "^$bin watch")" "1"
is "no zombies" "$(ps --ppid "$(cat "$tmp/run/clipscrub/pid")" -o stat= | grep -c Z)" "0"
"$bin" off > /dev/null
copy "$secret"; sleep 0.7
is "off leaves it" "$(paste)" "$secret"
is "nothing on disk" "$(grep -rl hunter2 "$tmp/run" "$tmp/config" | wc -l)" "0"

big=$(head -c 300000 /dev/zero | tr '\0' 'a')
copy "$big $secret"; "$bin" clean > /dev/null; sleep 0.7
is "large text" "$(paste | md5sum)" "$(printf '%s' "$big $clean" | md5sum)"

[ "$fails" = 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
