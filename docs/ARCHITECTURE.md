# Architecture: Mandi to Market Supply Chain Automation

**Status:** target architecture, approved by the owner 2026-11-27 (with decisions D1 and D2).
**Implementation 2026-11-29:** built as described with D3–D20 decided (docs/DECISIONS.md); provisioning status and evidence: docs/reports/PROJECT_STATUS.md. Deployment steps: docs/DEPLOYMENT.md; viva explanation: docs/VIVA_GUIDE.md.
It replaces the earlier two-EC2 design (see "Superseded design" at the end).
Open decisions are tracked in [DECISIONS.md](DECISIONS.md); the step-by-step plan is in [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md).

## 1. Application (already built and tested locally)

| Component | Technology | Notes |
|---|---|---|
| Frontend | React 18 + Vite + Tailwind + Recharts | Static build (~0.8 MB); calls the API at relative path `/api` |
| Backend | FastAPI (Python 3.14), uvicorn | 9 REST endpoints; ~285 MB RAM; `/api/health` reports `"status":"healthy"` |
| Database | SQLite, 18 MB, `app/backend/data/processed/mandi_market.db` | **Read-only at runtime**: the app never writes; it is rebuilt from `data/raw` by the pipeline |
| AI assistant | OpenRouter (optional key) + database fallback | LLM only plans and explains; all figures come from read-only SQL and are number-checked |

## 2. Tool responsibilities

| Tool | Responsibility | Not responsible for |
|---|---|---|
| **Git / GitHub** | Source control; private repo `nandithburla/mandi-to-market-supply-chain-automation` | — |
| **GitHub Actions** | CI/CD: test → build images → push to ECR → deploy to EKS (replaces Jenkins) | Creating infrastructure without approval |
| **Docker** | Builds two images: `mandi-frontend`, `mandi-backend` | Running in production (Kubernetes does) |
| **AWS ECR** | Stores the images (`mandi-frontend`, `mandi-backend`) | Building them |
| **Terraform** | Provisions AWS: VPC, subnets, IGW/routes, security groups, IAM, EKS cluster, managed node group, ECR repos, Nagios EC2 | Building images; configuring software inside servers or pods |
| **AWS VPC / IAM / EC2** | Network, permissions, compute (EKS worker nodes + Nagios server) | — |
| **AWS EKS** | Managed Kubernetes control plane (run by AWS) | Running pods itself (worker nodes do) |
| **Kubernetes / kubectl** | Runs and heals the application pods; `kubectl` is the client | Provisioning AWS resources |
| **Helm** | Installs third-party charts: NGINX Ingress Controller, Prometheus/Grafana stack, (AWS Load Balancer Controller) | Our own app manifests (plain YAML in `kubernetes/`) |
| **Nginx Ingress Controller** | **F5 NGINX Ingress Controller** (D2, approved; the community `ingress-nginx` is retired). Single entry point in EKS: `/` → frontend, `/api` → backend | — |
| **Ansible** | Configures the **Nagios EC2 server** from WSL (packages, Nagios, plugins, NRPE, firewall, services) | The EKS control plane or EKS-managed worker nodes; the application |
| **Nagios Core + Plugins + NRPE** | Infrastructure and service checks with WARNING/CRITICAL alerts | Time-series metrics/dashboards |
| **Prometheus** | Collects node, pod, container (and app/ingress) metrics inside EKS | Alerting e-mails / host checks (Nagios) |
| **Grafana** | Dashboards on top of Prometheus | Storing metrics |

Nagios and Prometheus/Grafana complement each other: Nagios answers "is it up and healthy right now?",
Prometheus/Grafana answer "how is it behaving over time?".

## 3. Target AWS architecture

```
 Developer laptop: Windows 11 + WSL Ubuntu 26.04
 git · gh · terraform · aws · docker · kubectl · helm · ansible
   │  git push (only with approval)             │ terraform / kubectl / helm / ansible / docker push
   ▼                                            │
 GitHub (private repo) ──► GitHub Actions ──────┤  (IAM OIDC role, short-lived credentials)
                            test · build · push │
                                                ▼
 AWS account 889038136425 (region eu-north-1, Stockholm)
 ┌──────────────────────────────────────── VPC ────────────────────────────────────────┐
 │  Public subnets (2 AZs)                     Private subnets (2 AZs)                 │
 │  ┌───────────────────────────────┐          ┌──────────────────────────────────┐   │
 │  │ AWS Load Balancer (NLB)       │──────────►│ EKS managed node group (EC2)     │   │
 │  │  ◄── internet: HTTP(S)        │          │  ns ingress:  NGINX Ingress Ctl.  │   │
 │  │ Nagios EC2 (Ansible-managed)  │──checks──►│  ns mandi:    frontend pods      │   │
 │  │  ◄── SSH/web: your IP only    │          │               backend pods       │   │
 │  │ NAT gateway (decision D4)     │◄─egress──│  ns monitoring: Prometheus,      │   │
 │  └───────────────────────────────┘          │      Grafana, node-exporter, ksm │   │
 │   Internet Gateway                           └──────────────────────────────────┘   │
 └─────────────────────────────────────────────────────────────────────────────────────┘
   EKS control plane (AWS-managed)   ECR: mandi-frontend, mandi-backend   IAM roles/policies
```

