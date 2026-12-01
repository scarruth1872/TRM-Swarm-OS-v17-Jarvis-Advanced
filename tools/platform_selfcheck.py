#!/usr/bin/env python3
"""platform_selfcheck.py — does the platform's self-description match reality?

`module_registry.json` claims 179 kernel modules, 192 platform modules and a summary. Article 119 already records that
an earlier version of this claim did not hold. This tool re-derives the truth from disk and from the running service
and classifies every claim:

  VERIFIED      file exists AND is declared (`mod X;`) in the crate root that owns it
  FILE_ONLY     file exists but is never declared -> never compiled, never invoked
  MISSING       the claimed source path does not exist
  UNKNOWN       the check itself could not be completed (never reported as a pass)

No adjectives, no percentages that cannot fail. Every count is printed beside the number that produced it.
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(r"F:/Development sites/TRM-Swarm-OS-v2")
KERNEL_SRC = ROOT / "trm_uefi_kernel" / "src"
HOST_SRC = ROOT / "trm_uefi_kernel" / "host_council_server" / "src"
PLATFORM_SRC = ROOT / "swarm_v2" / "core"


def crate_roots():
    """EVERY crate root under the kernel tree. Scanning only main/lib of two crates overstates orphans: a module
    declared in host_tranche/src/main.rs is compiled and invoked even though host_council_server never names it."""
    roots = []
    for p in (ROOT / "trm_uefi_kernel").rglob("*"):
        if p.name in ("main.rs", "lib.rs") and p.parent.name == "src":
            if any(part in ("target", "vendor", "scratch") for part in p.parts):
                continue
            roots.append(p)
    return sorted(set(roots))


def declared_names():
    """Every `mod X;` in any crate root the platform actually compiles."""
    out = {}
    for r in crate_roots():
        txt = r.read_text(encoding="utf-8", errors="replace")
        for name in re.findall(r"^\s*(?:pub )?mod ([a-z_0-9]+);", txt, re.M):
            out.setdefault(name, []).append(str(r.relative_to(ROOT)))
    return out


def all_rs_crates():
    """Every crate directory that holds a main.rs or lib.rs, so a module is looked for where it can actually live."""
    crates = {}
    for root in (ROOT / "trm_uefi_kernel").rglob("Cargo.toml"):
        if "target" in root.parts or "vendor" in root.parts or "scratch" in root.parts:
            continue
        srcdir = root.parent / "src"
        if srcdir.is_dir():
            key = root.parent.relative_to(ROOT).as_posix()  # posix keys: the report is read, not executed
            crates[key] = srcdir
    return crates


def resolve_kernel(name):
    """kernel:X.rs -> the file, preferring the live host crate, then the kernel crate, then anything outside scratch."""
    fn = f"{name}.rs"
    for d in (HOST_SRC, KERNEL_SRC):
        p = d / fn
        if p.exists():
            return p
    hits = [p for p in (ROOT / "trm_uefi_kernel").rglob(fn) if "target" not in p.parts]
    return hits[0] if hits else None


def resolve_platform(name):
    for d in (PLATFORM_SRC, ROOT / "swarm_v2", ROOT):
        p = d / f"{name}.py"
        if p.exists():
            return p
    hits = [p for p in (ROOT / "swarm_v2").rglob(f"{name}.py") if "__pycache__" not in p.parts]
    return hits[0] if hits else None


def http(path, timeout=4):
    try:
        out = subprocess.run(["curl", "-s", "-m", str(timeout), "-o", "/dev/null", "-w", "%{http_code}",
                              f"http://127.0.0.1:8022{path}"], capture_output=True, text=True)
        return out.stdout.strip()
    except Exception:
        return "ERR"


def main():
    reg = json.load(open(ROOT / "module_registry.json"))
    decl = declared_names()
    crates = all_rs_crates()

    # ---- kernel modules: claimed directory entries, checked against disk AND against the mod graph ----
    kstats = {"VERIFIED": 0, "FILE_ONLY": 0, "MISSING": 0, "UNKNOWN": 0}
    kernel_rows = []
    for m in reg.get("kernel_modules", []):
        name = m.get("name")
        p = resolve_kernel(name)
        if p is None:
            kstats["MISSING"] += 1
            kernel_rows.append({"module": name, "status": "MISSING", "why": "no .rs file by that name"})
            continue
        owner = next((c for c, d in crates.items() if p.parent == d), None)
        is_declared = name in decl
        status = "VERIFIED" if is_declared else "FILE_ONLY"
        kstats[status] += 1
        kernel_rows.append({"module": name, "status": status, "file": str(p.relative_to(ROOT)),
                            "crate": owner, "declared_in": decl.get(name, []),
                            "why": "" if is_declared else "file exists but no `mod` declaration compiles it"})

    # ---- platform modules ----
    pstats = {"VERIFIED": 0, "FILE_ONLY": 0, "MISSING": 0, "UNKNOWN": 0}
    platform_rows = []
    src_text = "\n".join(p.read_text(encoding="utf-8", errors="replace")
                         for p in PLATFORM_SRC.glob("*.py")) if PLATFORM_SRC.is_dir() else ""
    for m in reg.get("platform_modules", []):
        name = m.get("name")
        p = resolve_platform(name)
        if p is None:
            pstats["MISSING"] += 1
            platform_rows.append({"module": name, "status": "MISSING"})
            continue
        referenced = re.search(rf"(?:from\s+\.{re.escape(name)}\s+import|import\s+{re.escape(name)}\b|"
                               rf"from\s+[\w.]*{re.escape(name)}\s+import)", src_text) is not None
        status = "VERIFIED" if referenced else "FILE_ONLY"
        pstats[status] += 1
        platform_rows.append({"module": name, "status": status, "file": str(p.relative_to(ROOT)),
                              "why": "" if referenced else "no import of it anywhere in swarm_v2/core"})

    # ---- live truth per crate: files on disk vs modules the compiler sees ----
    all_decl = declared_names()
    live = {}
    for crate, srcdir in crates.items():
        files = sorted(p.stem for p in srcdir.glob("*.rs") if p.stem not in ("main", "lib"))
        # per-crate: what THIS crate's own root declares (its files must be named there to compile)
        own_roots = [srcdir / "main.rs", srcdir / "lib.rs"]
        own = set()
        for r in own_roots:
            if r.exists():
                own |= set(re.findall(r"^\s*(?:pub )?mod ([a-z_0-9]+);",
                                      r.read_text(encoding="utf-8", errors="replace"), re.M))
        live[crate] = {"files_on_disk": len(files),
                       "declared_in_own_root": len([f for f in files if f in own]),
                       "orphans_in_own_root": sorted(f for f in files if f not in own),
                       "orphans_declared_elsewhere": sorted(f for f in files if f not in own and f in all_decl)}

    # ---- routes the binary actually serves vs the ones this session has used ----
    main_rs = (HOST_SRC / "main.rs").read_text(encoding="utf-8", errors="replace")
    routes = sorted(set(re.findall(r'url(?:\.starts_with|==)\s*\(?\s*"(/[a-z0-9_/]+)"', main_rs)))
    probes = {p: http(p) for p in ["/health", "/council/status", "/system", "/gpu/compute/status"]}

    # ---- artifacts the platform depends on ----
    artifacts = {}
    for rel, label in [("scratch/wt_feat/assets/k3_heads.bin", "k3 gate blob (dense f32, 15 heads)"),
                       ("evidence/LITTLEBIT_FIXTURE_gate_l1e0.lbit2", "LBIT2 fixture (python-built)"),
                       ("evidence/LITTLEBIT_FIXTURE_gate_l1e0.rust.lbit2", "LBIT2 fixture (rust-built)"),
                       ("module_registry.json", "this registry")]:
        p = ROOT / rel
        artifacts[label] = {"path": rel, "exists": p.exists(), "bytes": p.stat().st_size if p.exists() else None}

    # ---- the modules added in this arc: does the platform's own registry know them? ----
    known = {m.get("name") for m in reg.get("kernel_modules", [])}
    new_mods = {}
    for rel in ["trm_uefi_kernel/tools/littlebit_parity", "trm_uefi_kernel/tools/littlebit_decompose",
                "trm_uefi_kernel/tools/gpu_ssm_parity"]:
        p = ROOT / rel
        new_mods[rel] = {"exists": p.exists(), "in_registry": p.name in known or rel.split("/")[-1] in known}

    out = {
        "generated": "2026-11-30",
        "registry_claims": {
            "kernel_modules": len(reg.get("kernel_modules", [])),
            "platform_modules": len(reg.get("platform_modules", [])),
            "summary_field": reg.get("summary"),
        },
        "kernel_check": kstats,
        "platform_check": pstats,
        "live": live,
        "routes": {"count_in_main_rs": len(routes), "sample": routes[:10], "probed": probes},
        "artifacts": artifacts,
        "new_modules": new_mods,
        "kernel_rows": kernel_rows,
        "platform_rows": platform_rows,
    }
    (ROOT / "evidence" / "PLATFORM_SELFCHECK.json").write_text(json.dumps(out, indent=1))

    # ---- report: every number beside its denominator ----
    kt = len(reg.get("kernel_modules", []))
    pt = len(reg.get("platform_modules", []))
    print(f"REGISTRY CLAIMS   kernel {kt}   platform {pt}   summary {reg.get('summary')}")
    print(f"KERNEL CHECK      VERIFIED {kstats['VERIFIED']}/{kt}   FILE_ONLY {kstats['FILE_ONLY']}   "
          f"MISSING {kstats['MISSING']}   UNKNOWN {kstats['UNKNOWN']}")
    print(f"PLATFORM CHECK    VERIFIED {pstats['VERIFIED']}/{pt}   FILE_ONLY {pstats['FILE_ONLY']}   "
          f"MISSING {pstats['MISSING']}")
    print("\nLIVE TRUTH (host_council_server):")
    tot_files = sum(v["files_on_disk"] for v in live.values())
    tot_orph = sum(len(v["orphans_in_own_root"]) for v in live.values())
    print(f"  crates scanned {len(live)}   module files on disk {tot_files}   "
          f"orphaned in their own crate root {tot_orph}")
    for crate, v in list(live.items())[:6]:
        print(f"    {crate:<46} files {v['files_on_disk']:>3}  orphans {len(v['orphans_in_own_root']):>3}"
              f"  (declared elsewhere: {len(v['orphans_declared_elsewhere'])})")
    print(f"\nROUTES in main.rs: {len(routes)}   probes: {probes}")
    print("ARTIFACTS:")
    for k, v in artifacts.items():
        print(f"  {k:<42} {'present ' + format(v['bytes'], ',') + ' B' if v['exists'] else 'ABSENT'}")
    print("MODULES ADDED THIS ARC (does the registry know them?):")
    for k, v in new_mods.items():
        print(f"  {k.split('/')[-1]:<22} exists {v['exists']}   in_registry {v['in_registry']}")
    # the failures are the point: print them
    bad_k = [r for r in kernel_rows if r["status"] != "VERIFIED"][:10]
    if bad_k:
        print(f"\nFIRST NON-VERIFIED KERNEL CLAIMS ({len([r for r in kernel_rows if r['status']!='VERIFIED'])} total):")
        for r in bad_k:
            print(f"  {r['module']:<34} {r['status']:<10} {r.get('why','')}")
    bad_p = [r for r in platform_rows if r["status"] != "VERIFIED"][:6]
    if bad_p:
        print(f"\nFIRST NON-VERIFIED PLATFORM CLAIMS ({len([r for r in platform_rows if r['status']!='VERIFIED'])} total):")
        for r in bad_p:
            print(f"  {r['module']:<34} {r['status']:<10} {r.get('why','')}")

    print("\nwrote evidence/PLATFORM_SELFCHECK.json")


if __name__ == "__main__":
    main()
