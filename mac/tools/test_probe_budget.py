"""The whole-machine probe is not starved by the slow log queries: its fast part runs before them, and a query with no
time left says it was not read instead of printing an empty result that reads as a clean machine."""
import pathlib, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
setup = (ROOT / "Resources/nullmoth-setup.sh").read_text()
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)
def func(n):
    i = setup.index(f"\n{n}() ") + 1; j = setup.index("\n}\n", i); return setup[i:j + 3]
bg = setup[setup.index("\nbudget_gone() ") + 1:].split("\n", 1)[0] + "\n"
probe = str(ROOT / "Resources/nullmoth-probe.sh")
for when, deadline in (("spent", int(time.time()) - 10), ("left", int(time.time()) + 300)):
    h = bg + func("lshow") + f'COLLECT_DEADLINE={deadline}\n. "{probe}"\nprobe_logs this | head -3'
    r = subprocess.run(["/bin/bash", "-c", h], capture_output=True, text=True, timeout=200)
    if when == "spent":
        arm("with the budget spent, the error scan says it was not read", "not read: the collection's time budget is used up" in r.stdout, r.stdout + r.stderr)
    else:
        arm("control: with time left the scan runs (no 'not read' line)", "not read" not in r.stdout and "== errors and faults" in r.stdout, r.stdout + r.stderr)
s = setup.index('probe_static "$COLLECT"')
arm("the fast probe runs before the slow queries", s < setup.index("probe_slow"), "")
if 'gg_kernel_log "$GG_DATA"' in setup:   # only the app that reads macOS 27's volume (Liberator) has this reader
    arm("the fast probe runs before the macOS 27 kernel log", s < setup.index('gg_kernel_log "$GG_DATA"'), "")
    arm("the 27 kernel log reader checks the budget first", "budget_gone" in func("gg_kernel_log"), "")
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
