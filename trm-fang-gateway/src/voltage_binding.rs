// voltage_binding.rs — TRM Swarm OS v19.001 "Sovereign"
// Physical Hardware Voltage & Monad Anchor Binding
//
// SUPERSESSION NOTE (measured 2026-12-14): the LIVE voltage binder is
// trm_uefi_kernel/host_council_server/src/voltage.rs (dynamic Phi_V from real
// telemetry, served at :8022 /voltage/telemetry and /voltage/probe). This module
// is the nominal anchor-binding surface. `new()` keeps the nominal constants as a
// fallback; `from_measured` takes rails read from that live binder so a binding can
// state which rails it was taken under instead of asserting constants.

pub const MONAD_ANCHOR: u64 = 0x4D4F4E4144000001;

pub struct VoltageBinding {
    pub monad_anchor: u64,
    pub v_core_mv: u32,
    pub v_soc_mv: u32,
    pub is_bound: bool,
    /// True only when the rails came from a measurement (live binder / HWiNFO feed),
    /// never from the nominal fallback constants.
    pub measured: bool,
    pub source: String,
}

impl VoltageBinding {
    pub fn new() -> Self {
        VoltageBinding {
            monad_anchor: MONAD_ANCHOR,
            v_core_mv: 1250,
            v_soc_mv: 1100,
            is_bound: true,
            measured: false,
            source: "nominal_constants".to_string(),
        }
    }

    /// Wire measured rails in (mV). `measured` stays false-free only if the caller
    /// supplies real readings; an empty source is treated as nominal.
    pub fn from_measured(v_core_mv: u32, v_soc_mv: u32, source: &str) -> Self {
        let real = !source.trim().is_empty();
        VoltageBinding {
            monad_anchor: MONAD_ANCHOR,
            v_core_mv,
            v_soc_mv,
            is_bound: true,
            measured: real,
            source: source.to_string(),
        }
    }

    pub fn verify_anchor(&self) -> bool {
        self.monad_anchor == MONAD_ANCHOR && self.is_bound
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nominal_fallback_is_marked_unmeasured() {
        let b = VoltageBinding::new();
        assert!(b.verify_anchor());
        assert!(!b.measured);
    }

    #[test]
    fn measured_binding_carries_source() {
        let b = VoltageBinding::from_measured(1260, 1105, "hwinfo_svi2");
        assert!(b.verify_anchor());
        assert!(b.measured);
        assert_eq!(b.v_core_mv, 1260);
    }

    #[test]
    fn empty_source_falls_back_to_nominal_flag() {
        let b = VoltageBinding::from_measured(1250, 1100, "  ");
        assert!(!b.measured);
    }
}
