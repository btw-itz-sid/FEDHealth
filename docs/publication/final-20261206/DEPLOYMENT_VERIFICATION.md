# Release preparation and exact public status

Read-only Render inspection:service srv-dc63cd2jnfac73dhu3g0;Docker Free;Oregon;main branch;Dockerfile ./Dockerfile.staging;context .;auto-deploy OFF;health path /api/v1/health/ready. Last successful deployed commit **67af64910f878a16a6b3772a3dc17e49ae0b8593** (deploy dep-dc77ee49v7es73akhqsg). This is older than the local Iraqi/SHAP implementation. No settings or environment values were changed/revealed.

Public checks:{"/api/v1/health": {"status": 200, "seconds": 47.493, "response": {"status": "healthy", "service": "fedhealth-api", "version": "0.1.0", "timestamp": "2026-12-05T19:23:02.518Z"}}, "/api/v1/health/ready": {"status": 200, "seconds": 0.791, "response": {"status": "ready"}}, "/api/v1/models": {"status": 401, "seconds": 0.347}, "/login": {"status": 200, "seconds": 0.264}}. Models returned401 unauthenticated, as expected. Current active public model IDs and current production migration table are **not verified**:no authenticated application session/database inspection was performed. An anonymous200 readiness response is not a migration inventory. Do not infer current model accuracy from the local candidate.

Local final tests:51 targeted Python tests;98 API tests across19 suites;both builds passed. Initial full API test run hit sandbox rename errors in temporary directories; the same persistence tests passed using workspace-local TEMP/TMP. The new real upload check found a genuine hidden-column CSV byte-loss bug in the outdated local checkout;metadata-only partial updates fixed it and the real test passed afterward. The current upstream main already contained the same fix plus restoration improvements;those12 upstream files were incorporated and retested before this release.

The final full API invocation passed97 tests and hit one5-second cold PGlite startup timeout. The affected six-test suite then passed with an explicit30-second allowance on only that database regression test. All98 unique tests were covered across those invocations. An additional broad core-Python suite did not complete within this bounded session and was interrupted;no passing result is claimed for it. The51 targeted research/serving tests passed separately. Full Linux CI remains a release gate.

Actual retained PostgreSQL test cluster:6 migrations applied. Backup created with pg_dump custom format, restored using pg_restore into a NEW isolated database, and counts for users/datasets/models/federation sessions/predictions/migrations and stored CSV bytes/round JSON compared. Details in evidence/COMPLETION_CHECKS.json. This is a verified TEST backup, **not a verified current production backup**. The dump stays private and is excluded from this ZIP.

Memory:observed Windows API+Python process-tree sum of individual peak working sets 374.8MiB (not simultaneous Linux cgroup peak, and not a load test). Render dashboard shows512MB RAM/0.1CPU. The measured research inference fits locally under that nominal limit, but Linux Docker build/runtime and concurrent workloads remain a release gate. Docker is unavailable locally. SHAP-only serving dependencies were added to Dockerfile.staging; Torch/Opacus/plotting are excluded from the serving requirements. SHAP is lazy-imported and serialized. Do not assume free-plan clinical/production readiness.

Prepared private candidate:output/private-release/iraqi-20261206/. Original pipeline hash is unchanged. Metadata embeds the bound training-only SHAP reference so database restoration can restore explanations without clinical rows in Git. Candidate prediction/explanation reload passed. Candidate remains inactive and unregistered in production. No private candidate files are included here.

## Release steps requiring explicit owner approval

1. Securely provision database access outside chat/logs. Inventory applied production migrations and released/active model IDs with a read-only admin/database session.
2. Create a timestamped current-production pg_dump custom backup via private environment credentials, record SHA256, restore it into a NEW isolated database and verify counts, model artifact hashes, round JSON and CSV bytes. Freeze the backup manifest and record the previous active model/commit. Do not overwrite/drop a production database for a restore rehearsal.
3. Run Linux CI/Docker image build and a512MB-cgroup inference+SHAP+batch check. Review migration diff; this phase adds no migration files. The startup script automatically runs pending migrations, so a deployment itself is a database-change boundary and requires approval.
4. Only after explicit approval:push the prepared local commit, deploy that exact commit manually in Render, and verify /login,/api/v1/health,/api/v1/health/ready and authenticated ordinary-user/admin flows. Retain all existing environment variables/users/datasets/artifacts.
5. After separate review/approval, import the private Iraqi candidate as INACTIVE with original model/version/hash and exact fold0 evaluation provenance; validate prediction/SHAP parity after a restart. Review and release/activate only through the existing administrator registry controls. Do not copy OOF scores into its checkpoint metrics.
6. Verify four-client federation, CSV/ZIP and SHAP on the public release. If failing, stop activation and use Render's previous successful release; retain data and candidate inactive. Do not run destructive migration reversions or restore over new user data without a separately reviewed recovery plan.

## Commands (instructions only; no public action executed)

```powershell
# Local preparation/build (already executed)
npm --prefix backend/api run build
npm --prefix frontend run build
backend/ml-service/.venv/Scripts/python.exe scripts/prepare_iraqi_release.py
# Requires installed Docker, uses a separate release tag
docker build -f Dockerfile.staging -t fedhealth:iraqi-release .
# AFTER explicit owner approval and the backup/CI gates above
git push origin HEAD
# Render Dashboard -> Manual Deploy -> Deploy a specific commit -> prepared SHA
```

Set PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD privately in the process environment;never paste a connection URI/password into history or documentation. Use `pg_dump -Fc --no-owner --no-acl -f <private-new-backup.dump>` and `pg_restore --list <private-new-backup.dump>`;the list check alone is NOT a restore verification. Run pg_restore only into a new disposable isolated database with its own environment. Production backup/migration/active-model verification remains an explicit blocker, not a completed task.

[Render free service limitations](https://render.com/docs/free). No upgrades/purchases,Git push,production migrations,deployment or public activation occurred in this session.
