//! Minimal zero-dependency safetensors reader (F32, F16, BF16).
//! Enough to load Theta checkpoints and any HF model exported as safetensors.

use std::collections::BTreeMap;

/// A tensor: shape + row-major f32 data.
#[derive(Debug, Clone)]
pub struct Tensor {
    pub shape: Vec<usize>,
    pub data: Vec<f32>,
}

impl Tensor {
    pub fn numel(&self) -> usize {
        self.data.len()
    }
    pub fn ndim(&self) -> usize {
        self.shape.len()
    }
}

/// Read a safetensors file into a name -> Tensor map.
pub fn read_safetensors(path: &str) -> Result<BTreeMap<String, Tensor>, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    // Header: u64 LE length, then JSON object.
    if bytes.len() < 8 {
        return Err("file too small for safetensors header".into());
    }
    let hlen = u64::from_le_bytes(bytes[0..8].try_into().unwrap()) as usize;
    if 8 + hlen > bytes.len() {
        return Err("header length out of bounds".into());
    }
    let header = std::str::from_utf8(&bytes[8..8 + hlen]).map_err(|e| e.to_string())?;
    let meta = parse_header(header)?;
    let data = &bytes[8 + hlen..];

    let mut out = BTreeMap::new();
    for (name, (dtype, shape, off, end)) in meta {
        if name.starts_with("__") {
            continue; // e.g. __metadata__
        }
        let start = off as usize;
        let stop = end as usize;
        if stop > data.len() || start > stop {
            return Err(format!("tensor {name}: bad data offsets"));
        }
        let raw = &data[start..stop];
        let tensor = match dtype.as_str() {
            "F32" => Tensor {
                shape,
                data: raw
                    .chunks_exact(4)
                    .map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]]))
                    .collect(),
            },
            "F16" => Tensor {
                shape,
                data: raw
                    .chunks_exact(2)
                    .map(|c| f16_to_f32(u16::from_le_bytes([c[0], c[1]])))
                    .collect(),
            },
            "BF16" => Tensor {
                shape,
                data: raw
                    .chunks_exact(2)
                    .map(|c| {
                        let bits = u32::from(c[1] as u32) << 8 | c[0] as u32;
                        f32::from_bits(bits << 16)
                    })
                    .collect(),
            },
            other => return Err(format!("tensor {name}: unsupported dtype {other}")),
        };
        out.insert(name, tensor);
    }
    Ok(out)
}

/// Write tensors as an F32 safetensors file (sorted by name, like HF).
pub fn write_safetensors(path: &str, tensors: &BTreeMap<String, Tensor>) -> Result<(), String> {
    let mut header_items: Vec<String> = Vec::new();
    let mut blobs: Vec<Vec<u8>> = Vec::new();
    let mut offset = 0u64;
    for (name, t) in tensors {
        let raw: Vec<u8> = t
            .data
            .iter()
            .flat_map(|x| x.to_le_bytes())
            .collect();
        let shape: Vec<String> = t.shape.iter().map(|d| d.to_string()).collect();
        header_items.push(format!(
            "\"{name}\":{{\"dtype\":\"F32\",\"shape\":[{}],\"data_offsets\":[{},{}]}}",
            shape.join(","),
            offset,
            offset + raw.len() as u64
        ));
        blobs.push(raw);
        offset += blobs.last().unwrap().len() as u64;
    }
    let header = format!("{{{}}}", header_items.join(","));
    let mut out: Vec<u8> = Vec::with_capacity(8 + header.len() + offset as usize);
    out.extend_from_slice(&(header.len() as u64).to_le_bytes());
    out.extend_from_slice(header.as_bytes());
    for b in blobs {
        out.extend_from_slice(&b);
    }
    std::fs::write(path, &out).map_err(|e| format!("{path}: {e}"))
}

fn f16_to_f32(h: u16) -> f32 {
    let sign = ((h >> 15) & 1) as u32;
    let exp = ((h >> 10) & 0x1F) as u32;
    let mant = (h & 0x3FF) as u32;
    let bits = match exp {
        0 => {
            if mant == 0 {
                sign << 31
            } else {
                // Subnormal half -> normalize into f32.
                let mut m = mant;
                let mut e: i32 = -1;
                while m & 0x400 == 0 {
                    m <<= 1;
                    e -= 1;
                }
                let exp32 = (127 + e - 1) as u32;
                (sign << 31) | (exp32 << 23) | ((m & 0x3FF) << 13)
            }
        }
        0x1F => (sign << 31) | 0x7F80_0000 | (mant << 13),
        _ => (sign << 31) | ((exp + 112) << 23) | (mant << 13),
    };
    f32::from_bits(bits)
}

