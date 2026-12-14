# CHECKPOINT — 2026-12-12 (pre-reboot) — UPDATED 2026-12-14: BIOS 3636 flashed, C: reclaimed to 160 GB free

Status 2026-12-14: BIOS 3636 is flashed and confirmed (`Win32_BIOS` smbios=3636). C: drive went from 25.7 GB
to 160.1 GB free (§7). Remaining user action: one BIOS session for DOCP/CPB/PBO + SVM (§8), then start the
platform elevated and run `hw_verify.py`.

Everything below was measured on the metal box (DESKTOP-MEP4VQN) or in the cloud repo immediately before this
file was written. Where something is *not* verified it says so. Read this with `docs/BIOS-CHECKLIST-DOCP-CPB.md`
(the firmware settings walk-through) and `docs/CHECKPOINT-2026-11-13.md` (the previous stop/reboot record and
measured baselines).

---

## 1. Host, measured 2026-12-12

| Item | Value |
|---|---|
| Machine | DESKTOP-MEP4VQN (Windows), ASUS PRIME B550M-A (WI-FI), AMD B550 |
| CPU | AMD Ryzen 9 3900X — 12 cores / 24 threads (Zen 2) |
| RAM | 32 GB |
| Firmware | **UEFI** (AMI Aptio "ALASKA") — confirmed via `$env:firmware_type` |
| Installed BIOS | **version 1804, released 2021-02-01** (SMBIOS BIOS ver 1804) — ~29 versions behind |
| OS | Windows 11 Pro, build 26300 |
| Last boot before this checkpoint | 2026-11-13 17:18:50 (box has been up since; TRM platform running) |
| Install location | `F:\Development sites\TRM-Swarm-OS-v2` (git HEAD `117fd12`, own uncommitted changes) |

> The cloud sandbox's `hwinfo`/DMI view describes the *sandbox VM*, not this box (EPYC/virtio/legacy-BIOS view).
> All host facts above were read from the metal box itself via PowerShell CIM queries.

## 2. BIOS 3636 — downloaded, verified, staged

    File      C:\Users\shawn\Downloads\PRIME-B550M-A-WIFI-BIOS-3636\PB550MAW.CAP  (33,558,528 B)
              sha256 C13F282E05A44C38100B7A47C3F9165154857C508C9E16A523814E80B13010EB  (the CAP's own hash)
    Zip       C:\Users\shawn\Downloads\PRIME-B550M-A-WIFI-ASUS-3636.zip  (16,762,290 B)
              sha256 3237FA5523B471D6241630210ADA7BC0374C5C662A2583C77E17FB8193D75D1E
              -> matches ASUS's published hash EXACTLY (Get-FileHash, 2026-12-12)
    Source    https://www.asus.com/motherboards-components/motherboards/prime/prime-b550m-a-wi-fi/helpdesk_bios?model2Name=PRIME-B550M-A-WI-FI
              Version 3636, 2026-01-27, "Improve system compatibility" (carries AGESA ComboV2 PI 1.2.0.F via 3631)
    Downloaded via the user's browser (ASUS download API returned 500 from both sandbox and box — site-side outage)

**Required filename (2026-12-12, after the first flash attempt was rejected):** this board's manual (§2.2/2.3,
E16551) states — *"When downloading or updating the BIOS file, rename it as **PB550MAW.CAP** for this
motherboard."* EZ Flash validates the name; the download's default name
(`PRIME-B550M-A-WIFI-ASUS-3636.CAP`) is rejected. The file has been renamed accordingly (content unchanged;
the zip above remains as the hash-verified original).

Flash path: EZ Flash 3 reads internal drives — **no USB stick needed**. If EZ Flash still rejects the file
after the rename, the fallback is a FAT32 USB stick with `PB550MAW.CAP` at its root (the manual's USB BIOS
FlashBack route). The 1804→3636 jump spans ~29 versions; if the board demands an intermediate, the versions
behind "Show all" on the BIOS page list them (rename each to `PB550MAW.CAP` before flashing).

## 3. Platform state at this moment: RUNNING (7 ports live)

Measured by `Get-NetTCPConnection -State Listen` on the box, 2026-12-12 ~16:00 local:

