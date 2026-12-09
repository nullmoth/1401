"""The previous-boot kernel log fits the 512 KB a report file may hold, keeps its newest lines, and says what was cut.

Twelve hours of kernel lines (up to 8000) overran the collector's 512 KB per file: it kept only the tail and warned
"reached its size or file limit", which users read as "not sent", and the start of the failed boot was lost. This
runs setup's real awk program on a log with two earlier boots and lines from the current boot.
"""
import pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
setup = (ROOT / "Resources/nullmoth-setup.sh").read_text()
block = setup[:setup.index('} > "$COLLECT/previous-boot-kernel-log.txt"')]
prog = re.findall(r"awk -v end=\"[^\n]*\" '\n(.*?)'\n", block, re.S)[-1]
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + detail[:300]))
    if not ok:
        fails.append(name)
def run(text, end="2026-12-08 12:00:00"):
    return subprocess.run(["/usr/bin/awk", "-v", "end=" + end, prog], input=text, capture_output=True, text=True).stdout

log = ("2026-12-08 08:00:00.000 Df kernel[0:0] Darwin Kernel Version 27.2.0: boot A\n"
       "2026-12-08 08:00:01.000 Df kernel[0:0] boot A line\n"
       "2026-12-08 10:00:00.000 Df kernel[0:0] Darwin Kernel Version 27.2.0: boot B\n"
       "2026-12-08 10:00:01.000 Df kernel[0:0] boot B line\n    continuation of boot B\n"
       "2026-12-08 10:05:00.000 Df kernel[0:0] boot B last words\n"
       "2026-12-08 12:00:05.000 Df kernel[0:0] Darwin Kernel Version 27.2.0: this boot\n"
       "2026-12-08 12:00:06.000 Df kernel[0:0] this boot line\n")
out = run(log)
arm("every line before this boot is kept when it fits", out.startswith("2026-12-08 08:00:00.000") and "boot A line" in out, out)
arm("it ends with that boot's last words and keeps continuation lines", out.rstrip().endswith("boot B last words") and "continuation of boot B" in out, out)
arm("nothing from the current boot gets in", "this boot" not in out, out)
big = "2026-12-08 10:00:00.000 Df kernel[0:0] Darwin Kernel Version 27.2.0: boot B\n" + "".join(
    f"2026-12-08 10:{i // 600 % 60:02d}:{i // 10 % 60:02d}.000 Df kernel[0:0] line {i} " + "x" * 200 + "\n" for i in range(6000)) + \
    "2026-12-08 11:00:00.000 Df kernel[0:0] the hang\n"
out = run(big)
arm("a long boot stays under 512 KB, keeps its end, and says what was left out",
    len(out.encode()) <= 524288 and out.rstrip().endswith("the hang") and out.startswith("(the first "), str(len(out.encode())))
arm("control: a small log gets no left-out note", not run(log).startswith("(the first "))
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
