//! Complex task suite: stress and edge-case scenarios for theta_ws.
//!
//! Each task group has a hard pass criterion. These are integration-level:
//! they exercise whole modules against adversarial and degenerate inputs.
use theta_ws::distill::{distill, DistillStrategy};
use theta_ws::embeddings::{kmeans, load_embeddings};
use theta_ws::refine::{cycle_loss, refine, RefineConfig};
use theta_ws::safetensors::{read_safetensors, write_safetensors, Tensor};
use theta_ws::StateDict;

fn sd(pairs: Vec<(&str, Vec<usize>, Vec<f32>)>) -> StateDict {
    pairs
        .into_iter()
        .map(|(n, s, d)| (n.to_string(), Tensor { shape: s, data: d }))
        .collect()
}

fn same(a: &StateDict, b: &StateDict, tol: f32) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter().zip(b).all(|((na, ta), (nb, tb))| {
        na == nb && ta.shape == tb.shape && ta.data.len() == tb.data.len()
            && ta.data.iter().zip(&tb.data).all(|(x, y)| (x - y).abs() <= tol)
    })
}

// ── Task 1: distillation algebraic identities ─────────────────────────────
#[test]
fn task1_distill_identities() {
    let student = sd(vec![
        ("a.w", vec![4], vec![1.0, 2.0, 3.0, 4.0]),
        ("b.w", vec![4], vec![-1.0, 0.5, 2.0, -3.0]),
    ]);
    let teacher = sd(vec![
        ("a.w", vec![4], vec![5.0, 6.0, 7.0, 8.0]),
        ("b.w", vec![4], vec![0.0, 1.0, 2.0, 3.0]),
    ]);

    // Copy: student becomes teacher on matched layers.
    let (out, rep) = distill(&student, &teacher, DistillStrategy::Copy);
    assert!(same(&out, &teacher, 0.0), "Copy must equal teacher exactly");
    assert_eq!(rep.copied, 2);

    // TaskVector λ=0 → student exactly; λ=1 → teacher exactly.
    let (out0, _) = distill(&student, &teacher, DistillStrategy::TaskVector { lambda: 0.0 });
    assert!(same(&out0, &student, 1e-6), "TaskVector λ=0 must equal student");
    let (out1, _) = distill(&student, &teacher, DistillStrategy::TaskVector { lambda: 1.0 });
    assert!(same(&out1, &teacher, 1e-6), "TaskVector λ=1 must equal teacher");

    // Slerp endpoints.
    let (s0, _) = distill(&student, &teacher, DistillStrategy::Slerp { lambda: 0.0 });
    assert!(same(&s0, &student, 1e-5), "Slerp λ=0 must equal student");
    let (s1, _) = distill(&student, &teacher, DistillStrategy::Slerp { lambda: 1.0 });
    assert!(same(&s1, &teacher, 1e-5), "Slerp λ=1 must equal teacher");

    // ScaleAlign with identical stats is the identity.
    let (sa, _) = distill(&student, &student, DistillStrategy::ScaleAlign);
    assert!(same(&sa, &student, 1e-5), "ScaleAlign(student, student) is identity");
}

// ── Task 2: adversarial inputs must not panic or hang ─────────────────────
#[test]
fn task2_adversarial_inputs() {
    // Empty teacher → everything skipped, student preserved.
    let student = sd(vec![("a.w", vec![3], vec![1.0, 2.0, 3.0])]);
    let empty: StateDict = Vec::new();
    let (out, rep) = distill(&student, &empty, DistillStrategy::Copy);
    assert!(same(&out, &student, 0.0));
    assert_eq!(rep.skipped, 1);

    // Shape mismatch → graceful skip under element-wise strategies.
    let mismatch = sd(vec![("a.w", vec![5], vec![0.0; 5])]);
    for strat in [
        DistillStrategy::Copy,
        DistillStrategy::TaskVector { lambda: 0.5 },
        DistillStrategy::Slerp { lambda: 0.5 },
    ] {
        let (out, rep) = distill(&student, &mismatch, strat);
        assert_eq!(rep.skipped, 1, "shape mismatch must skip for {strat:?}");
        assert!(same(&out, &student, 0.0), "skipped layers preserve student");
    }
    // ScaleAlign is cross-shape by design: it matches distribution stats
    // (mean/std are scalars), so it updates instead of skipping.
    let (out, rep) = distill(&student, &mismatch, DistillStrategy::ScaleAlign);
    assert_eq!(rep.updated, 1, "ScaleAlign applies across shapes");
    assert_eq!(out[0].1.shape, vec![3], "ScaleAlign preserves student shape");

    // NaN / inf weights: propagate without panic.
    let nan_sd = sd(vec![("a.w", vec![3], vec![f32::NAN, 1.0, f32::INFINITY])]);
    let (out, _) = distill(&nan_sd, &nan_sd, DistillStrategy::TaskVector { lambda: 0.5 });
    assert_eq!(out.len(), 1);
    assert!(out[0].1.data[0].is_nan());

    // Zero vectors through slerp → linear fallback, no panic.
    let z = sd(vec![("a.w", vec![3], vec![0.0; 3])]);
    let t = sd(vec![("a.w", vec![3], vec![1.0, 2.0, 3.0])]);
    let (out, _) = distill(&z, &t, DistillStrategy::Slerp { lambda: 0.5 });
    assert!((out[0].1.data[1] - 1.0).abs() < 1e-6);
}

