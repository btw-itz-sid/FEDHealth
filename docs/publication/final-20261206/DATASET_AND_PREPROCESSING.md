# Iraqi dataset and preprocessing

Source: Ahlam Rashid (2020), Diabetes Dataset, Mendeley Data, version1; DOI[10.17632/wj9rwkp9c2.1](https://doi.org/10.17632/wj9rwkp9c2.1), CC BY4.0. The source describes records extracted from Medical City Hospital and Al-Kindy Teaching Hospital in Iraq. Our Hospital A-D labels are SIMULATED partitions, not those institutions. No hospital provenance is inferred for individual CSV rows.

Local source: Datasets/Dataset of Diabetes .csv. SHA-256: `c1ea1cdd46f83eaac2eb1236fc2eed0629a0249e1e62ad5cd3289bd5804c715a`. All1,000 records retained; Y844,N103,P53. Binary Y=844 positive; N/P=156 not currently classified diabetic. P is not asserted healthy. This is contemporaneous classification, not future-onset forecasting. No new dataset cleaning/change was performed in the final phase.

Whitespace and label case normalized; Gender normalized F/M. ID and No_Pation excluded from predictors. Repeated patient numbers OR identical non-HbA1c feature profiles are connected transitively into the SAME evaluation group. 785 groups; largest20 records;39 repeated patient entries;174 identical full-feature entries;5 mixed-label groups. Zero missing entries. Suspicious values were audited and retained ({"Chol_zero": 1, "HbA1c_below_2": 4}); no test-driven row deletion.

Five frozen stratified GROUP folds are preserved. Matched study uses only outerfold0:801 development records (676Y/125N/P),199 test records (168Y/31N/P),151 held-out groups. No group overlap. No new tuning validation split is needed for the fixed matched runs. For the historical nested procedure, grouped inner development splits are in the original manifests; the199 test rows were not used to tune that procedure. They have since been repeatedly inspected, so this is reused evaluation, not untouched new external confirmation.

| Feature | Meaning | Units / documentation |
| --- | --- | --- |
| Gender | Recorded gender; F/M encoding | source categorical |
| AGE | Age | years assumed; source dictionary incomplete |
| Urea | Urea measurement | source units not verified |
| Cr | Creatinine measurement | source units not verified |
| HbA1c | Glycated haemoglobin measurement | source units not independently verified |
| Chol | Cholesterol | source units not verified |
| TG | Triglycerides | source units not verified |
| HDL | High-density lipoprotein | source units not verified |
| LDL | Low-density lipoprotein | source units not verified |
| VLDL | Very-low-density lipoprotein | source units not verified |
| BMI | Body mass index | usual kg/m2; source dictionary incomplete |

The primary source does not specify a complete units dictionary or an independently audited label adjudication protocol. Do not silently convert these columns into PIMA/Kaggle units or combine the schemas. The original dataset lists a sugar measurement concept, but the actual CSV's11 model predictors are those listed here; do not invent a glucose column.

HbA1c-inclusive and HbA1c-excluded models are separate historical ablations using the same grouping. Selected OOF without HbA1c:accuracy93.20%,F196.02%. Neither ablation alone establishes freedom from label leakage; laboratory values may have contributed to the diabetes label. Exact ablation/class-wise results are preserved in evidence/HISTORICAL_HBA1C_ABLATION.json.

IID assignment uses four stratified grouped partitions of the development cohort; held-out hospital assignment is fixed independently by grouped stratification. Non-IID assignment uses whole training groups and label-skew Dirichlet alpha0.3, minimum20 records per hospital (fixed feasibility procedure, no score selection). The exact row assignments and their distributions are in evidence/MATCHED_PROTOCOL.json and COMPLETE_RESULTS.json. For DP, this public routing is fixed side information, not a privacy-protected grouping algorithm.
