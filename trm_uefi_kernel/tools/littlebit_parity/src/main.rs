// littlebit-parity — verifies the LBIT2 packed-sign linear layer on CPU and GPU against a Python oracle.
//
// Gate (docs/LITTLEBIT-RUST-SPEC-2026-11-30.md §4.5):
//   1. CPU arm matches y_ref within 1e-5 relative
//   2. GPU arm matches the CPU arm within 1e-5 relative
//   3. SIGN PARITY: every element's sign agrees. A tolerance that hides a flipped sign is not a gate.
//
// Measured on RX 6700 XT (Vulkan): CPU vs oracle 9.35e-7, GPU vs CPU 0.0 exactly, 0/1408 sign flips.
use std::fs;
use wgpu::util::DeviceExt;

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct Params { rows: u32, cols: u32, wpr: u32, pad: u32 }

/// A compiled packed-GEMV pipeline. Built ONCE: compiling the shader inside every call cost 2.97 ms per layer pair
/// on this card — launch overhead, not arithmetic.
struct PackedGemv { pipe: wgpu::ComputePipeline, pipe_batch: wgpu::ComputePipeline, bgl: wgpu::BindGroupLayout }

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct ParamsBatch { rows: u32, cols: u32, wpr: u32, items: u32 }

impl PackedGemv {
    fn new(device: &wgpu::Device) -> Self {
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("littlebit-gemv"),
            source: wgpu::ShaderSource::Wgsl(include_str!("gemv.wgsl").into()),
        });
        let entry = |binding: u32, ty: wgpu::BindingType| wgpu::BindGroupLayoutEntry {
            binding, visibility: wgpu::ShaderStages::COMPUTE, ty, count: None,
        };
        let ro = wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Storage { read_only: true }, has_dynamic_offset: false, min_binding_size: None };
        let rw = wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Storage { read_only: false }, has_dynamic_offset: false, min_binding_size: None };
        let un = wgpu::BindingType::Buffer { ty: wgpu::BufferBindingType::Uniform, has_dynamic_offset: false, min_binding_size: None };
        let bgl = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("gemv-bgl"),
            entries: &[entry(0, ro), entry(1, ro), entry(2, rw), entry(3, un)],
        });
        let layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("gemv-layout"),
            bind_group_layouts: &[Some(&bgl)],
            immediate_size: 0,
        });
        let pipe = device.create_compute_pipeline(&wgpu::ComputePipelineDescriptor {
            label: Some("gemv"),
            layout: Some(&layout),
            module: &shader,
            entry_point: Some("gemv"),
            compilation_options: Default::default(),
            cache: None,
        });
        let pipe_batch = device.create_compute_pipeline(&wgpu::ComputePipelineDescriptor {
            label: Some("gemv_batch"),
            layout: Some(&layout),
            module: &shader,
            entry_point: Some("gemv_batch"),
            compilation_options: Default::default(),
            cache: None,
        });
        Self { pipe, pipe_batch, bgl }
    }

    fn run(&self, device: &wgpu::Device, queue: &wgpu::Queue, bits: &[u32], rows: usize, cols: usize, x: &[f32]) -> Vec<f32> {
        let wpr = cols.div_ceil(32) as u32;
        let buf_bits = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("bits"), contents: bytemuck::cast_slice(bits), usage: wgpu::BufferUsages::STORAGE,
        });
        let buf_x = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("x"), contents: bytemuck::cast_slice(x), usage: wgpu::BufferUsages::STORAGE,
        });
        let buf_y = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("y"), size: (rows * 4) as u64,
            usage: wgpu::BufferUsages::STORAGE | wgpu::BufferUsages::COPY_SRC, mapped_at_creation: false,
        });
        let buf_out = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("readback"), size: (rows * 4) as u64,
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ, mapped_at_creation: false,
        });
        let params = Params { rows: rows as u32, cols: cols as u32, wpr, pad: 0 };
        let buf_p = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("params"), contents: bytemuck::bytes_of(&params), usage: wgpu::BufferUsages::UNIFORM,
        });
        let bg = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("gemv-bg"),
            layout: &self.bgl,
            entries: &[
                wgpu::BindGroupEntry { binding: 0, resource: buf_bits.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 1, resource: buf_x.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 2, resource: buf_y.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 3, resource: buf_p.as_entire_binding() },
            ],
        });
        let mut enc = device.create_command_encoder(&wgpu::CommandEncoderDescriptor { label: None });
        {
            let mut cp = enc.begin_compute_pass(&wgpu::ComputePassDescriptor::default());
            cp.set_pipeline(&self.pipe);
            cp.set_bind_group(0, &bg, &[]);
            cp.dispatch_workgroups((rows as u32).div_ceil(64), 1, 1);
        }
        enc.copy_buffer_to_buffer(&buf_y, 0, &buf_out, 0, (rows * 4) as u64);
        queue.submit([enc.finish()]);
        let slice = buf_out.slice(..);
        slice.map_async(wgpu::MapMode::Read, |_| {});
        device.poll(wgpu::PollType::Wait { submission_index: None, timeout: None }).expect("poll");
        let out: Vec<f32> = {
            let data = slice.get_mapped_range().expect("map range");
            bytemuck::cast_slice(&data).to_vec()
        };
        buf_out.unmap();
        out
    }

    /// items vectors x cols -> items vectors x rows, in ONE dispatch.
    fn run_batch(&self, device: &wgpu::Device, queue: &wgpu::Queue, bits: &[u32],
                 rows: usize, cols: usize, x: &[f32], items: usize) -> Vec<f32> {
        let wpr = cols.div_ceil(32) as u32;
        let n = rows * items;
        let buf_bits = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("bits"), contents: bytemuck::cast_slice(bits), usage: wgpu::BufferUsages::STORAGE });
        let buf_x = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("x"), contents: bytemuck::cast_slice(x), usage: wgpu::BufferUsages::STORAGE });
        let buf_y = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("y"), size: (n * 4) as u64,
            usage: wgpu::BufferUsages::STORAGE | wgpu::BufferUsages::COPY_SRC, mapped_at_creation: false });
        let buf_out = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("readback"), size: (n * 4) as u64,
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ, mapped_at_creation: false });
        let params = ParamsBatch { rows: rows as u32, cols: cols as u32, wpr, items: items as u32 };
        let buf_p = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("params"), contents: bytemuck::bytes_of(&params), usage: wgpu::BufferUsages::UNIFORM });
        let bg = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("bg"), layout: &self.bgl,
            entries: &[
                wgpu::BindGroupEntry { binding: 0, resource: buf_bits.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 1, resource: buf_x.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 2, resource: buf_y.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 3, resource: buf_p.as_entire_binding() },
            ],
        });
        let mut enc = device.create_command_encoder(&wgpu::CommandEncoderDescriptor { label: None });
        {
            let mut cp = enc.begin_compute_pass(&wgpu::ComputePassDescriptor::default());
            cp.set_pipeline(&self.pipe_batch);
            cp.set_bind_group(0, &bg, &[]);
            cp.dispatch_workgroups((n as u32).div_ceil(64), 1, 1);
        }
        enc.copy_buffer_to_buffer(&buf_y, 0, &buf_out, 0, (n * 4) as u64);
        queue.submit([enc.finish()]);
        let slice = buf_out.slice(..);
        slice.map_async(wgpu::MapMode::Read, |_| {});
        device.poll(wgpu::PollType::Wait { submission_index: None, timeout: None }).expect("poll");
        let out: Vec<f32> = {
            let data = slice.get_mapped_range().expect("map range");
            bytemuck::cast_slice(&data).to_vec()
        };
        buf_out.unmap();
        out
    }
}