/// Tiny targeted parser for the safetensors header schema:
/// `{ "name": {"dtype": "...", "shape": [...], "data_offsets": [a, b]}, ... }`
fn parse_header(json: &str) -> Result<Vec<(String, (String, Vec<usize>, u64, u64))>, String> {
    let b = json.as_bytes();
    let mut i = 0usize;
    fn skip_ws(b: &[u8], i: &mut usize) {
        while *i < b.len() && (b[*i] as char).is_ascii_whitespace() {
            *i += 1;
        }
    }
    fn parse_string(b: &[u8], i: &mut usize) -> Result<String, String> {
        skip_ws(b, i);
        if *i >= b.len() || b[*i] != b'"' {
            return Err(format!("expected string at {i}"));
        }
        *i += 1;
        let start = *i;
        while *i < b.len() && b[*i] != b'"' {
            *i += 1;
        }
        let s = std::str::from_utf8(&b[start..*i]).map_err(|e| e.to_string())?.to_string();
        *i += 1;
        Ok(s)
    }
    fn parse_u64(b: &[u8], i: &mut usize) -> Result<u64, String> {
        skip_ws(b, i);
        let start = *i;
        while *i < b.len() && b[*i].is_ascii_digit() {
            *i += 1;
        }
        std::str::from_utf8(&b[start..*i])
            .map_err(|e| e.to_string())?
            .parse::<u64>()
            .map_err(|e: std::num::ParseIntError| e.to_string())
    }

    let mut out = Vec::new();
    skip_ws(b, &mut i);
    if i >= b.len() || b[i] != b'{' {
        return Err("header is not a JSON object".into());
    }
    i += 1;
    loop {
        skip_ws(b, &mut i);
        if i < b.len() && b[i] == b'}' {
            break;
        }
        let name = parse_string(b, &mut i)?;
        skip_ws(b, &mut i);
        if i >= b.len() || b[i] != b':' {
            return Err("expected ':'".into());
        }
        i += 1;
        skip_ws(b, &mut i);
        if i >= b.len() || b[i] != b'{' {
            return Err("expected value object".into());
        }
        i += 1;
        let mut dtype = String::new();
        let mut shape: Vec<usize> = Vec::new();
        let mut offs: [u64; 2] = [0, 0];
        loop {
            skip_ws(b, &mut i);
            if i < b.len() && b[i] == b'}' {
                i += 1;
                break;
            }
            let key = parse_string(b, &mut i)?;
            skip_ws(b, &mut i);
            if i >= b.len() || b[i] != b':' {
                return Err("expected ':'".into());
            }
            i += 1;
            skip_ws(b, &mut i);
            match key.as_str() {
                "dtype" => dtype = parse_string(b, &mut i)?,
                "shape" => {
                    if b[i] != b'[' {
                        return Err("shape is not an array".into());
                    }
                    i += 1;
                    loop {
                        skip_ws(b, &mut i);
                        if i < b.len() && b[i] == b']' {
                            i += 1;
                            break;
                        }
                        shape.push(parse_u64(b, &mut i)? as usize);
                        skip_ws(b, &mut i);
                        if i < b.len() && b[i] == b',' {
                            i += 1;
                        }
                    }
                }
                "data_offsets" => {
                    if b[i] != b'[' {
                        return Err("data_offsets is not an array".into());
                    }
                    i += 1;
                    offs[0] = parse_u64(b, &mut i)?;
                    skip_ws(b, &mut i);
                    if i < b.len() && b[i] == b',' {
                        i += 1;
                    }
                    offs[1] = parse_u64(b, &mut i)?;
                    skip_ws(b, &mut i);
                    if i < b.len() && b[i] == b']' {
                        i += 1;
                    }
                }
                _ => {
                    // Skip unknown field values (string or array).
                    if b[i] == b'"' {
                        let _ = parse_string(b, &mut i)?;
                    } else if b[i] == b'[' {
                        let mut depth = 0;
                        loop {
                            if b[i] == b'[' {
                                depth += 1;
                            } else if b[i] == b']' {
                                depth -= 1;
                            }
                            i += 1;
                            if depth == 0 {
                                break;
                            }
                        }
                    } else {
                        return Err(format!("unknown field {key} with non-array value"));
                    }
                }
            }
            skip_ws(b, &mut i);
            if i < b.len() && b[i] == b',' {
                i += 1;
            }
        }
        out.push((name, (dtype, shape, offs[0], offs[1])));
        skip_ws(b, &mut i);
        if i < b.len() && b[i] == b',' {
            i += 1;
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn f16_decoding() {
        // 1.0 = 0x3C00, -2.0 = 0xC000, 0.5 = 0x3800
        assert_eq!(f16_to_f32(0x3C00), 1.0);
        assert_eq!(f16_to_f32(0xC000), -2.0);
        assert_eq!(f16_to_f32(0x3800), 0.5);
        assert_eq!(f16_to_f32(0x0000), 0.0);
    }

    #[test]
    fn write_read_roundtrip() {
        let mut m = BTreeMap::new();
        m.insert("a".to_string(), Tensor { shape: vec![2, 2], data: vec![1.0, -2.5, 0.0, 3.25] });
        m.insert("b".to_string(), Tensor { shape: vec![3], data: vec![7.0, 8.0, 9.0] });
        let path = std::env::temp_dir().join("theta_ws_roundtrip.safetensors");
        let p = path.to_str().unwrap();
        write_safetensors(p, &m).unwrap();
        let back = read_safetensors(p).unwrap();
        assert_eq!(back["a"].data, m["a"].data);
        assert_eq!(back["a"].shape, vec![2, 2]);
        assert_eq!(back["b"].data, m["b"].data);
        std::fs::remove_file(&path).ok();
    }

    #[test]
    fn header_parser() {
        let j = r#"{"a": {"dtype": "F32", "shape": [2, 2], "data_offsets": [0, 16]}, "b": {"dtype": "F16", "shape": [3], "data_offsets": [16, 22]}}"#;
        let m = parse_header(j).unwrap();
        assert_eq!(m[0].0, "a");
        assert_eq!(m[0].1 .0, "F32");
        assert_eq!(m[1].1 .1, vec![3]);
        assert_eq!(m[1].1 .3, 22);
    }
}