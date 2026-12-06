# Limitations to carry into the paper

1. Four logical hospitals are simulated partitions of one public dataset; the network processes are independent, the institutions are not.

2. The Iraqi source has only1,000 records,156 N/P minority records and31 minority test records; confidence intervals are wide.

3. HbA1c and other diagnostic measurements may overlap the original labeling criteria; label provenance/adjudication is incomplete. Ablation does not eliminate this risk.

4. Task is current-status classification, not future diabetes onset, treatment selection or clinical diagnosis.

5. The same public outer-fold0 cohort has been inspected repeatedly. It is not fresh external validation or a new confirmatory test.

6. No prospective, external hospital or clinical validation is available. No all-datasets/general-world superiority claim is supported.

7. Minority F1 and specificity remain limitations; Non-IID recall improves at the expense of specificity. All three DP candidates fail minority classification at the frozen cutoff.

8. Conditional group intervals and three seeds do not capture all selection/noise/transport uncertainty. No universally superior ranking is established.

9. DP budgets cover a conditional training mechanism with public routing/counts only; no end-to-end, membership/count, patient, client, secure aggregation or cryptographic production guarantee.

10. Historical non-private models, grouping/statistics and SHAP releases are not retrospectively made private by the new DP experiments.

11. Communication numbers describe logical tensor serialization budgets. Actual HTTP/TLS/JSON bytes, retries and historical network training wall time were not measured.

12. KernelSHAP is approximate and background-dependent. Correlated features affect attributions; explanations are not causal medical conclusions.

13. Selected HTTP accuracy94.47% remains below the aspirational97% target. Centralized HGB results are separate architectures/scopes, not federated scores.

14. Free Render is a staging demonstration with cold starts, ephemeral files and limited resources; authenticated public Iraqi/SHAP release remains unverified until separately approved deployment.
