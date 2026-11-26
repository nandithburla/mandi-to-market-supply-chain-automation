# Project Status: Mandi to Market Supply Chain Automation

**Status date:** 2026-11-26 (architecture section updated 2026-11-27) · **Commit:** `c18a86a` (+ this report)
· **Branch:** `main` (local only, not pushed)
**Phase:** Phase 0 (repository setup and application hardening; previously numbered "6A and 6B") complete.
Next: Phase 1 (local environment); Phase 2 is blocked until the AWS account issue is resolved with AWS Support.

> **Architecture update 2026-11-27:** deployment target changed from two EC2 servers (app + Nagios) to
> **Amazon EKS** (Docker images in ECR, Kubernetes, NGINX Ingress, Helm, Prometheus/Grafana, GitHub Actions CI/CD)
> plus a separate Nagios EC2 configured by Ansible. Jenkins is not used. See `docs/ARCHITECTURE.md`,
> `docs/DEVELOPMENT_PLAN.md`, `docs/DECISIONS.md`. All results below remain valid.

## 1. Summary

The Mandi-to-Market application (React + FastAPI + SQLite + AI assistant) has been moved into this new
private repository, cleaned up, corrected and verified locally. It is ready to be containerised and deployed to
Amazon EKS (with Terraform, Kubernetes, GitHub Actions, Ansible-configured Nagios and Prometheus/Grafana) once a
working AWS account is available.

| Area | Result |
|---|---|
| Automated tests (clean checkout, fresh venv) | **162 / 162 pass** (original 35 + 127 new) |
| Database validation | **11 / 11** must-match checks pass |
| Assistant evaluation (database mode) | **26 / 26** questions routed and filtered correctly |
| Deployment rehearsal (systemd, latest commit) | **26 / 26** checks pass |
| Arrivals valued in market value | **19,996** arrivals, each exactly once |
| Secrets in git history | **none** (only deliberate fake test keys) |
| Original repository | untouched (last push 2026-09-22) |
| AWS resources | none created |
| GitHub pushes | none; new private repo still empty |

## 2. What was done

| # | Change | Evidence |
|---|---|---|
| 1 | Application imported unmodified from the original repository (first commit), then changed only in later commits | `git log` |
| 2 | Streamlit and Plotly removed (old dashboard files, `st.secrets`); `kpis.py` moved into the backend | API memory 339 → 280 MB; tests prove neither is imported |
| 3 | Crop names corrected: Kanak→Wheat, Makki→Maize, Narma→Cotton, Dhaan/चावल→Rice, Ganne Wheat→Sugarcane | `database_validation.md` §3–9 |
| 4 | AI assistant rebuilt: 12 read-only database tools, entity extraction (Hindi/Punjabi crop names, mandis, states, periods), validated LLM planning, number check, database fallback | `agent/`, 84 assistant tests, `eval_assistant.py` |
| 5 | Risk bands made continuous (Low 0–30, Medium >30–60, High >60–80, Critical >80–100); scores unchanged | `test_risk_bands.py`; all 57 mandis classified |
| 6 | Market value Rule A: prices averaged per (mandi, crop, date) before joining; per-mandi view joins on `arrival_id` | `market_value_investigation.md`, `database_validation.md` §10 |
| 7 | Market value labelled as an estimate with its coverage (API + dashboard) | `/api/overview` → `market_value_coverage_pct`, `market_value_basis` |
| 8 | React built locally (not on the server) | 484 MB peak build RAM kept off the runtime (in EKS it moves to the Docker build stage) |
| 9 | Production runtime rehearsed with a systemd unit (non-root, read-only DB) | `deployment_rehearsal.md` (superseded as a deployment template by the EKS design; results still valid) |

## 3. Key figures

| Figure | Original project | Now | Why |
|---|---|---|---|
| Crops | 12 labels | 7 crops | local names merged |
| Wheat average modal price | ₹2,537.08 | ₹2,317.18 | sugarcane ("Ganne") rows removed from wheat |
| Market-value rows | 20,066 | 19,996 | one row per arrival |
| **Estimated market value** | ₹1,467.9 million | **₹1,710.0 million** | crop fix matches more arrivals (+); Rule A counts each once (−5.47%) |
| Per-mandi view arrival total | inflated by +21.9% | exact | join on `arrival_id` |
| Mandis with a risk category | 56 of 57 | 57 of 57 | continuous bands |
| Total arrivals, avg price, % below MSP, risk scores | — | unchanged | per-row values untouched |

## 4. Important limitation: estimated market value

**The estimated market value is NOT total market revenue.**

