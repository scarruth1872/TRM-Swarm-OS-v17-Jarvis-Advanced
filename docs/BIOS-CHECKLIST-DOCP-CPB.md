# BIOS CHECKLIST — PRIME B550M-A (WI-FI): flash 3636, then DOCP + CPB

Status 2026-12-12: the box still runs **BIOS 1804 (2021-02-01)**. BIOS **3636 (2026-01-27)** is downloaded,
SHA-256-verified, and staged (see `docs/CHECKPOINT-2026-12-12.md` §2). Two firmware settings were measured as
off (G106/G107). Neither can be changed from Windows: boost mode was already "Aggressive" and minimum processor
state 100 -> 99 -> 5 never moved the core off 4,000 MHz. **A BIOS flash resets settings to defaults — do the
flash first, then re-apply DOCP/CPB/PBO in the same UEFI session.**

Baseline before the change (recorded 2026-11-13):

    Memory Clock      1,200 MHz   DDR4-2400    FCLK 1,200   UCLK 1,200   (1:1, but slow)
    Core clock        4,000.0 MHz flat under 12-process load, 105-108 W, Tctl 74.9 C
    Frequency Limit   4,440-4,625 MHz  (never reached)
    CPU 2B ternary    prefill 52.6 tok/s, decode 27.4 tok/s  (:8620)
    Fabric            9.27 items/s latency tier

---

## 0. Flash BIOS 3636 first (file staged, hash verified)

    Reboot -> Del/F2 -> F7 (Advanced Mode) -> Tool tab -> ASUS EZ Flash 3
    Select: C:\Users\shawn\Downloads\PRIME-B550M-A-WIFI-BIOS-3636\PB550MAW.CAP
    (EZ Flash reads internal drives - no USB stick needed)
    Flash -> let it reboot -> do NOT cut power mid-flash

**The file MUST be named `PB550MAW.CAP`** — the board manual (E16551 §2.2/2.3) requires this exact name and
EZ Flash validates it; the download's default name was rejected on the first attempt (2026-12-12). The staged
file is already renamed. Zip hash (ASUS-published): 3237FA55…D75D1E; the CAP's own hash:
C13F282E05A44C38100B7A47C3F9165154857C508C9E16A523814E80B13010EB.

If EZ Flash still rejects it: copy `PB550MAW.CAP` to the root of a FAT32 USB stick (USB BIOS FlashBack route).
If the board demands an intermediate version: download it from the BIOS page ("Show all"), rename to
`PB550MAW.CAP`, flash, repeat.

Verify after: `Get-CimInstance Win32_BIOS | fl Version,ReleaseDate`
should read 3636 / 2026-01-27. Then continue with sections 1-2 below (settings will be at defaults).

## 1. DOCP — memory at its rated 3,200

    Del / F2 at boot  ->  F7 (Advanced Mode)

    Ai Tweaker
      Ai Overclock Tuner ............ D.O.C.P.
      Memory Frequency .............. DDR4-3200 (from the D.O.C.P. profile list)
      DRAM Voltage .................. 1.35 V   (Auto usually sets it — verify, do not leave 1.20 V)
      FCLK Frequency ................ 1600 MHz (must be 1:1 with the memory clock)

Expected after: Memory Clock 1,600, FCLK 1,600, UCLK 1,600.
Read the profile name on screen — the exact SPD timings (likely 16-18-18-38) were not readable from the OS.

## 2. Core Performance Boost / PBO — the +11-16 % ceiling

    Advanced -> AMD CBS -> CPU Common Options -> Core Performance Boost = Enabled
    Ai Tweaker -> Precision Boost Overdrive = Enabled
        (or  Advanced -> AMD Overclocking -> Precision Boost Overdrive = Enabled)

Expected after: core clock under load above 4,000 MHz, up to the 4,440-4,625 MHz limit.

## 3. Save

    F10 -> Save & Exit

## 4. Before you enter the BIOS

    STOP_TRM_PLATFORM.bat (Run as administrator)   # the F: install's copy is the old stop path and will print
                                                   # [FAIL] lines; the verdict that matters is the final port
                                                   # re-probe. A reboot kills everything anyway - the journal
                                                   # ledger is append-only and was last written 2026-09-11,
                                                   # so the risk window is small (CHECKPOINT-2026-12-12 §3).

Nothing in the stack survives a reboot on its own; `START_TRM_PLATFORM.bat` (**Run as administrator** — the
services are elevated) brings it back afterwards.

---

## If DOCP does not train (no POST / returns to 2,400)

1. Power off, hold Clear CMOS / short CLRTC for 10 s, POST at defaults.
2. Re-enter BIOS, try DDR4-3000 or 3,133 instead of 3,200 (keep FCLK at half the memory clock: 1,500 / 1,566).
3. BIOS 3636 (flash 2026-12-12) carries AGESA ComboV2 PI 1.2.0.F — the memory fixes that 1804 predates are in.
   If DOCP still will not train at 3636, the profile itself is the suspect; check the QVL for this board.

## After the reboot, from Windows

    START_TRM_PLATFORM.bat       # council, models, Jarvis, UIs
    python tools/hw_verify.py

Pass conditions:

    docp_3200     Memory Clock >= 1,500
    fclk_1to1     FCLK == Memory Clock (1:1)
    boost_active  core clock > 4,001 MHz under load
    stable        zero WHEA Error/Critical events since boot

Then compare to the baseline: prefill 52.6 tok/s, decode 27.4 tok/s, fabric 9.27 items/s.

## Rollback

    Ai Overclock Tuner = Auto        (memory back to 2,400)
    Core Performance Boost = Auto    (back to 4,000 flat)
    PBO = Auto / Disabled
    F10, save, reboot.
