//! Silicon resonance harness — wires the EXISTING `silicon_crystallography`
//! module (build_unit_cell + compute_resonance) into the ledger, so the voltage
//! doctrine's phase-lock coherence field states its crystallographic basis with
//! real numbers instead of a paper scalar. No new physics: call the module.
//!
//! Usage: cargo run --release --example silicon_resonance [BASE_GHZ] [BOOST_GHZ]

use swarm_rust_kernel::silicon_crystallography::SiliconCrystallography;

fn main() {
    // This box: Ryzen 9 3900X nominal base 3.8 GHz / boost 4.6 GHz.
    let base: f64 = std::env::args().nth(1).and_then(|s| s.parse().ok()).unwrap_or(3.8);
    let boost: f64 = std::env::args().nth(2).and_then(|s| s.parse().ok()).unwrap_or(4.6);

    let cell = SiliconCrystallography::build_unit_cell();
    let m = SiliconCrystallography::compute_resonance(base, boost);

    println!("base_clock_ghz: {base}");
    println!("boost_clock_ghz: {boost}");
    println!("space_group: {} #{}", cell.space_group, cell.space_group_number);
    println!("lattice_a_angstrom: {:.4}", cell.lattice_a);
    println!("atoms: {}", cell.atoms.len());
    println!("optical_phonon_thz: {:.4}", m.optical_phonon_thz);
    println!("acoustic_phonon_thz: {:.4}", m.acoustic_phonon_thz);
    println!("phonon_to_base_clock_ratio: {:.6}", m.phonon_to_base_clock_ratio);
    println!("phonon_oscillations_per_cycle: {:.3}", m.phonon_oscillations_per_cycle);
    println!("sound_velocity_m_s: {:.0}", m.sound_velocity_m_s);
    println!("monad_anchor: {:#018X}", m.monad_anchor);
}
