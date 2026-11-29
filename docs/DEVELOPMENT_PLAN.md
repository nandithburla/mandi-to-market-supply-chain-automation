# Development Plan

Plan approved by the owner 2026-11-27 for the EKS architecture ([ARCHITECTURE.md](ARCHITECTURE.md)), including
the dependency-based ordering. Decisions D1 and D2 approved; all other decisions remain open.
Approval gates are marked **⛔ APPROVAL**. Open decisions (D3…D20) are in [DECISIONS.md](DECISIONS.md).

**Status verified by audit 2026-11-29 01:20 IST** (commit `bee722e`; full evidence in
[reports/PROJECT_STATUS.md](reports/PROJECT_STATUS.md)). **Update 2026-11-29 (later): D12 approved; Docker Engine
installed and verified → Phase 1 COMPLETE.**
**Update 2026-11-29 (end of day): Phase 6a COMPLETE: backend image, frontend image and Docker Compose stack
approved by the owner. Next: Phase 3 (Terraform code, local `init`/`fmt`/`validate` only), waiting for approval.**
Statuses used: COMPLETE · IN PROGRESS · READY TO START · BLOCKED · NOT STARTED · WAITING FOR USER APPROVAL.

## Status overview

| Phase | Status (2026-11-29, after AWS deployment) | Depends on | Gate |
|---|---|---|---|
| 0 Repo setup and app hardening | COMPLETE | — | |
| 1 Local tools | COMPLETE (2026-11-29: Docker Engine 29.10.1 + Compose v5.8.1 verified) | — | |
| 2 AWS account and pricing | **COMPLETE** (2026-11-29: new account 889038136425, IAM user mandi-admin, readiness audit, vCPU quota 5→8 approved) | owner | ✅ |
| 3 Terraform code | **COMPLETE** (10 .tf files, fmt/validate, hand-written resources D13) | — | ✅ |
| 4 Terraform plan review | **COMPLETE** (44 to create; owner approved; replacement plan for node type approved) | 2, 3 | ✅ |
| 5 AWS resource creation | **COMPLETE** (45 resources; t3.medium refused by Free plan → 2 × c7i-flex.large) | 4 | ✅ |
| 6a Local Docker images | **COMPLETE** (2026-11-29: backend, frontend and Docker Compose approved by the owner; image vulnerability scan is an open optional item N7) | 1 ✅, D21 ✅ | |
| 6b Push images to ECR | **COMPLETE** (`:1.0.0` both images; ECR scan on push) | 5, 6a | |
| 7 Connect to EKS | **COMPLETE** (kubeconfig context `mandi-eks`, 2 nodes Ready) | 5 | |
| 8 Deploy application | **COMPLETE in cluster; public NLB BLOCKED by AWS** (`OperationNotPermitted ... does not support creating load balancers` → AWS Support case) | 6b, 7 | owner: AWS Support |
| 9 Ansible configuration | **COMPLETE** (playbook ok/idempotent) | 5 | |
| 10 Nagios monitoring | **COMPLETE** (11/11 real checks OK; 4 website checks follow the NLB) | 9 | |
| 11 Prometheus and Grafana | **COMPLETE** (21/21 targets up, dashboard, real alert fired/resolved) | 7 | |
| 12 GitHub Actions CI/CD | **WRITTEN + VALIDATED, NOT RUN** (needs owner commit + push + repo variable AWS_DEPLOY_ROLE_ARN) | 5, 6a | |
| 13 Full testing and demos | **COMPLETE except public URL** (e2e 39/39, monitoring 11/11, Nagios 11/11, alert test) | 8–12 | |
| 14 Documentation and viva | **COMPLETE** (DEPLOYMENT, TESTING, TROUBLESHOOTING, VIVA_GUIDE, DECISIONS, STATUS) | all | |
| 15 Final review and push | **WAITING FOR OWNER** (commit + push) | all | |

"Prep possible now" = files may be written and checked locally (authorised 2026-11-27); nothing is run against AWS.

## Global rules (apply to every phase)

- Original repository `mandi-to-market-supply-chain-optimizer`: never modified.
- Work only in `~/projects/mandi-to-market-supply-chain-automation` (WSL). Local commits are fine; **no push
  without explicit approval**.
- **No AWS resource without explicit approval.** The owner's previous AWS accounts were suspended; the issue must be
  resolved with AWS Support before any account is used. No bypassing, no old credentials or old resources
  (old credentials exist in `C:\Users\nandu\.aws` and an old kubeconfig in `C:\Users\nandu\.kube`: never use them).
- Never ask for passwords, private keys or AWS secret keys in chat.
- Check current AWS pricing before recommending instance types or provisioning.
- Terraform state stays local; no S3 backend without approval.
- Never claim a cloud deployment is complete unless it was performed and verified.
- Explain commands in simple English; verify instead of assuming; preserve the tested application and its docs.

