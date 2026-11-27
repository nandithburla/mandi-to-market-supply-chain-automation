# Development Plan

Plan approved by the owner 2026-11-27 for the EKS architecture ([ARCHITECTURE.md](ARCHITECTURE.md)), including
the dependency-based ordering. Decisions D1 and D2 approved; all other decisions remain open.
**Current phase: Phase 1** (kubectl/Helm done; Docker waits for D12).
Approval gates are marked **⛔ APPROVAL**. Open decisions (D1…D20) are in [DECISIONS.md](DECISIONS.md).

## Global rules (apply to every phase)

- Original repository `mandi-to-market-supply-chain-optimizer`: never modified.
- Work only in `~/projects/mandi-to-market-supply-chain-automation` (WSL). Local commits are fine; **no push
  without explicit approval**.
- **No AWS resource without explicit approval.** The owner's previous AWS accounts were suspended; the issue must be
  resolved with AWS Support before any account is used. No bypassing, no old credentials or old resources.
- Never ask for passwords, private keys or AWS secret keys in chat.
- Check current AWS pricing before recommending instance types or provisioning.
- Terraform state stays local; no S3 backend without approval.
- Explain commands in simple English; verify instead of assuming; preserve the tested application and its docs.

## Phase 0: Repository setup and application hardening ✅ COMPLETE (2026-11-26)

Previously numbered "Phases 1–6B". GitHub account verified, private repo created (empty), original repo inspected
read-only, app imported, Streamlit/Plotly removed, crop names corrected, DB rebuilt and validated (11/11), AI
assistant rebuilt, risk bands fixed, market value Rule A, React built locally, systemd deployment rehearsal
(26/26), 162/162 tests from a clean checkout, git history secret scan clean.
Evidence: `docs/reports/PROJECT_STATUS.md` and the other reports in `docs/reports/`.

## Phase 1: Local environment preparation (partly done)

| Tool | Status |
|---|---|
| Git 2.53, GitHub CLI 2.105 (logged in as `nandithburla`) | ✅ installed |
| Terraform 1.17.2, Ansible core 2.20.1 + ansible-lint 26.1.1, AWS CLI 2.42.3, Node 22, Python 3.14 | ✅ installed |
| kubectl v1.37.3, Helm v4.3.2 | ✅ installed 2026-11-27 (official binaries, SHA-256 verified) |
| Docker Engine in WSL (D12) | ⏳ waits for decision D12 (only the Windows Docker Desktop shim is on the PATH) |
| kind (D19, optional) | ⏳ waits for decision D19 |

Deliverables: tools installed from official repositories with signature/checksum verification; versions recorded
in `docs/SETUP_LOCAL.md`. No AWS access needed.

## Phase 2: AWS account readiness and pricing review

