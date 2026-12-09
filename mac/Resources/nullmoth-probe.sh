# nullmoth-probe.sh: the whole-machine part of Send logs, sourced by nullmoth-setup.sh (--collect-logs, full scope).
#
# Reports used to carry the driver's own logs and little else, so most boot, device and crash problems could not be
# fixed from them: no ACPI tables, no device states, no kext refusals, no failed services, no crash reports from the
# user's own apps, no errors from the rest of the system. Each probe here writes one file into $COLLECT, bounded in
# time (bounded/lshow, inside the collection's deadline) and in size (probe_cap). Nothing is changed on the machine.
# Personal data is removed by the app before upload (redact() in ReportUpload.swift); these probes also leave out
# what is personal by nature (Wi-Fi network lists, file and account names), so they do not depend on that alone.
# findings.txt, written last, names every known problem signature found in the other files, with the line that shows it.
# Requires bash 3.2 (macOS's /bin/bash): no associative arrays, no mapfile.

# Size cap for one report file: past the limit the first and last halves are kept and the middle is counted.
# A report's file name may carry the Mac's name (diagnostic reports end in _<LocalHostName>.diag): replaced, then
# reduced to the characters a report name may hold.
probe_name() {  # <name>
  local n=$1 h
  for h in "$(scutil --get LocalHostName 2>/dev/null)" "$(scutil --get ComputerName 2>/dev/null | tr ' ' '-')" "$(scutil --get ComputerName 2>/dev/null)"; do
    [ ${#h} -gt 2 ] && n=${n//"$h"/this-mac}
  done
  printf '%s' "$n" | LC_ALL=C tr -c 'A-Za-z0-9._-' '_' | cut -c1-180
}
# Reads one report file, at most <bytes>. A file inside an account's home is read AS that account (the owner of the
# home folder, never the file's own owner, which a link would fake): root reading there could be pointed by a link
# swapped in after the check at any file on the Mac, and the collection folder is readable to the sender. Elsewhere
# the folder is root's or admin's, and those who can write it can already read anything.
probe_read() {  # <file> <bytes>
  local f=$1 n=$2 home owner
  case "$f" in
    /Users/*)
      home=${f#/Users/}; home="/Users/${home%%/*}"
      owner=$(stat -f %Su "$home" 2>/dev/null) || return 1
      [ -n "$owner" ] && [ "$owner" != root ] || return 1
      if [ "$(id -u)" = 0 ]; then sudo -n -u "$owner" /usr/bin/head -c "$n" -- "$f" 2>/dev/null
      else /usr/bin/head -c "$n" -- "$f" 2>/dev/null; fi ;;
    *) [ -f "$f" ] && [ ! -L "$f" ] && /usr/bin/head -c "$n" -- "$f" 2>/dev/null ;;
  esac
}
probe_cap() {  # <bytes>
  awk -v lim="${1:-480000}" '{ buf[++n] = $0 }
    END { tot = 0; for (i = 1; i <= n; i++) tot += length(buf[i]) + 1
          if (tot <= lim) { for (i = 1; i <= n; i++) print buf[i]; exit }
          half = lim / 2; h = 0; t = 0
          for (i = 1; i <= n; i++) { t += length(buf[i]) + 1; if (t > half) break; h = i }
          e = n + 1; t = 0
          for (i = n; i > h; i--) { t += length(buf[i]) + 1; if (t > half) break; e = i }
          for (i = 1; i <= h; i++) print buf[i]
          print "(" (e - h - 1) " lines in the middle are left out: a report file holds at most 512 KB)"
          for (i = e; i <= n; i++) print buf[i] }'
}

# Errors and faults of one window of the unified log, folded: the same message from the same process counts once,
# with how often it came and when first. Numbers, addresses and hex in a message are folded so repeats group.
probe_fold() {
  awk '
    /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] / {
      ts = $1 " " substr($2, 1, 8); line = $0
      p = ""; if (match(line, / [A-Za-z0-9_.-]+\[[0-9]+:[0-9a-f]+\] /)) { p = substr(line, RSTART + 1, RLENGTH - 2); sub(/\[.*/, "", p) }
      m = line; sub(/^[^]]*\] /, "", m)
      k = m; gsub(/0x[0-9a-fA-F]+/, "#", k); gsub(/[0-9]+/, "#", k)
      key = p "|" k
      if (!(key in cnt)) { order[++n] = key; first[key] = ts; text[key] = p ": " m }
      cnt[key]++
    }
    END { printf "%d distinct error or fault messages\n", n
          for (i = 1; i <= n; i++) { k = order[i]; printf "%6dx first %s  %s\n", cnt[k], first[k], substr(text[k], 1, 300) } }'
}

