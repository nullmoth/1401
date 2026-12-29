# Changelog

Each release also bundles the NVIDIA driver and Mac app of the same version; see the
[driver changelog](https://github.com/nullmoth/nvidia-macos-driver/blob/main/CHANGELOG.md).

## 3.4.2
A fix release for 1401 for Windows and the Mac app. The NVIDIA driver is unchanged and stays 3.4.1: the app installs
that package.

Building the startup files:
- 1401 for Windows no longer refuses to start after one Build. A download during the build replaced `macserial.exe`, a
  file the app ships and checks, so the next start said "changed: ...Scripts/macserial.exe" and only unpacking the
  zip again helped. A download never replaces a shipped file now (1401 #238).
- A driver whose GitHub project was removed no longer stops the build with "returned HTTP 404". Four projects were
  removed in December (two Realtek card-reader drivers, the Feixiao Realtek Wi-Fi driver, the Realtek Bluetooth
  firmware loader): each now comes from one exact file, from its author's own project or from NullMoth's mirror. If
  another project disappears, its driver is left out with a notice that says which part of the PC it was for; only a
  driver macOS cannot start without stops the build, and the message names it.
- NullEthernet is left out with a notice instead of stopping the build with HTTP 410: its only download was deleted
  by its host.
- Four Wi-Fi files from OpenCore Legacy Patcher (IOSkywalkFamily, IO80211FamilyLegacy, AirPortBrcmNIC-Tahoe,
  AirPortAtheros40-Tahoe) are fetched from one fixed commit of that project and checked by SHA-256. Their links
  answered HTTP 404 after that project renamed the files, which stopped every build for a legacy Broadcom or
  Atheros Wi-Fi card on macOS 15 and 26.
- A download that GitHub starts and then stops sending is asked of NullMoth's mirror next. Before, the app retried
  GitHub four times and gave up; the mirror was only tried when GitHub refused the request outright.
- The mirror list holds 42 more files, each checked on the server.
- MediaTek Wi-Fi (the experimental SimpleMtkWlan driver): the hosted build was replaced by one with its debug entries
  stripped; the driver's code is the same.
- AMD: the builder's own per-machine power table (SSDT-PLUG-ALT) stays on; only static SSDT-PLUG templates are
  switched off (1401 #162 #175 #176 #178 #197 #206 #221 #226).

The Mac app:
- "Finish" no longer stops with "a USB stick that is not connected now" when the stick is plugged in and was written
  with an MBR partition table (1401 #231).
- Turning code signing back on is refused on a Mac whose system files are root-patched unless its OpenCore loads
  AMFIPass; Broadcom Wi-Fi on macOS 26 stopped at the Apple logo otherwise (driver #726).
- Before an auxiliary kernel collection is made, a kext in /Library/Extensions that is not owned by root:wheel, or
  that others can write, is named with the command that fixes it. macOS leaves such a kext out silently and the
  start then reports "not all approved" (driver #721).

## 3.4.1
A fix release for the Mac app; 1401 for Windows and the NVIDIA driver are unchanged apart from the version.
- Experimental drivers: when the OpenCore EFI does not carry the chosen GPU driver yet (AMD RX 7000 and RDNA 3, Navi 22/24, RDNA 2 and Vega integrated graphics, Intel Rocket Lake), the app downloads it from NullMoth's mirror, checks it against its SHA-256 and adds it. It used to stop with "build the EFI again with 1401".
- An OpenCore config that lists AMFIPass.kext before Lilu.kext is put in the right order. Setup used to stop and ask for the config to be edited by hand.

## 3.4
1401 for Windows, the Mac app and the NVIDIA driver, all 3.4. For macOS 26 and earlier. The driver's changes are in its own changelog.
- Install, update and removal show each line as it happens, with how long the step has run. The window used to stay empty until the end.
- Send logs: one whole-machine report with findings, every collected file goes up, only what is new since the last send is sent, and "Clear my old reports" removes earlier sends. Every account name, full name, Wi-Fi network and email address is redacted, on Windows and on the Mac.
- USB sticks: the writer follows a stick that Windows renumbers instead of stopping; the stick health test gives a slow or refusing block the same recovery as the erase before turning a stick away (good sticks were refused on 3.2 and 3.3).
- Full installer: the mount step comes first wherever the Recovery command is shown (#222). An Apple recovery download refused with 403 says what a full installer does and does not replace.
- AMD B550 and A520 boards: the build declares the board's processors for macOS, from that PC's own ACPI tables.
- Intel boards that need DevirtualiseMmio get the BIOS checklist with that build.
- AMD Vanilla builds check their pinned file list after GitHub's compression is undone (#212 #214 #216 #218); the experimental, VirtualSMC and GPU packages are checked against the real mirror response (#224 #225).
- Driver settings save again (#220). The GPU kit, Intel Xe, RX 9070 and Ryzen power-limit switches run without a driver package (they stopped at "package not found").
- Real Macs set up with OpenCore Legacy Patcher: an older-card kit is no longer offered for a card that already has graphics acceleration.
- GPU firmware for AMD and Intel kits comes from NullMoth's mirror first, checked by SHA-256 (GitLab refused file-by-file downloads with HTTP 429).
- Every network request has its own time limit, so a stalled server can no longer hang the app.
- A report file that cannot be written or removed is logged instead of failing silently. The uninstaller logs whether the app or the boot menu started it.

## 3.3
1401 for Windows, the Mac app and the NVIDIA driver, all 3.3. For macOS 26 and earlier. The driver's changes are in its own changelog.
- macOS 26 can keep code signing switched on. The driver installs NMTrust, a small kernel extension that lets only the driver's own files, in the driver's own folders, past macOS's library check. After the driver has started once with it, the Mac app offers "Code signing: switch on"; that takes the three AMFI boot arguments out and turns AMFIPass off. "Switch off" puts them back, and a start where NMTrust is not working switches it off by itself and restarts once.
- Older graphics cards: the Mac app offers NullMoth's kits for AMD GCN 1-3, NVIDIA Kepler, NVIDIA Maxwell/Pascal and Intel HD 4000 to Iris Pro 6200 on the matching cards. The kits run on Macs without the Xcode command line tools, undo a placement that fails part-way, and report a removal macOS refused instead of calling it done.
- Experimental AMD and Intel drivers: Navi 22/24, RDNA 2 and Vega integrated graphics, RDNA 3, RDNA 4 (RX 9070 and RX 9060, AMDRadeonRDNA4 0.5.0 pinned by SHA-256) and Rocket Lake, each placed switched off and switched on from the app. Changing one no longer switches off an Intel Xe driver the Mac already uses.
- AMD: every other device id of a chip Apple accelerates is given that chip's accelerated id; Lexa (RX 540/550) is covered on macOS 15 and 26; GCN 1-3 same-die ids on macOS 15, 26 and 27.
- Intel Xe: WhateverXe 0.8.7 and its graphics package are pinned by SHA-256; an older loaded WhateverXe is updated first.
- Removing the driver no longer stops on other NullMoth kernel extensions (the Ryzen power driver, an older-card kit) and keeps an older-card kit's drivers in the collection.
- The Windows app pins the 3.3 driver package for the stick (it still named an older one).
- Security: root commands start in a clean environment; the Mac app's web views load only the app's own pages; Windows updates need the bound signature (.bsig); text from a USB stick is quoted safely in administrator commands; Send logs copies only plain files; the app refuses an update older than itself.
- The USB writer never erases a disk it cannot find again after Windows renumbers the stick.
- First-login report: NVIDIA display, probe, video encoder and audio codec lines, and whether the Intel Xe graphics package is installed.

## 3.2
1401 for Windows, the Mac app and the NVIDIA driver, all 3.2. For macOS 26 and earlier. The driver's changes are in its own changelog.
- Making the stick: everything is downloaded to the PC first and the stick is erased last, the stick's capacity and writes are tested before anything is erased, and a stick that comes back under a new disk number is found again.
- When Windows will not hand over the stick, the stop names the program that holds it, including programs running from the stick itself, and more diskpart error codes are explained.
- The full macOS installer option keeps a health check across the whole copy and resumes a cut-off copy.
- Apple's recovery download: 1401 asks early whether Apple's server can be reached and offers the full installer when it is refused or cut off. A download cut by the connection is retried once.
- A build whose HFS+ or APFS driver is missing is judged by the folder, not only by the download, so it no longer stops when the driver is already there.
- Legacy driver kits: wrong bytes from GitHub fall back to the site's copy, and the refusal says what arrived.
- The EFI checker restores boot files from a verified OpenCore download that matches the OpenCore the EFI carries (found by hash).
- A slow NVIDIA start names the exact BIOS setting to change (Above 4G Decoding, then Resizable BAR) from the driver's own BAR readings.
- AMD kernel patches come from a pinned AMD_Vanilla commit, checked by SHA-256.
- Before the build, a list of what will and will not work on this PC: emulated network adapters in VMware or Parallels, audio that is Intel Smart Sound or AMD ACP only, NVMe drives known to panic, NVIDIA cards older than Turing (with the community route for Kepler), and Navi 22, Navi 24 and RX 580 2048SP, which are no longer promised full acceleration.
- USB: XhciPortLimit is off from macOS 11.3 on, and the USB-C map step has a note for USB4 and Thunderbolt.
- Save the built EFI as a zip (#539), and an offline bundle that records a build and replays it on a PC with no internet (#677, #643).
- Audio: a macOS 15 PC whose codec is not in AppleALC's table gets the NullMoth audio driver.
- Laptops: AlpsHID for touchpads at the first I2C position, the brightness control on hybrid laptops, chassis and battery in the Windows scan, and LegionI2CArrowLake 1.2.0 and LegionITEKbdFix from their authors' renamed projects.
- Intel BE200, BE201 and BE202 Wi-Fi 7 cards, opt-in, through Eric's AirportItlwm build for each macOS.
- macOS start-up stops with no Metal device or an AppleKeyStore error get their own explanation.

## 3.1
1401 for Windows, the Mac app and the NVIDIA driver, all 3.1. For macOS 26 and earlier. The driver's changes are in its own changelog: the lock-screen crash loop, offline installs, the boot guard, the Ryzen power profile.
- Mac app: the window showed only drifting stars on a black background on some NVIDIA systems (#646); the page now draws in full.
- Mac app: settings that are saved as boot arguments (experimental features, verbose startup, brightness, Ryzen power) did nothing after a restart on Macs whose NVRAM refuses writes on macOS 26 (#590). They now go into the OpenCore config when NVRAM refuses them, and the app says so.
- Builds on networks where GitHub's downloads time out finish again. The OpenCore and kext lists are now read from the NullMoth mirror this release recorded, so every file they name is on the mirror too. In 3.0 the live lists moved on to OpenCore and Lilu builds published after the 3.0 mirror was recorded, and those builds stopped.
- When OcBinaryData cannot be downloaded, the build continues with OpenCore's own HFS+ driver (OpenHfsPlus.efi) and the built-in boot picker instead of stopping. macOS 26 still needs Apple's APFS driver from it; that build now says so and names the network as the cause.
- Experimental older macOS releases (10.7 to 14): the driver kits are on the release and the mirror, so choosing one no longer stops with "HTTP Error 404".
- Full macOS installer option: works now. 3.0 checked the whole 17 GB download against Apple's catalog Digest, but that Digest is the hash of the package's table of contents, so every download was thrown away at the end (#200, #174). 1401 now checks the table of contents against the catalog and every file inside against it.
- Full macOS installer option: a damaged part of the download is fetched again on its own (10 MB, using Apple's integrity data), instead of throwing away 17 GB. A partial download is resumed only for the same package; 3.0 could grow a leftover from another build past its size (#161, HTTP 416).
- Full macOS installer option: sticks sold as 32 GB are accepted (they hold 29.8 GiB; 3.0 asked for 32 GiB) (#173).
- A BaseSystem.dmg you put in the Recovery folder is checked against its chunklist before anything is erased. A cut-short copy is named with both sizes and 1401 downloads the image from Apple instead.
- The ACPI compiler on Windows is ACPICA 20260408, pinned by hash and on the mirror. The 20251212 build crashed on some firmware tables (exit 0xc0000005), which stopped those builds. A copy of the old version left in the app folder is replaced.
- OcBinaryData now gets every download retry before the build goes on without it (#196).

## 3.0
- Experimental: older macOS releases. The macOS picker now also lists macOS 14 Sonoma down to Mac OS X 10.7 Lion, each marked experimental. Their startup files and NVIDIA driver kits were checked against Apple's own files for each release and have not been run on a PC, so expect to send logs. macOS 15 and macOS 26 are unchanged and remain the supported releases.
- Releases below 10.13 are built as 10.13 and then changed for the older release; every change is listed in the build result with where it comes from. A PC that cannot run a release is told why before anything is written (AMD processors need 10.13 or later; a PC with only NVMe disks needs 10.10 or later).
- The stick carries the driver kit for the release it was built for. On these releases the driver is installed from Terminal with two lines the guide gives; the 1401 Mac app needs macOS 15 or later.
- The display driver starts first and the accelerator stays off until you switch it on, so a first start always shows the desktop on the display driver alone.

## 2.9
- Mac app: Intel Xe graphics now uses WhateverXe 0.8.0 and WhateverXe Graphics v0.4.1 (thanks b00t0x). New in the supported list: Tiger Lake `9A59 9AC0 9AC9 9AD9 9AF8`, Alder Lake `4626 4628 462A 46A0-46A2 46B0-46B2 46C0-46C2`, Raptor Lake-U `A720 A721`. Requirements are unchanged.
- 1401 for Windows: AMD processors can get IntelMKLFixup (thanks carnations-botanica) so applications built on Intel's Math Kernel Library run. It is an experimental driver: it is added only when "Include experimental drivers" is on.
- 1401 for Windows: the build notice now names community graphics projects that target a GPU in the scan (Radeon 680M beside an NVIDIA card, Meteor Lake and Arrow Lake, Radeon 780M/760M/740M), with author, licence and state. Nothing is downloaded for them. `docs/COMMUNITY-DRIVERS.md` lists every community Intel Xe and AMD graphics project we read, the licence text of each, and what we do with it.
- Radeon `1002:1900` is Phoenix / Hawk Point graphics, not Strix Halo; the notice names it correctly.
- Mac app: a new pane, Experimental drivers and features, with a switch per item and Select all / Deselect all. The builder places NullMoth's own EFI drivers that fit the PC (keyboard backlight on laptops, display audio) into the EFI switched off, and the pane turns each one on or off.
- Mac app: Driver settings window over the driver's settings catalogue, with the card's PCIe link and BAR facts.
- Mac app: Game Mode (off by default) with a menu-bar indicator; a GPU boost switch; a Ryzen laptop power-limit profile.
- Mac app: ARM apps can take an unencrypted iPhone or iPad app (.ipa).
- Every desktop gets SMCSuperIO for fan speeds, AMD ones included; VirtualSMC and its sensor plugins are built from source.
- Root actions resolve their package against the app's own pinned list, never from the page.
- Arrow Lake: a corrected MADT when firmware lists only x2APIC processors (#252, #64); extra processor devices hidden on HX laptops (#141, #110).
- AMD laptops: ALIB fix built per machine, 0xFF000000 MMIO whitelist, SSDT-PLUG tables off, relocation block when the installer needs it.
- DSDT repair: each deferred Scope is guarded, so macOS no longer drops the whole DSDT on some Lenovo and Dell laptops.
- Coffee Lake-H laptops: the firmware page every reported panic named is reserved (#328, #451).
- Resizable BAR: an installed EFI never resizes the GPU window above 8 GB, and the BIOS guide no longer contradicts itself.
- VMD and unusable internal drives are planned for (BIOS path per maker, reversible Windows preparation, external-drive option) instead of stopping the build.
- Full macOS installer option (verified, resumable download) for PCs where the online Recovery install fails. Finish a new macOS 26 install from Recovery when setup cannot draw (#86).
- Apple ID: every PCI Ethernet controller is marked built-in so it is en0.
- USB map import (your own UTBMap.kext), new serial, own recovery image, and own config.plist options.
- After a macOS update that left the driver parked, the Mac app says so (#484), retries the kernel collection build, and turns the driver back on.
- Updates keep your hidden auxiliary boot entries (#371). Vault is set to Optional (#153).
- Send logs: no more hang on "Waiting for your Mac password" (#369, #373, #525); flicker samples, display traces, WindowServer watchdog samples, and failed shaders are included; a per-frame log line can no longer fill the kernel log (#16).
- Clearer stops in the writer: antivirus removing built files, Windows "Access is denied" on the stick, Apple download failures, installer download errors.
- Stick logs name the board and CPU. The first-login report says whether the accelerator offered its Metal plugin.
- Intel Xe support updated (WhateverXe 0.8.0, 60 GPU ids). Community drivers reviewed against their licences.
- AMD/Intel side: H.264 and HEVC decode through Vulkan video where macOS has no hardware decoder, Mesa 26.3.0-rc3.

## 2.8.1
- Updates no longer fail when GitHub's downloads are down. If a GitHub download fails, the Mac app (driver updates and its own updates) and 1401 for Windows (the driver package on the stick) fetch the same file from nullmothsystems.com instead. Every file from either place is checked against the release's SHA-256 list and the NullMoth release signature, so a file that differs by one byte is refused. If GitHub's release list itself does not answer, the Mac app reads the release from the site the same way.

## 2.8
- 1401 for Windows and the Mac app now bundle NullMoth 2.8: NVIDIA 620, DLSS 4 / 4.5 behind MetalFX (Super Resolution, Frame Generation and Ray Reconstruction), Metal 4, and fixes for crashes and freezes in games with ray tracing and frame generation. See the driver changelog for every change.
- Mac app: the desktop report now says whether the audio driver started at this boot and, if it stood down, why, so a report from a Mac with no sound names the reason.
- Mac app and driver run on macOS 15 and macOS 26.

## 2.7.2
- Homebrew on Intel Macs: Homebrew's own installer now refuses Intel Macs. The ARM apps card has a Set up Homebrew button that installs ARM Homebrew in /opt/homebrew, with its packages translated for this Mac, beside Intel Homebrew in /usr/local. `brew` uses the one you pick as primary, and `abrew` and `ibrew` always reach ARM and Intel.
- ARM apps: installing a Homebrew formula translates the commands it puts in bin/ right away; its helper programs are translated the first time something runs them. Parts shared between programs, such as a bundled library, are translated once and reused, so a second program that bundles the same library translates in about a minute instead of more than twelve.
- ARM apps: instructions for CPU features Apple silicon does not have (SM3, SM4, SVE, the random number register) now behave as on Apple silicon instead of stopping the translation. Programs that bundle OpenSSL, such as git's HTTPS helper, translate and work.
- ARM apps: memory that is writable and executable at once is refused, as on Apple silicon, unless it was requested for just-in-time code.
- ARM apps and the driver are built for macOS 15 and macOS 26, and do not run on a later macOS.
- ARM apps: a command that was interrupted while translating is translated again the next time it runs.
- ARM apps: translation fixes for programs with hand-written assembly and interpreters: indirect jumps and calls between them carry the full register state, and a program resumes correctly after an error is thrown. Dot-product instructions that use one element of a register, and pointer-authentication hints, now translate correctly. Apps whose frameworks have spaces in their names, or that keep exception tables in the older DWARF form, translate.
- ARM apps: the shared system page reads the same values a real Apple silicon Mac reports.
- ARM apps: a translated copy of a hardened app stays hardened, and a translated program ignores image and fixup lists from the environment.
- Security: the Mac app's root scripts run from a private copy that root checks against hashes built into the app, so another program cannot swap one while the password prompt is up.
- Security: updates are checked against a signature that names the product and version, and the app refuses a driver or ARM package older than the installed one.
- Windows builds: updated OpCore Simplify (Intel, Wi-Fi, and kext updates). 1401 keeps choosing the NVIDIA settings itself, and stays on itlwm for Intel Wi-Fi.
- Bundles the NVIDIA driver and Mac app 2.7.2.

## 2.7.1
- ARM apps: turning ARM apps on keeps /Library/NullMoth readable and repairs it on Macs where 2.7 left it readable by root only, so translated apps start without `sudo chmod 711 /Library/NullMoth`.
- A Mac parked by -nvoff (for example halfway through a driver update) now shows why in the Mac app, with a button to turn the driver back on.
- Real Mac Pro (2019) support (experimental): a Mac Pro started by Apple's own firmware installs the driver without OpenCore. Its settings go in the Mac's NVRAM, and System Integrity Protection must be turned off first (Recovery > Terminal > csrutil disable). Removal takes out only what the install added.
- Real Macs set up with OpenCore Legacy Patcher (such as a Mac Pro 5,1) keep the model OCLP gave them when preparing for macOS 26 Tahoe.

## 2.7
- ARM apps (opt-in, experimental): the Mac app has an ARM apps card that installs NullMoth's translator for apps built only for Apple silicon, checks the Mac, and translates, opens, and removes apps. The package is checked against its SHA-256 and the NullMoth release signature before anything is installed.
- 1401 for Windows: tick Also set up ARM apps (opt-in) on a fresh install, and the Mac app offers a one-click finish on first start.
- Writing the stick: 1401 checks that Apple will serve the download before erasing your USB stick. If Apple refuses, the stick is not touched.
- Apple's 406, 405, 408, 425, and 429 answers are retried like server errors, try another route, and the message says Apple refused, not that your network failed.
- A resume that can never succeed (416) stops at once and says why.
- A failed readback names the stick and tells the two causes apart: a failing write (try another port) or a stick that reports a size it does not have (use another stick).
- The read-only message explains the lock switch, and what it means when the stick has none.
- Bundles the NVIDIA driver and Mac app 2.7.

## 2.6.6
- Recovery downloads: when Apple's server refuses the file list (403), 1401 asks again with a fresh token. A web page served in place of the file list, and a connection that answers with no data, are now named in the stop message instead of a bare error.
- Writing the stick: when Z: to G: are all taken, 1401 also tries F:, E: and D:, and lists the letters in use if none is free. A stick Windows reports offline now says why and how to bring it online, and a stick that drops off USB after the image is written says so in one line.
- Building: when OpenCore's check finds a driver missing, the stop lists what is in EFI/OC/Drivers.
- Intel PCs that stop at "EB.MM.AKM" with only a few kernel slides free get the BIOS checklist (Above 4G Decoding, CSM off, a smaller iGPU memory).
- Mac app: the stops for "runtime payload requires macOS" and "OpenCore's startup partition could not be confirmed" now name the macOS version and the partition the Mac started from.
- Security: 1401 for Windows installs its own update, and puts a driver or Mac app on the stick, only with a valid NullMoth signature; anything unsigned or changed is refused.
- Security (Mac app): administrator steps no longer write through files another program could swap in your user folder, and driver updates need a valid NullMoth signature.
- Bundles NVIDIA driver 2.6.6.

## 2.6.5
- Rebuilding a stick from its boot logs now reaches the kernel's boot arguments. Once one start had stored boot-args in the PC's NVRAM, OpenCore refused every later build's ("ignored, exists"), so added options such as npci=0x2000 never applied until NVRAM was reset by hand (#124, #126). When the logs show no installed macOS on an internal disk, the stick now replaces the stored boot-args; a PC that runs macOS keeps its own and is told to reset NVRAM once.
- If the screen stops inside the touchpad driver's start ("VoodooGPIO... Loading GPIO Data for AMD"), the rebuilt stick leaves the VoodooI2C touchpad stack off; the keyboard keeps working and a USB mouse drives the installer (#124).
- Two kext pairs that do the same job are never both on: USBInjectAll with USBToolBox, and IntelMausi with IntelSnowMausi. Every config in the field reports with the startup crash "element modified after free" had one of these pairs on. 1401 leaves USBInjectAll and IntelSnowMausi off when it builds, and the Mac app's EFI check flags either pair in an existing config and fixes it.
- Mac app: setup no longer picks a Windows (NTFS) partition as the OpenCore partition. An EFI folder copied onto one was chosen, and its config backup failed because macOS cannot write NTFS (nvidia-macos-driver #453).
- Mac app: a driver update can use the driver package from the 1401 download you already have, instead of downloading it again. The file must match the release's SHA-256 exactly (PR #125, thanks developforapple / wangbo).
- Bundles NVIDIA driver 2.6.5.

## 2.6.4
- Writing the stick no longer stops with "this is the disk the computer booted from" on PCs whose Windows storage service lists no disks. On that route, 1401 counted the stick's own boot partition as the PC's, and 28 of 29 such writes stopped there. It now refuses the disk holding the partition Windows actually started from.
- When Apple's recovery server answers "400 Bad Request", 1401 asks again over HTTPS. If it still fails, it says what to change (antivirus web scanning, a hotspot or a VPN) instead of showing only the error.
- Mac app: if a Mac's saved kernel panic shows IntelBTPatcher crashing Bluetooth at startup ("IOGMD: not wired"), the next driver update turns that kext off. Bluetooth keeps working through IntelBluetoothFirmware. Seven Tahoe laptops had this panic, one restarting ten times in twenty minutes.
- Mac app: a **HiDPI (Retina) modes** switch. It turns on the driver's larger desktop (boot-arg nvfbhidpi=1) that "looks like" sizes above half the screen need, for example 1920 x 1080 on a 2560 x 1440 screen, including sizes added with BetterDisplay.
- Laptops with AMD Ryzen AI 300 (Strix Point) processors are offered the USB input-lag fix XhciNudge when experimental drivers are on (#121).
- Mac app: the AMD / Intel test driver leaves alone any GPU that Apple's own drivers run.
- Bundles NVIDIA driver 2.6.4.

## 2.6.3
- Mac app: Intel Xe graphics for Tiger Lake, Alder Lake and Raptor Lake on macOS 15.8 or 26.7 and later, through b00t0x's WhateverXe (thanks b00t0x). It shows only on the Intel GPUs WhateverXe supports, downloads its parts from the author's GitHub with every file checked, and **Turn it off** puts the config back as it was.
- Mac app: **Allow an app...** under Microphone and camera lets an app such as Discord use the microphone, camera and screen recording. With the driver installed macOS never asks, so those apps got silence. The method follows tccplus by Jeremy Legendre.
- Mac app: when the driver is parked by "Start once without NVIDIA driver" or -nvoff, a **Turn the driver on** button removes only that switch.
- Mac app: the AMD / Intel test driver checks SIP before it downloads anything, and skips a firmware mirror that refuses the download.
- Mac app: Macs using itlwm for Wi-Fi are told to install HeliPort, the app itlwm joins networks through.
- The boot picker's "Start once without NVIDIA driver" also starts that one time without WhateverXe.
- MediaTek RZ616 Bluetooth works: its USB ID gets the firmware entry of its family (#336).
- Bundles NVIDIA driver 2.6.3.

## 2.6.2
- When the stick does not start macOS, 1401 for Windows now says what to change, in numbered steps, before it offers to send the logs. It reads the stick's logs, the line you type for where the screen stopped, and this PC's scan, and covers: no room in memory to start (EB.MM.AKM), Secure Boot blocking OpenCore's drivers, a stick missing HfsPlus.efi, the Windows entry chosen instead of 1401, a freeze at EXITBS:START (with the settings for your CPU: VT-d on Intel, IOMMU on AMD), a stop at PCI configuration, a black screen with only a cursor after the install, a kernel panic, the prohibited sign, no macOS entry in the menu, an installer that shows no disk (AHCI, VMD) and "waiting for root device".
- EFI builds work on Windows accounts whose names are not in English: OpenCore's validator could not read the config from such a folder, and every build there stopped with "ocvalidate issues=0" (115 builds).
- On Chinese Windows, the install guide and the other pages 1401's engine writes are in Chinese too; they were in English.
- Mac app: the window moves by its title bar again (it could not be dragged in 2.6.1).
- Mac app: each issue in **Check my EFI** shows what this Mac has now and the exact value to set, for example which boot-args to add. It checks the EFI your Mac starts from, not the rules meant only for the USB stick.
- Mac app: the installed driver version is read from the driver itself when its record is missing, so it no longer offers an update you already have.
- Mac app: the copy of your config saved before a change is named `config.plist.before-1401-<date>`, so the original is easy to find.
- Bundles NVIDIA driver 2.6.2, the same driver as 2.6.0.

## 2.6.1
- A new look for 1401 on Mac and Windows: the NullMoth colours as glass panels over the site's drifting starfield, a sidebar for each part of the app, and a light/dark switch in the title bar that remembers your choice.
- Mac app: the sidebar holds This Mac, Issues (Check my EFI, with a count of what to change), Tools, USB ports and Send a report. **Mount EFI** in Tools finds the EFI partition this Mac started from, mounts it and opens it in Finder, with one password prompt.
- Bundles NVIDIA driver 2.6.1, the same driver as 2.6.0.

## 2.6.0
- Bundles NVIDIA driver 2.6.0: updating the driver takes one restart. macOS's "system extensions updated" notice no longer needs approving and a second restart.
- 12th-gen and newer Intel, Core Ultra included: the BIOS checklist tells you to turn VT-d off. It used to leave VT-d out for exactly these PCs, and turning it off is what got them past EXITBS:START (#10, #11, #53, #58). When the BIOS hides it, the checklist says where to look: the Advanced or overclocking pages, X2APIC off first on some laptops (HONOR), and Kernel DMA Protection.
- DevirtualiseMmio on 12th-gen and newer Intel follows the PC: off on laptops (1401 #6), on for Core Ultra 200 desktops, as on a Core Ultra 5 225F that runs macOS 26, and as built on other desktops. Measured over 448 of these machines in the stick reports, forcing it off everywhere did not help desktops.
- One rule file for the EFI settings 1401 builds and the Mac app checks (p1401/efi_rules.json): what each setting is, which machines need it, why, and the steps to change it by hand. Tests hold the builder and both checkers to the same answers, including over 3,465 uploaded stick configs.
- Writing the stick on Windows builds without Windows PowerShell in System32: 1401 uses a PowerShell on PATH or PowerShell 7 instead of stopping (five runs on one PC). The PC scan does the same.
- Mac app: **Check my EFI** reads the OpenCore setup your Mac starts from, without changing it, and lists anything that should change, each with the steps to change it.

## 2.5.5
- Bundles NVIDIA driver 2.5.5: Discord videos play again, Screen Sharing shows the screen, remote-desktop apps get keyframes from the hardware encoder, and Brave and Edge use the GPU.
- Fixes 2.5.4's "EFI failed validation: ocvalidate issues=1" with "Include experimental drivers": the KernReserveLow driver's description had a "~", which OpenCore refuses in a comment (#101, thanks myvoow). Every comment in the built config is now kept to the characters OpenCore accepts.
- Writing the stick on PCs where Windows' storage service lists no disks (a missing or broken Storage Management Provider): 1401 lists the disks through classic WMI, checks the stick there and erases it with diskpart, instead of stopping with DISK-LIST-EMPTY.
- Sticks that refuse the raw erase with an I/O device error (Windows error 1117) are erased with diskpart instead of stopping, as sticks refusing it with access denied already were.
- A real Windows PC is no longer taken for Wine because some other program left a Software\\Wine registry key (#99).
- Rebuilding from a failed boot: when the stick's log shows the firmware has no memory attributes table ("MAT support is 0"), the build uses the booter settings for such firmware.
- Mac app: a config backup that fails on a read-only partition whose name has a space now says why and what to do; cancelling a Tahoe preparation that was never started no longer stops with "this driver has no kexts for macOS 15"; a Mac whose driver is loaded but shows no NVIDIA Metal device is told so, with what that means on a laptop without a MUX, instead of "installed but not running" (#98, thanks CGR-MIX).

## 2.5.4
- Bundles NVIDIA driver 2.5.4: desktops whose only GPU is the NVIDIA card start instead of looping on a black screen when the card's display does not come up, Discord and sandboxed apps' video use the GPU, and clearer installer stops.
- Fixes 2.5.3's "EFI failed validation: ocvalidate issues=1": community UEFI drivers were added without the HideVerbose key OpenCore checks, so builds that included one stopped (PR #92, thanks CreateRan).
- The window fits high-DPI screens and small work areas: text wraps, the page scrolls, and nothing is cut off (PR #72, thanks rootwhois). The macOS version picker and the experimental-drivers box show only on the build page.
- The BIOS guide no longer says "Resizable BAR: Disabled - turn it On" for NVIDIA cards: the Windows scan cannot see that setting on NVIDIA, so it is no longer guessed.
- Security: certifi 2026.10.23, which drops the last two emSign root certificates (2.5.3's 2026.10.19 still carried emSign Root CA - C1 and ECC Root CA - C3).
- Writing the stick: a PC missing Windows PowerShell gets a stop that says so and how to restore it; an empty disk list records which other Windows route still sees the disks.
- Mac app: the USB map no longer redraws every second (an open plug-type list closed and plug choices reset); the first-login report names the audio controller, its layout-id and codecs; a kernel log cut off by a moved clock (dual boot) is collected again; the uninstaller removes the driver's licence texts.

## 2.5.3
- Bundles NVIDIA driver 2.5.3: `nvregdwords=` options no longer stop the startup.
- Community drivers for hardware the builder had none for, added only when the scan finds a device each one matches and
  only for the macOS its author built it for. Behind "Include experimental drivers": Realtek Wi-Fi 6/6E/7 (AirportRTW),
  MediaTek MT7921/MT7922/RZ616 with the native Wi-Fi menu on macOS 26 (AirportMtkWlan), Qualcomm WCN7850 Wi-Fi
  (AirportWCN7850), the AMD laptop USB input-lag and USB-storage fixes (XhciNudge, KernReserveLow), Lenovo's
  cloud-recovery panic fix (LegionCbmrFix) and Arrow Lake clocks and power (LegionCpuPower). Without the opt-in, for the
  hardware they match: Qualcomm WCN7850 Bluetooth (BluetoothWCN7850), the Arrow Lake touchpad controller
  (LegionI2CArrowLake) and the ITE 8258 laptop keyboard (LegionITEKbdFix). NOTICE.md credits every author.
- Every download has a recorded licence (p1401/licenses.json). The download mirror keeps copies only of what each
  licence lets NullMoth redistribute, with the source beside every GPL binary; the rest comes from its author.
- Security: the Windows package runs Python 3.13.17 (3.12 gets no more Windows security builds) with certifi
  2026.10.19, which drops the emSign certificate authorities whose keys were compromised.
- Writing the stick: when Windows returns no disks at all, 1401 says so and records why, instead of reporting a
  renumbered stick.
- The Mac app's first-login report (opt-in, sent once) says which parts of the machine came up: audio, Wi-Fi,
  Bluetooth, network, keyboard and touchpad, battery, and the drivers that loaded. No network names, addresses or
  paired devices are included.
- Mac setup: a stick's config.plist that macOS will not let 1401 read is reported as that, with where to allow it, not
  as an invalid plist.

## 2.5.2
- Bundles NVIDIA driver 2.5.2: HDMI and DisplayPort audio, a startup hold that waits for slow laptop GPU bring-up, opt-in primary-GPU selection for several NVIDIA cards, opt-in deferred flip checks for high-refresh displays, and a quieter system log.
- The Mac app's uninstaller also removes the opt-in primary-GPU selector.

## 2.5.1
- Bundles NVIDIA driver 2.5.1: Apple TV video, sRGB shader writes (Blender), scaled and HiDPI desktop modes, faster window updates and GPU temperature.

## 2.5.0
- Bundles NVIDIA driver 2.5.0, built on NVIDIA's 615.78.08 driver: NVIDIA's fixes since 610, new cards, 12-bit HDMI deep colour and NVIDIA's driver options.
- The NVIDIA T-series workstation cards (T400, T500, T550, T600, T1000, T1200) and the second RTX 5070 device ID are recognised as supported.

## 2.4.4
- Bundles NVIDIA driver 2.4.4: hardware video encode on every GTX 16 card, HEVC past the second frame on GTX 16 and RTX 20,
  and no more app freezes after a missing GPU completion mark (#322).
- The first-login report sends the driver logs when the kernel is still running an older driver than the one installed.
- The first-login report no longer says the driver did not come up on laptops whose NVIDIA card drives no screen: it
  waits for the driver's own check, which gives those cards their Metal device a minute after start-up.
- Mac setup no longer turns off the NVIDIA hardware video encoder on GTX 16, RTX 20 and RTX 30 cards. A rule from before
  those cards had encoders kept them on Apple's software encoder; updating clears it.
- Writing the stick no longer stops on every try with "The scan changed after the EFI was built": 1401 builds the startup
  files again for the current check of the PC, then asks for the stick again.

## 2.4.3
- Bundles NVIDIA driver 2.4.3, which fixes a desktop freeze followed by a kernel panic shortly after logging in.

## 2.4.2
- Bundles NVIDIA driver 2.4.2, which fixes the black screen and the startup that stops on the verbose text after
  updating to the 2.4 or 2.4.1 driver.

## 2.4.1
- Bundles NVIDIA driver 2.4.1, which fixes the black screen after updating to the 2.4 driver, along with everything
  2.4 brought: hardware H.264 and HEVC encode on RTX 20 and RTX 30 cards, macOS 26 icons and glass panels, the stale
  shader cache cleared after an update, and the power source reported to the GPU on laptops

## 2.4
- Bundles NVIDIA driver 2.4: hardware H.264 and HEVC encode on RTX 20 and RTX 30 cards (it was RTX 50 only), picked
  automatically for each card; hardening against malformed input from apps; macOS 26 icons and glass panels draw again;
  a stale shader cache no longer leaves the login screen black after an update; the driver tells the GPU whether a
  laptop is on battery or mains power
- Mac: installs from a root-owned copy of the package and keeps the previous driver as an automatic fallback

## 2.3.6
- Bundles NVIDIA driver 2.3.6: smoother window dragging and cursor movement, OpenGL apps pace to the display's refresh
  rate, faster OpenGL (Minecraft), Chrome uses the GPU, Dock badges and text masks draw correctly, and Metal reports the
  card's whole video memory

## 2.3.5
- Bundles NVIDIA driver 2.3.5: the login screen no longer stays black for a minute after the display comes up

## 2.3.4
- Bundles NVIDIA driver 2.3.4 (pre-release to the early-updates program first; see its changelog)
- Mac: the first-login report names the kernel driver version the Mac is actually running next to the one installed
  on disk, and says STALE when they differ. A Mac that kept running an older kernel driver after an update used to
  report the new version
- Mac: hybrid laptops with WhateverGreen next to the driver get the boot argument it needs (gfxrst=4), so the boot
  screen is not copied from memory the other card has released

## 2.3.3
- Bundles NVIDIA driver 2.3.3: the 2.3.1 driver on both macOS 15 and 26, installable on Sequoia; the 2.3.2 display
  changes that made some Macs worse are withdrawn until they pass a staged test (see its changelog)
- Mac: the app can update itself again ("signature could not be downloaded" was a deadlock in the app, not the server)
- Mac: the first-login report carries the installed component hashes and each display's refresh rate, and attaches the
  driver logs when the driver did not come up
- Send logs: every query has its own time limit, so a slow Mac no longer loses the log it was sending

## 2.3.2
- Checking a PC no longer fails when Python is installed on it: 1401's own Python ignores the PC's Python packages
  ("certifi has no attribute where", "win32com ... __gen_path__")
- Under Wine, 1401 stops at once and says it needs real Windows, instead of failing three times to read the hardware
- A PC that can only run up to macOS Sequoia stops with that answer when Tahoe was picked, instead of looping on the
  macOS version question
- If something on the PC rewrites OpenCore's boot files after the build (security software), 1401 writes them back
  from the verified release and says what changed them
- After a BIOS change (for example turning VMD off), 1401 checks the PC again instead of using the old scan
- A DSDT the ACPI compiler cannot read now travels in the build log, so it can be repaired
- Mac: Send logs no longer times out on a broken GPU stack (every query has its own time limit); it also includes
  how much video memory the driver uses
- Bundles NVIDIA driver 2.3.2: installing and updating on macOS Sequoia works again, and screenshots and the lock
  screen show windows again (see its changelog)

## 2.3.1
- Writing the installer stick: on PCs where Windows' storage service lists no disks at all (the write stopped with
  1401-DISK-RENUMBERED, or the stick list said "Invalid class"), 1401 repairs the service itself and lists the disks
  again. It also uses 64-bit PowerShell and logs PowerShell's own error
- Bundles NVIDIA driver 2.3.1: a driver update that cannot bring the display up falls back to the previous driver
  automatically (see its changelog)

## 2.3.0
- Mac: after a successful install, 1401 can confirm once that the Mac reached its desktop (you choose; the default
  is not to send). It sends one small summary at the first login, then removes itself, so a working install can be
  told apart from one that failed silently
- Writing the installer stick: when Get-Disk lists no disks at all, 1401 reads them through Windows' storage WMI
  instead of stopping
- When Windows' storage management is missing or damaged, the USB stick list names the repair instead of only
  "Invalid class"
- Mac: the AMD and Intel GPU test program. Join from the AMD/Intel panel to get the newest signed test build; after
  each restart 1401 sends what the AMD/Intel driver did. Leave from the same panel
- Bundles NVIDIA driver 2.3.0 (see its changelog)

## 2.2.0
- Writing the installer stick: when Windows gives the stick a new disk number after it was picked, 1401 finds the
  same stick again and keeps going (it used to stop with 1401-DISK-RENUMBERED); a different disk that took the old
  number is never written
- The Mac app is part of 1401 now. It installs the NVIDIA driver with that package's own installer, and the AMD/Intel
  test driver comes from its own package
- Bundles NVIDIA driver 2.2.0 (the NVIDIA driver only: no boot logo, no background jobs; see its changelog)

## 2.1.0
- When Windows refuses to start PowerShell, 1401 retries once and the log says why it was refused
- Bundles driver and Mac app 2.1.0 (per-generation GPU support, Blender Eevee lighting, desktop no longer waits
  on every frame, Map my GPU)

## 2.0.4
- When the stick's disk number is gone at write time, the log now lists the USB disks Windows shows, so the cause
  can be found
- Bundles driver and Mac app 2.0.4 (Prepare this Mac for Tahoe is back; the AMD / Intel test driver turns on for an
  Intel or AMD GPU switched off in OpenCore)

## 2.0.3
- When Windows gives the stick a new disk number after you pick it, 1401 says so and reloads the list, instead of
  stopping with "the USB stick stopped accepting writes" on every retry
- A volume on the stick that Windows removes while the erase starts no longer stops the write
- When Apple's download server keeps cutting the connection, the stop says what to change on your network
- Intel PCs (12th gen and newer) that stop at EB.MM.AKM because no kernel slide fit: rebuilding with the stick plugged
  in reads its startup log and turns on DevirtualiseMmio for the next start
- Bundle driver 2.0.3: the driver saves and restores the GPU across system sleep, diagnostic sysctls are gone from
  normal builds, and the Mac app explains a hidden NVIDIA card, lets AMD/Intel-only Macs try the test GPU driver, and
  adds an opt-in laptop brightness switch

## 2.0.2
- A PC with no network adapter that works in the macOS installer gets its stick written, with a note to connect a
  supported Ethernet or Wi-Fi adapter before installing. 2.0.0 stopped the write and asked for a recovery image that
  would not have helped
- A stick that Windows gives a new disk number just before the erase is found again and written
- Bundle driver 2.0.2 (the same driver as 2.0.0)

## 2.0.1
- PCs with an NVIDIA card can build for macOS 26 Tahoe. 2.0.0 offered only macOS 15 for them, so picking
  Tahoe stopped the build
- Bundle driver 2.0.1 (the same driver as 2.0.0)

## 2.0.0
- Pick macOS 15 Sequoia or macOS 26 Tahoe before the build
- Bundle driver 2.0.0 (security fixes, GeForce RTX 50 compute, flicker, refresh-rate and black-screen fixes)
- Tahoe boots and updates on PC models Apple did not ship it for, and boards with a Realtek 2.5G/5G port and Intel or
  Broadcom Wi-Fi no longer stop at the Apple logo
- Hybrid-core Intel PCs that stopped at EXITBS:START boot, and Intel PCs that froze with "No slide values are usable"
  get the matching memory-map setting
- Every AMD graphics card is identified, with what macOS can do on it shown in the build summary
- Experimental drivers are off unless you tick "Include experimental drivers": the AMD RX 9070 display driver and the
  MediaTek MT7921/MT7922 Wi-Fi driver. With it off, the build says which one your PC could use
- MediaTek Bluetooth works on the OEM versions people have; PCs with no supported network adapter get the offline
  installer by default
- NVMe drives macOS cannot install to are named before you start
- A rebuild for the same PC keeps its serial number, board serial, UUID and ROM; ask for a new one if macOS Setup
  says the Mac belongs to an organization
- A PC with a NullMoth-driver card is built for macOS 15 even when the engine suggests Ventura
- A build that stopped in the EFI step no longer locks out every later build
- Apple download errors (403, 502, cut-off downloads, a bad chunk) are retried where they can be and explained where
  they cannot
- USB stick writing: sticks Windows could not format are erased with diskpart, a renumbered stick is found again, and
  files that read back wrong are written again
- The Remove NVIDIA driver startup entry stays visible in the boot picker

## 1.15.0
- Fix the build stopping on ACPI tables that declare a method twice (BIOSTAR B650 and similar)
- Bundle driver 1.15.0 (fixes the GTX 16 black screen that started in 1.14)

## 1.14.7
- Leave the optional boot logo off in new builds

## 1.14.6
- Retry Apple recovery downloads that return HTTP 403

## 1.14.3
- Check for a newer version of 1401 at start-up
- Let Windows pick any free drive letter for the stick
- Retry downloads when Apple's server keeps answering 502
- Wait for antivirus to release the OpenCore validator before erasing

## 1.14.2
- Fix an empty "UsbError:" on Windows set to Chinese and other languages
- Fix "IsADirectoryError" when the stick is not ready
- Fix "'NoneType' object has no attribute 'headers'" while downloading macOS

## 1.14.0
- Work with Windows Smart App Control
- Fix "OCB: DMG has been altered" from sticks that don't keep what is written
- Prepare desktops for macOS 26
- Fix the build stopping when Windows reports a graphics card without a PCI ID

## 1.13.0
- Fix Turing cards stuck at start-up
- Fix "Remove NVIDIA driver" hanging in the boot picker

## 1.12.0
- Keep the Intel GPU on for laptop panels macOS has no driver for
- Name the files that changed when an EFI no longer matches its machine profile

## 1.11.0
- Include Lilu and AMFIPass for supported NVIDIA cards
- Read the stick's last startup log on the next build
- Fix the build failing on laptops with Iris Xe

## 1.10.0
- Use the memory settings AM5 Ryzen CPUs boot with on the first build
- Drop the DMAR table on Intel Core Ultra
- Apply the CFG-lock fix only when the log shows it is needed

## 1.9.0
- Try one more memory setting on AM5 boards
- Erase stubborn sticks with diskpart

## 1.8.0
- Use known-good settings for boards that have booted before
- Fix "Format-Volume: Invalid property" and "WinError 2" when erasing

## 1.7.0
- Pass the board's DSDT to macOS again (was dropped on about 1 in 5 PCs)
- Keep writing when Windows re-mounts the stick mid-download

## 1.6.0
- Build an EFI from a Linux USB probe report
- Accept sticks whose serial number changes on every read
- Wait out longer network stalls during the macOS download

## 1.5.0
- Finish the macOS download on networks that cut connections

## 1.4.0
- Build on PCs whose ACPI tables crash the disassembler
- Accept partial hardware scans

## 1.3.0
- Resume downloads from the last byte
- Reuse a stick that already has macOS or Windows on it
- Step through boot fixes for PCs that freeze at EXITBS:START

## 1.0.x
First public releases.
