# Turing Resizable BAR (8 GB) and RTX 2070 Mobile 4K 60 Hz Tuning

> **Optional / opt-in.** These settings apply only to Turing GPUs (GTX 16xx / RTX 20xx) where Resizable BAR has been
> unlocked to 8 GB (`BAR1 = 8192 MB`). Do **not** enable `NVMTL_SHARED_VRAM=1` on a stock 256 MB BAR1 Turing card.

## Credit for Turing Resizable BAR

All of the Turing `SIZE_OVERRIDE` (PCIe Extended Config register `0x610`) discovery and Resizable BAR unlock work is
**Scorpion's** (`https://github.com/Wallsy19/scorpions-rebar`, building on `geforce-bar1-resize` by `noon-at-cgn`).

## 1. Enabling 8 GB Resizable BAR on Turing

Turing cards ship with a VBIOS Resizable BAR capability mask (`0xbbc`) capped at 64–256 MB (`0x1c0`). On systems with
**Above 4G Decoding** enabled in BIOS (on MSI laptops such as the GL75 Leopard, unlocked in Click BIOS Advanced via
Right Ctrl + Right Shift + Left Alt + F2 → System Agent → PCI Subsystem Settings):

- With the matching opt-in `nvrmturingrebar=1` boot argument in `nullmoth/nvidia-macos-driver`, `NVRM::placeLargeBar1()`
  unlocks `0x610` (`0x00000000 -> 0x00000b80`, expanding `0xbbc` from `0x00001c00` to `0x0003fc00`) and relocates BAR1
  to **8192 MB** (`normal surface budget 4096 MB`) inside the host bridge's ACPI `_CRS` 64-bit window.
- Verified on **MSI GL75 Leopard 10SFK-229FR** (i7-10750H, **RTX 2070 Mobile `10de:1f14`**, macOS 26.7.5 Tahoe):
  - `NVRM-xnu: bar1: PLACED — BAR1 8192 MB live at 0x7c00000000`
  - `NVRM-fb: BAR1 metadata: 8192 MB at 0x7c00000000; normal surface budget 4096 MB`
  - `debug.nvrmfb_vram_refused_budget: 0`

## 2. Smooth 4K 60 Hz tuning for RTX 2070 Mobile (with 8 GB BAR1 live)

Once `BAR1 = 8192 MB` is confirmed live, add the following block under `# --- my settings, kept on update ---` in
`/Library/GPUBundles/nvmtl/nvrm610.conf`:

```ini
NVMTL_SHARED_VRAM=1
NVMTL_SHARED_VRAM_BUDGET_MB=1024
NVMTL_PRIVATE_POOL=1
NVMTL_IMAGE_POOL=1
NVMTL_SURF_IMPORT_CACHE=1
NVMTL_SURF_IMPORT_CACHE_MAX_MB=512
NVMTL_HOST_PAGES_SHARE=1
NVMTL_HOST_PAGES_MB=512
```

And apply these runtime sysctls once `NVAccel` and `NVRMFB` have loaded (for example via a LaunchDaemon):

```sh
sysctl -w \
  debug.nvaccel_iop_flip=1 \
  debug.nvaccel_pageoff_unlocked_wait=1 \
  debug.nvrmfb_flip_latch=2 \
  debug.nvrmfb_flip_interval=0
```

### Measured results (LG HDR 4K `3840×2160` 2× HiDPI @ 60 Hz, `gpuboost=0`)

- **Zero-copy BAR1 scanout:** `debug.nvaccel_iop_flip=1` achieved 100% zero-copy flips (`nvaccel_iop_flip_refused=0`,
  `nvaccel_iop_flip_novram=0`).
- **Flip latency & animations:** `debug.nvrmfb_flip_latch=2` + `debug.nvrmfb_flip_interval=0` (tearing remains off in
  `NVRMFB`) reduced `flip_ms` from `9.5–9.75 ms` to `0.04–0.18 ms`. A 150-frame macOS Tahoe `NSGlassEffectView` Liquid
  Glass animation benchmark ran at **60.0 fps** with **0 dropped frames** (`max_dt = 20.4 ms`, silent fans).
- **WindowServer CPU & timeouts:** `NVMTL_HOST_PAGES_SHARE=1` + `NVMTL_IMAGE_POOL=1` lowered `WindowServer` CPU from
  `24.5%` to `17.0%` and `debug.nvaccel_surface_gpu_timeouts` from `19` to `7`.
- **Avoid:** Do not set `NVMTL_SURFIN_UPLOAD=cpu` or `NVMTL_ASYNC_SURFACE_UPLOAD=1` for `WindowServer`; disabling
  zero-copy host-page DMA import regressed `WindowServer` CPU to `69.0%` and raised `surface_gpu_timeouts` to `69`.
