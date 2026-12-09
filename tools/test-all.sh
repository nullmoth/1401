#!/bin/bash
# The one test command: the engine tests in tests/ and every mac/tools harness, then syntax checks of every shell
# script, then a typecheck of the Mac app. The engine tests and the Mac harnesses run side by side (they share no
# files), which halves the wall time; inside each lane the tests run one at a time, because several Mac harnesses use
# the same per-user paths. Every stage runs; the exit status is non-zero if any failed, and the failures are listed.
#   tools/test-all.sh            everything
#   tools/test-all.sh --quick    the engine tests and shell syntax only
# Optional inputs, each skipped out loud when missing:
#   NULLMOTH_DRIVER_REPO   driver checkout for the uninstaller comparison (default: ../wt-next-3.3 or ../driver)
#   NM_BUILT_APP           a built 1401.app for test_optional_diagnostics.sh (default: mac/build/1401.app)
set -u
export PYTHONDONTWRITEBYTECODE=1   # tests import from mac/Resources; no __pycache__ may appear there
cd "$(dirname "$0")/.." || exit 2
quick=0; [ "${1:-}" = --quick ] && quick=1
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT

# the signature arm of test_tester_lane needs the cryptography package: use the first python3 that has it
cpython=""
for p in python3 /usr/bin/python3; do
  "$p" -c 'import cryptography' 2>/dev/null && { cpython=$p; break; }
done

engine() {
  python3 -m unittest discover -s tests -t . -p 'test_*.py' > "$work/engine.log" 2>&1 || echo "tests/" >> "$work/failed"
}

harnesses() {
  for t in mac/tools/test_*.py; do
    py=python3
    if [ "$t" = mac/tools/test_tester_lane.py ]; then
      [ -n "$cpython" ] || { echo "SKIP $t (no python3 here has the cryptography package)" >> "$work/harness.log"; continue; }
      py=$cpython
    fi
    out=$("$py" "$t" 2>&1); rc=$?
    case "$rc" in
      0) ;;
      2) echo "SKIP $t ($(echo "$out" | grep -m1 UNKNOWN))" >> "$work/harness.log" ;;   # rc 2 = an input is missing
      *) echo "$t" >> "$work/failed"; { echo "FAIL $t"; echo "$out" | tail -3; } >> "$work/harness.log" ;;
    esac
  done
  app=${NM_BUILT_APP:-mac/build/1401.app}
  if [ -d "$app" ]; then
    bash mac/tools/test_optional_diagnostics.sh "$app" >/dev/null 2>&1 || echo "mac/tools/test_optional_diagnostics.sh" >> "$work/failed"
  else
    echo "SKIP mac/tools/test_optional_diagnostics.sh (no built app; run mac/build.sh or set NM_BUILT_APP)" >> "$work/harness.log"
  fi
}

echo "== tests/ and mac/tools harnesses"
engine & e=$!
[ "$quick" = 0 ] && harnesses
wait "$e"
tail -3 "$work/engine.log"
[ -f "$work/harness.log" ] && cat "$work/harness.log"

echo "== shell syntax"
while IFS= read -r f; do
  bash -n "$f" || echo "bash -n $f" >> "$work/failed"
done < <(git ls-files '*.sh' | grep -vE '^(upstream|vendor)/')

if [ "$quick" = 0 ]; then
  echo "== swift typecheck"
  xcrun swiftc -typecheck mac/Sources/*.swift >/dev/null 2>&1 || echo "swiftc -typecheck mac/Sources" >> "$work/failed"
fi

if [ -s "$work/failed" ]; then
  echo "FAILED:"; sed 's/^/  /' "$work/failed"; exit 1
fi
echo "all passed"
