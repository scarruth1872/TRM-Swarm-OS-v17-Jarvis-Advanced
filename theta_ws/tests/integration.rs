//! Integration test: the full weight-space pipeline on a synthetic Theta
//! checkpoint — tokenize a state dict, run the pure-Rust encoder/decoder,
//! and detokenize back. Verifies structural correctness, determinism, and
//! shape fidelity of the whole chain (no trained weights needed).

use theta_ws::{
    detokenize, distill, read_safetensors, tokenize, write_safetensors, ThetaNet,
    DistillStrategy, StateDict, TOKEN_SIZE,
};

fn rnd(n: usize, seed: &mut u64) -> Vec<f32> {
    (0..n)
        .map(|_| {
            *seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            (((*seed >> 11) % (1u64 << 24)) as f32 / (1u32 << 24) as f32) - 0.5
        })
        .collect()
}

/// Synthetic checkpoint with the released naming, tiny dims.
fn synthetic_checkpoint() -> StateDict {
    let mut seed = 7u64;
    let d = 64usize;
    let mut sd: StateDict = Vec::new();
    let mut push = |sd: &mut StateDict, name: &str, shape: Vec<usize>| {
        let n: usize = shape.iter().product();
        sd.push((name.to_string(), theta_ws::Tensor { shape, data: rnd(n, &mut seed) }));
    };
    push(&mut sd, "autoencoder.encoder.input_layer.weight", vec![d, TOKEN_SIZE]);
    push(&mut sd, "autoencoder.encoder.position_embedding.mix.weight", vec![d, 3 * d]);
    push(&mut sd, "autoencoder.encoder.position_embedding.mix.bias", vec![d]);
    push(&mut sd, "autoencoder.encoder.position_embedding.div_term", vec![d / 2]);
    push(&mut sd, "autoencoder.encoder.output_layer.weight", vec![8, d]);
    push(&mut sd, "autoencoder.encoder.output_layer.bias", vec![8]);
    push(&mut sd, "autoencoder.decoder.input_layer.weight", vec![d, 8]);
    push(&mut sd, "autoencoder.decoder.position_embedding.mix.weight", vec![d, 3 * d]);
    push(&mut sd, "autoencoder.decoder.position_embedding.mix.bias", vec![d]);
    push(&mut sd, "autoencoder.decoder.output_layer.weight", vec![TOKEN_SIZE, d]);
    push(&mut sd, "autoencoder.decoder.output_layer.bias", vec![TOKEN_SIZE]);
    push(&mut sd, "autoencoder.sampler.fc_mean.weight", vec![8, 8]);
    push(&mut sd, "autoencoder.sampler.fc_mean.bias", vec![8]);
    push(&mut sd, "autoencoder.signal_modules.encoder.position_encoding_concat.lape.weight", vec![d, 512]);
    push(&mut sd, "autoencoder.signal_modules.encoder.position_encoding_concat.lape.bias", vec![d]);
    push(&mut sd, "autoencoder.signal_modules.decoder.position_encoding_concat.lape.weight", vec![d, 512]);
    push(&mut sd, "autoencoder.signal_modules.decoder.position_encoding_concat.lape.bias", vec![d]);
    push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.0.weight", vec![8, 512]);
    push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.0.bias", vec![8]);
    push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.2.weight", vec![8, 8]);
    push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.2.bias", vec![8]);
    push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.3.weight", vec![8]);
    push(&mut sd, "autoencoder.signal_modules.decoder.adaln.description.bottleneck.3.bias", vec![8]);
    push(&mut sd, "autoencoder.conditioning_dropout.nulls.description", vec![512]);
    for i in 0..2 {
        let p = format!("autoencoder.encoder.transformer.transformer.{i}");
        push(&mut sd, &format!("{p}.ln_1.weight"), vec![d]);
        push(&mut sd, &format!("{p}.ln_2.weight"), vec![d]);
        push(&mut sd, &format!("{p}.attn.c_attn.weight"), vec![3 * d, d]);
        push(&mut sd, &format!("{p}.attn.c_proj.weight"), vec![d, d]);
        push(&mut sd, &format!("{p}.attn.q_norm.weight"), vec![d]);
        push(&mut sd, &format!("{p}.attn.k_norm.weight"), vec![d]);
        push(&mut sd, &format!("{p}.mlp.c_fc.weight"), vec![4 * d, d]);
        push(&mut sd, &format!("{p}.mlp.c_proj.weight"), vec![d, 4 * d]);
        let q = format!("autoencoder.decoder.transformer.transformer.{i}");
        push(&mut sd, &format!("{q}.adaln.linear.weight"), vec![6 * d, 8]);
        push(&mut sd, &format!("{q}.adaln.linear.bias"), vec![6 * d]);
        push(&mut sd, &format!("{q}.attn.c_attn.weight"), vec![3 * d, d]);
        push(&mut sd, &format!("{q}.attn.c_proj.weight"), vec![d, d]);
        push(&mut sd, &format!("{q}.attn.q_norm.weight"), vec![d]);
        push(&mut sd, &format!("{q}.attn.k_norm.weight"), vec![d]);
        push(&mut sd, &format!("{q}.mlp.c_fc.weight"), vec![4 * d, d]);
        push(&mut sd, &format!("{q}.mlp.c_proj.weight"), vec![d, 4 * d]);
    }
    let q = "autoencoder.decoder.transformer";
    push(&mut sd, &format!("{q}.final_adaln.linear.weight"), vec![2 * d, 8]);
    push(&mut sd, &format!("{q}.final_adaln.linear.bias"), vec![2 * d]);
    sd
}

