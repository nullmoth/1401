"""Every button reaches the code it names. A user report (12-08): the Intel Xe and Intel Wi-Fi buttons stopped with
"package not found" for every user, because the setup script's generic checks did not know those switches. The same
class of break hides in three more links, each checked here from the sources themselves, so a new button is covered
the day it is added:
  1. every action the page posts (app.js `post({ act: "..." })`) has a handler in the app (main.swift `case "..."`)
  2. every option the app passes to the setup script is one setup's option parser knows
  3. every Swift source file is in build.sh (ReportFreshness.swift once was not, and the app did not build)
Each check first finds a planted break, so a clean result means the check can see one."""
import pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:500]))
    if not ok:
        fails.append(name)

appjs = (ROOT / "Resources/app.js").read_text() + "\n" + (ROOT / "Resources/index.html").read_text()
swift_files = sorted((ROOT / "Sources").glob("*.swift"))
swift = "\n".join(p.read_text() for p in swift_files)
mainswift = (ROOT / "Sources/main.swift").read_text()
setup = (ROOT / "Resources/nullmoth-setup.sh").read_text()
build = (ROOT / "build.sh").read_text()

def posted(js): return set(re.findall(r'act:\s*"([A-Za-z0-9_-]+)"', js))
def handled(sw):
    out = set()
    for line in re.findall(r'^\s*case\s+(".*?):', sw, re.M):
        out.update(re.findall(r'"([A-Za-z0-9_-]+)"', line))
    return out
def unhandled(js, sw): return sorted(posted(js) - handled(sw))

def setup_opts(sh): return set(re.findall(r'(--[a-z0-9-]+)\)', sh))
def sent_opts(sw):
    # every option literal in the app's message handlers (main.swift builds some into an `extra` array before the
    # run(...) call), less the app's own command-line flags (argv.contains("--scan") and the like)
    own = set(re.findall(r'argv\.contains\("(--[a-z0-9-]+)"\)', sw)) | set(re.findall(r'argv\.firstIndex\(of: "(--[a-z0-9-]+)"\)', sw)) \
        | set(re.findall(r'argv == \[argv\[0\], "(--[a-z0-9-]+)"', sw))
    # arguments handed to system tools by absolute path (kmutil, codesign, scutil) are not setup's options
    sw = re.sub(r'sh(?:Bounded)?\("/[^"]+",\s*\[[^\]]*\]', "", sw)
    sw = re.sub(r'\.arguments\s*=\s*\[[^\]]*\]', "", sw)
    return set(re.findall(r'"(--[a-z0-9-]+)"', sw)) - own
def unknown_opts(sw, sh): return sorted(sent_opts(sw) - setup_opts(sh))

def unbuilt(files, b): return sorted(p.name for p in files if p.name not in b)

# planted breaks first: each check must see one
arm("control: an action the page posts with no handler is found", unhandled(appjs + '\npost({ act: "zzplanted" })', swift) == unhandled(appjs, swift) + ["zzplanted"] or "zzplanted" in unhandled(appjs + '\npost({ act: "zzplanted" })', swift))
arm("control: an option setup does not know is found", "--zz-planted" in unknown_opts(swift + '\nrun(mode: "verbose", pkg: "", efi: "auto", extra: ["--zz-planted", "on"])', setup))
arm("control: a Swift file missing from build.sh is found", unbuilt(swift_files + [pathlib.Path("ZzPlanted.swift")], build) == unbuilt(swift_files, build) + ["ZzPlanted.swift"])

# the source was read (positive controls on the real files)
arm("the page's actions were read", len(posted(appjs)) >= 30, len(posted(appjs)))
arm("the app's setup options were read", len(sent_opts(mainswift)) >= 20, sorted(sent_opts(mainswift)))

u = unhandled(appjs, swift)
arm("every action the page posts has a handler in the app", not u, u)
k = unknown_opts(mainswift, setup)
arm("every option the app passes to setup is known to setup's parser", not k, k)
m = unbuilt(swift_files, build)
arm("every Swift source file is built", not m, m)
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