## Phase 0: Repository setup and application hardening: COMPLETE (2026-11-26, re-verified 2026-11-29)

Previously numbered "Phases 1–6B". GitHub account verified, private repo created (empty), original repo inspected
read-only, app imported, Streamlit/Plotly removed, crop names corrected, DB rebuilt and validated, AI assistant
rebuilt, risk bands fixed, market value Rule A, React built locally, systemd deployment rehearsal (26/26 on
`4e70d04`), git history secret scan clean.
**Re-verified 2026-11-29:** 162/162 tests, 26/26 assistant evaluation, 11/11 database checks with a byte-identical
rebuild, `verify_api.py` 9/9, all endpoints 200, browser check without console errors.
Known limitations carried forward: market value covers 9.08 % of arrival quantity (labelled); real OpenRouter key
untested; `httpx` deprecation warning; 787 kB frontend bundle; weather inconsistency N1 (see Phase 13).

## Phase 1: Local environment preparation: COMPLETE (2026-11-29)

**2026-11-29 update:** D12 approved. Docker Engine 29.10.1, Compose plugin v5.8.1 and Buildx v0.39.1 installed from
Docker's official apt repository (key fingerprint verified); `docker --version`, `docker compose version` and
`docker run hello-world` verified as user `nandu` without sudo; service enabled; `docker` resolves to
`/usr/bin/docker`. Docker Desktop untouched (WSL integration off). Docs drift N5 fixed in the project rules file and
`docs/SETUP_LOCAL.md`. The table below is the audit state before the installation.

| Tool | Status (verified 2026-11-29) |
|---|---|
| Git 2.53, GitHub CLI 2.105 (logged in as `nandithburla`) | ✅ working |
| Terraform 1.17.2, Ansible core 2.20.1 + ansible-lint 26.1.1, AWS CLI 2.42.3, Node 22.22.1, Python 3.14.4 | ✅ working |
| kubectl v1.37.3, Helm v4.3.2 | ✅ working (installed 2026-11-27, SHA-256 verified) |
| Docker in WSL | ❌ not working: `docker` on the WSL PATH is an **empty 0-byte file** `C:\Windows\System32\docker`; no engine |
| Docker Desktop 4.98.0 (Windows) | installed, not running, WSL integration not enabled |
| kind (D19, optional) | not installed; waits for D19 |

Remaining tasks:
1. ⛔ **D12:** owner chooses Docker Engine in WSL (recommended) or Docker Desktop WSL integration.
2. Install/enable accordingly; verify `docker version`, `docker run hello-world`, `docker compose version` from WSL
   as the normal user; confirm `docker` no longer resolves to the empty Windows file.
3. Record versions in `docs/SETUP_LOCAL.md`; fix doc drift found by the audit (the project rules file still lists kubectl/Helm as
   "to install"; `SETUP_LOCAL.md` calls the empty file a "Docker Desktop shim").

## Phase 2: AWS account readiness and pricing review: BLOCKED

