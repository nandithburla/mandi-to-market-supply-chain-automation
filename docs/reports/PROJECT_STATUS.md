# Project Status: Mandi to Market Supply Chain Automation

## CURRENT STATUS: AWS deployment, 2026-11-29 ~10:15 UTC (supersedes everything below)

Account `889038136425` ("Nandu", Free plan), region `eu-north-1`, profile `mandi` (IAM user `mandi-admin`).
Evidence for every line: `docs/TESTING.md` §4.

| Component | Status | Detail |
|---|---|---|
| Terraform infrastructure | **PASS** | 45 resources in local state: VPC 10.20.0.0/16, 2 public + 2 private subnets, IGW, 1 NAT gateway, routes, SGs, 4 IAM roles + GitHub OIDC provider, EKS, node group, Pod Identity, access entries, 2 ECR repos, Nagios EC2 |
| EKS cluster `mandi-eks` | **PASS** | ACTIVE, Kubernetes 1.37 (standard support), endpoint public + IAM-authenticated |
| Node group `mandi-demo-nodes` | **PASS** | 2 × **c7i-flex.large** Ready (t3.medium refused by the Free plan; owner chose c7i-flex.large) |
| ECR | **PASS** | `mandi-backend:1.0.0`, `mandi-frontend:1.0.0` (immutable, scanned on push) |
| App on EKS (namespace `mandi`) | **PASS** | backend 2/2, frontend 2/2, ingress routing, DB healthy; e2e suite 39/39 |
| F5 NGINX Ingress Controller | **PASS** (in cluster) | 2/2 pods, routing verified through the controller |
| **Public Network Load Balancer** | **PASS (since 02:58 UTC)** | AWS lifted the restriction; `mandi-demo-nlb` created automatically: http://mandi-demo-nlb-624022b6948dd85c.elb.eu-north-1.amazonaws.com/ |
| ~~Load balancer (old row)~~ | superseded | AWS: `OperationNotPermitted: This AWS account currently does not support creating load balancers. For more information, please contact AWS Support.` The Service stays `<pending>`; the controller retries automatically, so the NLB appears **without any further command** once AWS enables load balancers |
| **Public application URL** | **PASS: https://51-20-121-119.sslip.io/** | Fallback B (approved): Apache reverse proxy + Let's Encrypt on the Nagios EC2 → NodePort 31218 on both nodes → F5 NGINX Ingress; public e2e 33/33 from outside AWS (docs/TESTING.md §5, docs/PUBLIC_ACCESS_PLAN.md) |
| Nagios (Ansible) | **PASS** | **http://51.20.121.119:8080/** (your IP only, user `nagiosadmin`, password in Ansible Vault); 4 hosts UP, 19/19 services OK incl. 6 public HTTPS checks + certificate expiry |
| AI assistant (improved) | **PASS** | conversational, date-coverage aware, new turnover/season/crop/coverage tools; 198 tests + eval 34/34; OpenRouter key live via Secret `mandi-openrouter` (model ERNIE 5.5 Flash free, 50 calls/day), database fallback verified; backend 1.1.1 / frontend 1.1.0 |
| Prometheus + Grafana | **PASS** | 21/21 targets up, real data, dashboard `mandi-overview`, real alert fired and resolved; access via `kubectl port-forward` |
| GitHub Actions | **PASS** | pushed (`61b004e`, `1068b15`); CI/CD run #2 fully successful: tests, Docker checks, OIDC → ECR push → EKS rollout → verified; infrastructure checks pass (docs/TESTING.md §7) |
| ~~GitHub Actions (old row)~~ | superseded | `ci-cd.yml` + `terraform-checks.yml` written and validated locally (YAML parses, Ansible CI step simulated, fallback verify commands tested on the cluster); the OIDC deploy role exists in AWS. Not executed because nothing is committed/pushed: the commit was refused by a local tool permission check, so the owner must commit and push (all 58 changes are staged) and set repo variable `AWS_DEPLOY_ROLE_ARN` |