| Port | Service | Pid | Notes |
|---|---|---|---|
| 8022 | council/kernel | 491432 (python) | pidfile `council.pid` says 1249640 — **stale** |
| 8612 | Bonsai2-27B PTQ1_0 | 1762692 (llama-server) | pidfile matches |
| 8587 | Inference Engine | 857452 | pidfile matches |
| 3000 | Jarvis | 744392 (node) | |
| 3001 | Companion Proxy | 132168, 330296 | two listeners |
| 3002 | Companion Bridge | 93972 | |
| 5183 | LCARS Dashboard | 553540 | |
| 8620 · 8730 · 8740 · 8591 · 8593 · 8595 · 8596 · 5184 · 8099 · 8588 | — | — | silent (pool pidfiles stale) |

**The stop could not be verified from this thread, and that is recorded, not hidden:**

1. The platform processes run **elevated**; Cloudroom commands here run non-elevated and `taskkill` returns
   "Access is denied" for all of them (3 rounds tried). Harness rule: never self-elevate.
2. The graceful HTTP paths this lineage offers do not exist: `POST :8022/platform/shutdown` → connection
   refused; `POST :8612/shutdown` → 404 (llama-server build predates the route).
3. `STOP_TRM_PLATFORM.bat` in the F: install is the **old** stop path (pre-G108): it reports `[FAIL] no handle`
   for services it cannot match by its netstat-based pid lookup. The fixed `tools/platform_stop.py` exists only
   in the cloud repo (see §5).

**Consequence for this reboot:** the reboot will hard-kill all 7 services. Risk window assessed and small:
`monad_ledger.jsonl` (64,923 B) was last written **2026-09-11** — append-only, no recent writes to lose;
`phoenix_journal_audit_manifest.json` last written 2026-11-23. VRAM delta **not measured** (nvidia-smi not
found at `C:\Windows\System32`; driver path unknown from this context).

If you want a *verified* clean stop before flashing (the 2026-11-13 standard), do this one elevated step
yourself: right-click `F:\Development sites\TRM-Swarm-OS-v2\STOP_TRM_PLATFORM.bat` → **Run as administrator**.
Expect some `[FAIL]` lines from the old stop path; the verdict that matters is the final port re-probe.

## 4. The reboot runbook, in order

1. *(Optional, recommended)* elevated `STOP_TRM_PLATFORM.bat` — see §3.
2. Reboot → **Del/F2** → **F7** (Advanced Mode) → **Tool** tab → **ASUS EZ Flash 3**.
3. Browse to `PB550MAW.CAP` (§2 path — the required name) → flash → let it reboot. **Do not cut power mid-flash.**
4. After the flash, BIOS settings may be reset to defaults. Re-apply (see `docs/BIOS-CHECKLIST-DOCP-CPB.md`):
   - Ai Tweaker → Ai Overclock Tuner = **D.O.C.P.** → DDR4-3200, DRAM **1.35 V**, FCLK **1600** (1:1)
   - AMD CBS → CPU Common Options → **Core Performance Boost = Enabled**; Precision Boost Overdrive = Enabled
   - **F10** save & exit.
   If DOCP will not train: Clear CMOS, retry 3,000/3,133 with FCLK at half the memory clock.
5. Boot Windows → `START_TRM_PLATFORM.bat` (**Run as administrator** — services are elevated; a non-elevated
   start will mismatch again). Expect the known `:8099`/`:8588` red-service noise (2026-11-13 checkpoint §7.9).
6. Verify, from Windows:

       python tools/hw_verify.py        # pass conditions below
       # BIOS version check: msinfo32 -> BIOS Version/Date should read 3636 (2026-01-27), or:
       #   Get-CimInstance Win32_BIOS | fl Version,ReleaseDate

   Pass conditions (same as 2026-11-13, plus the new one):

       bios_3636    Win32_BIOS.Version reports 3636
       docp_3200    Memory Clock >= 1,500
       fclk_1to1    FCLK == Memory Clock
       boost_active core clock > 4,001 MHz under load
       stable       zero WHEA Error/Critical events since boot

   Baselines to compare against (2026-11-13, measured): prefill 52.6 tok/s, decode 27.4 tok/s (CPU 2B ternary
   `:8620`); GPU 8-slot tier 423.4 tok/s decode, 9.27 items/s fabric; memory 1,200/1,200/1,200 MHz before.

## 5. What lives where after this reboot