EKS requires subnets in at least two Availability Zones.

### Request flow
`Browser → NLB → NGINX Ingress Controller → /api/* → backend Service → FastAPI pod`
`                                          → /*     → frontend Service → nginx (static React) pod`

### Kubernetes objects (our manifests, `kubernetes/`)
- Namespace `mandi`
- `backend` Deployment + ClusterIP Service (port 8000); readiness/liveness probes on `/api/health`;
  non-root user, read-only root filesystem, resource requests/limits
- `frontend` Deployment + ClusterIP Service (port 8080, unprivileged nginx serving the React build)
- ConfigMap (non-secret settings, e.g. `OPENROUTER_MODEL`, timeouts)
- Secret `openrouter` (created out-of-band, **never committed**; see section 6)
- Ingress (`ingressClassName: nginx`): `/api` → backend, `/` → frontend

## 4. SQLite storage strategy on Kubernetes (decision D1: option A APPROVED 2026-11-27)

Facts established by local testing:
- The backend **only reads** the database; nothing writes at runtime (health check and assistant open it with
  `mode=ro`; dashboard queries are SELECT-only). The deployment rehearsal proved the API works with the file
  owned by root and unwritable by the service user.
- The database is a **build artifact**: `scripts/rebuild_and_validate.sh` regenerates it deterministically
  (byte-identical) from the raw files in git.

| Option | How | Pros | Cons |
|---|---|---|---|
| **A. Bake into the backend image (recommended)** | `COPY` the validated DB into the image; mount read-only; `readOnlyRootFilesystem: true` | No volumes, no EBS CSI driver, no single-writer problem; every replica identical; DB versioned with the code and image tag; rollback = previous image | +18 MB image; DB updates require a new image (which is what CI does anyway) |
| B. EBS PersistentVolume (gp3, ReadWriteOnce) | EBS CSI driver add-on + IAM role; PVC mounted by the backend | Survives pod restarts; needed only if the app ever writes | RWO = one node at a time; one AZ; replicas must share a node or be 1; extra IAM, add-on and EBS cost; snapshots for backup |
| C. EFS (ReadWriteMany) | EFS CSI driver | Shared across nodes | SQLite locking over NFS is unsafe; **not recommended** |
| D. Download at start (initContainer from S3) | S3 bucket + IAM | Image stays small | Extra bucket, IAM and failure point; no benefit over A |

**Decision: A (approved).** Multiple backend replicas are safe because none of them writes. Backup is the git
history (raw data + pipeline) plus the immutable ECR image tags. If a write feature is ever added, switch to
B with a single replica, `strategy: Recreate`, and EBS snapshots, or discuss a client/server database first
(PostgreSQL will not be introduced without approval).

## 5. Monitoring design

### Nagios (separate EC2, configured by Ansible)
| Check | How | Notes |
|---|---|---|
| Monitoring server CPU, memory, disk, load | local plugins / NRPE on the Nagios host | NRPE demonstrated here |
| Website availability | `check_http` → load balancer DNS name `/`, content match | through the real entry point |
| FastAPI health | `check_http` → `/api/health`, must contain `"status":"healthy"` | catches dead API and broken DB |
| Worker node reachability | ICMP to node private IPs (security-group rule from Nagios SG) | node IPs discovered from AWS by Ansible |
| Worker node CPU / memory / disk | node-exporter (`:9100`, from the Prometheus stack) or Prometheus API, queried by a Nagios plugin | **no agent installed on EKS-managed nodes** (decision D6) |
| Network connectivity | ICMP/TCP to load balancer, DNS resolution, outbound HTTPS | |
| Kubernetes service availability (optional) | read-only `kubectl`-based plugin (pod ready counts) | needs a read-only IAM principal (D6) |

Because node groups replace instances, node IPs change: the Ansible playbook discovers current node IPs
(EC2 API, tag `eks:nodegroup-name`) and regenerates the Nagios host file on each run.

**Viva demo (adapted to Kubernetes self-healing):** deleting a pod no longer causes an outage (Kubernetes
recreates it in seconds, which is itself a demo point). For CRITICAL alerts:
`kubectl scale deploy/backend -n mandi --replicas=0` → API health CRITICAL, website still OK → scale back → OK;
scale the ingress controller to 0 → website CRITICAL → scale back → OK; CPU/memory load on a node via a
temporary stress pod → WARNING/CRITICAL.