probe_system() {
  echo "== macOS"; sw_vers 2>&1; uname -v 2>&1
  echo; echo "== start-up"
  sysctl kern.boottime kern.bootargs kern.osversion kern.hv_support kern.safeboot 2>&1
  echo "uptime: $(uptime 2>&1)"
  echo "boot-args (NVRAM): $(bounded 5 nvram boot-args 2>&1 | cut -f2-)"
  echo "csr-active-config: $(bounded 5 nvram csr-active-config 2>&1 | cut -f2-)"
  bounded 10 csrutil status 2>&1 | head -n 20
  bounded 10 csrutil authenticated-root status 2>&1 | head -n 2
  echo "OpenCore: $(bounded 5 nvram 4D1FDA02-38C7-4A6A-9CC6-4BCCA8B30102:opencore-version 2>&1 | cut -f2-)"
  echo "boot path: $(bounded 5 nvram efi-boot-device 2>&1 | grep -o 'IOMatch.\{0,200\}' | head -n 1)"
  echo; echo "== processor"
  sysctl machdep.cpu.brand_string machdep.cpu.vendor machdep.cpu.family machdep.cpu.model machdep.cpu.stepping \
         machdep.cpu.microcode_version machdep.cpu.core_count machdep.cpu.thread_count machdep.cpu.features \
         machdep.cpu.leaf7_features machdep.cpu.extfeatures hw.model hw.memsize hw.physicalcpu hw.logicalcpu 2>&1
  echo; echo "== hardware overview"
  bounded 40 system_profiler SPHardwareDataType SPSoftwareDataType SPMemoryDataType 2>&1 \
    | grep -v -i -E 'serial|uuid|user name|computer name|provisioning'
  echo; echo "== power"
  bounded 10 pmset -g 2>&1; bounded 10 pmset -g assertions 2>&1 | head -n 60
}

probe_devices() {
  echo "== PCI devices: location, IDs, the driver bound to each (a device with no driver under it is unclaimed)"
  bounded 30 ioreg -r -c IOPCIDevice -w0 -d 2 2>&1 | head -n 2500
  echo; echo "== PCI device properties that decide matching, interrupts and power"
  bounded 30 ioreg -r -c IOPCIDevice -w0 -l 2>&1 | grep -E '\+-o |"(vendor-id|device-id|subsystem-vendor-id|subsystem-id|class-code|revision-id|IOName|pcidebug|IOPCIMSIMode|IOInterruptSpecifiers|IOInterruptControllers|IOPCIExpressLinkStatus|IOPCIExpressLinkCapabilities|IOPCIExpressASPMDefault|IOPowerManagement|acpi-path|built-in|AAPL,slot-name|IODeviceMemory)"' | head -n 4000
  echo; echo "== services that are not registered, not matched, or still busy (a busy node holds the start-up back)"
  bounded 40 ioreg -w0 -p IOService 2>&1 | grep -E 'busy [1-9]|!registered|!matched' | head -n 400
  echo; echo "== interrupt controllers"
  bounded 20 ioreg -r -c IOInterruptController -w0 -l -d 1 2>&1 | grep -E '\+-o |"(InterruptControllerName|Base Vector Number|Vector Count|IOInterruptControllerName)"' | head -n 200
}