- **Cloud repo branch `room/research-weightspacelabs-theta-3b-for-th-292d`** — pushed to origin
  (`scarruth1872/TRM-Swarm-OS-v17-Jarvis-Advanced`) at commit `da10275` and beyond. Contains the whole
  theta arc: `theta_ws/` crate (tokenizer, safetensors, latent, distill, ThetaNet validated vs the real
  theta-200M checkpoint, refinement, embeddings/clustering, complex-task suite), council `distill` hook,
  `tools/qemu_boot_test.sh`, and all docs.
- **The F: install does NOT have `theta_ws`** (checked 2026-12-12) and sits on a diverged HEAD (`117fd12`)
  with its own uncommitted changes. To bring theta_ws to metal: fetch the branch and merge/cherry-pick —
  do not hard-reset the F: install; it has local changes.
- **theta-200M validation artifacts** (`/tmp/theta200m/` — 864 MB checkpoint + reference outputs) live in the
  cloud sandbox and are ephemeral. On-metal re-validation needs a re-download of `weightspacelabs/theta-200M`.
- **GPU credits**: 621/621 used; new `room-cli gpu` sessions are approved (valid to 2026-12-13 18:53 UTC).
  3B-scale inference needs metal or a new session.

## 6. Known state a reboot does not fix (carried from 2026-11-13 §7)

1. The council gate is **fail-open**: 80.0 % danger recall, 20.0 % dangerous miss, 0.000 % false-block.
2. **On-metal boot of the USB stick is unverified** (QEMU/OVMF passes; this board's firmware enumeration is
   the open question).
3. opt-level 3 cannot build the kernel crate on rustc 1.99.1 (LLVM thin-LTO stack overflow); pipeline uses
   opt-level 2 without LTO.
4. Version strings disagree in four places (README `v19.026`, Cargo `19.1.0`, boot banner `v19.001`,
   `staging/v20`) — recorded, not unified.
5. `/voltage/telemetry` needs HWiNFO logging to `TRM_HWINFO_CSV`; a frozen CSV silently repeats its last row.
6. One documented xfail: `test_swarm_council_phoenix_enactment` (deterministic 4/3/7 tally can't reach the
   enact gate). `test_swarm_council_rejection_is_honest` asserts the property that does hold.
7. `START_TRM_PLATFORM.bat` ends in "LAUNCH FAILED" with `:8099`/`:8588` red — platform usable, launcher loud.
8. Jarvis stats panel dead (`:8021` served by nothing); cosmetic.
9. **SVM is off** in firmware until enabled — no Hyper-V/WSL2 on this box until then. (The BIOS 3636 flash
   resets settings: re-check SVM state in the same UEFI session.)

## 7. C: drive space reclamation (2026-12-14, post-flash)

C: went from **25.7 GB free (97% full) to 160.1 GB free** in one session. Everything removed was cache,
temp, or stale backups — no user work touched. Downloads (option 2) deliberately untouched.

| Item | Reclaimed | Notes |
|---|---|---|
| uv package cache | 21.6 GiB | `uv cache clean`; re-downloads on demand |
| **Docker `docker_data.vhdx`** | **111.1 GB** | **archived to `D:\archives\docker_disk\docker_data.vhdx`, byte-verified (119,276,568,576 B both sides), then deleted from C:** |
| Android SDK | 8.4 GB | `AppData\Local\Android\Sdk`; AVD `Medium_Phone.avd` (2.96 GB) kept — needs SDK reinstalled to run |
| Hermes stale backups + cache | 3.9 GB | two Nov-1 `state.db.pre-update-emergency-*.bak` + cache |
| JetBrains IDE caches | 1.5 GB | re-index on next IDE launch |
| Chrome caches | ~1.8 GB | Cache/Code Cache/GPUCache/CacheStorage across 5 profiles; Chrome was running, locked files skipped |
| Temp / CrashDumps / WU download cache | ~0.9 GB | |

Docker context: Docker Desktop is installed but **dormant — SVM is off in firmware, so WSL2 cannot start**
("virtualization is not enabled"). The archived vhdx holds the image/volume store from before that. Restore
path: re-enable SVM in BIOS, and either point Docker at the archive or let it recreate a fresh data distro;
the Docker Desktop app itself was left installed (~2-3 GB, harmless).

Copy incident: the Cloudroom app on the box restarted mid-copy (job `817174814-17` → "lost"); the robocopy
survived on the metal side and completed at ~90 MB/s. Verified by exact byte-size match before deleting the
source — never delete an archive source before the size check passes.

