# Reproduce without overwriting evidence

The publication ZIP excludes raw CSVs, trusted checkpoints and database dumps. Obtain the public source from its cited DOI and verify SHA256 first. Obtain preserved trusted model artifacts through the project owner; never load untrusted joblib/pickle files. PRESERVED_MODEL_MANIFEST.json maps local artifact paths to hashes. The frozen split/protocol and evidence files are included, but original full training artifacts remain local. Do not rerun an existing study output directory:research scripts intentionally refuse to overwrite it.

Install core ML requirements from backend/ml-service/requirements.lock.txt; optional SHAP from requirements-serving-explainability.txt,plotting from requirements-explainability.txt;optional DP from requirements-dp.txt. Torch can be installed in a separate environment;the local run used tmp/torch-research-deps. No noise seeds are distributed;exact saved prediction/checkpoint replay is possible, exact stochastic private refitting is intentionally not promised.

Commands from repository root:

```powershell
# Tests; requires locally preserved evidence fixtures for research replay tests
backend/ml-service/.venv/Scripts/python.exe -m pytest backend/ml-service/tests/test_iraqi_explainability.py backend/ml-service/tests/test_iraqi_dp.py backend/ml-service/tests/test_iraqi_research_network.py backend/ml-service/tests/test_iraqi_network_mlp.py backend/ml-service/tests/test_iraqi_serving.py backend/ml-service/tests/test_batch_evaluation.py backend/ml-service/tests/test_prediction_service.py -q
npm --prefix backend/api test -- --runInBand
npm --prefix backend/api run build
npm --prefix frontend run build
# Frozen matched study, SHAP and DP research sources (already completed; do not overwrite runs)
backend/ml-service/.venv/Scripts/python.exe backend/ml-service/research/run_iraqi_matched.py
backend/ml-service/.venv/Scripts/python.exe backend/ml-service/research/explain_iraqi_network.py
backend/ml-service/.venv/Scripts/python.exe backend/ml-service/research/run_iraqi_dp.py
```

The three DP noise multipliers0.8/1.2/2.0,threshold0.5,13 rounds,2 local epochs and data-independent encoder are predeclared in DP_PROTOCOL.json. Their exact per-client accountants/checkpoint hashes and test scores are in COMPLETE_RESULTS.json. To replay statistics/curves, use the published score tables and whole-group bootstrap seed81821. Refit into a new versioned study only with a new declared protocol, not by deleting these outputs.

Four independent actual-client demonstration:

1. Start configured local PostgreSQL/Nest/FastAPI and the frontend. Use a LOCAL test database, not production .env credentials. Existing scripts/start-backend.ps1 starts the backends;Vite is frontend npm run dev. Use API origin127.0.0.1:3001, or Vite5173 only while its /api proxy is running.
2. Admin creates four assigned hospital research accounts and an Iraqi research-MLP session in Hospital federation. Profile must be iraqi-research-mlp-fedavg-v2,13 rounds. Download each hospital's separate session credential via the masked operator flow. Do not put keys in argv.
3. Each operator opens its own terminal/process, selects its own local labeled Iraqi CSV and uses FEDHEALTH_CLIENT_KEY as a private process environment variable. Repeat for A-D:

```powershell
$sessionKey = Read-Host 'Hospital session key' -AsSecureString
$env:FEDHEALTH_CLIENT_KEY = [Net.NetworkCredential]::new('', $sessionKey).Password
try {
  backend/ml-service/.venv/Scripts/python.exe backend/hospital-client/agent.py --server http://127.0.0.1:3001 --session <session-id> --csv C:\hospital\hospital-A.csv
} finally { Remove-Item Env:FEDHEALTH_CLIENT_KEY }
```

4. Watch rounds and the aggregation inspector;register final candidate inactive. Ordinary client data uses its local group-aware train/validation/test splitting and MUST receive its own evaluation. Do not paste the frozen199-record study metrics onto arbitrary new CSVs.
5. For the exact frozen real-stack integration, from backend/api run `node -r ts-node/register/transpile-only test/run-iraqi-stack.ts`. It creates a NEW isolated PostgreSQL cluster and four client processes, using preserved fixture preparation;it is a test harness, not a production deployment. PostgreSQL binaries default tmp/tools/pgsql/bin. The accepted existing run is tmp/iraqi-real-stack-EPO6ti,which should be preserved.
6. Scoped retained-cluster checks:`node -r ts-node/register/transpile-only test/verify-iraqi-frontend.ts ../../tmp/iraqi-real-stack-EPO6ti --completion-only` or `--xai-only`. These create only local test records and stop services afterward. Completion checks create a new isolated restore database;do not confuse its backup with production backup.

The hospital kit and full masked-credential operator procedure are in docs/HOSPITAL_OPERATOR_QUICKSTART.md. Independent-client credentials expire and are bound to a session/participant;never share one key among all hospitals. Raw rows stay local only during this training path;assessment/batch uploads are server-side inference.