# The firmware's ACPI tables: what the platform driver reads to find processors, interrupts and PCI windows. Both
# Apple's platform driver (macOS 26) and A2XACPIPlatform (macOS 27) publish them as "ACPI Tables" on the platform
# expert in the service plane (the device tree's acpi node holds none: measured on 27). Each table is gzip -9 then
# base64, so the whole set fits a report. MSDM and SLIC are left out: they carry the machine's Windows licence key.
probe_acpi() {
  local x keys k b64 raw tmp
  tmp=$(mktemp -d /private/var/tmp/1401-acpi.XXXXXXXX) || { echo "(no private folder)"; return 0; }
  bounded 30 ioreg -a -l -w0 -r -k "ACPI Tables" -d 1 > "$tmp/all.plist" 2>/dev/null
  keys=$(plutil -extract "0.ACPI Tables" xml1 -o - "$tmp/all.plist" 2>/dev/null | sed -n 's/^[[:space:]]*<key>\([A-Za-z0-9_-]\{1,12\}\)<\/key>$/\1/p')
  if [ -z "$keys" ]; then rm -rf "$tmp"; echo "(no ACPI Tables property on this macOS's platform expert)"; return 0; fi
  echo "== ACPI tables (each: gzip -9, then base64; decode with base64 -D | gunzip)"
  for k in $keys; do
    case "$k" in MSDM*|SLIC*) echo "table $k: left out (licence key)"; continue;; esac
    plutil -extract "0.ACPI Tables.$k" raw -o - "$tmp/all.plist" 2>/dev/null | base64 -D > "$tmp/t.bin" 2>/dev/null || continue
    raw=$(stat -f %z "$tmp/t.bin" 2>/dev/null); [ "${raw:-0}" -gt 0 ] || continue
    b64=$(gzip -9 -c "$tmp/t.bin" | base64 | tr -d '\n')
    echo "table $k: $raw bytes"
    printf '%s\n' "$b64" | fold -w 120
  done
  rm -rf "$tmp"
}

probe_kexts() {
  echo "== loaded kernel extensions that are not Apple's"
  bounded 30 kmutil showloaded --list-only 2>&1 | grep -v ' com\.apple\.' | head -n 200
  echo "Apple kernel extensions loaded: $(bounded 30 kmutil showloaded --list-only 2>/dev/null | grep -c ' com\.apple\.')"
  echo; echo "== kernel collections"
  ls -la /Library/KernelCollections /System/Library/KernelCollections 2>&1 | head -n 20
  echo; echo "== system extensions"
  bounded 15 systemextensionsctl list 2>&1 | head -n 40
  echo; echo "== kernel extension refusals and failures, this start"
  lshow 40 --last boot --style compact --predicate 'process == "kernelmanagerd" OR process == "kextd" OR process == "syspolicyd" OR (process == "kernel" AND (eventMessage CONTAINS[c] "kext" OR eventMessage CONTAINS[c] "failed to load" OR eventMessage CONTAINS[c] "link"))' 2>&1 \
    | grep -i -E 'fail|error|refus|denied|not loadable|bad code signature|authenticat|pending|reboot|invalid|missing|could not' | head -n 300
}

probe_services() {
  echo "== launch daemons and agents that exited with an error or keep failing"
  bounded 20 launchctl list 2>&1 | awk 'NR == 1 || ($2 != "0" && $2 != "-")' | head -n 200
  echo; echo "== services launchd turned off or throttled"
  bounded 30 launchctl print system 2>&1 | grep -E 'disabled|=> (false|true)|spawn failed|throttled|exited' | head -n 120
}

probe_storage() {
  echo "== disks"; bounded 30 diskutil list 2>&1 | head -n 200
  echo; echo "== APFS"; bounded 30 diskutil apfs list 2>&1 | grep -v -E '^\s*\|?\s*$' | head -n 300
  echo; echo "== storage controllers"
  bounded 40 system_profiler SPNVMeDataType SPSerialATADataType SPStorageDataType 2>&1 | grep -v -i -E 'serial|uuid' | head -n 300
  echo; echo "== free space"; df -h 2>&1 | head -n 30
}

