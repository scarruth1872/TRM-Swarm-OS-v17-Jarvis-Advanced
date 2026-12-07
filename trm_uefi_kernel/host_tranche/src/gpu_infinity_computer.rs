//! TRM Swarm OS - gpu_infinity_computer (1:1 port of swarm_v2/core/gpu_infinity_computer.py).
//!
//! WHAT THIS MODULE IS — AND IS NOT. The reference audit is `docs/INFINITY-CACHE-CLAIM-AUDIT.md`
//! ("Infinity Cache as Ternary Compute Fabric"). Its verdict, which this port obeys:
//!
//!   * The GEOMETRY is real and defensible: the RX 6700 XT has 96 MiB of Infinity Cache
//!     (805,306,368 bits of SRAM, x6 transistors/cell = 4,831,838,208, /2 bits per trit =
//!     402,653,184 trits). Those four figures survive recomputation and are what this module returns.
//!   * The MECHANISM is not realizable: on RDNA 2 the Infinity Cache is a hardware-managed cache
//!     behind the L2 slices. There is no load/store path, no software-visible address space, no pin
//!     operation and no programmable coherence. "Writing bit patterns to cache lines" cannot be done:
//!     a program writes to an address and hardware decides residency. Compute happens in the CUs,
//!     never in the cache.
//!   * `S_BITCMP_B32` appears in this repository only as a string in comments (see the audit, §4).
//!     The GPU path this platform actually runs is Vulkan.
//!
//! Therefore: this module computes CELL COUNTS. It does not expose a throughput, and no caller may
//! present these numbers as a measured fabric performance. The Python's `throughput_tps` formula
//! (trits x 2.1e12 / 1e12) is deliberately NOT ported - it multiplies a trit count by a bandwidth
//! figure and calls the product ops/s.
//!
//! CORRECTIONS TO THE PYTHON, both measured:
//!   1. `compare_fabrics()['cpu']['cache']` said "32MB L3". Measured on this host
//!      (`Get-CimInstance Win32_Processor` L3CacheSize = 65536 KB): 64 MB total, 2 CCDs x 32 MB.
//!      The 32 is per-CCD, so the CPU row was 2x low. Same correction as sram_pattern_computer (G333).
//!   2. `gpu_pattern_cellular()` returned `(size_mb*1024*1024*8)//8`, which is the BYTE count of the
//!      cache (100,663,296), not the cell count of an 8192x8192 grid (67,108,864). The audit flagged
//!      exactly this reuse. This returns the grid truth, capped by the cache's actual cell capacity.

extern crate alloc;

/// Infinity Cache size, MiB (RX 6700 XT, Navi 22).
pub const INFINITY_CACHE_MB: u64 = 96;
/// SRAM cells (bits) in the Infinity Cache: 96 MiB x 8.
pub const IC_CELLS: u64 = 805_306_368;
/// Transistors at 6T per SRAM cell.
pub const IC_TRANSISTORS: u64 = IC_CELLS * 6; // 4,831,838,208
/// Ternary trits at 2 cells per trit.
pub const IC_K3_TRITS: u64 = IC_CELLS / 2; // 402,653,184
/// CPU L3 MEASURED on this host: 64 MiB total (2 CCDs x 32 MiB), not the 32 MiB the Python recorded.
pub const CPU_L3_MB: u64 = 64;
/// CPU L3 cells: 64 MiB x 8 = 536,870,912.
pub const CPU_L3_CELLS: u64 = CPU_L3_MB * 1024 * 1024 * 8;
/// Cellular-automaton grid edge in the source design (8192x8192).
pub const CA_GRID_EDGE: u64 = 8192;

/// Pathway 1 - FPGA-lite LUT count over `size_mb` of cache.
///
/// Python: `lines = (size_mb * 1024 * 1024) // 128` (one 7-input LUT per 128 B line), and
/// `total_luts = lines`. NOTE the Python docstring claims "8MB = 131K LUTs" while its own
/// arithmetic yields 8,388,608/128 = 65,536. The arithmetic is what a caller gets; the docstring
/// figure is not reproducible from it.
pub fn gpu_pattern_fpga(size_mb: u64) -> u64 {
    size_mb.saturating_mul(1024 * 1024) / 128
}

/// Pathway 2 - neurons over `size_mb` of cache (8 B per neuron, 16-bit weights x 4).
pub fn gpu_pattern_neural(size_mb: u64) -> u64 {
    size_mb.saturating_mul(1024 * 1024) / 8
}

/// Synapses for the neural pathway: 4-way connectivity.
pub fn gpu_pattern_neural_synapses(size_mb: u64) -> u64 {
    gpu_pattern_neural(size_mb).saturating_mul(4)
}

/// Pathway 3 - cellular automaton cells for an 8192x8192 grid, capped by the cache's cell capacity.
///
/// 8192^2 = 67,108,864 cells. The Python returned 100,663,296 here, which is the cache's BYTE count.
pub fn gpu_pattern_cellular(size_mb: u64) -> u64 {
    let grid = CA_GRID_EDGE * CA_GRID_EDGE;
    grid.min(size_mb.saturating_mul(1024 * 1024 * 8))
}

/// Pathway 4 - K3 ternary trits addressable in the full cache: 2 cells per trit.
pub fn gpu_pattern_k3_ternary() -> u64 {
    IC_K3_TRITS
}

/// Combined programmable SRAM cells: measured 64 MiB CPU L3 + 96 MiB Infinity Cache.
///
/// The Python reported "1.07B SRAM cells" from 32+96 MiB; at the measured 64 MiB the total is
/// 1,342,177,280. Returned as a cell count, not as a performance figure.
pub fn compare_fabrics() -> u64 {
    CPU_L3_CELLS + IC_CELLS
}

/// Arithmetic parity with the reference implementation, and the two corrections that keep this
/// port from republishing a refuted figure.
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn geometry_matches_the_reference_audit() {
        // docs/INFINITY-CACHE-CLAIM-AUDIT.md §1 recomputed all four of these as consistent.
        assert_eq!(IC_CELLS, 805_306_368);
        assert_eq!(IC_TRANSISTORS, 4_831_838_208);
        assert_eq!(IC_K3_TRITS, 402_653_184);
        assert_eq!(gpu_pattern_k3_ternary(), 402_653_184);
    }

    #[test]
    fn pathway_math_matches_the_python_arithmetic() {
        assert_eq!(gpu_pattern_fpga(8), 65_536); // not the docstring's 131K
        assert_eq!(gpu_pattern_neural(64), 8_388_608);
        assert_eq!(gpu_pattern_neural_synapses(64), 33_554_432);
        assert_eq!(gpu_pattern_cellular(96), 67_108_864); // 8192^2, not 100,663,296 (bytes)
    }

    #[test]
    fn cpu_row_uses_the_measured_l3() {
        // 32 MiB was per-CCD; the host reports 65,536 KB total.
        assert_eq!(CPU_L3_CELLS, 536_870_912);
        assert_eq!(compare_fabrics(), 1_342_177_280);
    }

    #[test]
    fn nothing_returns_zero() {
        for v in [
            gpu_pattern_fpga(1),
            gpu_pattern_fpga(8),
            gpu_pattern_neural(64),
            gpu_pattern_cellular(96),
            gpu_pattern_k3_ternary(),
            compare_fabrics(),
        ] {
            assert!(v > 0, "a pathway returned 0");
        }
    }
}
