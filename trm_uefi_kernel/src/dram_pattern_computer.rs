//! TRM Swarm OS - dram_pattern_computer (1:1 port of swarm_v2/core/dram_pattern_computer.py).
//!
//! WHY THIS FILE WAS REWRITTEN (2026-12-06)
//! Every function here returned `0 // TODO: complete 1:1 math`, and the constants were `DRAM_SPECS: u64 = 0` and
//! `RAM_ARCHITECTURES: u64 = 0` - the tables were empty too. That mattered beyond the stub count:
//! `trm_uefi_kernel/src/main.rs:3474-3476` calls three of these to paint the LCARS hardware line, so the kernel UI
//! was rendering `DRAM: rowbuf(128)=0` as if it were a computed figure.
//!
//! CONTRACT: the Python returns DICTS; these return the headline scalar each dict carries, because that is what the
//! callers consume and this crate is no_std + alloc with no JSON layer. Every remaining dict field survives as a
//! constant or a named helper. The tests below assert the Python's own measured output, not arithmetic redone by hand.

extern crate alloc;

/// Total DRAM cells: 32 GB x 1024^3 x 8 bits = 274,877,906,944. Was `0`.
pub const DRAM_SPECS: u64 = 274_877_906_944;
/// Number of combined RAM architectures the Python exposes (fpga, neural, stochastic, row_buffer, bulk_k3, rowhammer).
pub const RAM_ARCHITECTURES: u64 = 6;
/// Capacity in GB, as the Python dict records it.
pub const DRAM_CAPACITY_GB: u64 = 32;
/// Physical banks: 2 DIMM x 8 chips x 8 banks.
pub const DRAM_BANKS: u64 = 128;
/// Row buffer per bank, in bytes.
pub const DRAM_ROW_BUFFER_BYTES: u64 = 8192;
/// Row cycle time, ns.
pub const DRAM_ROW_CYCLE_NS: u64 = 45;
/// Sustained bandwidth, GB/s (DDR4-3200, 2 channels).
pub const DRAM_BANDWIDTH_GBPS: f64 = 51.2;
/// RowHammer threshold: activations before an adjacent bit flips.
pub const DRAM_ROWHAMMER_THRESHOLD: u64 = 100_000;
/// SRAM tier cells: L3 32 MB + GPU infinity cache 96 MB = 128 MB at 8 bits.
pub const SRAM_CELLS: u64 = 1_073_741_824;
/// Cells in one bank's row buffer: `row_buffer_bytes * 8`.
pub const CELLS_PER_BANK: u64 = DRAM_ROW_BUFFER_BYTES * 8;

/// Pathway 1 - row buffer pattern (deterministic). `total_cells = banks_to_use * cells_per_bank`.
///
/// Python: `{'name': 'Row Buffer Pattern (Deterministic)', 'access_time_ns': 45,
///           'use_case': 'FPGA-lite, small LUTs, agent state vectors'}`
pub fn pathway_row_buffer(banks_to_use: u64) -> u64 {
    banks_to_use.saturating_mul(CELLS_PER_BANK)
}

/// Pathway 2 - bulk K3 ternary fabric. Returns `total_cells`, the dict's headline figure.
///
/// Python: `usable_cells = cells * 0.85` (15% refresh overhead); `trits = usable_cells / 2`.
pub fn pathway_bulk_k3() -> u64 {
    DRAM_SPECS
}

/// Usable cells after the 15% refresh overhead (`cells * 0.85`).
pub fn bulk_k3_usable_cells() -> u64 {
    (DRAM_SPECS as f64 * 0.85) as u64
}

/// Ternary trits in the bulk fabric: 2 cells per trit.
pub fn bulk_k3_trits() -> u64 {
    bulk_k3_usable_cells() / 2
}

/// Pathway 3 - RowHammer probabilistic computing. Returns `activations_per_flip`.
pub fn pathway_rowhammer() -> u64 {
    DRAM_ROWHAMMER_THRESHOLD
}

/// FPGA-lite architecture: 6-input LUTs over the 128-bank row-buffer config.
pub fn ram_architecture_fpga() -> u64 {
    pathway_row_buffer(128) / 64
}

/// Neural architecture: `neurons = int(trits / 1024)`.
pub fn ram_architecture_neural() -> u64 {
    bulk_k3_trits() / 1024
}

/// Neural architecture synapses: the Python reports `synapses = int(trits)`.
pub fn ram_architecture_neural_synapses() -> u64 {
    bulk_k3_trits()
}

/// Boltzmann machine: one node per pair of cells across all bank row buffers.
pub fn ram_architecture_stochastic() -> u64 {
    DRAM_BANKS * DRAM_ROW_BUFFER_BYTES * 8 / 2
}

/// Total addressable cells across the hierarchy: DRAM + the 128 MB SRAM tier.
pub fn full_system_summary() -> u64 {
    DRAM_SPECS + SRAM_CELLS
}

#[cfg(test)]
mod tests {
    use super::*;

    // Expected values produced by running swarm_v2/core/dram_pattern_computer.py itself.
    #[test]
    fn matches_the_python_original() {
        assert_eq!(DRAM_SPECS, 274_877_906_944);
        assert_eq!(CELLS_PER_BANK, 65_536);
        assert_eq!(pathway_row_buffer(128), 8_388_608);
        assert_eq!(pathway_bulk_k3(), 274_877_906_944);
        assert_eq!(bulk_k3_usable_cells(), 233_646_220_902);
        assert_eq!(bulk_k3_trits(), 116_823_110_451);
        assert_eq!(pathway_rowhammer(), 100_000);
        assert_eq!(ram_architecture_fpga(), 131_072);
        assert_eq!(ram_architecture_neural(), 114_085_068);
        assert_eq!(ram_architecture_neural_synapses(), 116_823_110_451);
        assert_eq!(ram_architecture_stochastic(), 4_194_304);
        assert_eq!(full_system_summary(), 275_951_648_768);
    }

    #[test]
    fn no_pathway_still_returns_zero() {
        // Guards the exact defect this file had: functions claiming to compute that returned a constant 0.
        for v in [
            pathway_row_buffer(1),
            pathway_row_buffer(128),
            pathway_bulk_k3(),
            pathway_rowhammer(),
            ram_architecture_fpga(),
            ram_architecture_neural(),
            ram_architecture_stochastic(),
            full_system_summary(),
        ] {
            assert!(v > 0, "a pathway returned 0");
        }
    }
}
