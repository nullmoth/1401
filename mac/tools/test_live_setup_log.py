"""An install shows what it is doing while it runs. Users saw an empty window until an install ended (up to 30 min) and
could not tell whether it was working: the root side wrote setup's output only to a private file, read at the end.
Now nullmoth-operation-capture.sh tees it to a live copy in a root-owned folder, the app shows new lines every 2 s with
how long it has run, and the full log replaces them at the end. The real capture script is run here (its root-only
lines pointed at a temp folder) with a setup that prints, waits, prints and fails."""
import base64
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
CAP = (ROOT / "Resources/nullmoth-operation-capture.sh").read_text()
fails = 0


def arm(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def harness(td, live_dir):
    s = CAP.replace('[ "$(/usr/bin/id -u)" = 0 ]', "true").replace("/private/var/root/1401-operation.", td + "/task.")
    (pathlib.Path(td) / "nullmoth-operation-capture.sh").write_text(s)
    (pathlib.Path(td) / "nullmoth-setup.sh").write_text('echo "STEP one"\necho "OK two"\nsleep 3\necho "STOP three"\nexit 3\n')
    return subprocess.Popen(["/bin/bash", os.path.join(td, "nullmoth-operation-capture.sh")], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, env={"PATH": "/usr/bin:/bin", "NM_LIVE_DIR_FOR_TESTS": live_dir})


with tempfile.TemporaryDirectory() as td:
    live = os.path.join(td, "logs")
    p = harness(td, live)
    time.sleep(1.5)
    during = pathlib.Path(live, "setup-live.log").read_text() if os.path.exists(os.path.join(live, "setup-live.log")) else ""
    out, _ = p.communicate(timeout=30)
    after = pathlib.Path(live, "setup-live.log").read_text()
    arm("the lines setup printed so far are in the live copy while it still runs", "STEP one" in during and "OK two" in during
        and "STOP three" not in during, during)
    arm("the live copy ends with every line", after.splitlines() == ["STEP one", "OK two", "STOP three"], after)
    st = re.search(r"NMCOLLECT_STATUS (\d+)", out)
    arm("setup's own exit status still comes back (3), not the tee's", st is not None and st.group(1) == "3", out[-300:])
    f = re.search(r"NMCOLLECT_FILE setup-output.txt (\S+)", out)
    full = base64.b64decode(f.group(1)).decode() if f else ""
    arm("the full output is still captured for the log", "STEP one" in full and "STOP three" in full, out[-300:])
    arm("the live copy is readable by its owner and group only", oct(os.stat(os.path.join(live, "setup-live.log")).st_mode & 0o777) == "0o640")

with tempfile.TemporaryDirectory() as td:
    target = os.path.join(td, "elsewhere"); os.makedirs(target)
    os.symlink(target, os.path.join(td, "logs"))
    out, _ = harness(td, os.path.join(td, "logs")).communicate(timeout=30)
    arm("a live folder that is a link is never written through", os.listdir(target) == [], os.listdir(target))
    arm("control: without the live copy the run and its capture are exactly as before",
        "NMCOLLECT_STATUS 3" in out and "NMCOLLECT_FILE setup-output.txt" in out, out[-200:])

with tempfile.TemporaryDirectory() as td:
    shutil.copy(ROOT / "Resources/nullmoth-operation-capture.sh", td)
    subprocess.run([sys.executable, str(ROOT / "tools/strip_test_hooks.py"), os.path.join(td, "nullmoth-operation-capture.sh")],
                   capture_output=True)
    shipped = pathlib.Path(td, "nullmoth-operation-capture.sh").read_text()
    arm("the shipped script takes no folder from the environment (the test hook is stripped)",
        "NM_LIVE_DIR_FOR_TESTS" not in shipped and "LIVE_DIR=/Library/NullMoth/logs" in shipped)

run = (ROOT / "Sources/main.swift").read_text()
osg = run
js = (ROOT / "Resources/app.js").read_text()
html = (ROOT / "Resources/index.html").read_text()
arm("the app reads the same live path the script writes", '"/Library/NullMoth/logs/setup-live.log"' in osg)
arm("the install run gets the live reader, and its lines are redacted",
    'self.send("live", lines)' in run and ".map { redact(String($0)) }" in run and "watch?.cancel()" in run)
arm("the full log replaces the live lines before it is shown", run.index('self.send("liveclear", true)') < run.index("_ = self.flush(log, from: 0)"))
arm("the page shows live lines, clears them, and says how long it has run",
    'event === "live"' in js and 'event === "liveclear"' in js and 'event === "livestat"' in js and 'id="runstat"' in html)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
