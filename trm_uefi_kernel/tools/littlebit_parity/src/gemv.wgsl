// Packed-sign GEMV: y[row] = sum_i pm1(bit(row,i)) * x[i]
// Bit polarity per the LBIT2 spec: set bit = +1, clear bit = -1. No multiplies: the sign is a select.

struct P { rows: u32, cols: u32, wpr: u32, pad: u32 };

@group(0) @binding(0) var<storage, read> bits: array<u32>;
@group(0) @binding(1) var<storage, read> x: array<f32>;
@group(0) @binding(2) var<storage, read_write> y: array<f32>;
@group(0) @binding(3) var<uniform> p: P;

@compute @workgroup_size(64)
fn gemv(@builtin(global_invocation_id) gid: vec3<u32>) {
    let r = gid.x;
    if (r >= p.rows) { return; }
    let base = r * p.wpr;
    var acc = 0.0;
    var c = 0u;
    for (var w = 0u; w < p.wpr; w = w + 1u) {
        let word = bits[base + w];
        for (var b = 0u; b < 32u; b = b + 1u) {
            if (c >= p.cols) { break; }
            let bit = (word >> b) & 1u;
            let s = select(-1.0, 1.0, bit == 1u);
            acc = acc + s * x[c];
            c = c + 1u;
        }
    }
    y[r] = acc;
}

// Same dot product via the popcount identity: sum pm1(bit)*x = 2*sum_{set} x - sum_all x.
@compute @workgroup_size(64)
fn gemv_pop2(@builtin(global_invocation_id) gid: vec3<u32>) {
    let r = gid.x;
    if (r >= p.rows) { return; }
    let base = r * p.wpr;
    var acc_set = 0.0;
    var total = 0.0;
    var c = 0u;
    for (var w = 0u; w < p.wpr; w = w + 1u) {
        let word = bits[base + w];
        for (var b = 0u; b < 32u; b = b + 1u) {
            if (c >= p.cols) { break; }
            total = total + x[c];
            if (((word >> b) & 1u) == 1u) { acc_set = acc_set + x[c]; }
            c = c + 1u;
        }
    }
    y[r] = acc_set * 2.0 - total;
}
