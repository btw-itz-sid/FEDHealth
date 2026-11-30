# Public research release — 30 November 2026

The existing free Render service is live at **https://fedhealth-demo.onrender.com**. This is a public-data research demo, with no established clinical validity. It is not an always-on clinical production service.

## Release and recovery point

- Application commit: `1f904df003ad03137d19eaf7d1d8f8d1033899fe`, merging reviewed PRs [#1](https://github.com/btw-itz-sid/FEDHealth/pull/1) and [#2](https://github.com/btw-itz-sid/FEDHealth/pull/2). Its file tree exactly matches the CI-tested branch head `ec72105ce9dc63ca859b2397e0dc94513c40f850`.
- Merged-main [Linux/PostgreSQL/Docker CI](https://github.com/btw-itz-sid/FEDHealth/actions/runs/46360755469) passed. Local checks covered 67 API unit/schema tests, 17 HTTP tests and 113 ML tests, plus API/frontend builds.
- Render deployment: `dep-dc6gndgu01pc73cb7k80`, explicitly pinned to the release SHA. Render recorded it live at 11:09 AM IST, 30 November. Auto-deploy remains off; the Free plan was retained.
- Before migrations, Neon created the retained data-and-schema branch `pre-clinical-release-20261130` (`br-spring-union-bfl4eqfm`) from the serving `production` branch (`br-bitter-scene-bfs23kzr`). The copy was queried successfully and contained the existing two accounts, one dataset, no models/assessments and two migrations. It does not auto-delete. The earlier snapshot/restore branch was retained as well. No destructive restore, paid upgrade, development-account migration or database-URL change occurred.
- The release applied the two additive hospital/federation migrations. Read-only verification found four applied migrations. Existing accounts and dataset records were retained; unassigned legacy research records remain administrator-only.

## Actual public four-client run

- [Session](https://fedhealth-demo.onrender.com/federation?session=4ac6f170-ac44-4cec-82b1-f56d2098a923): `4ac6f170-ac44-4cec-82b1-f56d2098a923`.
- Four distinct public-data demo hospitals were created through the deployed Administration UI. No existing account roles or passwords were changed.
- Four independent Python processes on the operator's laptop each read one frozen Kaggle clinical CSV locally and connected over certificate-verified HTTPS to the public coordinator. These are four simulated partitions of one public source, not four real hospital cohorts. No CSV rows were uploaded to the coordinator.
- All 40 rounds and four final local evaluations completed. Each CSV has 23,991 rows: 15,353 training, 3,839 reserved validation, 4,799 held-out test. Totals: 61,412 training, 15,356 validation, 19,196 test.
- Accuracy **95.9262%**, precision **81.6068%**, recall **68.9696%**, F1 **74.7579%**. Confusion matrix `[[17256,261],[521,1158]]`. The always-negative baseline is **91.2534% accurate with zero positive recall**. This repeats the frozen benchmark; it is not independent external validation or a PIMA improvement.
- All 40 persisted round traces were independently reconstructed. Maximum arithmetic error was `1.11e-16`; continuity error was zero. All 19 final parameters exactly matched the offline reference (maximum difference zero). Client processes exited successfully.
- Candidate `network_fedavg_4ac6f170ac444cec82b1f56d2098a923`, version `network-clinical-v1-4ac6f170ac44`, was registered inactive, reviewed with an explicit limitation-aware reason, then activated through the public administrator UI. The registry stores the real 1,092-byte pipeline and matching metadata in Neon.

Source audit, duplicate/conflict removal, validation-only selection and the fixed decision cutoff are documented in [KAGGLE_CLINICAL_PROFILE.md](KAGGLE_CLINICAL_PROFILE.md). No threshold, seed or training schedule was changed after observing final test results.

## Browser and restart acceptance

The existing staging administrator signed in with its existing credentials. A blank clinical form was rejected with all eight fields marked invalid and no result. Fictional example A produced **0.1%**, recorded as the active clinical model version; history retained all eight submitted inputs. This fictional example checks application behavior, not accuracy.

Render recorded **Service restarted by you** at 11:23 AM IST. After that real restart, the existing authenticated session and saved assessment remained available, and a fresh prediction for the same fictional example again returned 0.1% using `network-clinical-v1-4ac6f170ac44`. Model bytes were restored from database storage into the new service runtime. The completed federation and active-model choice remained available.

Point-in-time public checks passed after restart:

- `/api/v1/health/ready`: 200, database and ML ready.
- `/api/v1/health/assessment`: 200, active model available.
- `/api/v1/predictions` without authentication: 401.
- `/api/v1/federations` without authentication: 401.
- Anonymous requests to a nonexistent client task: 404; no session or credential data returned.

Local, gitignored evidence is in `tmp/public-release-20261130/`: four client logs, `client-evidence.json`, `final-round.json`, `parameter-parity.json`, `persistence-before-restart.json`, `all-rounds-verification.json`, `final-health-check.txt` and browser screenshots. No administrator password or plaintext client key was saved in these evidence files. One-time client keys were handed to the processes through a one-use encrypted envelope, removed after consumption; its private decryption key stayed in memory.

## Guide demonstration and limits

Open the public session, show the four reported training/test counts, choose a recorded round and inspect the weighted FedAvg calculation. Then show held-out scores with class balance, the approved registry model, and a fictional assessment with saved history. For a fresh training demonstration, create a new session immediately before use, select the clinical profile and 40 rounds, and connect each hospital's matching CSV/key through the Windows launcher or Python agent. Existing completed-session keys are unnecessary for viewing its evidence.

Free hosting can sleep after inactivity and delay the first request; open the app before the meeting. Cold-start latency and sustained multi-user load have not been benchmarked. Only public or fictional records should be used. Individual updates remain visible to the coordinator and may leak information; this protocol has no secure aggregation, differential privacy, attestation or independent verification of client counts. Email delivery, MFA, a retained off-site backup schedule, external alerting, independent clinical validation and real-hospital governance remain production work. Bootstrap secrets are still private in Render; their eventual removal must be coordinated with secure retention of the administrator's own password/recovery key.
