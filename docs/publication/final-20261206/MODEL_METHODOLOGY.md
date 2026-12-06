# Frozen neural methodology

Protocol: iraqi-research-mlp-fedavg-v2. Encoder:11 clinical features plus50 positive-part hinge coordinates, five knots for each of10 numeric predictors. Gender is F=0/M=1. Each hinge uses max(x-knot,0)/scale. The frozen reference encoder's means, scales and knots were fitted on the original801 outer-fold0 development records; these coordinates are reused unchanged for matched methods. This restricts the independent evaluation scope to that held-out fold.

Network: Linear61x64+b64 ->ReLU ->Linear64x32+b32 ->ReLU ->Linear32x1+b1. Parameter counts:3,968+2,080+33=6,081. Sigmoid converts the last logit to positive probability. Stored order is W1 row-major,b1,W2 row-major,b2,W3,b3. Shared initialization is data-independent Xavier using public seed20261205. The NumPy/TypeScript initialization parity test checks all6,081 coordinates.

Loss: weighted binary cross-entropy; fixed weight1.5 for N/P,1.0 for Y; no label-derived weighting in the matched procedure. Adam learning rate0.003; batch32; two local epochs per round; L2 coefficient0.0001;13 rounds. Adam moments reset at each round. Local parameter changes are norm-clipped to5 before aggregation. This UPDATE clipping is not per-example DP clipping.

FedAvg: w_(t+1)=w_t + SUM_k[(n_k/SUM_j n_j)*Delta_k,t]. All four clients receive w_t, perform their own forward/backward passes, and submit their parameter delta and sample count. The actual coordinator persists every accepted update and weighted global result in PostgreSQL. Raw CSV rows are not part of the independent-client protocol. Browser uploads/simulations have a different, centralized data flow.

Cutoff0.5 is frozen from the selected development procedure. The final matched experiments and DP experiments do not select thresholds on the199 test records. Original bounded model selection used grouped development-only validation and retained fold-specific selected procedures; see preserved historical report. No new optimization in this phase.

Matched seeds:20261205,20261206,20261207; split/partition seed42; Non-IID label-skew Dirichlet alpha0.3 with fixed feasibility seeds71031+attempt. Bootstrap seed81821,1,000 whole-group draws. Three seeds quantify sensitivity, not three independently sampled populations. All three configurations/results are retained rather than choosing the best seed.

DP uses the same61/64/32/1 dimensions and13x2 schedule, but a separate data-independent hinge encoder, Opacus1.5.4, PyTorch2.9.1 float32, Poisson sampling and per-example gradient clipping1.0. Adam acts on DP-SGD gradients (DP-Adam); this is not ordinary unmodified SGD. See its complete fixed protocol and scope below. It is not a strictly matched isolation of noise alone.

SHAP: KernelExplainer of the ACTUAL saved HTTP checkpoint; identity probability link;16 training-only reference groups;512 sampled coalitions;l1_reg=0. The11 original clinical features define coalitions; all derived hinges move together. All199 test records are explained after fitting. Exact checkpoint binding, assessment ownership, version, saved probability/rounding and numerical additivity are verified. The public training references are carried in private model metadata for deployment rather than clinical rows in Git.