Blocked until the owner confirms the suspension is resolved with AWS Support and an account is active.
- Owner provides: account email, 12-digit account ID, preferred region, confirmation it is active (no secrets).
- Secure CLI access (IAM Identity Center or dedicated IAM user; owner types credentials); `aws sts get-caller-identity`.
- Budget alarm (owner's e-mail). Free-tier/credit status checked in the console.
- **Pricing review** for the chosen region: EKS control plane, node instance types (D20), NAT gateway (D4), NLB,
  EBS, public IPv4, ECR, data transfer → estimated hourly/daily/monthly cost and a "destroy after session" plan.
- Decisions D4, D7, D11, D20.

## Phase 3: Terraform infrastructure development (no resources created)

`infra/terraform/`: providers/versions, variables + `terraform.tfvars.example`, VPC (2 AZs, public + private subnets,
IGW, routes, NAT per D4), security groups, IAM (cluster, nodes, ECR read, GitHub OIDC provider + deploy role,
AWS Load Balancer Controller role per D3, Nagios instance role), EKS cluster (D11, D14) + managed node group,
ECR repos `mandi-frontend`/`mandi-backend` (scan on push, lifecycle policy), Nagios EC2 + key pair, outputs,
Ansible inventory generation. Commands: `terraform init`, `fmt`, `validate`, `plan` only.

## Phase 4: Terraform plan review ⛔ APPROVAL

Show the full `terraform plan`, resource list, estimated cost per hour/day/month, and the destroy procedure.
Nothing is applied without the owner's explicit approval.

## Phase 5: AWS infrastructure provisioning

`terraform apply` (approved plan only), `terraform output`, `terraform state list`; verify VPC, EKS, node group,
ECR, Nagios EC2. Budget alarm active.

## Phase 6: Docker image creation and ECR integration

**Order adjustment (dependency):** building and testing the images needs no AWS, so 6a can run right after
Phase 1, before AWS is ready. Only 6b (push) needs the ECR repositories from Phase 5.

- **6a (local):** `app/backend/Dockerfile` (python:3.14-slim, pinned requirements, non-root, read-only DB baked
  in per D1, `uvicorn` on 8000), `app/frontend/Dockerfile` (Node 22 build stage → unprivileged nginx serving
  `dist/`), `.dockerignore` files; build and run both locally; run the test suite and `verify_api.py` against the
  container; image size and vulnerability scan.
- **6b (AWS):** `aws ecr get-login-password | docker login`, tag with git SHA, push both images manually.

## Phase 7: EKS connectivity and Kubernetes setup

`aws eks update-kubeconfig --region <region> --name <cluster>`, `kubectl get nodes`, access entries checked,
namespaces. Optional before this (D19): test the manifests on a free local `kind` cluster.

## Phase 8: Application deployment and Nginx Ingress

Helm: AWS Load Balancer Controller (D3), NGINX Ingress Controller (D2). `k8s/`: namespace, backend/frontend
Deployments + Services, ConfigMap, Ingress; OpenRouter Secret created from WSL (D5), never in git.
`kubectl apply -f k8s/`, rollout checks, test `/` and `/api/health` through the load balancer. HTTPS per D15.
Update the outdated System-page text and comments (D18).

## Phase 9: Ansible monitoring server configuration

`infra/ansible/`: inventory from Terraform outputs, `ansible.cfg`, playbook(s), roles (`common`, `nagios_server`,
`nrpe`), variables, handlers, Ansible Vault for the Nagios admin password, firewall, services. Idempotency proof
(second run `changed=0`). Ansible does not touch EKS or its nodes.

## Phase 10: Nagios Core and plugin configuration

Nagios Core + plugins + NRPE on the monitoring server; host and service definitions per ARCHITECTURE §5; node IP
discovery from AWS; WARNING/CRITICAL thresholds; web UI restricted to the owner's IP.
**Dependency note:** node CPU/memory/disk checks without an agent on EKS nodes (D6) read node-exporter, which
is installed by the Prometheus stack in Phase 11. Either run Phase 11 before Phase 10, or add those checks at
the end of Phase 11. Reachability, website and API checks do not depend on Phase 11.

## Phase 11: Prometheus and Grafana deployment

Helm `kube-prometheus-stack` in namespace `monitoring`; Prometheus targets (nodes, pods, kube-state-metrics,
ingress controller); Grafana with Prometheus data source and dashboards (node CPU/memory, pod CPU/memory, pod
health/restarts, ingress requests/latency/errors); app metrics per D8; access per D9.

## Phase 12: GitHub Actions CI/CD automation

`.github/workflows/ci-cd.yml` as in ARCHITECTURE §7 (tests → build → OIDC → ECR → EKS rollout);
`.github/workflows/terraform.yml` (fmt/validate; plan/apply per D10, manual approval per D16).
⛔ APPROVAL: CI/CD only runs after pushing to GitHub (D17), so each push in this phase needs explicit approval.

## Phase 13: End-to-end testing, security validation and monitoring demonstrations

Functional tests through the load balancer; assistant with the real OpenRouter key; pod self-healing; Nagios
CRITICAL/OK demos (scale to 0 and back); Grafana dashboards under load; security checks (non-root pods, no
secrets in images/repo, IAM least privilege, security groups, image scan); cost check.

## Phase 14: Documentation, architecture diagrams, README and viva preparation

README, architecture diagrams, runbooks (deploy, rollback, destroy), viva demo script and Q&A, cost/cleanup guide.

## Phase 15: Final review ⛔ APPROVAL

Review all changes, test results and docs; explicit approval before pushing any outstanding commits; confirm
`terraform destroy` or a running-cost plan.
