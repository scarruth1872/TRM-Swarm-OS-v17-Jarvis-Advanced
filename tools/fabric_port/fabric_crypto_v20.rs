//! The two crypto primitives the fabric modules need, for a node that does not carry `ofp_wire`.
//!
//! v20 has no `ofp_wire` module at all, so `fabric_dispatch`/`fabric_ledger` cannot import it. This file is the
//! node-specific half of the port: the SAME two function names, built on this tree's own `council_expiry::sha256_hex`
//! so no new dependency enters Cargo.toml and no second SHA-256 implementation is invented.
//!
//! The `sha256_raw` test pins the borrowed primitive against the NIST vector for "abc", because a hash function that is
//! subtly wrong would make every envelope fail to verify and look like a key problem.

/// Raw 32-byte digest, decoded from this tree's hex implementation.
pub fn sha256_raw(data: &[u8]) -> [u8; 32] {
    let hex = crate::council_expiry::sha256_hex(data);
    let mut out = [0u8; 32];
    for (i, slot) in out.iter_mut().enumerate() {
        let pair = hex.get(i * 2..i * 2 + 2).unwrap_or("00");
        *slot = u8::from_str_radix(pair, 16).unwrap_or(0);
    }
    out
}

const HMAC_BLOCK: usize = 64;

pub fn hmac_sha256(key: &[u8], data: &[u8]) -> [u8; 32] {
    let mut block = [0u8; HMAC_BLOCK];
    if key.len() > HMAC_BLOCK {
        let h = sha256_raw(key);
        block[..32].copy_from_slice(&h);
    } else {
        block[..key.len()].copy_from_slice(key);
    }
    let mut ipad = [0x36u8; HMAC_BLOCK];
    let mut opad = [0x5cu8; HMAC_BLOCK];
    for i in 0..HMAC_BLOCK {
        ipad[i] ^= block[i];
        opad[i] ^= block[i];
    }
    let mut inner = Vec::with_capacity(HMAC_BLOCK + data.len());
    inner.extend_from_slice(&ipad);
    inner.extend_from_slice(data);
    let inner_hash = sha256_raw(&inner);
    let mut outer = Vec::with_capacity(HMAC_BLOCK + 32);
    outer.extend_from_slice(&opad);
    outer.extend_from_slice(&inner_hash);
    sha256_raw(&outer)
}

pub fn hex_encode(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        s.push(HEX[(b >> 4) as usize] as char);
        s.push(HEX[(b & 0x0f) as usize] as char);
    }
    s
}

/// Resolve the federation secret: env first, then the on-disk secret the launchers write.
/// Fails closed with an explicit error - a fabric signature must never fall back to a default key.
pub fn federation_secret() -> Result<String, String> {
    fn usable(s: &str) -> bool {
        s.trim().len() >= 32
    }
    if let Ok(v) = std::env::var("SWARM_FEDERATION_SECRET") {
        if usable(&v) {
            return Ok(v.trim().to_string());
        }
        return Err(format!("SWARM_FEDERATION_SECRET is {} chars; require at least 32", v.trim().len()));
    }
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        let path = std::path::Path::new(&local).join("hermes").join("swarm").join("federation_secret");
        match std::fs::read_to_string(&path) {
            Ok(raw) if usable(&raw) => return Ok(raw.trim().to_string()),
            Ok(raw) => {
                return Err(format!(
                    "secret file {} exists but is {} chars; require at least 32",
                    path.display(),
                    raw.trim().len()
                ))
            }
            Err(e) => return Err(format!("no SWARM_FEDERATION_SECRET and {} unreadable: {e}", path.display())),
        }
    }
    Err("federation secret unavailable (no SWARM_FEDERATION_SECRET, no LOCALAPPDATA)".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_borrowed_primitive_is_really_sha256() {
        // NIST vector: sha256("abc")
        assert_eq!(
            hex_encode(&sha256_raw(b"abc")),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn hmac_matches_the_rfc_4231_case_2_vector() {
        // RFC 4231 test case 2: key "Jefe", data "what do ya want for nothing?"
        let mac = hmac_sha256(b"Jefe", b"what do ya want for nothing?");
        assert_eq!(
            hex_encode(&mac),
            "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
        );
    }
}