// ── Task 3: refinement invariants ─────────────────────────────────────────
#[test]
fn task3_refine_determinism_and_bounds() {
    use theta_ws::theta_net::ThetaNet;
    let sd_map = theta_ws::theta_net::synthetic_state_dict_for_tests();
    let net = ThetaNet::from_state_dict(&sd_map).expect("synthetic net");
    let positions2 = vec![(0u32, 0u32), (1u32, 2u32)];
    let tokens: Vec<Vec<f32>> = vec![vec![0.1; 256], vec![-0.2; 256]];
    let latents = net.encode(&tokens, &positions2, None).expect("encode");
    let z = latents[0].clone();
    let positions = vec![(0u32, 0u32)]; // cycle_loss/refine work on one latent

    // Determinism: identical config → identical result.
    let cfg = RefineConfig { steps: 1, lr: 0.1, eps: 1e-2, probes: 4, seed: 11 };
    let (r1, h1) = refine(&net, &z, &positions, &cfg, None, None).expect("refine 1");
    let (r2, h2) = refine(&net, &z, &positions, &cfg, None, None).expect("refine 2");
    assert_eq!(r1, r2, "refinement must be deterministic");
    assert_eq!(h1, h2);

    // A clean latent must not blow up: final loss ≤ initial + tiny epsilon.
    let (rf, hist) = refine(&net, &z, &positions, &RefineConfig::default(), None, None)
        .expect("refine default");
    let _ = rf;
    assert!(
        hist.last().copied().unwrap_or(f32::INFINITY) <= hist[0] + 1e-5,
        "refinement must not increase loss: {:?}, {}",
        hist,
        hist.last().copied().unwrap_or(-1.0)
    );

    // cycle_loss on a valid latent is finite.
    let l = cycle_loss(&net, &z, &positions, None, None).expect("cycle");
    assert!(l.is_finite(), "cycle loss must be finite, got {l}");
}

#[test]
fn task3_refine_degenerate_latents() {
    use theta_ws::theta_net::ThetaNet;
    let net = ThetaNet::from_state_dict(&theta_ws::theta_net::synthetic_state_dict_for_tests())
        .expect("net");
    let positions = vec![(0u32, 0u32)];
    // Empty latent must error, not NaN-divide.
    let err = cycle_loss(&net, &[], &positions, None, None);
    assert!(err.is_err(), "empty latent must be rejected, got {:?}", err.ok());
    // Zero latent must work (finite loss).
    let z0 = vec![0.0f32; 8];
    let l = cycle_loss(&net, &z0, &positions, None, None).expect("zero latent");
    assert!(l.is_finite());
}

