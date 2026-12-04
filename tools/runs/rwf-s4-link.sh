#!/bin/bash
# RWF-S4: ath10k link gap before and after the shim file. Run on a build Mac (needs the rtw89 tree, make, clang, Linux 7.3).
#
# What it does, in order:
#   1. builds the rtw89 daemon in <rtw89 tree> as it stands (make all) and runs the ath10k compile + link census:
#      this is the BEFORE count (the plan row says 16 missing of 356 undefined);
#   2. copies <shim.c> into <rtw89 tree>/Daemon/rt/lkpi_ath10k.c (the Makefile globs Daemon/rt/lkpi_*.c, so no Makefile edit),
#      rebuilds, and runs the same census again: the AFTER count (expected 0);
#   3. prints both counts, the symbols that were resolved, and the symbols still missing; removes the copied shim unless KEEP=1.
# Exit 0 only when AFTER is 0. Exit 3 when no shim file was given (the BEFORE half still prints and the missing list is saved,
# which is the exact list the shim has to cover). Exit 2 for anything that cannot run (UNKNOWN is never reported as 0).
#
# usage: rwf-s4-link.sh <rtw89-macos tree> <linux 7.3 tree> <lib-gate tools/census dir> <scratch dir> [shim.c]
#   The census scripts refuse to run outside a scratch folder named b8-wifi* (e.g. scratch/b8-wifi-ath10k): the scratch dir
#   argument must live in one, or the census stops with UNKNOWN.
#   rtw89 tree  = b8/compat-ath-wifi (Makefile, Daemon/rt, Daemon/compat)
#   scratch dir = an empty or reusable folder; results land in <scratch>/before and <scratch>/after
set -u
RT=${1:?rtw89-macos tree}; LX=${2:?linux 7.3 tree}; CEN=${3:?lib-gate tools/census dir}; SCR=${4:?scratch dir}; SHIM=${5:-}
for f in "$RT/Makefile" "$CEN/ath10k-census.sh" "$CEN/wifi-link-census.sh" "$CEN/link-census.py"; do
  [ -f "$f" ] || { echo "UNKNOWN: $f not found"; exit 2; }
done
[ -d "$LX/drivers/net/wireless/ath/ath10k" ] || { echo "UNKNOWN: no ath10k sources in $LX"; exit 2; }
[ -z "$SHIM" ] || [ -f "$SHIM" ] || { echo "UNKNOWN: shim file $SHIM not found"; exit 2; }
mkdir -p "$SCR" || exit 2
SHIM_DST="$RT/Daemon/rt/lkpi_ath10k.c"
[ -e "$SHIM_DST" ] && { echo "UNKNOWN: $SHIM_DST already exists; move it away so BEFORE is measured without it"; exit 2; }

build() {  # build the daemon in the rtw89 tree; a failed build stops the run
  ( cd "$RT" && make all > "$SCR/make-$1.log" 2>&1 ); rc=$?
  if [ $rc != 0 ]; then echo "UNKNOWN: make all failed at stage $1 (rc $rc), see $SCR/make-$1.log"; exit 2; fi
  [ -f "$RT/build/rtw89d" ] && [ -d "$RT/build/obj" ] || { echo "UNKNOWN: make all left no build/rtw89d or build/obj"; exit 2; }
}

census() {  # census <stage>: compile + link census, prints the missing count; the list goes to <stage>/missing.list
  local d="$SCR/$1"; rm -rf "$d"; mkdir -p "$d"
  ( cd "$d" && bash "$CEN/ath10k-census.sh" "$RT" "$RT" "$LX" > census.log 2>&1 ); rc=$?
  if [ $rc != 0 ]; then echo "UNKNOWN: census failed at stage $1 (rc $rc), see $d/census.log"; exit 2; fi
  local n; n=$(sed -n 's/.*distinct undefined symbols: [0-9]*   missing: \([0-9]*\).*/\1/p' "$d/census.log" | tail -1)
  [ -n "$n" ] || { echo "UNKNOWN: no 'missing:' line in $d/census.log (the check did not run)"; exit 2; }
  if [ -f "$d/link-out/missing.tsv" ]; then cut -f1 "$d/link-out/missing.tsv" | sort -u > "$d/missing.list"; else : > "$d/missing.list"; fi
  # the file list and the printed count must agree, else the parse is wrong and the number is not to be trusted
  local l; l=$(wc -l < "$d/missing.list" | tr -d ' ')
  if [ "$n" != "$l" ]; then echo "UNKNOWN: count $n but $l symbols listed in $d/missing.tsv"; exit 2; fi
  echo "$n"
}

echo "== BEFORE: ath10k link census on the tree as it stands"
build before
BEFORE=$(census before) || { echo "$BEFORE"; exit 2; }
case "$BEFORE" in UNKNOWN*|*UNKNOWN*) echo "$BEFORE"; exit 2;; esac
echo "missing before: $BEFORE  (plan row: 16)  list: $SCR/before/missing.list"
[ "$BEFORE" = 16 ] || echo "note: BEFORE is not 16; the tree or the Linux version differs from the plan row"

if [ -z "$SHIM" ]; then
  echo "no shim file given: stopping after BEFORE. The shim must define every symbol in $SCR/before/missing.list"
  exit 3
fi

echo "== AFTER: with $SHIM as Daemon/rt/lkpi_ath10k.c"
cp "$SHIM" "$SHIM_DST" || exit 2
cleanup() { [ "${KEEP:-0}" = 1 ] || rm -f "$SHIM_DST"; }
trap cleanup EXIT
build after
AFTER=$(census after) || { echo "$AFTER"; exit 2; }
case "$AFTER" in *UNKNOWN*) echo "$AFTER"; exit 2;; esac
echo "missing after: $AFTER  (expected 0)  list: $SCR/after/missing.list"
echo "resolved by the shim:"; comm -23 "$SCR/before/missing.list" "$SCR/after/missing.list" | sed 's/^/  /'
echo "still missing:"; cat "$SCR/after/missing.list" | sed 's/^/  /'
echo "newly missing (should be none):"; comm -13 "$SCR/before/missing.list" "$SCR/after/missing.list" | sed 's/^/  /'
[ "$AFTER" = 0 ] && { echo "RESULT: $BEFORE -> 0"; exit 0; }
echo "RESULT: $BEFORE -> $AFTER (not closed)"; exit 1
