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
| 2026-11-29 | **D12 approved:** Docker Engine + official Compose plugin installed inside WSL Ubuntu from Docker's apt repository; Docker Desktop stays installed on Windows with WSL integration **off**; WSL Docker must not depend on Docker Desktop. Installed and verified 2026-11-29 (Engine 29.10.1, Compose v5.8.1, `hello-world` OK) |
| 2026-11-29 | **Coding standards** (simple, commented what/why/how, descriptive names, explain every file, small verified stages) apply to all DevOps files; see the project rules file |
| 2026-11-29 | No `git commit` (and no push) without the owner's explicit approval |
| 2026-11-29 | **D21 approved, folder structure:** app stays in `app/backend` + `app/frontend`; `docker/` (`backend.Dockerfile`, `frontend.Dockerfile` + per-Dockerfile `.dockerignore`, `frontend-nginx.conf`, `docker-compose.yml`); `terraform/` (`provider.tf`, `variables.tf`, `main.tf`, `networking.tf`, `security-groups.tf`, `iam.tf`, `eks.tf`, `ecr.tf`, `nagios-server.tf`, `outputs.tf`, `terraform.tfvars.example`); `ansible/` (`ansible.cfg`, `inventory.example.ini` committed, `inventory.ini` local/ignored, `site.yml`, `README.md`, `group_vars/nagios_servers/{vars.yml,vault.yml}`, `roles/nagios/{tasks,handlers}/main.yml`); `kubernetes/` (namespace, configmap, backend/frontend deployment + service, ingress, `examples/secret.example.yml`, `helm-values/`); `monitoring/` (`nagios/{hosts.cfg.j2,services.cfg.j2,commands.cfg}` = the only Nagios config source, `prometheus/prometheus-stack-values.yml`, `grafana/dashboards/`); `.github/workflows/{ci-cd.yml,terraform-checks.yml}`; `docs/`. Folders are created only when their phase starts; no empty placeholders |
| 2026-11-29 | Frontend Dockerfile + `frontend-nginx.conf` approved (the frontend's `/api/` → 404 is intentional for Kubernetes). Docker Compose stage adds **`docker/gateway-nginx.conf`** (local stand-in for the Ingress, used only by `docker/docker-compose.yml`; requested by the owner); local gateway published on `127.0.0.1:8088` because a Windows Jenkins server already uses port 8080 |
| 2026-11-29 | Gateway correction approved: `proxy_read_timeout 120s` (calculated AI worst case ≈ 104 s) and accurate forwarding-header comment. **Docker Compose stage approved → Phase 6a complete** (`docker/backend.Dockerfile`, `backend.Dockerfile.dockerignore`, `frontend.Dockerfile`, `frontend.Dockerfile.dockerignore`, `frontend-nginx.conf`, `docker-compose.yml`, `gateway-nginx.conf`) |

| 2026-11-29 | **New AWS account** (owner: suspension resolved): account `889038136425` "Nandu", Free plan, $100 credits, plan ends 2027-03-23. CLI profile `mandi` = IAM user `mandi-admin` (group `mandi-admins`: AdministratorAccess + SignInLocalDevelopmentAccess) via `aws login`; root not used for CLI; user MFA intentionally not configured (owner's decision) |
| 2026-11-29 | **Master prompt** (owner): complete the project end-to-end on the approved architecture; budgets/billing alerts deferred; quota requests, apply, pushes and GitHub settings still need explicit approval |
| 2026-11-29 | **D7 region `eu-north-1`**, **D11 Kubernetes 1.37** (standard support until 2027-12-01; `upgrade_policy STANDARD`), **D20 nodes 2 × t3.medium + Nagios t3.small** (6 vCPU) |
| 2026-11-29 | EC2 On-Demand vCPU quota increase 5 → 8 requested with owner approval (request `…xle`), **approved by AWS (applied value 8)** |
| 2026-11-29 | **D3 AWS Load Balancer Controller** (Helm chart 3.7.0, IAM via EKS Pod Identity; official policy file `terraform/policies/aws-load-balancer-controller-iam-policy.json`, an addition to the D21 layout needed because Terraform reads the policy from a file) |
| 2026-11-29 | **D4 one NAT gateway** (AZ-a); **D14 public EKS endpoint, IAM-authenticated** + private endpoint for nodes; **D15 HTTP** on the NLB DNS name (no domain); **D9 Grafana/Prometheus via `kubectl port-forward`**; **D10 CI runs Terraform fmt/validate only**; **D5 OpenRouter key as an optional Kubernetes Secret** created from a local file |
| 2026-11-29 | **D13 hand-written Terraform resources** (no community modules): every resource is visible and explainable, and the EKS module's default KMS key and CloudWatch log group (extra cost) are avoided. Chosen under the master prompt's "avoid unnecessary abstractions" rule |
| 2026-11-29 | **D6 no agent on EKS nodes**: Nagios pings nodes and reads node-exporter (port 9100, allowed only from the Nagios SG) through `monitoring/nagios/check_node_exporter.py` (an addition to the D21 layout: the plugin that turns node-exporter metrics into Nagios OK/WARNING/CRITICAL/UNKNOWN); NRPE demonstrated on the Nagios server itself |
| 2026-11-29 | Terraform plan reviewed (44 to create, 0 change/destroy; no KMS/CloudWatch/S3) and **`terraform apply` approved by the owner** |
| 2026-11-29 | First apply: 43/44 created; **node group CREATE_FAILED**: AWS Free plan refused t3.medium (`InvalidParameterCombination - The specified instance type is not eligible for Free Tier`). Owner chose **D20 = 2 × c7i-flex.large** (Free-Tier-eligible, 2 vCPU / 4 GiB, 29 pods/node, $0.091/h) over upgrading to the Paid plan; replacement plan (2 add, 1 destroy of the failed group) approved and applied |

| 2026-11-29 | **Public access Fallback B + HTTPS approved and implemented** (AWS blocks load balancers: `OperationNotPermitted`): Apache reverse proxy + Let's Encrypt (`51-20-121-119.sslip.io`, HTTP-01 webroot, no e-mail registered) on the existing Nagios EC2 → NodePort 31218 (pinned) on both nodes; 4 SG rules added (80/443 public, 8080 admin, 31218 from Nagios SG), none removed; Nagios dashboard moved to port 8080; Apache templates in `ansible/roles/nagios/templates/` (addition to the D21 layout). Public URL https://51-20-121-119.sslip.io/ |

| 2026-11-29 | **AI assistant improved** (owner request): conversational replies (greetings/thanks/capabilities never reach the database tools), dynamic date coverage (requested years outside the data are explained, never replaced; partial coverage clipped and stated; "latest" = latest date in the database), new tools `turnover` (existing `market_value` table, Rule A), `season` (general knowledge clearly separated from database arrival patterns), `crop_list`, `data_coverage`; mandi-vs-mandi comparison; clarification questions; spelling correction; follow-ups via optional `history` (API field, backward compatible); planner skipped when keywords are certain (1 OpenRouter call instead of 2); ranking tools provide the gap between #1 and #2 so the AI never has to calculate. Tests 162 → 198 (all pass), eval 26 → 34 (all pass) |
| 2026-11-29 | **OpenRouter configured**: key stored only in `~/.config/mandi/openrouter.key` (WSL, mode 600) and the Kubernetes Secret `mandi-openrouter` (created from that file); never in git, images, ConfigMap or frontend. Model `baidu/ernie-5.5-flash-preview:free` set in `kubernetes/configmap.yml` (the default `openrouter/free` returned empty answers from reasoning models). LLM token budgets raised (planner 600, explainer 1200) for reasoning models. Free tier: 50 requests/day. Live images: backend `1.1.1`, frontend `1.1.0` |

| 2026-11-29 | **Committed and pushed with the owner's approval** (`72ada04`; repository later made public by the owner). First CI/CD run: tests and container checks passed, deploy failed at OIDC: GitHub sends the **immutable subject** `repo:nandithburla@150075721/mandi-to-market-supply-chain-automation@1472211529:ref:refs/heads/main` (CloudTrail AccessDenied). Trust policy updated to exactly that subject (Terraform: 0 add, 1 change, 0 destroy; `5fc7561`); second run **fully successful** (ECR push + EKS rollout with commit-SHA image tags + verification). Repository variable `AWS_DEPLOY_ROLE_ARN` set |
| 2026-11-29 | **AWS lifted the load-balancer restriction**: the AWS Load Balancer Controller created the planned NLB `mandi-demo-nlb` automatically (02:58 UTC). Both entry points are live: NLB (HTTP, preferred design) and the HTTPS reverse proxy on the Nagios EC2 (kept, because it provides HTTPS). Nagios re-configured by Ansible: 5 hosts, 23 checks |

## Superseded

| Date | Superseded decision | Replaced by |
|---|---|---|
| 2026-11-25 | Puppet in the synopsis | Ansible (2026-11-25) |
| 2026-11-25 | Two EC2 servers (app server with Nginx + systemd FastAPI, Nagios server); Ansible deploys the app | EKS architecture (2026-11-27) |
| 2026-11-25 | "Docker / Kubernetes / CI/CD are future enhancements" | All part of the final stack (2026-11-27) |
| 2026-11-26 | systemd unit as the Ansible deployment template | Kubernetes Deployment with equivalent hardening |
| — | Jenkins (in early course planning; never present in this repository) | GitHub Actions |

## Open decisions (recommendation first)

> **Update 2026-11-29:** D3, D4, D5, D6, D7, D9, D10, D11, D13, D14, D15 and D20 are now decided (see Approved).
> Still open: D8 (`/metrics` endpoint in the app; not added, ingress + pod metrics are used), D16/D17 (GitHub
> environments / push timing: every push needs the owner's approval), D18 (outdated architecture text inside
> the app), D19 (`kind` was not used; manifests are validated with server-side dry-run on EKS).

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
| ~~D12~~ | ~~Docker in WSL~~ | **APPROVED 2026-11-29: Docker Engine in WSL** (see Approved) | — | — |
| ~~D21~~ | ~~Repository folder structure~~ | **APPROVED 2026-11-29: the adjusted structure** (see Approved) | — | — |
| D13 | Terraform style | official `terraform-aws-modules` (vpc, eks) · hand-written resources | **modules for EKS/VPC** with each input explained for the viva | Phase 3 |
| D14 | EKS API endpoint | public (IAM-authenticated) · public restricted to owner IP (blocks GitHub-hosted runners) · private (needs self-hosted runner) | **public, IAM-authenticated**, access entries least-privilege | Phase 3 |
| D15 | HTTPS | HTTP on the load balancer DNS name · domain + ACM certificate | **HTTP** unless a domain is available | Phase 8 |
| D16 | Manual approval in GitHub Actions | Environments with required reviewers (may need a paid plan for **private** repos, verify) · `workflow_dispatch`-only manual trigger | verify plan; fall back to `workflow_dispatch` | Phase 12 |
| D17 | Push timing | CI/CD (Phase 12) cannot run without pushing to GitHub; constraint says push only with explicit approval | ask for **explicit approval per push** at Phase 12, before Phase 15 | Phase 12 |
| D18 | Out-of-date architecture text inside the app | System page (`SettingsPage.jsx`) says "Terraform + Ansible + Nagios on AWS EC2 / systemd"; comments in `llm_client.py`, `run_server.py` mention systemd | update the text in Phase 8 (text/comment-only change) | Phase 8 |
| D19 | Local Kubernetes test before paying for EKS | `kind` in WSL to test images and manifests · go straight to EKS | **kind** (free, reduces paid EKS time) | Phase 6–7 |
| D20 | Worker node size/count | depends on pod count (ingress + app + Prometheus stack) and pricing | decide in Phase 2 with real prices | Phase 2 |
