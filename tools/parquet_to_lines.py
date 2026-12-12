#!/usr/bin/env python3
"""Convert a theta-embeddings population.parquet to theta_ws's line-based format.

Usage: python3 tools/parquet_to_lines.py <population.parquet> <out.txt>

Output lines (whitespace-separated):
  <model_idx> <domain> <task_group> <model_type> <f1> ... <f128>
Floats are hex-free decimal with 6 digits — parseable by any sovereign parser.
"""
import sys

def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    import pyarrow.parquet as pq

    table = pq.read_table(sys.argv[1])
    cols = {c: table.column(c).to_pylist() for c in table.column_names}
    n = len(cols["model_idx"])
    with open(sys.argv[2], "w") as f:
        for i in range(n):
            lat = cols["latent"][i]
            if len(lat) != 128:
                sys.exit(f"row {i}: expected 128-d latent, got {len(lat)}")
            parts = [
                str(cols["model_idx"][i]),
                str(cols.get("domain", ["unknown"] * n)[i]),
                str(cols.get("task_group", ["unknown"] * n)[i]),
                str(cols.get("model_type", ["unknown"] * n)[i]),
            ]
            parts += [f"{v:.6f}" for v in lat]
            f.write(" ".join(parts) + "\n")
    print(f"wrote {n} rows to {sys.argv[2]}")

if __name__ == "__main__":
    main()