**Running now and billed per hour** (≈ $0.38/h ≈ $9.1/day while the NLB is blocked; ≈ $0.41/h with it):
EKS control plane $0.100, 2 × c7i-flex.large $0.182, NAT gateway + EIP $0.051, Nagios t3.small + IPv4 $0.027,
EBS 60 GB $0.007, ECR storage ≈ $0. Free plan credits: $100 (balance shown in the Billing console).

**Owner actions needed:**
1. **AWS Support case** (optional now that the HTTPS fallback works; Billing/Account support is free on every plan): console → Support Center → Create case →
   *Account and billing* → ask to enable Elastic Load Balancing for account 889038136425 in eu-north-1
   (message text in the final report). Nothing else changes when it is enabled.
2. After the NLB exists: `cd ansible && ansible-playbook site.yml` (adds the NLB checks to Nagios; the HTTPS proxy can then stay or be rolled back, docs/PUBLIC_ACCESS_PLAN.md).
   **Single point of failure:** do not stop the Nagios EC2 during the evaluation (public site + monitoring run there; a stop/start changes the IP and URL).
3. Stop/destroy after the evaluation: `docs/DEPLOYMENT.md` → "Stop / destroy" (needs your approval; uninstall
   nginx-ingress first).

---

**Audit date/time:** 2026-11-29 01:10–01:20 IST (2026-11-28 19:40–19:50 UTC) · **Audited commit:** `8b8b8b7`
· **Branch:** `main` (local only) · **Previous version of this report:** 2026-11-26, backed up outside the
repository at `~/work/audit-backups/2026-11-29/PROJECT_STATUS.md.bak`.

> **Status update 2026-11-29 (end of day), supersedes the audit snapshot where they differ:**
> - **Phase 1 COMPLETE:** D12 approved; Docker Engine 29.10.1 + Compose v5.8.1 (+ Buildx v0.39.1) installed in WSL
>   from Docker's official repository and verified (`hello-world` OK, no sudo needed).
> - **Folder structure D21 approved.**
> - **Phase 6a COMPLETE (all approved by the owner):**
>   - `mandi-backend:local` (python:3.14.10-slim, non-root uid 10001, read-only DB baked in per D1, 798 MB):
>     hardened container test 30/30, 162/162 tests inside the image.
>   - `mandi-frontend:local` (multi-stage Node 22 → nginx-unprivileged 1.30.6, uid 101, 91 MB): 21/21.
>   - `docker/docker-compose.yml` + `docker/gateway-nginx.conf` (local Ingress stand-in, only `127.0.0.1:8088`
>     published): 42/42 + browser check; configuration audit 47/47; gateway timeout corrected to 120 s; re-test 22/22.
> - **Nothing committed:** `docker/` untracked + doc edits uncommitted (HEAD `8b8b8b7`, 11 commits, nothing pushed).
> - **Next:** Phase 3 (Terraform code, local `init`/`fmt`/`validate` only), waiting for the owner's approval.
>   AWS (Phases 2, 4, 5, …) remains blocked by the account suspension.
> The audit findings below describe the state on 2026-11-29 *before* Docker was installed.

Legend: **[V]** = verified during this audit by running a command or test · **[R]** = taken from an earlier
report and not re-run (reason given) · **[N/A]** = cannot be verified yet (component does not exist).

## 1. Project overview

University DevOps project. A mandi (agricultural market) analytics app (React + FastAPI + read-only SQLite +
database-grounded AI assistant) is being prepared for deployment on **Amazon EKS** with Terraform, Docker/ECR,
Kubernetes + Helm, the F5 NGINX Ingress Controller, GitHub Actions, an Ansible-configured Nagios EC2 server, and
Prometheus/Grafana (architecture approved 2026-11-27, `docs/ARCHITECTURE.md`).

**Overall:** the application is complete and verified locally (Phase 0). **No DevOps implementation exists yet:**
no Dockerfiles, Terraform, Kubernetes manifests, Helm values, Ansible playbooks, Nagios configs or workflows.
Phase 1 is waiting on decision D12 (Docker). All AWS work is blocked by the previous account suspension.
*(Update 2026-11-29 end of day: Phases 1 and 6a are now complete; see the status update at the top.)*

