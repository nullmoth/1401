# Requests for field data and retests (12-02)

Plain text for a reply or a checklist. Each item names the row it settles. None of these are posted from here.

R1 (BUG-02, BUG-04). "Please send, from a stick built with 3.0 or newer: the stick's EFI/OC/Config.plist and the opencore-*.txt log, plus a photo of the last line on the screen with verbose boot on. The log stops at EXITBS:START for every report so far, and only the last screen line says which step failed."
R2 (BUG-03). "Your boot-args contain cpus=1. Please boot once with the generated boot-args unchanged (no cpus=1, no nvme=0x11) and send a photo of the panic or the verbose screen."
R3 (BUG-12, C31-V31-BOOTSTALL). "Please photograph the last screen of a verbose boot (hold the photo still, text readable) and send it with the opencore-*.txt log."
R4 (BUG-09). "Please run Check this PC again and send the report; we need the motherboard model of the Intel desktops that stop right after boot.efi."
R5 (BUG-13). "If you saw 'GIOScreenLockState 3', please reinstall with driver 1.0.5 or newer and tell us whether it still stops."
R6 (BUG-14). "On the RTX 3060 (ga10x) machine: boot with the driver, then send the kernel log (log show --last boot) or the panic file from the hung boot."
R7 (BUG-15). "The stick's opencore-*.txt only; the config arrived without it. 3.1 names the cause from the log."
R8 (C31-V31-SLEEP). "After a failed wake: pmset -g log (last 200 lines), pmset -g assertions, and the setup log's sleep-wake.txt from Send logs."
R9 (BUG-07). "Install the driver build that carries the argument guard and send the log lines that start with 'resset:'. They name the class of each new object and, on a bad argument, the calling function."
R10 (BUG-08). "Run the Geekbench OpenCL test on driver 1.0.6 or newer; if it still aborts send the doesNotRecognizeSelector line."
R11 (C31-V31-BACKLIGHT). "Laptop with no iGPU: ioreg -l -w0 | grep -i -B2 -A8 backlight, and the driver log lines 'NVRM-fb: backlight'."
R12 (C31-V31-APPS). "Which apps show black or do not launch, and for each: log show --last 5m --predicate 'process == \"launchd\"' right after trying."
R13 (C31-V31-MACAPP #598). "setup-verbose.log from the run that froze at 'installing driver', and whether sudo ./install.sh from the package folder finishes."
R14 (C31-V31-ERR94 #637). "On the Recovery-mounted volume: find <mount> -inum 10723, then fsck_apfs -n on the volume (full output), then one boot with -nvoff on the same disk."
R15 (C31-SEC-ENFORCE). "From uploads: every 'nvrmbarobserve' and pin-cap line, with the app that was running."

## Retests for rows marked done in 3.1 (one request per issue)

T1 (BUG-01, installer hangs at "[PCI configuration begin]"). Run: build a stick with 3.1, boot it, and if it stops there again let the app's "Check my stick" read the log. Send back: the stick's opencore-*.txt and the boot-args line the new config carries (it should show npci=0x2000, then 0x3000 on the next build).
T2 (BUG-05, BUG-09, stop at EB.MM.AKM / STOP 0x16 on Intel). Run: the same build on 3.1 and boot; if it stops again run Check my stick. Send back: opencore-*.txt, the motherboard model from Check this PC, and the photo of the last verbose line. A success needs only "reached the installer".
T3 (BUG-11, STOP 0x16 on AMD after boot.efi). Run: rebuild on 3.1 (the memory-map step is chosen from the log). Send back: opencore-*.txt of the first boot and of the second, and which one reached the installer.
T4 (BUG-16, install stage 2 loops with STOP 0x15). Run: after the first stage, boot the stick again with the log kept. Send back: opencore-*.txt; the log should contain AKMR. 3.1 turns on AllowRelocationBlock and slide=0 for the next build from it.
T5 (BUG-19, build failed on ocvalidate MmioWhitelist). Run: the same build on 3.1. Send back: only "built" or the exact ocvalidate line.

## GHC-N17 reply stubs (replace the section 7 text for these two)

#453 (config.plist backup). "Fixed in the Mac app since 2.6.5: setup no longer picks a Windows (NTFS) partition as the OpenCore partition (an EFI folder on one was chosen, and macOS cannot write NTFS so the config backup failed). It prints 'Windows (NTFS) partition, skipped'. Please update to 3.1; no further data needed unless the same message comes back."
#369 (won't update to 2.5.3). "The update check offers an update whenever it cannot read which driver version is installed. Please send: the app version (menu > About), the version the update dialog shows as installed and as latest, the output of cat /Library/NullMoth/driver-version and of plutil -extract CFBundleShortVersionString raw /Library/Extensions/NVRM.kext/Contents/Info.plist, and whether you installed from the Mac app or from the 1401 stick."
