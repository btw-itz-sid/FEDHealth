# Kaggle clinical-demographic research profile

Public rollout update: a separate four-client public run completed and its reviewed model is active on Render. See [PUBLIC_RELEASE_VERIFICATION.md](PUBLIC_RELEASE_VERIFICATION.md) for its session, exact parameter parity, assessment and restart checks. Local model/session IDs below remain local evidence.

The new `clinical-poly-logreg-v1` profile uses a separate schema from PIMA. The reference four-hospital experiment achieved **95.93% accuracy, 68.97% positive-class recall and 74.76% F1** on 19,196 held-out records. The negative-majority baseline achieved 91.25% accuracy with zero positive recall. These results do not establish clinical validity or a comparable improvement over the PIMA population.

## Source and audit

Source: [Kaggle, iammustafatz/diabetes-prediction-dataset](https://www.kaggle.com/datasets/iammustafatz/diabetes-prediction-dataset), version 1. Source SHA-256: `f233fc470e904201f35310d061cb46ca0a6bc7ca5c3e428b769fb4f87f69929b`. The download metadata labels the license “Data files © Original Authors.” Raw data is excluded from Git. Review redistribution and deployment rights separately before distributing the source files.

The source has 100,000 rows, 8,500 positive labels, no missing cells and 3,854 exact duplicate rows. The preparation removes all 223 rows in conflicting-label feature groups, then deduplicates the remaining feature vectors. This leaves 95,964 unique, nonconflicting rows with 8,391 positives. All cleaning is defined before splitting. Four disjoint, stratified public-data partitions have 23,991 rows each. They are simulated hospitals from one source, not independent hospital cohorts. Lack of patient/site identifiers prevents verification of person-level independence or collection provenance.

Columns: `gender,age,hypertension,heart_disease,smoking_history,bmi,HbA1c_level,blood_glucose_level,diabetes`. The target is known current diabetes status. HbA1c and glucose are contemporaneous measurements that may also inform diagnosis, so this is current-status classification, not forecasting future onset. Collection timing and the labeling process are not independently verified.

## Frozen evaluation and model

Seed 42 is fixed. Each hospital reserves 20% for final testing and 20% of the remaining development pool for validation. Totals: 61,412 training rows, 15,356 validation rows and 19,196 test rows. Duplicate feature vectors cannot appear across hospitals or splits after preparation.

All clients use the same fixed preprocessing coordinates: six scaled numeric inputs, one-hot gender/smoking categories, two squared laboratory terms and their interaction. There are 18 model weights plus one bias. The basis is data independent and does not encode clinical decision thresholds.

A frozen search compared two learning rates, balanced/unbalanced training, 10/20/40 rounds and three decision cutoffs. Selection used hospital-local validation only, maximizing positive F1 among candidates meeting validation accuracy ≥90% and recall ≥70%. The selected configuration uses learning rate 0.05, no class balancing, five local epochs, batch size 256, 40 FedAvg rounds, L2 penalty 0.0001, update clipping norm 5 and cutoff 0.35. The final test recall of 68.97% fell below the validation recall constraint and remains a material limitation. No cutoff or seed was changed to improve the observed test score.

Final confusion matrix: `[[17256, 261], [521, 1158]]`. Offline ROC-AUC is 0.962537 and average precision is 0.833114. Offline diagnostics use local benchmark predictions. Network clients transmit confusion counts only, so the app does not claim a network-pooled ROC-AUC.

The [full report](benchmarks/kaggle-four-hospital-v1.json) records all 36 validation candidates, split hashes, baseline and final results. The reference benchmark is an in-process calculation. A separate authenticated HTTP rehearsal also completed all 40 rounds with four Python processes: session `2f1ca9e1-b254-48fa-bdf0-bedfef1abcc1`. Its final 19 parameters match the reference exactly (maximum absolute error 0), and its aggregate confusion counts and scores match the report. Local evidence is `tmp/network-rehearsal-20261129-181455/evidence.json` and `candidate-parity.json`.

Candidate `network_fedavg_2f1ca9e1b25448fabdf0bedfef1abcc1`, version `network-clinical-v1-2f1ca9e1b254`, was reviewed and activated in the local development workspace. This does not deploy the candidate to the public Render service. The old PIMA model remains available for an explicit reviewed rollback.

## Reproduce and connect

```powershell
backend/ml-service/.venv/Scripts/python.exe scripts/download_kaggle_diabetes.py
backend/ml-service/.venv/Scripts/python.exe scripts/benchmark_kaggle_federation.py
backend/ml-service/.venv/Scripts/python.exe scripts/prepare_kaggle_hospitals.py
```

Open Hospital federation, choose **Clinical & demographic research**, select four hospitals and use 40 rounds for the reference schedule. On each Windows client, open `scripts/start-hospital-client.cmd`, enter the coordinator/session, browse its own `tmp/kaggle-four-hospital/hospital_[a-d]_clinical.csv`, enter that hospital's one-time key and connect. The launcher keeps credentials in memory, limits the child environment, displays real agent logs and stops only its own client process. Python CLI remains available on other platforms. Use Python 3.12+ and the hospital-client requirements.

The coordinator accepts 19 finite deltas only for this profile. PIMA sessions continue to require their original nine-parameter protocol. Session protocol, preprocessing and cutoff are immutable to the clients. Raw rows remain on client machines. Individual updates are visible to the coordinator; secure aggregation and differential privacy are not provided.

Completed sessions register inactive model candidates. Administrator review is required before activation. The assessment page loads the active model's input schema and history preserves that model's version. Clinical forms require all eight numeric/categorical measurements, and the API rejects stale forms for a different active profile. Do not use PIMA or mock-PIMA CSVs with this profile.

## Operational work

Status/task polling now reads a coherent session snapshot without row locks or writes. Actual updates retain transactional row locking, fixed training counts, stale-model checks and idempotency.

The private restore rehearsal command is `node backend/api/dist/database/restore-rehearsal.js --rehearse` after an API build. It requires the existing admin credentials through environment variables and PostgreSQL tools through `FEDHEALTH_PG_BIN` or the local portable tool directory. It takes a consistent read-only source snapshot, encrypts database/available model/CSV contents with authenticated encryption, restores into a newly created loopback PostgreSQL cluster, verifies every table count/archived file checksum and boots an isolated API/ML pair for login, synthetic prediction and history checks. Missing inactive historical artifacts are reported; a missing active artifact fails the rehearsal. The temporary encryption key and plaintext restore are removed afterward. This is a rehearsal, not a retained disaster-recovery backup or public failover.

The actual rehearsal completed on 30 November 2026 with status **passed-with-source-artifact-gaps**: nine tables restored, all row counts and archived file hashes matched, and the restored clinical model served a fictional assessment that was saved with its version. Of 50 model registry rows, 15 artifacts were available and 35 inactive historical files were already missing at the source. Those missing files were not reconstructed or silently called backed up. Evidence is `tmp/database-restore-2026-11-30T05-19-18-022Z/evidence.json`. Source records were not modified by this rehearsal.

Point-in-time local checks also passed for database/ML readiness, active-model availability and anonymous assessment-history rejection (401). Email delivery, MFA, retained off-site backups, external monitoring, secure aggregation and independent clinical validation remain separate production work.
