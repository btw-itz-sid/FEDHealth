# Local four-client verification — 29 November 2026

The existing local development administrator signed in through the actual React login form. The frontend ran at `http://127.0.0.1:5173`, Nest API at port 3001, and FastAPI at port 8000. The old ML worker was identified by its exact listener PID and this checkout's virtualenv parent, then restarted to load the new artifact route. No public release, database cutover, account role change or credential change was performed.

## Recorded run

- Session: `d7e3588d-b82e-412f-ac15-d8958a5b2e7b`.
- Local page: `http://127.0.0.1:5173/federation?session=d7e3588d-b82e-412f-ac15-d8958a5b2e7b`.
- Four distinct hospital records were created through Administration: Hospital A–D — public-data demo.
- Four independent Python processes each read one separate public-data CSV locally. All processes ran on this laptop; this is not a real deployment at four hospitals.
- Each source has 192 records: 122 training, 31 reserved validation, 39 final test. Combined training count 488; final test count 156. Validation was reserved, not used for tuning.
- All 20 rounds completed with four updates each. Every global parameter was independently reconstructed from the recorded sample counts and deltas; all arithmetic checks passed.
- Final client-reported held-out accuracy **69.87%**, recall **75.00%**, precision **56.00%**, F1 **64.12%**. Confusion matrix `[[67, 33], [14, 42]]`. No pooled ROC-AUC was calculated.
- Candidate: `network_fedavg_d7e3588db82e412fac15d8958a5b2e7b`, version `network-v1-d7e3588db82e`.
- The candidate artifact served a separate synthetic inference check through FastAPI. Its probability matched a direct calculation from the saved nine global parameters to within 1e-6.
- The candidate was registered **inactive**. The existing approved simulation model `fedavg_20261129_140657_9c14ba` was retained. The network run is an architecture demonstration, not an accuracy improvement over the previous 70.51% result. Do not tune against the final test set to improve this headline.

Evidence is local and gitignored: `tmp/network-rehearsal-20261129-170745/evidence.json`, `candidate-prediction-check.json`, and four client logs. Session credentials and administrator passwords are not in the evidence. The coordinator retains session/round history in the configured development database. The candidate's pipeline/metadata are in the local model store.

## Browser checks and fixes

The actual session creation form selected four distinct hospitals and produced masked one-time credentials. A separate disposable connection-form session was cancelled; it retains its history and no longer displays credential controls. The completed actual training session showed all four training/test counts, final scores and the nine-parameter numerical inspector. The registry showed the candidate, federation evidence link and administrator release review; activation remained disabled without a review reason.

An empty assessment was rejected before generating a result. The example assessment produced 8.8% using the retained approved model, and its saved history details showed the same `v1.0_20261129_140657` version and all eight inputs. That assessment is separate from the new candidate's direct inference parity check; do not present it as using the inactive network candidate.

The walkthrough corrected stale home-page wording that called all clients a single process, made Hospital federation the research entry point, updated the login illustration to four hospitals, kept action errors from being cleared by background polling, removed contradictory local client URL instructions, hid cancelled-session credentials, and used actual hospital names in the numerical trace. The trace labels the reconstructed value as “Starting + sent delta”, which remains accurate when clipping changes the raw local update. The frontend production build passes.

Use `scripts/rehearse_network_clients.py` to repeat the local run with existing administrator credentials supplied through `FEDHEALTH_ADMIN_EMAIL` and `FEDHEALTH_ADMIN_PASSWORD`. It accepts only the prepared public-data demo, verifies source checksums, connects only to the loopback API, launches separate agents, checks round arithmetic and registers an inactive candidate. It never assigns roles or activates a model. Client processes receive only the operating-system environment they need and their own session key. If interrupted before completion, inspect or cancel the recorded session in the app; no lost keys are recovered from logs.

## Staging snapshot work, paused before deployment

A manual snapshot of the dedicated Neon `fedhealth-staging` production branch was created at **2026-11-29 16:58:23 UTC**. Neon successfully restored it into a separate branch, `br-lingering-water-bfqbruh8`, leaving the serving branch `br-bitter-scene-bfs23kzr` unchanged. An aggregate-only query on the restored branch returned one account, zero datasets/experiments/models/assessments, and two applied migrations. No credential hashes or personal rows were exported. This establishes a successful snapshot restore and readable old schema; it does not establish full application restore acceptance or verify nonempty model/history restoration.

The user then requested local-only testing. Public deployment and migrations remain on hold. The restored branch and snapshot were retained; no destructive restore, connection migration, paid upgrade or environment-secret change was performed. Before resuming a public rollout, recheck source state, current backup coverage, administrator access and all staging acceptance gates in `network-hospital-clients.md`.
