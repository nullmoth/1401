# Optional: Realtek USB Wi-Fi (`RTL8852CU`) Native Apple Wi-Fi Integration

> **Optional / not in default 1401 builds.** This document records the hardware-verified method for attaching a Realtek
> `RTL8852CU` / `RTL8832CU` USB Wi-Fi 6/6E adapter (tested on **TP-Link Archer TXE70UH**, USB `35BC:0101`) directly to
> macOS 26 Tahoe's **native Apple Wi-Fi stack** (`IO80211Family` / `IOSkywalkFamily`, System Settings Wi-Fi menu +
> Auto-Join) without any third-party menu-bar app, without `IO80211FamilyLegacy`, and without bundling any Apple
> binaries.

## Supported USB IDs (`RTL8852CU` / `RTL8832CU`)

| Adapter / Chipset | USB VID:PID | Notes |
|---|---|---|
| Realtek ZeroCD initial mode | `0BDA:1A2B` | Auto-switched in kernel (`RTLZeroCD`) to Wi-Fi mode |
| TP-Link Archer TXE70UH | `35BC:0101` | **Verified on real hardware** (macOS 26.7.5 Tahoe, `25G450`) |
| Realtek RTL8852CU | `0BDA:C85A`, `0BDA:C85D` | Same chipset family |
| Realtek RTL8832CU | `0BDA:C832` | Same chipset family |
| MSI AXE5400 | `0DB0:991D` | Same chipset family |
| Other RTL8852CU OEM IDs | `2C4E:0127`, `3574:6251`, `35B2:0502` | Same chipset family |

## Architecture for native Apple Wi-Fi (`IO80211Family` on macOS 26 Tahoe)

Instead of exposing a fake Ethernet interface (`IOEthernetController`) with a user-space companion app, or downgrading
macOS's `IOSkywalkFamily` with legacy Apple kexts, the driver binds directly to macOS 26's native WCL `IO80211Family`
ABI:

1. **Open-source base (GPL-2.0, zero Apple binaries):**
   - Core Realtek hardware/MAC/PHY layer from `morrownr/rtl8852cu-20251113` (GPL-2.0).
   - macOS USB transport & IOKit scaffolding derived from `ozzylac/RTL8852AU-macOS` (GPL-2.0) + `acidanthera/MacKernelSDK`.
   - Dynamically links only against macOS's own `com.apple.iokit.IO80211Family`, `com.apple.iokit.IOSkywalkFamily`,
     `com.apple.iokit.IONetworkingFamily`, `com.apple.iokit.IOUSBHostFamily`, and `com.apple.driver.corecapture`.

2. **Persistent `USBWrapper` / `USBTransport` split (fixes `ml_thread_policy` and USB hot-replug):**
   - A persistent wrapper service owns a shared `IO80211WorkQueue` and keeps the `IO80211Controller` +
     `IO80211SkywalkInterface` (`enX`) alive across USB hot-unplug / hot-replug cycles.
   - This prevents `IONetworkController::start()` from calling `ml_thread_policy` on a null work-queue thread and
     prevents `airportd` from losing its `IO80211APIUserClient` when the USB dongle re-enumerates (for example after
     ZeroCD switching or sleep/wake).
   - A lightweight `IOUSBHostInterface` transport nub (`IOProbeScore = 70000`) forwards plug/unplug and bulk/control
     USB I/O to the persistent controller.

3. **Kernel ZeroCD switcher (`0BDA:1A2B`):**
   - Matches the Realtek mass-storage ZeroCD interface at boot and sends the standard USB mode-switch command in-kernel
     so the adapter switches to its Wi-Fi PID (`35BC:0101`, etc.) before `airportd` starts auto-joining.

4. **Native macOS 26 WCL interface (`IO80211InfraProtocol`) + 1st-attempt Auto-Join:**
   - Subclasses `IO80211Controller` and `IO80211InfraProtocol` (macOS 26 WCL ABI).
   - On `USB_HOST_NOTIFICATION` (sent by `airportd` right after attaching to `enX`) and controller ready, posts
     `AirportWCL::DriverAvailable(1)` (`reason = 0xe0821803`) so `IO80211Family` transitions `isDriverAvailable` from
     `0` to `1`. Without this, `airportd` rejects Auto-Join with `"driver not available"`.
   - Before starting association, pre-populates `wclBssInfo` and `wclBeaconInfo` with the full cached beacon frame and
     RSN/WPA2/WPA3 IEs from the scan cache (`seedBssFromCacheLocked`). Without this, `IO80211Family` can miss IEs when
     the 4-way EAPOL handshake completes before a live beacon arrives, causing `airportd` Auto-Join to time out with
     `error=-3905` on the first attempt.

## Verified result

- **Hardware:** MSI GL75 Leopard 10SFK-229FR + TP-Link Archer TXE70UH (`35BC:0101`)
- **OS:** macOS 26.7.5 Tahoe (`25G450`)
- **Behaviour:** Appears as native macOS Wi-Fi in System Settings and Control Center; automatically connects to known
  WPA2/WPA3 access points on the first attempt after boot (~690 ms join, `auto=yes`, `error=0`).
- **OpenCore integration (optional):** Add `RTL8852CU.kext` to `EFI/OC/Kexts` and `Kernel -> Add` in `config.plist`.
  No `IO80211FamilyLegacy` or `IOSkywalkFamily` downgrade is required.