probe_buses() {
  echo "== USB"; bounded 20 ioreg -p IOUSB -w0 2>&1 | head -n 300
  echo; echo "== audio"; bounded 40 system_profiler SPAudioDataType 2>&1 | head -n 120
  echo; bounded 20 ioreg -r -c IOAudioEngine -w0 -d 1 2>&1 | head -n 60
  echo; echo "== network hardware and drivers (no addresses or network names)"
  bounded 20 networksetup -listallhardwareports 2>&1 | grep -v -E '^Ethernet Address' | head -n 60
  bounded 40 system_profiler SPAirPortDataType 2>&1 | grep -E 'Card Type|Firmware Version|Supported PHY Modes|Supported Channels|Country Code|Status:|MAC Address' \
    | grep -v -i 'mac address' | head -n 20
  bounded 20 ioreg -r -c IOEthernetController -w0 -d 1 2>&1 | head -n 40
  echo; echo "== displays"; bounded 40 system_profiler SPDisplaysDataType 2>&1 | grep -v -i serial | head -n 120
}

# Crash, hang and panic reports of the last 14 days, the system's and every account's: an index of all of them, and
# the newest ones whole as their own files (they carry the stack that names the cause).
probe_crashes() {  # <folder for the copied reports>
  local out=$1 f n=0 list dest
  list=$(find /Library/Logs/DiagnosticReports /Library/Logs/DiagnosticReports/Retired /Users/*/Library/Logs/DiagnosticReports \
           -maxdepth 1 -type f \( -name '*.ips' -o -name '*.panic' -o -name '*.crash' -o -name '*.spin' -o -name '*.hang' -o -name '*.diag' \) \
           -mtime -14 2>/dev/null | head -n 2000 | while IFS= read -r f; do printf '%s\t%s\n' "$(stat -f %m "$f" 2>/dev/null)" "$f"; done | sort -rn | head -n 200 | cut -f2-)
  echo "== crash, hang and panic reports of the last 14 days (newest first)"
  if [ -z "$list" ]; then echo "(none)"; return 0; fi
  while IFS= read -r f; do
    [ -f "$f" ] && [ ! -L "$f" ] || continue
    if [ -n "${COLLECT_DEADLINE:-}" ] && [ "$(date +%s)" -ge "$COLLECT_DEADLINE" ]; then echo "(stopped here: the collection's time budget is used up)"; break; fi
    echo "$(date -r "$(stat -f %m "$f")" '+%Y-%m-%d %H:%M') $(stat -f %z "$f") ${f##*/} | $(probe_read "$f" 4000 | grep -o -E '"(exception|type|signal|bug_type|procName|panicString)" *: *"[^"]{0,160}' | head -n 4 | tr '\n' ' ')"
    n=$((n + 1))
    if [ "$n" -le 6 ] && [ -n "$out" ]; then
      case "$f" in /Users/*) dest="crash-user-$n-${f##*/}" ;; *) dest="crash-system-$n-${f##*/}" ;; esac
      dest=$(probe_name "$dest")
      probe_read "$f" 480000 > "$out/$dest.txt"
    fi
  done <<EOF
$list
EOF
}

probe_logs() {  # <this|previous>
  local boot
  if [ "$1" = this ]; then
    echo "== errors and faults since this start, folded"
    if budget_gone; then echo "(not read: the collection's time budget is used up)"; return 0; fi
    lshow 90 --last boot --style compact --predicate 'messageType == error OR messageType == fault' 2>/dev/null | probe_fold | head -n 3000
  else
    boot=$(sysctl -n kern.boottime | sed -E 's/.*sec = ([0-9]+),.*/\1/')
    echo "== errors and faults in the 12 hours before this start (the previous starts), folded"
    if budget_gone; then echo "(not read: the collection's time budget is used up)"; return 0; fi
    # log show runs past --end (measured for the previous-boot kernel log), so lines from this start are cut here
    lshow 90 --start "$(date -r $((boot - 43200)) '+%Y-%m-%d %H:%M:%S')" --end "$(date -r "$boot" '+%Y-%m-%d %H:%M:%S')" \
      --style compact --predicate 'messageType == error OR messageType == fault' 2>/dev/null \
      | awk -v end="$(date -r "$boot" '+%Y-%m-%d %H:%M:%S')" '/^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] / { keep = ($1 " " substr($2, 1, 8)) < end } keep' \
      | probe_fold | head -n 3000
  fi
}

