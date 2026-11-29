"""Create four disjoint public-data hospital demo CSVs; never real hospital data.

Run with backend/ml-service/.venv/Scripts/python scripts/prepare_hospital_demo.py.
The source is the user's existing data/diabetes.csv. Output stays gitignored.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def prepare(source: Path = ROOT / "data/diabetes.csv", destination: Path = ROOT / "tmp/four-hospital-demo"):
    df = pd.read_csv(source)
    features = [c for c in df.columns if c != "Outcome"]
    if df.duplicated(subset=features).any():
        raise ValueError("Source has duplicate measurements; resolve them before partitioning")
    rng = np.random.default_rng(42)
    buckets = [[] for _ in range(4)]
    for label in (0, 1):
        for index, rows in enumerate(np.array_split(rng.permutation(np.flatnonzero(df.Outcome == label)), 4)):
            buckets[index].extend(rows.tolist())
    destination.mkdir(parents=True, exist_ok=True)
    sources = []
    for letter, rows in zip("ABCD", buckets):
        path = destination / f"hospital_{letter.lower()}_demo.csv"
        df.iloc[sorted(rows)].to_csv(path, index=False)
        sources.append({"hospital": f"Hospital {letter}", "file": path.name, "records": len(rows),
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = {"mode": "simulated_hospitals_from_one_public_dataset", "seed": 42,
                "source": source.name, "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "total_records": len(df), "sources": sources,
                "limitations": "Four disjoint public-data partitions, not four independently collected hospital datasets."}
    (destination / "provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    prepare()