### Prometheus + Grafana (inside EKS, Helm)
- `kube-prometheus-stack` chart: Prometheus Operator, Prometheus, Grafana, node-exporter, kube-state-metrics.
- Metrics: node CPU/memory/disk, pod CPU/memory, restarts and readiness, ingress request rate/latency/errors
  (NGINX Ingress Controller metrics), application metrics only if a `/metrics` endpoint is added (D8).
- Grafana: Prometheus data source pre-provisioned; dashboards for nodes, pods, restarts, ingress requests.
  Access through `kubectl port-forward` or an authenticated ingress path (D9). No persistent volume initially.

## 6. Security

- **AWS access:** IAM Identity Center or a dedicated IAM user; no root keys; credentials typed by the owner
  into `aws configure` in WSL, never into chat. Budget alarm before any paid resource.
- **CI/CD:** GitHub Actions assumes an IAM role through **OIDC** (short-lived credentials; trust limited to
  this repository and branch); no long-lived AWS keys in GitHub. The role gets only ECR push and EKS deploy
  rights (EKS access entry scoped to namespace `mandi`).
- **OpenRouter key (D5):** never in git, images, ConfigMaps or Terraform. Initially a Kubernetes Secret created
  from WSL (`kubectl create secret generic ... --from-file` reading a local, git-ignored file); optional upgrade
  to AWS Secrets Manager + External Secrets Operator. Injected into the backend as `OPENROUTER_API_KEY`.
- **Nagios admin password:** Ansible Vault (only the monitoring server uses Ansible).
- **Pods:** non-root, read-only root filesystem, no privilege escalation, resource limits.
- **Network:** worker nodes in private subnets (D4); Nagios SSH/web restricted to the owner's IP; node security
  group allows the Nagios SG only for ICMP and node-exporter.
- **Terraform state:** local only (git-ignored) until an S3 backend is approved; it can contain sensitive values.

## 7. CI/CD (GitHub Actions)

`.github/workflows/ci-cd.yml` (application), GitHub-hosted runners:
1. Trigger: push to `main` (and pull requests for test-only runs)
2. Checkout → set up Python 3.14 and Node 22 → install dependencies
3. Backend tests (`pytest`, 162 tests) → frontend build (and tests if added)
4. Build `mandi-frontend` and `mandi-backend` images (tag = git SHA)
5. Configure AWS credentials via OIDC → log in to ECR → push both images
6. `aws eks update-kubeconfig` → update the two Deployments to the new tags → `kubectl rollout status`

`.github/workflows/terraform.yml` (infrastructure): `fmt` / `validate` on every change; **plan/apply only by
manual trigger with explicit approval**. With local state (constraint), CI cannot see the real state, so plan/apply
from CI waits for an approved remote backend (D10).

The first deployment is done manually from WSL to understand every step; automation follows (Phase 12).

## 8. Cost drivers (indicative; verified per region in Phase 2 before any approval)

| Item | Notes |
|---|---|
| EKS control plane | **$0.10/h ≈ $73/month** on a standard-support version; **$0.60/h** on extended support → always use a version in standard support |
| Worker nodes (EC2, ≥2 for HA) | size depends on pods: ingress + app + Prometheus stack; pods-per-node limits apply |
| NAT gateway | hourly + per-GB; needed for private-subnet nodes (D4) |
| Load balancer (NLB) | hourly + LCU |
| Nagios EC2, EBS volumes, public IPv4 addresses, ECR storage, data transfer | smaller items |

The cluster is expensive to leave running: plan to `terraform destroy` between working sessions/demos.

## 9. Repository layout (planned; created in the phases noted)

```
app/backend/            existing FastAPI app (+ Dockerfile, .dockerignore - Phase 6)
app/frontend/           existing React app   (+ Dockerfile, nginx.conf, .dockerignore - Phase 6)
infra/terraform/        VPC, EKS, node group, ECR, IAM (incl. GitHub OIDC), Nagios EC2 - Phase 3
infra/ansible/          inventory, playbooks, roles for the Nagios server, Ansible Vault - Phase 9-10
kubernetes/             namespace, deployments, services, configmap, ingress (no secrets) - Phase 8
helm/                   values files for NGINX Ingress, AWS LB Controller, kube-prometheus-stack - Phase 8/11
.github/workflows/      ci-cd.yml, terraform.yml - Phase 12
docs/                   architecture, plan, decisions, setup, reports
```

## 10. Superseded design (kept for history)

From 2026-11-25 to 2026-11-27 the plan was two EC2 instances: an application server (Nginx + FastAPI as a
systemd service + SQLite, configured by Ansible) and a Nagios server. That plan is **superseded** by this
document. Still valid from that work: the application changes, tests, database validation, and the deployment
rehearsal results (they prove the backend runs read-only as a non-root service; the same hardening carries over
to the container). No longer planned: Ansible deploying the application, the systemd unit as a deployment
template, NRPE on the application server.