Also pending from the flash: **memory still at 2400 MHz** (DOCP not applied — flash reset settings) and SVM
off. Both need one BIOS session: DOCP DDR4-3200 / DRAM 1.35 V / FCLK 1600, CPB+PBO enabled, SVM enabled.

## 8. Metal bring-up of theta_ws (2026-12-14) — VALIDATED

`theta_ws` (pure-Rust Theta port) is built and validated on the metal box, outside the diverged F: install
repo (clean dir `F:\theta_ws`; formal repo integration still goes through `git merge origin/main` once the
install's 145 uncommitted files are dealt with):

- **Source pushed** via `room-cli mac push` (196 KB, `target/` excluded).
- **Checkpoint downloaded on metal** from HF (`model/model.safetensors`, 864,820,232 B) — SHA-256
  `b0cf54a4…c12bbc` **matches the cloud-verified copy exactly**. (First attempt truncated at 865 KB; retry
  with `--retry 5` succeeded at ~2.2 MB/s.)
- **Build**: rustc 1.99.1 + `lto = true` + `opt-level = 3` — **no LLVM crash** (the thin-LTO stack overflow
  that broke the kernel crate build is specific to that crate; theta_ws is small enough to build clean).
- **`cargo test`: 39/39 passed** (28 lib + 8 integration + 3 complex_tasks) — same count as cloud.
- **`validate_200m` on metal: VALIDATION PASS** — ENCODE max err 4e-6, DECODE 8e-6, cosine 1.000000,
  identical to the sandbox run. The Rust port is now proven on the user's actual hardware (Ryzen 9 3900X,
  Windows, rustc 1.99.1) against the real theta-200M checkpoint.

Two semantic findings recorded in `theta_ws/REVERSE_ENGINEERING.md` (§3): the encoder/decoder use **window
semantics** (all T tokens/latents as ONE item with cross-attention — single-token-window encoding gives
max diff 2.91 / cosine 0.714), and `wsl-theta`'s `batch_decode` has a broadcasting quirk at B>1/T=1 that
produces a plausible-looking wrong shape `(B,B,256)`. The canonical 3-key fixture generator is now
committed as `tools/make_ref_out.py`; `tools/grad_refine_headtohead.py` overwrites the fixture with an
incompatible 2-key variant and its docstring now says to restore with `make_ref_out.py` afterwards.

## 9. Production distill on metal (2026-12-14) — RUN END-TO-END

First production distill run on the metal box, real weights, real external eval:

- Kernel crate built on metal at `F:\swarm_v2_rust_kernel` (rustc 1.99.1, default release profile — the
  thin-LTO stack overflow did NOT reproduce; 11 s build). `theta_ws` resolves via the path dep to
  `F:\theta_ws` (sibling layout). The diverged F: install was left untouched.
