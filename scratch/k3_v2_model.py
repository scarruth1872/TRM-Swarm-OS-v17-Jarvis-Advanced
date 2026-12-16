"""Featuriser-v2 model wrapper for the K3 heads.

The v1 model (scratch/train_bonsai_instella.py:BonsaiInstellaModel with
buckets>0) is `nn.EmbeddingBag(buckets, dim, mode='mean')` fed 192 padded ids:
the mean divides by 192 even when only 105 ids are real. This wrapper keeps the
parent's block/MoE/classifier maths untouched and replaces ONLY the front end:

    x = sum(emb[id] for id in ids if id != 0) / count(ids != 0)
    x = x / ||x||                       (unit length: neither padding nor input
                                         length sets the input scale)

Bucket 0 is reserved for padding by scratch/k3_feat_v2.py (real ids are
crc32 % (buckets-1) + 1), so the mask is exact and the mean never sees a pad row.

state_dict is exported with the same key names the blob format uses ('A', 'B',
..., 'emb.weight'), see export(), so tools/export_k3_heads.py needs no change
beyond writing feat_version into the header.
"""
import torch


class K3V2Model(torch.nn.Module):
    def __init__(self, base_cls, dim=96, state_dim=16, num_experts=8, top_k=2,
                 buckets=4096):
        super().__init__()
        # The parent with buckets=0 keeps its fixed-BoW branch but it is never
        # called: this wrapper always feeds it a float vector.
        self.core = base_cls(dim=dim, state_dim=state_dim, num_experts=num_experts,
                             top_k=top_k, buckets=0)
        self.emb = torch.nn.Embedding(buckets, dim, padding_idx=0)
        torch.nn.init.normal_(self.emb.weight, std=0.02)
        with torch.no_grad():
            self.emb.weight[0].zero_()
        self.buckets = buckets
        self.dim = dim
        self.feat_version = 2

    @property
    def block_qat_factor(self):
        return self.core.block_qat_factor

    def set_block_qat(self, v):
        self.core.block_qat_factor = v
        return self

    def forward(self, ids):
        mask = (ids != 0).to(self.emb.weight.dtype)
        e = self.emb(ids) * mask.unsqueeze(-1)
        cnt = mask.sum(dim=1, keepdim=True).clamp(min=1.0)
        x = e.sum(dim=1) / cnt
        x = x / x.norm(dim=1, keepdim=True).clamp(min=1e-8)
        return self.core(x)

    def export(self):
        """state_dict with the 'core.' prefix stripped, so blob keys are v1-shaped."""
        out = {}
        for k, v in self.state_dict().items():
            out[k[len('core.'):] if k.startswith('core.') else k] = v
        return out
