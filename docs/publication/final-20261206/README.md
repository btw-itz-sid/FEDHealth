# Final FedHealth publication evidence

This directory retains the lightweight research evidence from the verified publication package prepared at commit `fc5a2e3`.
It is research evidence, not a clinically validated diagnostic product or a superiority certificate.

- [Research overview](FINAL_RESEARCH_EVIDENCE.md)
- [Complete metrics CSV](COMPLETE_RESULTS.csv) and [JSON](COMPLETE_RESULTS.json)
- [Methodology](MODEL_METHODOLOGY.md), [dataset/preprocessing](DATASET_AND_PREPROCESSING.md)
- [DP/noise-utility scope and negative results](DIFFERENTIAL_PRIVACY_RESULTS.md)
- [Statistical uncertainty](STATISTICAL_ANALYSIS.md) and [limitations](LIMITATIONS.md)
- [Archived figure PDF](https://github.com/btw-itz-sid/FEDHealth/blob/cafa96266766cd5d601e51eaceb770f095b3d5fa/docs/publication/final-20261206/PUBLICATION_FIGURES.pdf) and [archived PNG/JPG/SVG figures](https://github.com/btw-itz-sid/FEDHealth/tree/cafa96266766cd5d601e51eaceb770f095b3d5fa/docs/publication/final-20261206/figures)
- [Reproducibility commands](REPRODUCIBILITY_GUIDE.md)
- [Preserved model paths/hashes](PRESERVED_MODEL_MANIFEST.json)

Large figure exports, screenshots and PDFs were removed from the current source tree on 8 December 2026 to keep source downloads small. They remain unchanged in the owner's local publication/handoff ZIPs and in the [preserved complete repository snapshot](https://github.com/btw-itz-sid/FEDHealth/tree/cafa96266766cd5d601e51eaceb770f095b3d5fa/docs/publication/final-20261206). No research scores were changed.

`PACKAGE_MANIFEST.json` and the figure manifests describe that original complete package, including files intentionally absent from a current checkout. Verify the complete package against those manifests using the archived snapshot or the original local ZIP, not the reduced source checkout. Status documents are frozen snapshots from preparation; consult [the release report](../../releases/final-20261206.md) for later regression, Linux CI, backup and deployment status.

No raw CSV datasets, model checkpoints, clinical SHAP background records, secrets or database dumps are included. Source-row indices in the public evaluation score tables are positional research identifiers, not patient IDs. `docs/benchmarks/iraqi-shap-attributions-20261206.csv` contains SHAP contributions (probability units), not the corresponding raw measurements. Sanitized SHAP example JSON omits raw clinical input fields.

The primary IID row and HTTP row refer to the same checkpoint. Five-fold procedure scores, exported fold-0 scores and actual HTTP network scores must stay distinct. All three DP candidates failed minority classification at the frozen cutoff; their RDP numbers are reference-accountant outputs, not an established end-to-end privacy guarantee.