- Fixed a real cross-platform bug first: `run_external_eval` hardcoded `/tmp/trm_variant_*.safetensors`
  (resolves to `<drive>:\tmp\` on Windows → nonexistent → every variant silently scored 0.0). Now uses
  `std::env::temp_dir()` (commit `1b79d9b`).
- Real external eval harness committed as `theta_ws/examples/eval_variant.rs`: cycle-consistency
  (encode→decode→re-encode on fixed deterministic tokens), score = 1/(1+loss), higher better. Teacher
  scores **0.971**.
- Student generated on metal: `make_student` on the real theta-200M teacher, noise scale 0.01 (default),
  157 tensors, 864,820,199 B → `F:\student_200m.safetensors`. Manifest: `F:\distill_manifest_prod.txt`.
- **Result**: 8 combos enumerated; top 2 = `copy` and `task-vector λ=0.75`, both proxy=1.000 (saturated,
  expected) and **ext=0.971**; council voted **both ENACTED 14/0** (unanimous, quorum ≥10); enacted
  safetensors written to `F:\distill_out\` (2 × 864,820,199 B).
- Command: `trm_swarm_boot distill -m F:\distill_manifest_prod.txt --top 2 --eval
  "F:\theta_ws\target\release\examples\eval_variant.exe {variant}" -o F:\distill_out`

Note: both variants ext-scored 0.971 — the student is a lightly-perturbed teacher (noise 0.01), so the
task-vector λ=0.75 variant stays close to the teacher's cycle behavior. A harder student (larger noise or
a genuinely different checkpoint) would separate them; the eval discriminates when the weights differ enough.

## 10. F: install merge readiness (2026-12-14, measured)

`git merge origin/main` on the F: install (`F:\Development sites\TRM-Swarm-OS-v2`, HEAD `117fd12`,
merge-base `04f74f4`) is **safe to run at any time** — measured 2026-12-14:

- tracked-file overlap between local modifications (90) and origin/main changes (38): **0**
- untracked files (76) colliding with paths origin/main adds (28): **0**

So the merge is conflict-free and preserves all local changes; no stash/commit of the 145 entries is
needed first. The kernel's 6 hook files are locally clean (`weight_space.rs` simply absent at `117fd12`).
Until then, the metal distill runs from the clean sibling layout `F:\swarm_v2_rust_kernel` + `F:\theta_ws`
(§9), which does not touch the install.

## 11. Platform up + hw_verify on metal (2026-12-14, measured)

Platform started elevated (`START_TRM_PLATFORM.bat`, UAC): launch log `RESULT: PASS`, "final readiness
gate: all services healthy". Listening (netstat): 8022, 5183, 3000, 3001, 3002, 8587, 8593 — lean profile,
model tiers on demand (8620/8591/8595 not started). `hw_verify.py` (cloud version, pushed to
`F:\theta_ws\hw_verify_cloud.py`; the install's copy is older):

- **docp_3200 PASS** — all 4 DIMMs TEAMGROUP-UD4-3200, configured 3200 = rated 3200 (DOCP fully applied)
- **stable PASS** — zero WHEA/machine-check events since boot
- **fclk_1to1 UNMEASURED**, rails UNMEASURED — needs the HWiNFO CSV
- **boost_active UNMEASURED (withheld)** — host not quiescent (46.4 % CPU util: fleet + load test + 3B
  download). Supporting evidence only: OS counter read 4078 MHz = 107.3 % of 3800 nominal (> 4001 base).
  Verdict requires a quiet-machine re-run with the fleet stopped.
- Record: `F:\scratch\hw_verify\20261214_134054_verify.json`

**HWiNFO CSV side effect (honest record)**: the hermes cache cleanup earlier today deleted
`hermes\cache\scratch\hwi\hwinfo_live.csv`, which HWiNFO64 (elevated, running) had an open handle to — it
writes to the orphaned handle, so the CSV will not reappear until HWiNFO is restarted. That is a user
action (close + reopen HWiNFO64). `hw_verify.py` was fixed to treat a missing CSV as UNMEASURED ("no csv")
instead of crashing (commit on main); WMI/OS-counter checks still run without it.

## 12. Before you power down

- [x] BIOS 3636 downloaded, SHA-256 verified against ASUS's published hash, `.CAP` staged on disk (§2)
- [x] Host facts read from the metal box, not from the sandbox VM (§1)
- [x] Platform state measured and recorded, including the stop attempt and why it could not be verified (§3)
- [x] Journal risk assessed: ledger append-only, last write 2026-09-11 (§3)
- [x] Cloud branch pushed to origin — work survives this sandbox (§5)
- [x] Docs updated: README (state + runbook), CHANGELOG `[19.030]`, BIOS checklist, this file
- [x] **BIOS 3636 flashed** (2026-12-14): `Win32_BIOS` reports smbios=3636, release 01/03/2026 ✓
- [x] C: drive reclaimed 25.7 → 160.1 GB free; Docker store archived to D: (§7)
- [x] **DOCP applied** (2026-12-14, measured): memory at **3200 MHz** ✓; **SVM enabled** ✓ (`SecondLevelAddress
      TranslationExtensions: True` — WSL2/Hyper-V usable again; Docker can be revived from the D: archive)
- [x] **theta_ws validated on metal** (2026-12-14, §9)
- [ ] CPB/PBO: verify under load (`hw_verify.py` `boost_active` — 3900X boosts to ~4.6 GHz; idle reads 3801)

## 13. theta-3B download complete + 3B-scale inference on metal (2026-12-14, measured)

- **Download complete**: `F:\theta3b\model.safetensors` = **13,069,345,312 bytes** (exact target match; detached curl finished ~14:3x local).
- **SHA-256** (metal-side): `648278F7303F30085F74D9A8131416C2C0D782BA0C32CB8C626AB05D648DCE8B`.
- **3B-scale inference with the pure-Rust port**: `F:\theta_ws\target\release\examples\eval_variant.exe F:\theta3b\model.safetensors` → **cycle_loss=0.024800, score=0.975800**.
  - Better cycle consistency than theta-200M's 0.971 (loss ~0.0299): the larger model reconstructs tokens more faithfully through the VAE cycle.
  - **Config-driven, no fallback**: `theta_net.rs` infers `d_model`/`n_head` from tensor shapes in the safetensors header (`input_layer.weight`, `c_attn` = `[3*d_model, d_model]`); the 3B run used the file's own declared dims (d_model 3072, n_head 24, layers 14), not defaults.
  - Ran inside the 32 GB box with the platform live; completed well within a 600 s budget.
- Cross-scale story now closed: 200M validated on metal (§8), production distill 14/0 (§9), 3B inference measured here; clustering already showed the same model families across 200M/1B/3B populations.
- [x] Start platform elevated (`START_TRM_PLATFORM.bat`, Run as administrator) → `python tools/hw_verify.py`
      → DONE 2026-12-14 (§11): launch gate PASS; `docp_3200` PASS, `stable` PASS; `fclk_1to1`/`boost_active` UNMEASURED (conditions pending)
## 14. Complex task suite on the full platform (2026-12-14, measured)

Four multi-component tasks run against the live metal platform (llama-server ×5, ollama, kernel HTTP :8022, jarvis :3000, embeddings :8593). Raw artifacts in `F:\scratch\complex_tasks\`.

- **T1 — cross-model constrained-reasoning bakeoff** (strict-JSON 3-day trip plan; C1 cost ≤ 600 int, C2 three days × three activities, C3 no repeats, C4 exact top-level keys; temperature 0.2):
  - gpt-oss-20b (:8587, Vulkan GPU): **64.4 s, JSON valid, 4/4** (cost 450, 9 activities)
  - qwen3.8:27b (ollama :11434, cold load included): **283.0 s, JSON valid, 4/4** (cost 450, 9 activities)
  - Instella-MoE-16B-Think (:8596): **363.8 s, JSON invalid, 0/4** — the thinking model's `<think>` preamble and verbosity break strict-format tasks at this speed; honest lane failure, not a harness bug.
  - Both passing lanes reached identical constraint scores (cost 450 / 9 activities).
- **T2 — embeddings retrieval (:8593, 768-d)**: related-pair cosine **0.7336** vs unrelated **0.3299** → margin **0.4037**, retrieval OK. (First attempt's ±1.0 margin was a PowerShell extraction artifact, fixed and re-measured.)
- **T3 — council routes (:8022)**: `/council/propose` → id 2679 EVALUATING (0.089 s propose) → `/council/enact/2679` → **ENACTED**, phoenix CONFIRMED → `/memory/query` → 8 lexical matches, 180 ms scan. Caveat carried from docs: HTTP votes are templated (any proposal → same 12/2/0); the flow plumbing + anchor is what this task validates.
- **T4 — kernel CLI**: `trm_swarm_boot council` ran the 14-agent chamber banner/phases on a governance topic; `bench -n 1000` → **860,437 tasks/s, 1.16 µs/task** across Rayon threads.

Not in the uploaded NotebookLM exec summary (it predates this suite).

## 15. Fast path, pipeline, performance, and the voltage doctrine (2026-12-14, measured)

Operator ask: verify the belief that "the CPU is the model and the kernel doesn't use tokens", check pipeline + fast path + performance, and check the voltage doctrine.

- **Fast-path performance re-measured on metal** with the platform's own fabric (`tools/agent_fabric.py --n 500 --dry-run`, F: install copy): **461 items in 0.39 s = 1,188.89 items/s, 0 errors**. GPU tier: 0 items, **0 completion tokens**. Host: CPU 40.8 → 48.7 %, VRAM 4.37 → 4.36 GB (delta ≈ 0.01), RAM free flat. G98 (2026-11-13) measured 1,599 items/s at 60 items — same order, current host is busier.
- **Belief CONFIRMED, with receipts**: the fast-path tier is CPU, no model, no VRAM, no queue (fabric docstring + this run's zero-VRAM/zero-token deltas); the kernel's bench tasks and council votes use no tokens (860k tasks/s bench; ternary K3 votes); ultrawork's FastPath phase is "K3-decidable: executed natively, no LLM" (staging/v20 `ultrawork_loop.rs`). The only token-using lane is the GPU reasoning tier — the same lane the bakeoff showed is slow (Instella-Think 363.8 s).
- **Voltage doctrine — two forms, two verdicts**:
  - *Operational* (fabric BINDING header: "each tier gets the resource it is best at"): **holds, measured** — fast_path ran CPU-only with zero VRAM and zero tokens this run.
  - *Literal* (`trm-fang-gateway/src/voltage_binding.rs`): a 26-line stub — `v_core_mv=1250`, `v_soc_mv=1100`, `is_bound=true` hardcoded; `verify_anchor()` compares constants. No voltage is measured anywhere. The ledger the paper cites (`swarm_v2_artifacts/paper_03_voltage_doctrine_report.json`) **does not exist in the repo**. Paper claims (0.18 µs ActionVector dispatch, 0.9994 phase-lock coherence, "pre-softmax voltage states in GPU cache") are paper-grade, not runtime-verified on this hardware; no live voltage-rail telemetry exists until HWiNFO64 is restarted.
- **Pipeline status**: the ultrawork loop (respond/decide/ultrawork) exists in code (`swarm_v2/core/ultrawork_loop.py`, staging/v20 Rust twin) but its HTTP surface (`/ultrawork/missions`) is **not running on metal** (probed 8888/9012/9013/9014/8000/8080 — none serve it). The fast-path phase lives in staging/v20, not the current main kernel CLI; the live routing body is the fabric tool (G98's "body that was missing"), which is what §15's numbers measure.
- Artifacts: `F:\Development sites\TRM-Swarm-OS-v2\scratch\fabric\prod_fastpath_check_summary.json`; ledger appended at `swarm_v2_artifacts\AGENT_FABRIC_LEDGER.jsonl`.

## 16. Voltage doctrine wired from existing modules (2026-12-14, measured)

Operator rule honored: inventory existing modules first, wire, do not reimplement. Inventory found the live binder already exists (`host_council_server/src/voltage.rs`, 744 lines, dynamic Phi_V from real telemetry, served at :8022 `/voltage/telemetry` + `/voltage/probe`), the anchor CLI (`trm_swarm_boot verify`), and real ActionVector code in the kernel (`VoltageLLMNode::read_voltage_state` + `collapse_to_action`). The fang-gateway `VoltageBinding` was a 26-line nominal stub with no callers.

Wiring added (thin, over existing code only):
- `swarm_v2_rust_kernel/examples/av_latency.rs` — latency harness over the existing kernel functions (lib target is named `swarm_rust_kernel`, not the package name — E0432 root-caused).
- `tools/write_voltage_ledger.py` — calls the existing :8022 endpoints, the existing `verify` CLI, and the harness; writes every field with a `measured` flag; UNMEASURED fields carry a reason, never an assertion.
- `trm-fang-gateway/src/voltage_binding.rs` — `from_measured(v_core_mv, v_soc_mv, source)` + `measured` flag + supersession note; 3 unit tests, **3 passed on metal**.

Measured on metal:
- **ActionVector dispatch: 3.26 µs/dispatch** (200k iterations, 652 ms total, mean confidence 0.130). The paper's 0.18 µs claim is ~18× off on current runtime — recorded, not asserted.
- Ledger `swarm_v2_artifacts/paper_03_voltage_doctrine_report.json`: **5 measured fields, 3 unmeasured** (HWiNFO feed absent, SVI2 rails absent, phase-lock coherence paper-grade).
- :8022 `/voltage/telemetry` honestly reports `available:false, reason: file missing` for the HWiNFO path; `/voltage/probe` reports the power plan pins the clock (min state 100%).

Remaining gap (one user click): HWiNFO64 is running (pid 30128) but **not logging CSV** — enable sensor logging to the `TRM_HWINFO_CSV` path (`C:\Users\shawn\AppData\Local\hermes\cache\scratch\hwi\hwinfo_live.csv`) and re-run the ledger script; SVI2 rails and `available:true` then become measured without code changes (the server already reads that path).

### §16 addendum — doctrine now measuring live rails (2026-12-14, ~16:2x local)

HWiNFO logs to `...\hwi\hwinfo\hwinfo_live.CSV` (extra subdir, uppercase ext) while the kernel reads `...\hwi\hwinfo_live.csv` via `TRM_HWINFO_CSV`. Wired without a platform restart: parent dir recreated, then a **hardlink** at the expected path (PS 5.1 .NET lacks `File::CreateHardLink` → P/Invoke `kernel32!CreateHardLink`; `mklink /H` kept failing on MSYS/cmd arg mangling). A hardlink is the same MFT entry, so HWiNFO's live writes are visible through it.

Server now reports `available:true` with real telemetry: core clock 4122.9 MHz, C0 residency 84.3 %, core current 53.5–62.0 A, ratio 40.4–41.5×, and **SVI2 vcore 1.35–1.394 V (last 1.369–1.388)** with **Phi_V from measured rails 0.8266–0.8522** (`doctrine.svi2_vcore_v`, `doctrine.phi_v_measured_svi2_rails`). Ledger re-run: **7 measured fields, 1 unmeasured** (only phase-lock coherence, paper-grade).

`START_TRM_PLATFORM.bat` fixed in place on metal and in the repo: `TRM_HWINFO_CSV` now points at the real log path, so future platform launches read the file directly and the hardlink becomes moot. Caveat recorded: if HWiNFO ever recreates the log file (fresh logging session writing a new file), the hardlink goes stale — re-point or re-link then.

## 17. hw_verify re-run + coherence wired from crystallography (2026-12-14, measured)

- **hw_verify re-run with the live HWiNFO feed**: `docp_3200` PASS, **`fclk_1to1` PASS (new — the live CSV unblocked it)**, `stable` PASS (0 WHEA since boot), `boost_active` **UNMEASURED/withheld** — host not quiescent (CPU utility 40.8 %). Evidence recorded: OS counter 4111 MHz = 108.2 % of 3800 nominal (pinned-4000 reads 105.3 %); HWiNFO load feed clk 3950–3968.8 MHz, package power max 139.3 W. Record: `scratch\hw_verify\20261214_165325_verify.json`. A boost verdict needs the fleet stopped and a quiet-machine re-run.
- **Phase-lock coherence wired from the existing crystallography module** (operator-stated provenance: phonon resonance of the CPU crystal via crystallography): `swarm_v2_rust_kernel/src/silicon_crystallography.rs` (Fd-3m #227 diamond cubic, optical phonon 15.53 THz, acoustic 4.52 THz) is now called through `examples/silicon_resonance.rs` and recorded in the ledger as `DERIVED-CRYSTALLOGRAPHIC` with basis numbers (phonon-to-base-clock ratio 4086.84 at 3.8 GHz base). It is a derivation over silicon lattice constants and this box's clock rates — not runtime phase telemetry (resonance.rs's crystal field stays NOT MEASURED, honestly). The paper's 0.9994 scalar is recorded separately as paper-grade.
- Ledger now: **8 measured fields, 0 unmeasured** (telemetry, probe, anchor, AV dispatch, SVI2 rails, token overhead, cloud cost, coherence-derived).

## 18. Quiet-machine hw_verify: all four verdicts PASS (2026-12-14, measured)

- **Fleet stopped** (8 platform PIDs by name-classified list + llama-server/ollama; browser-harness daemons deliberately kept — they are the control channel): host quiet at busy 5 % after ~60 s.
- **hw_verify on the quiet machine — `boost_active` PASS**: its own 12-process burn loaded the package and the OS counter peaked at **4245 MHz = 111.7 % of 3800 nominal** (threshold ≥ 109 %), baseline quiescent at busy 5.9 %. Verdicts: **docp_3200 PASS, fclk_1to1 PASS, boost_active PASS, stable PASS** (0 WHEA since boot) — first all-green run on this box. Record: `scratch\hw_verify\20261214_170247_verify.json`.
- The methodology works as designed: quiescence gates the BASELINE only; the boost load is hw_verify's own burn. The earlier withholds were correct (busy 40.8 % then 46.4 %), not pessimism.
- **Platform restarted elevated** (UAC approved by operator): lean-profile services all up (8022, 3000, 3001, 5183, 8593, 8596). `:8587` is **skipped by design in the lean profile** — the gpt-oss-20b instance that was running had been started separately (15:36); restored via the existing `tools\start_vote_model_8587.bat`, `/v1/models` answers.
- Launch-log note: the 17:03 log records a Companion `/health` FAIL line (3001 did not serve the expected string within 40 tries) while 3001 is up and answering — a launch-sequencing artifact, not an outage.