# macOS 27 read from macOS 26: errors and faults of every process in its newest start (the same archive of links
# gg_kernel_log uses), and its panic reports whole. Without these a 27 start that reached user space and stopped
# (a black screen, a login that never finished) left nothing a report could show.
probe_m27() {  # <macOS 27 data volume root> <folder for the copied reports>
  local db="$1/private/var/db" tmp a d newest start f n=0
  echo "== macOS 27: errors and faults of its newest start, every process, folded"
  if budget_gone; then echo "(not read: the collection's time budget is used up)"; return 0; fi
  if ! gg_dir "$1" private/var/db/diagnostics || ! gg_dir "$1" private/var/db/uuidtext \
     || [ ! -d "$db/diagnostics" ] || [ ! -d "$db/uuidtext" ]; then echo "(not read: the log store is not there or is a link)"
  else
    tmp=$(mktemp -d /private/var/tmp/1401-m27err.XXXXXXXX) && a="$tmp/m27.logarchive" && mkdir "$a" && {
      for d in "$db"/diagnostics/* "$db"/uuidtext/*; do [ -d "$d" ] && [ ! -L "$d" ] && ln -s "$d" "$a/${d##*/}"; done
      gg_archive_info > "$a/Info.plist"
      newest=$(find "$db/diagnostics/Persist" "$db/diagnostics/Special" -type f -name '*.tracev3' -exec stat -f %m {} + 2>/dev/null | sort -n | tail -n 1)
      if [ -n "$newest" ]; then
        start=$(date -r $((newest - 43200)) '+%Y-%m-%d %H:%M:%S')
        lshow 120 --archive "$a" --start "$start" --style ndjson --predicate 'messageType == error OR messageType == fault' 2>/dev/null \
          | awk 'match($0, /"bootUUID":"[0-9A-Fa-f-]+"/) { b = substr($0, RSTART + 12, RLENGTH - 13); if (b != cur) { cur = b; n = 0 }
                   ts = ""; if (match($0, /"timestamp":"[^"]*"/)) ts = substr($0, RSTART + 13, 26)
                   p = ""; if (match($0, /"processImagePath":"[^"]*"/)) { p = substr($0, RSTART + 20, RLENGTH - 21); sub(/.*\//, "", p) }
                   m = ""; if (match($0, /"eventMessage":"([^"\\]|\\.)*"/)) { m = substr($0, RSTART + 16, RLENGTH - 17); gsub(/\\n/, " ", m); gsub(/\\"/, "\"", m); gsub(/\\\//, "/", m) }
                   buf[++n] = ts " x[0:0] " p "[0:0] " m }
                 END { for (i = 1; i <= n; i++) print buf[i] }' \
          | sed -E 's/^([0-9-]+ [0-9:.]+) x\[0:0\] /\1 /' | probe_fold | head -n 3000
      else echo "(the log store holds no log files)"; fi
      rm -rf "$tmp"; }
  fi
  echo; echo "== macOS 27 panic and crash reports (newest 6 whole, as their own files)"
  if [ -d "$1/Library/Logs/DiagnosticReports" ] && gg_dir "$1" Library/Logs/DiagnosticReports; then
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      f="$1/Library/Logs/DiagnosticReports/$f"; [ -f "$f" ] && [ ! -L "$f" ] || continue
      n=$((n + 1)); echo "${f##*/} $(stat -f %z "$f")"
      [ "$n" -le 4 ] && [ -n "$2" ] && probe_read "$f" 480000 > "$2/$(probe_name "m27-crash-$n-${f##*/}").txt"
    done <<EOF
$(ls -t "$1/Library/Logs/DiagnosticReports" 2>/dev/null | grep -E '\.(ips|panic)$' | head -n 40)
EOF
  fi
  echo "reports listed: $n"
}

# The panic macOS 27 saved in NVRAM (a2x-panic0..3, written by the platform driver when it panics before the log
# store runs): the only record of a start that died early. Four chunks, "A2XP" + length, then XNU's 7-bit packed text.
# The variables are not cleared after a start, so the record may be older than the last failure: its boot-args and
# backtrace tell. Read-only here.
probe_nvram_panic() {
  local i hex=""
  for i in 0 1 2 3; do
    hex="$hex$(bounded 5 nvram -x "a2x-panic$i" 2>/dev/null | awk '/<data>/{d=1;next} /<\/data>/{d=0} d' | tr -d ' \t\n' | base64 -D 2>/dev/null | xxd -p | tr -d '\n')"
  done
  if [ -z "$hex" ]; then echo "== macOS 27 panic saved in NVRAM: none"; return 0; fi
  echo "== macOS 27 panic saved in NVRAM (a2x-panic0..3; it may be from an earlier start)"
  printf '%s' "$hex" | awk '
    function hv(c) { return index("0123456789abcdef", c) - 1 }
    { if (substr($0, 1, 8) != "41325850") { print "(not an A2XP record)"; exit }
      len = 0; for (k = 3; k >= 0; k--) len = len * 256 + hv(substr($0, 9 + 2 * k, 1)) * 16 + hv(substr($0, 10 + 2 * k, 1))
      acc = 0; bits = 0; s = ""
      for (i = 17; i < 17 + 2 * len && i <= length($0); i += 2) {
        acc += (hv(substr($0, i, 1)) * 16 + hv(substr($0, i + 1, 1))) * (2 ^ bits); bits += 8
        while (bits >= 7) { c = acc % 128; acc = int(acc / 128); bits -= 7
          if (c == 10) { print s; s = "" } else if (c >= 32 && c < 127) s = s sprintf("%c", c) } }
      if (s != "") print s }'
}

# Known problem signatures: <file glob>|<extended regex>|<what it means>. Each hit names the file and the first line.
PROBE_RULES='driver-kernel-log.txt macos27-kernel-log.txt previous-boot-kernel-log.txt|without a vector range|the platform driver found the PCI message controller but no vector range: devices get no MSI interrupts (GPU, NVMe, network stall)
*|Authenticating extension failed|Bad code signature|macOS rejected a kernel extension signature: the auxiliary collection was rebuilt without it
*|rootvnode is not set|Still waiting for root device|the start-up disk was not found by the kernel (storage controller or its driver)
probe-nvram-panic.txt|^panic\(cpu|macOS 27 saved a kernel panic in NVRAM (the start died before its log store ran; check its boot-args to date it)
*|panic\(cpu|Kernel panic|panicString|a kernel panic was recorded (see the panic report)
probe-devices.txt|busy [1-9]|a device stayed busy: the start-up waits on it (IOKitWaitQuiet)
*|RmInitAdapter failed|rm_init_adapter.*fail|the NVIDIA GPU did not initialise (GSP or firmware)
*|nv-starts guard struck|the driver start guard turned the NVIDIA driver off after starts without a desktop
*|EXITBS:START|OpenCore stopped at ExitBootServices: the kernel did not take over (memory map, Above 4G, CSM or a quirk)
*|Golden Gate state on the startup partition could not be read|the Liberator app is older than Beta 10 (state check bug): update the app
*|Could not resolve host|downloads failed to reach their server (no network or DNS)
*|No space left on device|not enough space|a disk is full
*|^[^=].*error 94|page-in errors: a disk returned read errors
*|AMFI: .*(not allowed|denied|killed)|library validation failed|code signing refused a program or library
*|a2x-stop:|FATAL: |the macOS 27 interpreter stopped a program (see its stop record)
*|WindowServer.*(crash|exited|terminated)|watchdog timeout|the window server crashed or hung
*|EXC_BAD_ACCESS|SIGSEGV|SIGBUS|an app crashed on a memory access (see its crash report)
*|Sandbox: .*deny.*file-write|a sandboxed process was refused a file write'

probe_findings() {  # <collect folder>
  local rules=$1 globs re what f hit any=0
  echo "== findings: known problem signatures found in this report (file: first line that shows it)"
  # the rules are split on their first and last "|" (a pattern holds "|" itself); tab separates them from here on
  while IFS="$(printf '\t')" read -r globs re what; do
    [ -n "$re" ] || continue
    for f in $(cd "$rules" && for g in $globs; do ls -1 $g 2>/dev/null; done | sort -u); do
      [ "$f" = findings.txt ] && continue
      hit=$(grep -a -m 1 -E "$re" "$rules/$f" 2>/dev/null | cut -c1-220)
      [ -n "$hit" ] || continue
      echo "* $what"; echo "    $f: $hit"; any=1; break
    done
  done <<EOF
$(printf '%s\n' "$PROBE_RULES" | awk -F'|' '{ what = $NF; re = $2; for (i = 3; i < NF; i++) re = re "|" $i; print $1 "\t" re "\t" what }')
EOF
  [ "$any" = 1 ] || echo "(no known signature matched; the files below are the evidence)"
}

# setup defines budget_gone; on its own (tests, a hand run) there is no deadline
command -v budget_gone >/dev/null 2>&1 || budget_gone() { return 1; }
# The whole probe, in order of cost: the static parts take seconds, the log queries run last inside the deadline.
# Setup runs probe_static before its own slow log queries and probe_slow at the end.
probe_all() { probe_static "$1"; probe_slow "$1"; }
probe_static() {  # <collect folder>
  local c=$1
  probe_system   2>&1 | probe_cap > "$c/probe-system.txt"
  probe_devices  2>&1 | probe_cap > "$c/probe-devices.txt"
  probe_acpi     2>&1 | probe_cap 500000 > "$c/probe-acpi.txt"
  probe_kexts    2>&1 | probe_cap > "$c/probe-kexts.txt"
  probe_services 2>&1 | probe_cap > "$c/probe-services.txt"
  probe_storage  2>&1 | probe_cap > "$c/probe-storage.txt"
  probe_buses    2>&1 | probe_cap > "$c/probe-buses.txt"
  probe_crashes "$c" 2>&1 | probe_cap > "$c/probe-crashes.txt"
  # findings from the fast parts now, so a collection cut short by its time limit still carries them
  probe_findings "$c" > "$c/findings.txt" 2>&1
  probe_nvram_panic 2>&1 | probe_cap > "$c/probe-nvram-panic.txt"
  probe_findings "$c" > "$c/findings.txt" 2>&1
}
probe_slow() {  # <collect folder>
  local c=$1
  # only where this setup reads macOS 27's volume (Liberator); the 1401 app's setup has no Golden Gate part
  if command -v gg_volumes >/dev/null 2>&1 && [ "$(sw_vers -productVersion 2>/dev/null | cut -d. -f1)" -lt 27 ] 2>/dev/null && gg_volumes "" 2>/dev/null; then
    probe_m27 "$GG_DATA" "$c" 2>&1 | gg_private | probe_cap > "$c/probe-macos27-errors.txt"
    for f in "$c"/m27-crash-*.txt; do [ -f "$f" ] && gg_private < "$f" > "$f.p" && mv -f "$f.p" "$f"; done
  fi
  probe_logs this     2>&1 | probe_cap > "$c/probe-errors-this-start.txt"
  probe_logs previous 2>&1 | probe_cap > "$c/probe-errors-previous-starts.txt"
  probe_findings "$c" > "$c/findings.txt" 2>&1
}
