//! The two crypto primitives the fabric modules need, behind one name so the same `fabric_dispatch.rs` and
//! `fabric_ledger.rs` compile on a node that does not carry `ofp_wire`.
//!
//! Desktop: this is a re-export of `ofp_wire` - nothing new is invented, and the secret still resolves
//! env-first then on-disk, failing closed.
//! Field laptop (v20): the same two functions built on that tree's `council_expiry::sha256_hex`, because v20 has
//! no `ofp_wire` at all.

pub use crate::ofp_wire::{federation_secret, hmac_sha256};