## 2. Repository and Git status [V]

| Item | Value |
|---|---|
| Local path | `~/projects/mandi-to-market-supply-chain-automation` (WSL Ubuntu) |
| Branch / HEAD | `main` / `8b8b8b7f8316ebc81d9334278fc4a6c4ac529ae8` |
| Latest commit | 2026-11-27 15:04 UTC "Record approved architecture, D1 and D2; Phase 1: kubectl and Helm installed" |
| Local commits | 11, all authored and committed by Nandith Burla <nandithburla8341@gmail.com>; `git fsck` OK |
| Working tree (before this audit's two doc edits) | clean; ignored only: `app/frontend/dist/`, `app/frontend/node_modules/` |
| Remote | `origin` = `https://github.com/nandithburla/mandi-to-market-supply-chain-automation.git` |
| GitHub repo | exists, **PRIVATE**, owner `nandithburla`, created 2026-11-25, **empty** (0 branches, `git ls-remote` returns no refs) |
| Synchronisation | none: no upstream tracking branch; all 11 commits are local only; nothing pushed |
| GitHub description | still says "…Terraform, Ansible and Nagios deployment… on AWS EC2" (outdated; not changed: settings change needs approval) |
| Original repo | `nandithburla/mandi-to-market-supply-chain-optimizer`: PUBLIC, last push 2026-09-22, HEAD `287a366`; untouched; read-only clone `~/reference/mandi-original` has 0 changes |
| Offline snapshot | `E:\Saving project\` (folder + zip, made 2026-11-27, 11 commits); a snapshot, not kept in sync |

## 3. Local environment [V]

WSL Ubuntu 26.04 LTS (kernel 6.6.87.2-microsoft-standard-WSL2), systemd enabled.

| Tool | Installed | Version | Working | Notes |
|---|---|---|---|---|
| Git | yes | 2.53.0 | yes | |
| GitHub CLI | yes | 2.105.0 | yes | authenticated as `nandithburla` |
| Terraform | yes | 1.17.2 | yes (CLI) | no configuration to init/validate yet |
| Ansible / ansible-lint | yes | core 2.20.1 / 26.1.1 | yes | `ansible localhost -m ping` SUCCESS |
| AWS CLI | yes | 2.42.3 | CLI yes | **no credentials** (see §8) |
| Node.js / npm | yes | 22.22.1 / 9.2.0 | yes | frontend builds |
| Python | yes | 3.14.4 | yes | venvs in `~/venvs/` |
| kubectl | yes | v1.37.3 | client only | no kubeconfig, no cluster |
| Helm | yes | v4.3.2 | yes | no cluster, so `helm list` cannot connect (expected) |
| **Docker (WSL)** | **no** | — | **no** | `docker` on the WSL PATH is `C:\Windows\System32\docker`, an **empty 0-byte file**; no engine, no socket, no `docker` group |
| Docker Compose (WSL) | no | — | no | |
| Docker Desktop (Windows) | yes | 4.98.0 (client 29.9.2, Compose v5.6.1) | **not running** | AutoStart off; `docker-desktop` WSL distro stopped; engine pipe unavailable |
| Docker Desktop WSL integration | — | — | **not enabled** | no Ubuntu entry in Docker Desktop settings; `/mnt/wsl/docker-desktop` absent (cannot be fully confirmed while Desktop is stopped) |
| kind / eksctl | no | — | — | kind depends on D19; eksctl not in the plan |

## 4. Application status [V]

| Area | Result |
|---|---|
| Backend API | started with `run_server.py`; all endpoints 200: `/api/health, /filters, /overview, /arrivals, /prices, /weather, /risk, /transport`, filtered overview, SPA `/`; empty question → 400, 501-char question → 422 |
| Project smoke test `scripts/verify_api.py` | 9/9 sections passed ("ALL VERIFICATION TESTS COMPLETED SUCCESSFULLY") |
| Health / database | `"status":"healthy"`; counts 57 mandis, 25,000 arrivals, 12,000 prices, 15,000 weather, 10,000 trips; `ai.llm_configured=false` |
| SQLite read-only | a write through a `mode=ro` connection is rejected ("attempt to write a readonly database"); the app opens the DB read-only for health and assistant queries |
| Frontend | production build OK (into a temporary folder outside the repo); pages Overview, Weather, Risk, Assistant load in a browser with no console errors |
| AI assistant | database mode works (badge "Answered directly from the database", chart rendered); parameterised read-only SQL tools; OpenRouter path covered by simulated tests only (no real key) |
| Crop normalisation | 7 canonical crops; Ganne→Sugarcane, Kanak→Wheat, चावल→Rice |
| Market value (Rule A) | 19,996 rows = 19,996 arrivals = 19,996 distinct arrival IDs; ₹1,709,974,199.00; coverage 9.08 % (API: 9.1 %, labelled "not transaction revenue") |
| Risk classification | continuous bands (30→Low, 30.19→Medium, 60.01→High); Risk page 57 mandis: Low 7, Medium 50 |

## 5. Test results [V unless marked]

| Check | Result |
|---|---|
| Backend tests (`pytest`) | **162 passed**, 0 failed, 1 warning (Starlette: `httpx` deprecated in favour of `httpx2`; harmless) |
| Tests per file | agent_api 17 · agent_llm 16 · agent_tools 13 · agent_understanding 38 · api 9 · cleaning 14 · data_integrity 16 · kpis 7 · market_value 11 · risk_bands 16 · validation 5 |
| Assistant evaluation | **26/26** (database mode) |
| Raw data checksums | 6/6 OK |
| Database rebuild + validation | **11/11 must-match checks PASS**; rebuilt DB **byte-identical** to the committed DB; regenerated report identical to `database_validation.md` except the timestamp (generated outside the repo in `~/work/audit/`) |
| Frontend build | OK; warning: main JS chunk 786.6 kB (> 500 kB advisory) |
| Deployment rehearsal (systemd) | **[R] 26/26 on `c18a86a` (2026-11-25).** Not re-run: it creates a system user, a systemd unit and a venv, which this audit's no-install rule excludes. `app/` is unchanged since `c18a86a` (0 files), so the result still applies to the current code |

## 6. Docker status

**[V] NOT STARTED.** No Dockerfile or `.dockerignore` exists; no images exist locally (Docker Desktop's engine is
stopped and WSL has no engine). Image builds are not possible from WSL until D12 is decided and Docker is set up.

**Update 2026-11-29 (end of day): COMPLETE for local use (Phase 6a), approved by the owner.** Files in `docker/`:
`backend.Dockerfile` (+ `.dockerignore`), `frontend.Dockerfile` (+ allow-list `.dockerignore`), `frontend-nginx.conf`,
`docker-compose.yml`, `gateway-nginx.conf`. Local images `mandi-backend:local` (798 MB, uid 10001) and
`mandi-frontend:local` (91 MB, uid 101). Stack: `docker compose -f docker/docker-compose.yml up -d --build --wait` →
http://localhost:8088 (gateway only, bound to 127.0.0.1; all containers read-only, `cap_drop: ALL`,
`no-new-privileges`). Tests: backend 30/30 + 162/162 in image, frontend 21/21 + routing 7/7, Compose 42/42,
configuration audit 47/47, gateway re-test 22/22. Not yet done: image vulnerability scan (N7, needs a tool approval),
pushing to ECR (Phase 6b, needs AWS).

## 7. Terraform status

**[V] NOT STARTED.** No `.tf` files, no `infra/terraform/`, no state files. `terraform init/validate` not run
(nothing to validate). `~/.terraform.d` contains only Terraform's update-check cache.

## 8. AWS status [V]

- WSL: no credentials (`aws configure list` all `<not set>`, no `AWS_*` variables, `aws sts get-caller-identity` →
  "Unable to locate credentials"). `~/.aws` holds only the CLI's own session cache created by those checks.
- **Windows (`C:\Users\nandu\.aws\credentials` and `config`, dated 2026-09-22) exist.** They were not opened or
  used. They probably belong to a previous (suspended) account and must never be used for this project.
- **No AWS resources exist for this project.** AWS work is **blocked** until the owner resolves the previous
  account suspension with AWS Support and confirms an active account.

## 9. Kubernetes / EKS status [V]

NOT STARTED. No `k8s/` manifests, no `helm/` values, no kubeconfig in WSL, no cluster. A Windows
`C:\Users\nandu\.kube\config` (2026-11-03) exists; it was not opened or used and is unrelated to this project.

## 10. Ansible status [V]

NOT STARTED. No `infra/ansible/`, `ansible.cfg`, inventory or playbooks. Ansible itself works (local ping).

## 11. Nagios status [V]

NOT STARTED. No Nagios/NRPE configuration or install scripts. Design only (`docs/ARCHITECTURE.md` §5).

## 12. Prometheus / Grafana status [V]

NOT STARTED. No Helm values or dashboards; no cluster to deploy to.

## 13. GitHub Actions status [V]

NOT STARTED. No `.github/workflows/`; no OIDC role (needs Terraform + AWS). Nothing can run until code is pushed (approval-gated, D17).

## 14. Phase-by-phase status

| Phase | Status | Evidence |
|---|---|---|
| 0 Repo setup and app hardening | **COMPLETE** | 162/162 tests, 26/26 eval, 11/11 DB checks, byte-identical rebuild, smoke test 9/9, browser check (this audit) |
| 1 Local tools | **COMPLETE** (updated 2026-11-29) | Docker Engine 29.10.1 + Compose v5.8.1 installed and verified after D12 approval |
| 2 AWS account and pricing | **BLOCKED** | no credentials; account suspension unresolved (owner action with AWS Support) |
| 3 Terraform code | **READY TO START** (next; waiting for approval) | authorised as local preparation; no files yet; style/inputs need D13 (+ D3, D4, D11, D14 placeholders); `terraform plan` itself needs AWS credentials |
| 4 Terraform plan review ⛔ | **BLOCKED** | a real plan and prices need Phases 2–3 |
| 5 AWS resource creation | **BLOCKED** | needs Phase 4 approval and an active account |
| 6a Local Docker images | **COMPLETE** (updated 2026-11-29) | backend 30/30 + 162/162 in image; frontend 21/21; Compose 42/42, audit 47/47, re-test 22/22; all approved |
| 6b Push to ECR | **BLOCKED** | needs ECR (Phase 5) |
| 7 Connect to EKS | **BLOCKED** | needs a cluster (Phase 5) |
| 8 Deploy application | **BLOCKED** | needs Phases 5–7; manifests may be prepared locally (authorised) |
| 9 Ansible configuration | **NOT STARTED** | playbooks may be prepared/syntax-checked now; running needs the Nagios EC2 (Phase 5) |
| 10 Nagios monitoring | **NOT STARTED** | configs may be prepared now; node-metric checks also need Phase 11 |
| 11 Prometheus and Grafana | **NOT STARTED** | values/dashboards may be prepared now; deployment needs EKS |
| 12 GitHub Actions CI/CD | **NOT STARTED** | workflows may be written now; running needs OIDC (Phase 5) and push approval (D17) |
| 13 Full testing and demos | **NOT STARTED** | depends on Phases 8–12 |
| 14 Documentation and viva | **IN PROGRESS** | architecture, plan, decisions, setup and reports exist; README, diagrams, runbooks, viva script missing |
| 15 Final review and push ⛔ | **NOT STARTED** | end gate |

## 15. Open decisions

Approved: **D1** (read-only SQLite inside the backend image), **D2** (F5 NGINX Ingress Controller). Open: D3–D20
(see `docs/DECISIONS.md`; recommendations summarised in `docs/DEVELOPMENT_PLAN.md`). ~~D12 is needed now.~~
*Update 2026-11-29: D12 and D21 approved. Needed next (Phase 3): D13, D3, D4, D14. Also logged: N7 image
vulnerability scan, N8 backend does not trust proxy headers, N9 Ingress needs a 120 s read timeout
(`docs/DEVELOPMENT_PLAN.md`).*
Newly found items that need a decision before any change (proposed, not yet in `DECISIONS.md`):
- **N1:** the dashboard Weather page reports rainfall summed across sensors (285,305 mm total) and a rainfall/arrivals
  correlation of **0.61**, while the assistant (per-reading rainfall) reports **−0.03**. The two parts of the app give
  conflicting conclusions. Fixing it changes application code.
- **N2:** update the outdated GitHub repository description (GitHub settings change).

## 16. Blockers

1. **AWS account suspension** (owner action with AWS Support) blocks Phases 2, 4, 5, 6b, 7, 8 and the deployment parts of 9–13.
2. ~~**D12 (Docker)** blocks Phase 1 completion and Phase 6a.~~ Resolved 2026-11-29 (D12 approved, Docker installed).
3. **Push approval (D17)** will be needed before GitHub Actions can run (Phase 12).

## 17. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| EKS cost ($0.10/h control plane [verified on the AWS pricing page 2026-11-27] + nodes + NAT + load balancer [not yet priced]) | a cluster left running could cost a few hundred USD/month (estimate; real prices in Phase 2); extended-support versions cost 6× | Phase 2 pricing, budget alarm, standard-support version, destroy after sessions |
| Old AWS credentials and kubeconfig on Windows | accidental use of a suspended/old account or cluster | never used; WSL is separate; owner may archive them |
| Empty `C:\Windows\System32\docker` file shadows Docker in WSL | `docker` commands silently do nothing in WSL | resolved by D12 (a Linux `/usr/bin/docker` comes first on the PATH), or owner removes the file |
| Weather inconsistency (N1) | contradictory answers during the viva | decide N1 before Phase 13 |
| Large frontend bundle (787 kB) | slower first load | optional code-splitting later |
| Docs drift | the project rules file still lists kubectl/Helm as "to install"; `SETUP_LOCAL.md` calls the empty file a "Docker Desktop shim" | fix in the next permitted documentation update |
| Python 3.14 is new | possible base-image or library gaps in Docker | verified locally with pinned wheels; re-check in Phase 6a |

## 18. Recommended next action

**Decide D12, then complete Phase 1 by installing Docker Engine inside WSL Ubuntu** (official Docker apt
repository, verified signing key), confirm `docker run hello-world` and `docker compose version` work as your user,
and record versions. Reason: it is the only blocker for Phase 6a, which can then build and test both images
locally with no AWS cost. Approval required: yes (D12 and the software installation).

**Update 2026-11-29 (end of day): done (Phases 1 and 6a complete). New next action: Phase 3, writing the Terraform
code locally** (`terraform/`, `init` + `fmt` + `validate` only; no `plan`/`apply`, no AWS credentials, no AWS
resources). Approval required: yes (the Phase 3 proposal, the provider download in `terraform init`, and D13, D3,
D4, D14).

## Key figures carried over from Phase 0 [R, re-verified where marked V above]

| Figure | Original project | Now |
|---|---|---|
| Crops | 12 labels | 7 crops [V] |
| Wheat average modal price | ₹2,537.08 | ₹2,317.18 |
| Market-value rows | 20,066 | 19,996 [V] |
| Estimated market value | ₹1,467.9 million | ₹1,710.0 million [V] (covers only 9.08 % of arrival quantity) |
| Mandis with a risk category | 56 of 57 | 57 of 57 [V] |

**The estimated market value is NOT total market revenue:** it values only the 9.08 % of arrival quantity that has a
same-day price (average recorded modal price).

Evidence: `docs/reports/database_validation.md`, `market_value_investigation.md`, `deployment_rehearsal.md`;
audit outputs (outside the repository) in `~/work/audit/`.