#[test]
fn full_pipeline_tokenize_encode_decode_detokenize() {
    // A "model" to encode: two small weight tensors.
    let model: StateDict = vec![
        ("layers.0.weight".into(), theta_ws::Tensor { shape: vec![2, 300], data: (0..600).map(|x| (x as f32) * 0.001).collect() }),
        ("layers.0.bias".into(), theta_ws::Tensor { shape: vec![2], data: vec![0.01, 0.02] }),
    ];

    // 1. Tokenize with the ported tokenizer.
    let tok = tokenize(&model);
    assert!(!tok.tokens.is_empty());
    // positions: structure columns [2, 3] = (row, col)
    let positions: Vec<(u32, u32)> = tok
        .structure
        .iter()
        .map(|s| (s[2], s[3]))
        .collect();

    // 2. Encode with the pure-Rust ThetaNet.
    let sd = synthetic_checkpoint();
    let net = ThetaNet::from_state_dict(&sd).expect("synthetic checkpoint loads");
    let latents = net.encode(&tok.tokens, &positions, None).expect("encode");
    assert_eq!(latents.len(), tok.tokens.len());
    assert!(latents.iter().flatten().all(|v| v.is_finite()));

    // 3. Decode.
    let desc = vec![0.01f32; 512];
    let decoded_tokens = net
        .decode(&latents, &positions, Some(&desc), None)
        .expect("decode");
    assert_eq!(decoded_tokens.len(), tok.tokens.len());
    assert!(decoded_tokens.iter().flatten().all(|v| v.is_finite()));

    // 4. Detokenize back to a state dict using the tokenizer port.
    let round = theta_ws::Tokenized {
        tokens: decoded_tokens,
        mask: tok.mask.clone(),
        structure: tok.structure.clone(),
    };
    let rebuilt = detokenize(&round, &model);
    assert_eq!(rebuilt.len(), model.len());
    assert_eq!(rebuilt[0].1.shape, model[0].1.shape);
    assert_eq!(rebuilt[1].1.shape, model[1].1.shape);

    // 5. Determinism: same inputs -> same outputs.
    let latents2 = net.encode(&tok.tokens, &positions, None).unwrap();
    assert_eq!(latents, latents2);
}

#[test]
fn safetensors_roundtrip_then_load_into_net() {
    // Write the synthetic checkpoint, read it back, load into ThetaNet.
    let sd = synthetic_checkpoint();
    let path = "/tmp/theta_ws_integration_ckpt.safetensors";
    let map: std::collections::BTreeMap<String, theta_ws::Tensor> =
        sd.iter().map(|(n, t)| (n.clone(), t.clone())).collect();
    write_safetensors(path, &map).unwrap();
    let back = read_safetensors(path).unwrap();
    let back_sd: StateDict = back.into_iter().collect();
    let net = ThetaNet::from_state_dict(&back_sd).expect("loads from disk");

    let tokens = vec![vec![0.05f32; TOKEN_SIZE]; 2];
    let positions = vec![(0u32, 1u32); 2];
    let latents = net.encode(&tokens, &positions, None).unwrap();
    let out = net.decode(&latents, &positions, None, None).unwrap();
    assert_eq!(out[0].len(), TOKEN_SIZE);
    std::fs::remove_file(path).ok();
}

#[test]
fn distill_still_works_alongside() {
    // Sanity: the training-free distillation path is unaffected by the
    // neural additions.
    let t = |data: Vec<f32>| theta_ws::Tensor { shape: vec![data.len()], data };
    let student: StateDict = vec![("w".into(), t(vec![1.0, 2.0]))];
    let teacher: StateDict = vec![("w".into(), t(vec![3.0, 4.0]))];
    let (out, rep) = distill(&student, &teacher, DistillStrategy::TaskVector { lambda: 0.5 });
    assert_eq!(rep.updated, 1);
    assert_eq!(out[0].1.data, vec![2.0, 3.0]);
}