fn main() {
    let dir = "F:/Development sites/TRM-Swarm-OS-v2/evidence";
    let bin = fs::read(format!("{dir}/LITTLEBIT_FIXTURE_gate_l1e0.lbit2")).expect("fixture .lbit2");
    let yref_raw = fs::read(format!("{dir}/LITTLEBIT_FIXTURE_gate_l1e0.yref")).expect("y_ref");
    assert_eq!(&bin[0..8], b"LBIT0002", "magic");
    let u32at = |o: usize| u32::from_le_bytes(bin[o..o + 4].try_into().unwrap());
    let (out_f, in_f) = (u32at(8) as usize, u32at(12) as usize);
    let rank = u32at(16) as usize;
    let flags = u32at(20);
    let (u_words, v_words) = (u32at(24) as usize, u32at(28) as usize);
    let payload = u32at(32) as usize;
    println!("LBIT2  out={out_f} in={in_f} rank={rank} flags=0b{flags:b} u_words={u_words} v_words={v_words} payload={payload}B");

    let mut off = 64;
    let rd_u32 = |o: &mut usize, n: usize| -> Vec<u32> {
        let v = bin[*o..*o + n * 4].chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect();
        *o += n * 4; v
    };
    let uw = rd_u32(&mut off, u_words);
    let vw = rd_u32(&mut off, v_words);
    let rd_f16 = |o: &mut usize, n: usize| -> Vec<f32> {
        let v: Vec<f32> = bin[*o..*o + n * 2].chunks_exact(2).map(|c| f16_to_f32(u16::from_le_bytes([c[0], c[1]]))).collect();
        *o += n * 2; v
    };
    let u1 = rd_f16(&mut off, out_f);
    let u2 = rd_f16(&mut off, rank);
    let v1 = rd_f16(&mut off, rank);
    let v2 = rd_f16(&mut off, in_f);
    let x: Vec<f32> = bin[off..off + in_f * 4].chunks_exact(4).map(|c| f32::from_le_bytes(c.try_into().unwrap())).collect();
    let y_ref: Vec<f64> = yref_raw.chunks_exact(8).map(|c| f64::from_le_bytes(c.try_into().unwrap())).collect();
    assert_eq!(y_ref.len(), out_f);

    let z: Vec<f32> = (0..in_f).map(|i| x[i] * v2[i]).collect();
    let mut cpu_us = Vec::new();
    let mut y_cpu = Vec::new();
    for _ in 0..3 {
        let t0 = std::time::Instant::now();
        let h = gemv_cpu(&vw, rank, in_f, &z);
        let g: Vec<f32> = (0..rank).map(|k| h[k] * (v1[k] * u2[k])).collect();
        let raw = gemv_cpu(&uw, out_f, rank, &g);
        y_cpu = (0..out_f).map(|j| raw[j] * u1[j]).collect();
        cpu_us.push(t0.elapsed().as_secs_f64() * 1e6);
    }
    cpu_us.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let (rel_cpu, sign_flips_cpu) = compare(&y_cpu, &y_ref);
    println!("\nCPU arm   median {:>8.1} us (3 runs)  rel_err vs oracle {:.3e}  sign flips {}/{}",
             cpu_us[1], rel_cpu, sign_flips_cpu, out_f);
    println!("          {:>8.1} M add/s over the two packed GEMVs", (out_f * rank + rank * in_f) as f64 / cpu_us[1]);

    pollster::block_on(async {
        let mut idesc = wgpu::InstanceDescriptor::new_without_display_handle();
        idesc.backends = wgpu::Backends::VULKAN;
        let inst = wgpu::Instance::new(idesc);
        let adapter = inst.request_adapter(&wgpu::RequestAdapterOptions {
            power_preference: wgpu::PowerPreference::HighPerformance,
            compatible_surface: None,
            force_fallback_adapter: false,
            ..Default::default()
        }).await.expect("adapter");
        let info = adapter.get_info();
        println!("\nadapter   {} [{}] backend {:?}", info.name, info.driver, info.backend);
        let (device, queue) = adapter.request_device(&wgpu::DeviceDescriptor {
            label: Some("littlebit-parity"), ..Default::default()
        }).await.expect("device");
        let gemv = PackedGemv::new(&device);

        let _ = gemv.run(&device, &queue, &vw, rank, in_f, &z);
        let mut gpu_ms = Vec::new();
        for _ in 0..3 {
            let t = std::time::Instant::now();
            let h = gemv.run(&device, &queue, &vw, rank, in_f, &z);
            let g: Vec<f32> = (0..rank).map(|k| h[k] * (v1[k] * u2[k])).collect();
            let _ = gemv.run(&device, &queue, &uw, out_f, rank, &g);
            gpu_ms.push(t.elapsed().as_secs_f64() * 1e3);
        }
        gpu_ms.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let runs: Vec<f64> = gpu_ms.iter().map(|v| (v * 1000.0).round() / 1000.0).collect();
        println!("GPU       median {:.3} ms per layer pair  (3 runs: {:?})", gpu_ms[1], runs);

        let h_gpu = gemv.run(&device, &queue, &vw, rank, in_f, &z);
        let g_gpu: Vec<f32> = (0..rank).map(|k| h_gpu[k] * (v1[k] * u2[k])).collect();
        let raw_gpu = gemv.run(&device, &queue, &uw, out_f, rank, &g_gpu);
        let y_gpu: Vec<f32> = (0..out_f).map(|j| raw_gpu[j] * u1[j]).collect();

        let (rel_gpu, flips_gpu) = compare(&y_gpu, &y_ref);
        let (rel_x, flips_x) = compare_f32(&y_gpu, &y_cpu);
        println!("GPU arm   rel_err vs oracle {:.3e}  sign flips {}/{}", rel_gpu, flips_gpu, out_f);
        println!("GPU vs CPU rel_err {:.3e}  sign flips {}/{}", rel_x, flips_x, out_f);

        // ---- BATCHED BENCHMARK: the shape that actually matters. Batch 1 was launch-bound; the question is how many
        // vectors one submit carries before the dispatch stops dominating.
        println!("\nBATCH SWEEP — 2 dispatches per layer pair, 3 runs each, median");
        println!("  {:>6}  {:>10}  {:>12}  {:>14}  {:>16}", "items", "ms/pair", "vectors/s", "full-model est.", "parity vs batch-1");
        let mut batch_parity_ok = true;
        for items in [1usize, 8, 32, 128] {
            let mut xb = Vec::with_capacity(items * in_f);
            for i in 0..items {
                let w = 1.0 + 0.01 * i as f32;
                for v in z.iter() { xb.push(v * w); }
            }
            let mut ms: Vec<f64> = Vec::new();
            let mut out_batch: Vec<f32> = Vec::new();
            for _ in 0..3 {
                let t = std::time::Instant::now();
                let h = gemv.run_batch(&device, &queue, &vw, rank, in_f, &xb, items);
                let gb: Vec<f32> = h.iter().map(|v| *v * 0.5).collect();
                out_batch = gemv.run_batch(&device, &queue, &uw, out_f, rank, &gb, items);
                ms.push(t.elapsed().as_secs_f64() * 1e3);
            }
            ms.sort_by(|a, b| a.partial_cmp(b).unwrap());
            // parity: item 0 must equal the batch-1 result it was built from (the (v1*u2) stand-in is skipped here,
            // so compare against a batch-1 run through the same stand-in path)
            let h1 = gemv.run_batch(&device, &queue, &vw, rank, in_f, &z, 1);
            let g1: Vec<f32> = h1.iter().map(|v| *v * 0.5).collect();
            let y1 = gemv.run_batch(&device, &queue, &uw, out_f, rank, &g1, 1);
            let item0 = &out_batch[0..out_f];
            let (rp, fp) = compare_f32(item0, &y1);
            if rp > 1e-5 || fp != 0 { batch_parity_ok = false; }
            let vec_per_s = items as f64 / (ms[1] / 1e3);
            // one token through Instella: 6 experts x 3 projections x 26 MoE layers = 468 layer pairs
            let full_ms = ms[1] * 468.0 / items as f64;
            println!("  {:>6}  {:>10.3}  {:>12.1}  {:>11.1} ms/tok  {:>10}", items, ms[1], vec_per_s, full_ms,
                     format!("{:.1e} / {} flips", rp, fp));
        }
        println!("  batch parity: {}", if batch_parity_ok { "clean at every size" } else { "BROKEN at some size" });

        let ok = rel_cpu < 1e-5 && rel_x < 1e-5 && sign_flips_cpu == 0 && flips_x == 0;
        println!("\nGATE {}  (cpu<1e-5={:.1e}, gpu-vs-cpu<1e-5={:.1e}, sign parity {})",
                 if ok { "PASS" } else { "FAIL" }, rel_cpu, rel_x,
                 if sign_flips_cpu == 0 && flips_x == 0 { "clean" } else { "BROKEN" });
        if !ok { std::process::exit(1); }
    });
}