// ── Task 4: clustering invariants ─────────────────────────────────────────
#[test]
fn task4_clustering_invariants() {
    // k=1 → everything in cluster 0.
    let data: Vec<Vec<f32>> = (0..20).map(|i| vec![i as f32, (i % 3) as f32]).collect();
    let a = kmeans(&data, 1, 10, 1).unwrap();
    assert!(a.iter().all(|&x| x == 0));

    // Determinism: same seed → same assignment.
    let b = kmeans(&data, 3, 10, 7).unwrap();
    let c = kmeans(&data, 3, 10, 7).unwrap();
    assert_eq!(b, c, "kmeans must be deterministic for a fixed seed");

    // Different seed → (usually) different assignment; at minimum valid.
    let d = kmeans(&data, 3, 10, 99).unwrap();
    assert!(d.iter().all(|&x| x < 3));

    // k > n points: still terminates with valid assignments.
    let e = kmeans(&data, 50, 5, 1).unwrap();
    assert_eq!(e.len(), data.len());
    assert!(e.iter().all(|&x| x < 50));

    // Ragged input rejected.
    let ragged = vec![vec![0.0f32; 3], vec![0.0f32; 2]];
    assert!(kmeans(&ragged, 2, 5, 1).is_err());

    // Single point, k=1.
    let one = kmeans(&vec![vec![1.0f32, 2.0]], 1, 5, 1).unwrap();
    assert_eq!(one, vec![0]);
}

// ── Task 5: embedding loader edge cases ───────────────────────────────────
#[test]
fn task5_loader_edge_cases() {
    let dir = std::env::temp_dir().join("theta_ws_complex5");
    let _ = std::fs::create_dir_all(&dir);
    let p = dir.join("edge.txt");
    std::fs::write(
        &p,
        "\n# not a comment in this format but blank lines ok\n0 text generative bert 1.0 2.0\r\n\n1 vision cls vit 3.0 4.0\n",
    )
    .unwrap();
    // Blank lines skipped; CRLF handled; empty lines ignored.
    let embs = load_embeddings(p.to_str().unwrap()).unwrap();
    assert_eq!(embs.len(), 2);
    assert_eq!(embs[0].latent, vec![1.0, 2.0]);
    assert_eq!(embs[1].model_type, "vit");

    // Missing latent floats → error, not silent empty.
    let p2 = dir.join("nolat.txt");
    std::fs::write(&p2, "0 text generative bert\n").unwrap();
    assert!(load_embeddings(p2.to_str().unwrap()).is_err());
}

// ── Task 6: safetensors round-trip under odd shapes ───────────────────────
#[test]
fn task6_safetensors_odd_shapes() {
    let dir = std::env::temp_dir().join("theta_ws_complex6");
    let _ = std::fs::create_dir_all(&dir);
    let p = dir.join("odd.safetensors");
    let mut map = std::collections::BTreeMap::new();
    map.insert("scalar".to_string(), Tensor { shape: vec![], data: vec![3.5] });
    map.insert("1d".to_string(), Tensor { shape: vec![4], data: vec![1.0, 2.0, 3.0, 4.0] });
    map.insert("3d".to_string(), Tensor { shape: vec![2, 3, 4], data: (0..24).map(|i| i as f32).collect() });
    write_safetensors(p.to_str().unwrap(), &map).expect("write");
    let back = read_safetensors(p.to_str().unwrap()).expect("read");
    assert_eq!(back.len(), 3);
    assert_eq!(back["3d"].shape, vec![2, 3, 4]);
    assert_eq!(back["3d"].data, (0..24).map(|i| i as f32).collect::<Vec<f32>>());
    assert_eq!(back["scalar"].data, vec![3.5]);
}

// ── Task 7: manifest parsing under garbage ────────────────────────────────
#[test]
fn task7_manifest_garbage() {
    // Exercised through the kernel crate's parser semantics replicated here:
    // only teacher/student roles survive; comments and blanks ignored.
    let text = "\n# comment\nTEACHER /a.safetensors\nstudent /b.safetensors\ngarbage\nteacher\njudge /c\n";
    // Mirror of swarm_v2_rust_kernel::parse_manifest (kept local to avoid a
    // circular dev-dependency).
    let entries: Vec<(String, String)> = text
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .filter_map(|l| {
            let mut parts = l.split_whitespace();
            let role = parts.next()?.to_lowercase();
            let path = parts.next()?.to_string();
            if role != "teacher" && role != "student" {
                return None;
            }
            Some((role, path))
        })
        .collect();
    assert_eq!(entries.len(), 2);
    // 'teacher' with no path is dropped (needs 2 tokens); judge dropped.
    assert_eq!(entries[0], ("teacher".into(), "/a.safetensors".into()));
    assert_eq!(entries[1], ("student".into(), "/b.safetensors".into()));
}