- It is arrival quantity × the **average recorded modal price** for the same mandi, crop and day.
- Only **9.08 % of arrival quantity** (1,808 of 19,996 arrivals) has such a same-day price. The remaining
  ~91 % of arrivals is **not valued at all**, so ₹1,710.0 million describes only that 9.08 % slice.
- The dashboard card is marked "Est. Market Value*" with "*Only 9.1% of arrival qty has a same-day price",
  and the API returns the coverage with every overview response.

## 5. Verification performed for this report

1. **Clean environment:** `git archive` of commit `c18a86a` into an empty folder, new venv from
   `requirements-dev.txt` with `--no-cache-dir --only-binary=:all:`. Raw checksums OK, **162/162 tests**,
   assistant **26/26**, Streamlit/Plotly not installed.
2. **Deployment rehearsal on the latest commit:** system user `mandi`, venv from system Python 3.14.4 with only
   the pinned runtime requirements (57 s install), systemd unit with the production command. **26/26 checks**,
   including: service active/enabled, non-root, localhost-only, health `"healthy"`, all endpoints 200, assistant,
   57 mandis classified, market value ₹1,709,974,199 with 9.1 % coverage label, journal clean, crash restart,
   manual stop/start. Memory 281 MB. All rehearsal artefacts removed afterwards.
3. **Database read-only for the application user** (all PASS): cannot append to the file, cannot write via SQLite
   (`CREATE TABLE` rejected), cannot create files in the data directory, database byte-identical to the
   committed file after the attempts; reading via SQLite works. File `root:mandi 0640`, directory `0750`.
   The application itself also opens the database read-only (`mode=ro`) for health checks and the assistant.
4. **Git history:** 8 commits on `main`, all by Nandith Burla <nandithburla8341@gmail.com>; `git fsck` clean;
   no remote branches fetched; nothing pushed. Secret scan of every added line in every commit found only the
   two deliberate fake keys in `tests/test_agent_api.py` and `tests/test_agent_llm.py`
   (`sk-or-test-NOT-A-REAL-KEY-123`, `sk-or-secret-value`), which test that a key never leaks. No AWS keys,
   private keys, tokens, old AWS account IDs, `.env`, `tfstate`, `tfvars`, vault or inventory files.
   Repository size 23 MB (the 18 MB database appears in three versions).

## 6. Known limitations and open items

| Item | Status |
|---|---|
| Market value covers 9.08 % of arrival quantity | data limitation; labelled everywhere |
| Price records' district rarely matches the mandi's district (4.9 %) | synthetic-data quirk; district not used for matching |
| 1,061 price records have no mandi ID | used in crop-level figures, excluded from mandi rankings |
| Dashboard weather page still shows the summed-sensor rainfall | assistant uses per-reading rainfall; dashboard page unchanged |
| AI path tested with simulated OpenRouter replies only | real test after the new key is stored as a Kubernetes Secret (Phase 8, decision D5) |
| `httpx` deprecation warning in tests | harmless; `httpx2` deliberately not adopted |
| Rehearsal ran in WSL, not in a container on a cluster | first proof in a clean environment: Docker image (Phase 6a) and EKS (Phase 8) |
| System page text and two code comments still describe the EC2/systemd design | to update in Phase 8 (decision D18) |

## 7. Evidence files

- `docs/reports/database_validation.md`: rebuild validation (11/11), every expected difference explained
- `docs/reports/market_value_investigation.md`: evidence for Rule A (state before the fix)
- `docs/reports/deployment_rehearsal.md`: systemd runtime rehearsal (evidence; no longer a deployment template)
- `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT_PLAN.md`, `docs/DECISIONS.md`, `docs/SETUP_LOCAL.md`: current plan
- `docs/reports/data_quality_report.json`: pipeline data-quality report
- Reproduce: `app/backend/scripts/rebuild_and_validate.sh`, `scripts/eval_assistant.py`, `pytest`

## 8. Next steps

Updated 2026-11-27 for the EKS architecture (full plan: `docs/DEVELOPMENT_PLAN.md`).

1. **AWS account:** resolve the earlier suspension with AWS Support before opening or using any new account.
2. Phase 1: install Docker Engine, kubectl and Helm in WSL (decisions D12, D19).
3. Phase 6a (no AWS needed): build and test the frontend and backend Docker images locally.
4. Phase 2: secure AWS CLI access (no secrets in chat), regional pricing review incl. EKS ($0.10/h control plane).
5. Phases 3–5: Terraform (VPC, EKS, node group, ECR, IAM/OIDC, Nagios EC2) → ⛔ plan approval → apply.
6. Phases 6b–11: push images to ECR, deploy to EKS behind NGINX Ingress, Ansible + Nagios, Prometheus + Grafana.
7. Phases 12–15: GitHub Actions CI/CD (each push approved), end-to-end tests and demos, docs/viva, final review.