Blocked until the owner confirms the suspension is resolved with AWS Support and an account is active.
Verified 2026-11-29: no credentials in WSL; no AWS resources exist.
- Owner provides: account email, 12-digit account ID, preferred region, confirmation it is active (no secrets).
- Secure CLI access (IAM Identity Center or dedicated IAM user; owner types credentials); `aws sts get-caller-identity`.
- Budget alarm (owner's e-mail). Free-tier/credit status checked in the console.
- **Pricing review** for the chosen region: EKS control plane, node instance types (D20), NAT gateway (D4), NLB,
  EBS, public IPv4, ECR, data transfer → estimated hourly/daily/monthly cost and a "destroy after session" plan.
- Decisions D4, D7, D11, D20.

## Phase 3: Terraform infrastructure development: READY TO START (no resources created)

`infra/terraform/`: providers/versions, variables + `terraform.tfvars.example`, VPC (2 AZs, public + private subnets,
IGW, routes, NAT per D4), security groups, IAM (cluster, nodes, ECR read, GitHub OIDC provider + deploy role,
AWS Load Balancer Controller role per D3, Nagios instance role), EKS cluster (D11, D14) + managed node group,
ECR repos `mandi-frontend`/`mandi-backend` (scan on push, lifecycle policy), Nagios EC2 + key pair, outputs,
Ansible inventory generation.
Local commands possible now: `terraform init` (downloads providers only), `fmt -check`, `validate`.
**`terraform plan` needs AWS credentials** (provider data sources), so it waits for Phase 2.
Decision needed at start: **D13** (modules vs hand-written); region and other open values stay variables.

## Phase 4: Terraform plan review ⛔ APPROVAL: BLOCKED (needs Phases 2 and 3)

Show the full `terraform plan`, resource list, estimated cost per hour/day/month, and the destroy procedure.
Nothing is applied without the owner's explicit approval.

## Phase 5: AWS infrastructure provisioning: BLOCKED (needs Phase 4 approval)

`terraform apply` (approved plan only), `terraform output`, `terraform state list`; verify VPC, EKS, node group,
ECR, Nagios EC2. Budget alarm active.

## Phase 6: Docker image creation and ECR integration

**Order adjustment (dependency):** building and testing the images needs no AWS, so 6a runs right after Phase 1,
before AWS is ready. Only 6b (push) needs the ECR repositories from Phase 5.

- **6a (local): IN PROGRESS.** 2026-11-29: `docker/backend.Dockerfile` + `docker/backend.Dockerfile.dockerignore`
  created; image `mandi-backend:local` built (python:3.14.10-slim, 798 MB, non-root uid 10001, DB baked read-only per
  D1); hardened container test 30/30 (read-only filesystem, all capabilities dropped); 162/162 tests pass inside the
  image. **Backend approved by the owner 2026-11-29.**
  2026-11-29: `docker/frontend.Dockerfile` (multi-stage: node:22.23.5-alpine build → nginx-unprivileged:1.30.6-alpine,
  uid 101, port 8080), `docker/frontend.Dockerfile.dockerignore` (allow-list; build context = repository root so
  the build can read `docker/frontend-nginx.conf`), `docker/frontend-nginx.conf` (SPA fallback, `/healthz`,
  `/api/` → 404, security headers, gzip, caching). Image `mandi-frontend:local` 91.2 MB; hardened container test
  21/21; frontend + backend through a local Ingress emulator (test harness in `~/work/`, not a project file) 7/7
  plus a browser check (dashboard data, assistant, deep-URL refresh, no console errors). **Frontend approved 2026-11-29.**
  2026-11-29: `docker/docker-compose.yml` (backend + frontend + gateway, private bridge network, healthchecks with
  `depends_on: service_healthy`, read-only/cap_drop/no-new-privileges on all three, optional OpenRouter settings via
  environment variables only) and `docker/gateway-nginx.conf` (local Ingress stand-in: `/api/` → backend,
  `/` → frontend, Docker DNS re-resolution). Stack healthy in ~9 s; tests 42/42 (health, routing, dashboard data,
  assistant, isolation, security, env-var key, backend stop/start and crash recovery) + browser check on
  `http://localhost:8088`. Audit of both files 47/47 (2 false positives in the audit's own search patterns explained).
  Gateway correction approved and applied: `proxy_read_timeout` 60 s → 120 s (worst case of one AI question ≈ 104 s:
  2 OpenRouter calls × 2 attempts × (5 s + 20 s) + pauses + tool work) and accurate forwarding-header comment;
  re-test 22/22. **Docker Compose stage approved by the owner 2026-11-29 → Phase 6a COMPLETE.**
  Open optional item N7: image vulnerability scan (no scanner installed; adding one needs approval).
  Carry-over to Phase 8: the Kubernetes Ingress needs the same 120 s read timeout for `/api`.
  Original plan text: `app/backend/Dockerfile` (python:3.14-slim, pinned requirements,
  non-root, read-only DB baked in per D1, `uvicorn` on 8000), `app/frontend/Dockerfile` (Node 22 build stage →
  unprivileged nginx serving `dist/`), `.dockerignore` files; build and run both locally; run the test suite,
  `verify_api.py` (expects port 8000) and the endpoint checks against the containers; image size and vulnerability
  scan; confirm Python 3.14 wheels install in the slim image.
- **6b (AWS): BLOCKED.** `aws ecr get-login-password | docker login`, tag with git SHA, push both images manually.

## Phase 7: EKS connectivity and Kubernetes setup: BLOCKED (needs Phase 5)

`aws eks update-kubeconfig --region <region> --name <cluster>`, `kubectl get nodes`, access entries checked,
namespaces. Install a kubectl version within ±1 minor of the chosen EKS version (D11).
Optional before this (D19): test the manifests on a free local `kind` cluster.

## Phase 8: Application deployment and Nginx Ingress: BLOCKED (needs 6b, 7)

Helm: AWS Load Balancer Controller (D3), F5 NGINX Ingress Controller (D2, approved). `k8s/`: namespace,
backend/frontend Deployments + Services, ConfigMap, Ingress; OpenRouter Secret created from WSL (D5), never in git.
`kubectl apply -f k8s/`, rollout checks, test `/` and `/api/health` through the load balancer. HTTPS per D15.
Update the outdated System-page text and comments (D18). Manifests may be prepared locally now.

## Phase 9: Ansible monitoring server configuration: NOT STARTED

`infra/ansible/`: inventory from Terraform outputs, `ansible.cfg`, playbook(s), roles (`common`, `nagios_server`,
`nrpe`), variables, handlers, Ansible Vault for the Nagios admin password, firewall, services. Idempotency proof
(second run `changed=0`). Ansible does not touch EKS or its nodes.
Prep now: write roles and run `ansible-playbook --syntax-check` / `ansible-lint`. Running needs the Nagios EC2 (Phase 5).

## Phase 10: Nagios Core and plugin configuration: NOT STARTED

Nagios Core + plugins + NRPE on the monitoring server; host and service definitions per ARCHITECTURE §5; node IP
discovery from AWS; WARNING/CRITICAL thresholds; web UI restricted to the owner's IP.
**Dependency note:** node CPU/memory/disk checks without an agent on EKS nodes (D6) read node-exporter, which
is installed by the Prometheus stack in Phase 11. Those checks are added at the end of Phase 11. Reachability,
website and API checks do not depend on Phase 11.

## Phase 11: Prometheus and Grafana deployment: NOT STARTED

Helm `kube-prometheus-stack` in namespace `monitoring`; Prometheus targets (nodes, pods, kube-state-metrics,
ingress controller); Grafana with Prometheus data source and dashboards (node CPU/memory, pod CPU/memory, pod
health/restarts, ingress requests/latency/errors); app metrics per D8; access per D9.
Prep now: values files and dashboard JSON. Deployment needs EKS (Phase 7).

## Phase 12: GitHub Actions CI/CD automation: NOT STARTED

`.github/workflows/ci-cd.yml` as in ARCHITECTURE §7 (tests → build → OIDC → ECR → EKS rollout);
`.github/workflows/terraform.yml` (fmt/validate; plan/apply per D10, manual approval per D16).
Prep now: write workflows locally (check with a workflow linter). Running needs the OIDC role (Phase 5).
⛔ APPROVAL: CI/CD only runs after pushing to GitHub (D17), so each push in this phase needs explicit approval.

## Phase 13: End-to-end testing, security validation and monitoring demonstrations: NOT STARTED

Functional tests through the load balancer; assistant with the real OpenRouter key; pod self-healing; Nagios
CRITICAL/OK demos (scale to 0 and back); Grafana dashboards under load; security checks (non-root pods, no
secrets in images/repo, IAM least privilege, security groups, image scan); cost check.
**New (audit 2026-11-29):** resolve or document **N1** before the demos. The dashboard Weather page shows summed
rainfall and a 0.61 rainfall/arrivals correlation, while the assistant shows −0.03 (per-reading rainfall). This is
an app-code change and needs approval.

## Phase 14: Documentation, architecture diagrams, README and viva preparation: IN PROGRESS

Done: ARCHITECTURE, DEVELOPMENT_PLAN, DECISIONS, SETUP_LOCAL, the project rules file, reports. To do: README, architecture
diagrams, runbooks (deploy, rollback, destroy), viva demo script and Q&A, cost/cleanup guide.
⛔ **N2:** updating the outdated GitHub repository description ("…on AWS EC2") is a GitHub settings change and needs approval.

## Phase 15: Final review ⛔ APPROVAL: NOT STARTED

Review all changes, test results and docs; explicit approval before pushing any outstanding commits; confirm
`terraform destroy` or a running-cost plan.

## Newly discovered items (audit 2026-11-29)

| ID | Item | Phase | Approval needed |
|---|---|---|---|
| N1 | Weather metric inconsistency between dashboard and assistant | 13 (or earlier) | yes (app code) |
| N2 | Outdated GitHub repository description | 14 | yes (GitHub settings) |
| N3 | Empty `C:\Windows\System32\docker` file shadows Docker in WSL | 1 | **resolved 2026-11-29** (`/usr/bin/docker` now comes first); the empty Windows file is left untouched |
| N4 | Old AWS credentials and kubeconfig on Windows | 2 | never use; owner may archive |
| N5 | Doc drift in the project rules file and `SETUP_LOCAL.md` | 1 | **fixed 2026-11-29** |
| D21 | Repository folder structure for DevOps files | 6a | **approved 2026-11-29** |
| N7 | Container image vulnerability scan (e.g. Trivy) | 6a/12 | yes (new tool) |
| N8 | Backend does not trust proxy headers (logs show gateway/Ingress IP, not client IP) | 8 | yes (changes the approved backend start command) |
| N9 | Ingress needs a 120 s read timeout for `/api` (AI worst case ≈ 104 s) | 8 | part of Phase 8 manifests |
| N6 | 787 kB frontend bundle warning | 6a/14 | optional |
