# Decision Log

Approved decisions are binding; open decisions need the owner's approval before the phase that depends on them.

## Approved

| Date | Decision |
|---|---|
| 2026-11-25 | New private repository `mandi-to-market-supply-chain-automation`; original repository `mandi-to-market-supply-chain-optimizer` stays untouched |
| 2026-11-25 | Streamlit and Plotly removed; `kpis.py` moved into the backend |
| 2026-11-25 | Keep and improve the AI assistant (OpenRouter + database fallback, number check) |
| 2026-11-25 | Crop-name merges (Kanak→Wheat, Makki→Maize, Narma→Cotton, Dhaan/चावल→Rice) and Ganne Wheat→Sugarcane; DB rebuilt and validated |
| 2026-11-25 | Notebooks and notebook-building script excluded from the new repository |
| 2026-11-26 | Continuous risk bands: Low 0–30, Medium >30–60, High >60–80, Critical >80–100 (scores unchanged) |
| 2026-11-26 | Market value Rule A: average price records per (mandi, crop, date) before joining; label as an estimate with its coverage |
| 2026-11-26 | Local implementation (old numbering "Phase 6A/6B") accepted as complete |
| 2026-11-27 | **Final architecture**: GitHub Actions, Docker, ECR, Terraform, VPC, IAM, EC2, **EKS** + managed node group, Kubernetes, kubectl, Helm, Nginx Ingress Controller, Ansible (monitoring server), Nagios Core + Plugins + NRPE, Prometheus, Grafana |
| 2026-11-27 | **Jenkins removed** from the plan; GitHub Actions is the CI/CD tool |
| 2026-11-27 | Separate Dockerfiles/images for frontend and backend; ECR repositories `mandi-frontend`, `mandi-backend` |
| 2026-11-27 | First deployment manual from WSL; GitHub Actions automation afterwards; OIDC instead of stored AWS keys |
| 2026-11-27 | Terraform state stays local until an S3 backend is approved |
| 2026-11-27 | **Architecture documents and the 15-phase plan approved** (incl. the dependency-based ordering: Phase 6a before AWS; Nagios node-metric checks after Phase 11). Open decisions are NOT implicitly approved |
| 2026-11-27 | **D1 approved:** the existing read-only SQLite database is baked into the backend image; runtime access stays read-only; no EBS unless needed; no PostgreSQL without separate approval |
| 2026-11-27 | **D2 approved:** F5's maintained NGINX Ingress Controller (not the retired community `ingress-nginx`) |

## Superseded

| Date | Superseded decision | Replaced by |
|---|---|---|
| 2026-11-25 | Puppet in the synopsis | Ansible (2026-11-25) |
| 2026-11-25 | Two EC2 servers (app server with Nginx + systemd FastAPI, Nagios server); Ansible deploys the app | EKS architecture (2026-11-27) |
| 2026-11-25 | "Docker / Kubernetes / CI/CD are future enhancements" | All part of the final stack (2026-11-27) |
| 2026-11-26 | systemd unit as the Ansible deployment template | Kubernetes Deployment with equivalent hardening |
| — | Jenkins (in early course planning; never present in this repository) | GitHub Actions |

## Open decisions (recommendation first)

| ID | Decision | Options | Recommendation | Needed by |
|---|---|---|---|---|
| ~~D1~~ | ~~SQLite storage on Kubernetes~~ | **APPROVED 2026-11-27: option A** (see Approved) | — | — |
| ~~D2~~ | ~~Ingress controller~~ | **APPROVED 2026-11-27: F5 NGINX Ingress Controller** (see Approved) | — | — |
| D3 | Load balancer integration | AWS Load Balancer Controller (NLB, IAM role) · legacy in-tree Service LoadBalancer | **AWS Load Balancer Controller** | Phase 3 (IAM) / 8 |
| D4 | Private-subnet egress for nodes | single NAT gateway · NAT per AZ · nodes in public subnets (no NAT) · VPC endpoints | **Single NAT gateway** if Phase 2 pricing is acceptable; otherwise discuss public nodes | Phase 3 |
| D5 | OpenRouter key in Kubernetes | Kubernetes Secret created from WSL · AWS Secrets Manager + External Secrets Operator | **Kubernetes Secret** first; ESO optional later | Phase 8 |
| D6 | Nagios checks on EKS worker nodes | no agent: ICMP + node-exporter/Prometheus queries · NRPE via node launch-template user data · NRPE installed by Ansible on managed nodes (conflicts with "don't modify managed nodes") | **No agent on nodes**; NRPE on the Nagios server itself | Phase 10 |
| D7 | AWS region | to be chosen by owner after pricing review | — (e.g. ap-south-1 for India; verify EKS availability and prices) | Phase 2 |
| D8 | Application metrics | add a `/metrics` endpoint to FastAPI (small app change) · use only ingress/pod metrics | **Ingress + pod metrics first**; `/metrics` only with approval | Phase 11 |
| D9 | Grafana access | `kubectl port-forward` · ingress path with Grafana login | **port-forward** for the demo | Phase 11 |
| D10 | Terraform from GitHub Actions | fmt/validate only (local state) · S3 backend with native lock file for CI plan/apply | **fmt/validate only** until a backend is approved | Phase 12 |
| D11 | Kubernetes version | latest version in **standard** support (extended support costs 6×) | latest standard-support version at Phase 3 | Phase 3 |
| D12 | Docker in WSL | Docker Engine installed in WSL Ubuntu · Docker Desktop WSL integration | **Docker Engine in WSL** (works with `kubectl`/CI-like workflow, no Desktop dependency) | Phase 1 |
| D13 | Terraform style | official `terraform-aws-modules` (vpc, eks) · hand-written resources | **modules for EKS/VPC** with each input explained for the viva | Phase 3 |
| D14 | EKS API endpoint | public (IAM-authenticated) · public restricted to owner IP (blocks GitHub-hosted runners) · private (needs self-hosted runner) | **public, IAM-authenticated**, access entries least-privilege | Phase 3 |
| D15 | HTTPS | HTTP on the load balancer DNS name · domain + ACM certificate | **HTTP** unless a domain is available | Phase 8 |
| D16 | Manual approval in GitHub Actions | Environments with required reviewers (may need a paid plan for **private** repos, verify) · `workflow_dispatch`-only manual trigger | verify plan; fall back to `workflow_dispatch` | Phase 12 |
| D17 | Push timing | CI/CD (Phase 12) cannot run without pushing to GitHub; constraint says push only with explicit approval | ask for **explicit approval per push** at Phase 12, before Phase 15 | Phase 12 |
| D18 | Out-of-date architecture text inside the app | System page (`SettingsPage.jsx`) says "Terraform + Ansible + Nagios on AWS EC2 / systemd"; comments in `llm_client.py`, `run_server.py` mention systemd | update the text in Phase 8 (text/comment-only change) | Phase 8 |
| D19 | Local Kubernetes test before paying for EKS | `kind` in WSL to test images and manifests · go straight to EKS | **kind** (free, reduces paid EKS time) | Phase 6–7 |
| D20 | Worker node size/count | depends on pod count (ingress + app + Prometheus stack) and pricing | decide in Phase 2 with real prices | Phase 2 |
