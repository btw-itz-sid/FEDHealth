# Separate Opacus experiments: exact privacy scope

| Noise sigma | Accuracy | Recall | Positive F1 | Minority F1 | Specificity | ROC-AUC | Accountant epsilon (reference) | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.8 | 84.42% | 100.00% | 91.55% | 0.00% | 0.00% | 97.75% | 23.5801 | 39.98 |
| 1.2 | 84.42% | 100.00% | 91.55% | 0.00% | 0.00% | 97.31% | 11.1813 | 22.23 |
| 2.0 | 84.42% | 100.00% | 91.55% | 0.00% | 0.00% | 97.33% | 5.2038 | 14.37 |

delta=0.00001 for each conditional mechanism bound. All three runs use13 communication rounds x2 local epochs. C=1.0 clips each record's entire parameter-gradient norm; Gaussian standard deviation is sigma*C BEFORE expected-batch normalization. Fixed negative class weight1.5 is inside the per-record loss. Adam receives clipped/noised gradients; L2 optimizer postprocessing and final delta norm clipping5 do not expose unnoised per-example gradients. Models start from public Xavier initialization, NEVER the fitted non-private checkpoint.

Each client uses an Opacus Poisson loader: q=1/ceil(n_k/32); each epoch has ceil(n_k/32) steps; expected batch size is the framework's n_k*q normalization, not necessarily32. Empty batches still take a noise-only step. Each client's RDPAccountant persists across all13 rounds (optimizer moments reset, accountant does not). Exact q,steps and histories are in COMPLETE_RESULTS.json. Sequential local-step composition and conversion to epsilon use the framework's RDP orders; four fixed disjoint client populations allow a conditional parallel bound=max(client epsilon).

Releasing ALL THREE runs on the same training cohort requires sequential composition. Their histories are merged in RDP space before converting at the same delta; the resulting worst-client conditional epsilon is **28.031773**, not three unrelated budget claims. Independent randomness seeds for noise/sampling use OS entropy and are not saved. Public initialization is reproducible; realized DP weights/probabilities are preserved and reload exactly; stochastic training cannot be replayed bit-for-bit from published initialization alone.

## Why these are not end-to-end formal privacy claims

Privacy unit is one training RECORD, not a patient. The accountant uses the subsampled Gaussian add/remove-record convention CONDITIONAL on a fixed, publicly known split/hospital routing and public sample-count weights. Cohort construction, label-stratified routing, transitive profile grouping and sample counts were not privatized. Do not claim membership/count privacy or privacy for a new private grouping operation. Patient numbers repeat, so one person's records may affect more than one clipped example; record-level bounds do not equal patient-level bounds.

Important qualification:the actual dataset loader derives its sample rate,number of steps and aggregation weights from published client counts. A standard add/remove neighbor changes those counts;conditioning them as fixed public metadata is not a proof of an end-to-end add/remove-record guarantee, nor a proof for replace-one adjacency. The numeric epsilons are therefore REFERENCE accountant outputs for the stated fixed sampling schedules,not a verified DP bound for the full executed pipeline. Establishing such a bound requires a separately reviewed fixed-capacity/null-record mechanism or private count/routing/preprocessing accounting,with the correct adjacency analysis. No such extension was retroactively assumed for these three runs. Reporting as noise-utility analysis is required.

Data-dependent mean/scale/quantile fitting of the non-private encoder is excluded. The DP experiments instead use pre-existing fixed v1 engineering centers/scales and data-independent offsets[-1,-0.5,0,0.5,1] for each numeric hinge grid. These are not refitted. No balancing/SMOTE, test-selected thresholds, private warm start, private training loss output or private SHAP background is used. Reported convergence uses PUBLIC held-out loss evaluated on DP weights (postprocessing); it never tunes a configuration.

The public evaluation cohort is outside the protected training unit. This is NOT a DP release of confidential held-out labels. Existing raw public SHAP backgrounds, historical models and other non-private releases are outside these accountants. If those releases on the same protected cohort are considered jointly, there is NO finite end-to-end epsilon established by this work.

secure_mode=False uses PyTorch pseudo-random noise; the cryptographically hardened Opacus/torchcsprng path was not verified here. Numerical/RNG implementation attacks are outside the experimental accountant. Coordinator sees local noised updates; clients must implement clipping/noise honestly. No secure aggregation, client-level DP, patient-level DP or malicious-client guarantees. Therefore use the paper wording **'Opacus-accounted conditional training mechanism and noise-utility study'**, not 'the application guarantees differential privacy'. Historical 'DP-configured' results remain historical unverified configurations.

## Utility outcome and comparability

All three froze cutoff0.5 and produced confusion matrix[[0,31],[0,168]]:100% diabetic recall but0% specificity,0% minority F1 and50% balanced accuracy. High positive F1 in this imbalanced cohort must not be presented as successful clinical discrimination. These candidates are inactive and do not replace the non-private model.

The baseline uses the same architecture/cohort/schedule/loss/learning rate, but a DIFFERENT data-fitted encoder, non-Poisson batches and NumPy float64. DP candidates use data-independent hinges, PyTorch float32, per-example clipping and stochastic Gaussian noise. Thus the utility drop cannot be attributed to Gaussian noise alone. Only these three predetermined configurations were run; no post-test threshold adjustment or tuning was performed. One noise realization per configuration; grouped CIs are conditional on those realizations, not uncertainty across private-training randomness.

Opacus1.5.4 /Torch2.9.1 versions and candidate hashes are included. The DP experiment is offline orchestration of four separate client model/engine instances, not DP support in the actual HTTP hospital coordinator. Per-example clipping arithmetic, accountant continuation/composition, parameter ordering and checkpoint reload were tested. Source:[PrivacyEngine](https://opacus.ai/api/privacy_engine.html),[RDPAccountant](https://opacus.ai/api/accounting/rdp.html).