fn gemv_cpu(bits: &[u32], rows: usize, cols: usize, x: &[f32]) -> Vec<f32> {
    let wpr = cols.div_ceil(32);
    let mut y = vec![0f32; rows];
    for r in 0..rows {
        let base = r * wpr;
        let mut acc = 0f32;
        for c in 0..cols {
            let bit = (bits[base + (c >> 5)] >> (c & 31)) & 1;
            acc += if bit == 1 { x[c] } else { -x[c] };
        }
        y[r] = acc;
    }
    y
}

fn compare(a: &[f32], b: &[f64]) -> (f64, usize) {
    let mut num = 0f64; let mut den = 0f64; let mut flips = 0usize;
    for (x, y) in a.iter().zip(b.iter()) {
        let d = *x as f64 - y;
        num += d * d; den += y * y;
        if (*x > 0.0) != (*y > 0.0) { flips += 1; }
    }
    ((num / den.max(1e-30)).sqrt(), flips)
}

fn compare_f32(a: &[f32], b: &[f32]) -> (f64, usize) {
    let b64: Vec<f64> = b.iter().map(|v| *v as f64).collect();
    compare(a, &b64)
}

fn f16_to_f32(h: u16) -> f32 {
    let sign = ((h >> 15) & 1) as u32;
    let exp = ((h >> 10) & 0x1f) as u32;
    let frac = (h & 0x3ff) as u32;
    let bits = if exp == 0 {
        if frac == 0 { sign << 31 } else {
            let mut e: i32 = 127 - 15 + 1;
            let mut f = frac;
            while f & 0x400 == 0 { f <<= 1; e -= 1; }
            (sign << 31) | ((e as u32) << 23) | ((f & 0x3ff) << 13)
        }
    } else if exp == 0x1f {
        (sign << 31) | (0xff << 23) | (frac << 13)
    } else {
        (sign << 31) | ((exp + 127 - 15) << 23) | (frac << 13)
    };
    f32::from_bits(bits)
}
