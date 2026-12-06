# Final FedHealth publication evidence

This directory preserves the verified publication package prepared at commit `fc5a2e3`.
It is research evidence, not a clinically validated diagnostic product or a superiority certificate.

- [Research overview](FINAL_RESEARCH_EVIDENCE.md)
- [Complete metrics CSV](COMPLETE_RESULTS.csv) and [JSON](COMPLETE_RESULTS.json)
- [Methodology](MODEL_METHODOLOGY.md), [dataset/preprocessing](DATASET_AND_PREPROCESSING.md)
- [DP/noise-utility scope and negative results](DIFFERENTIAL_PRIVACY_RESULTS.md)
- [Statistical uncertainty](STATISTICAL_ANALYSIS.md) and [limitations](LIMITATIONS.md)
- [22-page figure PDF](PUBLICATION_FIGURES.pdf), plus PNG/JPG/SVG files in `figures/`
- [Reproducibility commands](REPRODUCIBILITY_GUIDE.md)
- [Preserved model paths/hashes](PRESERVED_MODEL_MANIFEST.json)

The original package files are unchanged and their SHA-256 manifest is retained. Its status documents are frozen snapshots from preparation, so consult [the current release report](../../releases/final-20261206.md) for later regression, Linux CI, backup and deployment status. The original local ZIP is preserved; another duplicate ZIP is deliberately not stored in Git.

No raw CSV datasets, model checkpoints, clinical SHAP background records, secrets or database dumps are included. Source-row indices in the public evaluation score tables are positional research identifiers, not patient IDs. `docs/benchmarks/iraqi-shap-attributions-20261206.csv` contains SHAP contributions (probability units), not the corresponding raw measurements. Sanitized SHAP example JSON omits raw clinical input fields.

The primary IID row and HTTP row refer to the same checkpoint. Five-fold procedure scores, exported fold-0 scores and actual HTTP network scores must stay distinct. All three DP candidates failed minority classification at the frozen cutoff; their RDP numbers are reference-accountant outputs, not an established end-to-end privacy guarantee.
