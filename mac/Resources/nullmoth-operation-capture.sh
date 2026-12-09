#!/bin/bash
set -u
set -o pipefail
umask 077
# Runs as root. Every binary below is called by absolute path; this keeps that
# safe if a bare call is ever added.
PATH=/usr/bin:/bin:/usr/sbin:/sbin; export PATH
HERE=$(cd "$(/usr/bin/dirname "$0")" && pwd -P) || exit 1
[ "$(/usr/bin/id -u)" = 0 ] || { echo "NMCOLLECT_STATUS 77"; exit 0; }
TASK=$(/usr/bin/mktemp -d /private/var/root/1401-operation.XXXXXXXX) || { echo "NMCOLLECT_STATUS 73"; exit 0; }
RETAIN=0
trap '[ "$RETAIN" = 1 ] || /bin/rm -rf "$TASK"' EXIT
# A live copy for the window (the app reads it every 2 s), in a root-owned folder: users saw nothing until an install
# ended. Only when the folder is root's and not a link; the file is recreated (never followed) and readable by admins
# only, since setup output can hold paths. Without it the run is exactly as before.
LIVE_DIR=/Library/NullMoth/logs; LIVE_UID=0
# test-hook-begin
[ -n "${NM_LIVE_DIR_FOR_TESTS:-}" ] && { LIVE_DIR=$NM_LIVE_DIR_FOR_TESTS; LIVE_UID=$(/usr/bin/id -u); }
# test-hook-end
LIVE=$LIVE_DIR/setup-live.log; LIVE_OK=0
if [ ! -L "$(/usr/bin/dirname "$LIVE_DIR")" ] && /bin/mkdir -p "$LIVE_DIR" 2>/dev/null && [ ! -L "$LIVE_DIR" ] \
   && [ "$(/usr/bin/stat -f %u "$LIVE_DIR" 2>/dev/null)" = "$LIVE_UID" ] && /bin/chmod 755 "$LIVE_DIR" 2>/dev/null \
   && /bin/rm -f "$LIVE" && (set -C; : > "$LIVE") 2>/dev/null && { [ "$LIVE_UID" != 0 ] || /usr/sbin/chown root:admin "$LIVE" 2>/dev/null; } \
   && /bin/chmod 640 "$LIVE" 2>/dev/null; then LIVE_OK=1; fi
if [ "$LIVE_OK" = 1 ]; then
    /bin/bash "$HERE/nullmoth-setup.sh" "$@" 2>&1 | /usr/bin/tee -a "$LIVE" > "$TASK/output.txt"
    STATUS=${PIPESTATUS[0]}
else
    /bin/bash "$HERE/nullmoth-setup.sh" "$@" > "$TASK/output.txt" 2>&1
    STATUS=$?
fi
EXPORT=0
WARNED="|"
warn() {
    case "$WARNED" in *"|$1|"*) ;; *) printf 'NMCOLLECT_WARNING %s\n' "$1"; WARNED="$WARNED$1|";; esac
    EXPORT=1; RETAIN=1
}
emit() {
    local name=$1 mode=$2 count=$3
    if [ "$mode" = head ]; then
        /usr/bin/head -c "$count" "$TASK/output.txt" > "$TASK/fragment.bin" || { warn read-failed; return 0; }
    else
        /usr/bin/tail -c "$count" "$TASK/output.txt" > "$TASK/fragment.bin" || { warn read-failed; return 0; }
    fi
    if ! /usr/bin/base64 < "$TASK/fragment.bin" | /usr/bin/tr -d '\r\n' > "$TASK/encoded.txt"; then warn encode-failed; return 0; fi
    [ -s "$TASK/encoded.txt" ] || { warn encode-failed; return 0; }
    printf 'NMCOLLECT_FILE %s ' "$name"
    if ! /bin/cat "$TASK/encoded.txt"; then warn encode-failed; return 1; fi
    printf '\n'
}
if SIZE=$(/usr/bin/stat -f %z "$TASK/output.txt") && [[ "$SIZE" =~ ^[0-9]+$ ]]; then
    if [ "$SIZE" -gt 524288 ]; then
        echo "NMCOLLECT_TRUNCATED setup-output.txt"
        emit setup-output-head.txt head 262144
        emit setup-output-tail.txt tail 262144
    elif [ "$SIZE" -gt 0 ]; then emit setup-output.txt tail 524288; fi
else warn stat-failed; fi
if [ "$EXPORT" = 1 ]; then
    [ "$STATUS" != 0 ] || STATUS=74
    printf 'NMCOLLECT_RETAINED %s\n' "$TASK"
else
    if ! /bin/rm -rf "$TASK"; then
        warn cleanup-failed; [ "$STATUS" != 0 ] || STATUS=74
        printf 'NMCOLLECT_RETAINED %s\n' "$TASK"
    fi
fi
printf 'NMCOLLECT_STATUS %s\n' "$STATUS"
