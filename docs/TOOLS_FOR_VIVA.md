# Every tool in this project: what it is, its role, what it does (viva preparation)

DEVOPS 3 / INT 333 · Mandi-to-Market Supply Chain Automation · Owner: Nandith Burla

How to use this file: for each tool read **What it is → Role here → What it does in this project →
Demo → Viva questions**. The big picture first, then tool by tool in the order the work flows.

---

## 0. The big picture in one diagram

```
 YOU (laptop, WSL Ubuntu)
  │  Git ──────────────► GitHub (code)  ──► GitHub Actions (CI/CD: test → build → push → deploy)
  │  Docker  ─ builds 2 images (frontend, backend)
  │  Terraform ─ creates the AWS infrastructure (VPC, EKS, ECR, IAM, Nagios EC2)
  │  Helm ─ installs ready-made add-ons into Kubernetes
  │  kubectl ─ applies our Kubernetes YAML files
  │  Ansible ─ configures the Nagios server (Nagios, Apache HTTPS proxy, Let's Encrypt)
  ▼
 AWS eu-north-1 (Stockholm)
  ECR (image store) ──► EKS (Kubernetes) ──► pods: 2 frontend + 2 backend (+ SQLite inside backend image)
                                ▲
  User ─HTTPS─► Apache on Nagios EC2 ─► NodePort 31218 ─► F5 NGINX Ingress ─► /  → frontend
             (or AWS NLB ─────────────────────────────────►)                  /api → backend
  Watching it: Nagios (is it up NOW?)  +  Prometheus/Grafana (how is it behaving OVER TIME?)
```

**One-line story for the examiner:** "I wrote the code, Docker packages it, Terraform builds the cloud,
Kubernetes runs it, Helm installs the add-ons, Ansible configures the monitoring server, Nagios and
Prometheus/Grafana watch it, and GitHub Actions repeats the build-and-deploy automatically on every push."

**DevOps lifecycle mapping (common viva question):**

| Phase | Tool(s) in this project |
|---|---|
| Plan / code | Git, GitHub |
| Build | Docker (multi-stage builds) |
| Test | pytest (198 tests), assistant evaluation, container checks in CI |
| Release / store | Amazon ECR (image registry, immutable tags) |
| Infrastructure as Code | Terraform |
| Configuration management | Ansible |
| Deploy / orchestrate | Kubernetes on Amazon EKS, Helm, kubectl |
| CI/CD automation | GitHub Actions (+ OIDC to AWS) |
| Monitor | Nagios, Prometheus, Grafana, Alertmanager |

---

## 1. WSL (Windows Subsystem for Linux), Ubuntu

- **What it is:** a real Linux (Ubuntu) running inside Windows.
- **Role here:** the workstation. Every DevOps tool runs here (git, Docker, Terraform, AWS CLI, kubectl, Helm, Ansible).
- **Why:** these tools are Linux-first; Ansible does not run natively on Windows; same commands as a real server.
- **Viva Q:** *Why not run on Windows directly?* → Ansible needs Linux; Docker Engine, bash scripts and file
  permissions (SSH key mode 600) behave like production.

## 2. Git and GitHub

- **What it is:** Git = version control (history of every change). GitHub = online host for the Git repository.
- **Role here:** single source of truth for all code, infrastructure files and docs. Repo:
  `nandithburla/mandi-to-market-supply-chain-automation` (branch `main`).
- **What it does:** every change is a commit; a push to `main` triggers the CI/CD pipeline.
- **Kept out of Git (`.gitignore`):** Terraform state, `terraform.tfvars`, `inventory.ini`, API keys, `.env`.
- **Viva Q:** *What is a commit SHA and where do you use it?* → the unique ID of a commit; CI tags every Docker
  image with it, so you can tell exactly which code is running in the cluster.

## 3. The application tools (what is being deployed)

| Tool | What it is | Role here |
|---|---|---|
| **Python + pandas** | data processing | cleans 5 messy datasets (crop names in Hindi/Punjabi, mixed units, wrong dates) |
| **SQLite** | file-based SQL database | `mandi_market.db` (18 MB) built by the pipeline, baked into the backend image, opened **read-only** |
| **FastAPI** (+ uvicorn) | Python web API framework | backend: `/api/health`, `/api/overview`, `/api/prices`, … and `/api/agent/query` |
| **scikit-learn, statsmodels** | ML / statistics | K-Means clustering of mandis, Holt forecast (14 days), anomaly detection |
| **React + Vite + Tailwind + Recharts** | frontend framework, build tool, CSS, charts | 8-page dashboard + AI assistant chat |
| **OpenRouter (LLM)** | gateway to AI models | assistant understands the question and writes the answer; **every number is checked against the database** (grounding); without AI it still answers from the database |
| **pytest** | Python test runner | 198 tests; run in CI before any image is built |

- **Viva Q:** *Why SQLite and not RDS/PostgreSQL?* → data is read-only and 18 MB; shipping it inside the image
  means no database server to pay for or secure, and every pod has identical data. Trade-off: data updates
  need a new image (which CI/CD makes easy).

## 4. Docker (and Docker Compose)

- **What it is:** packages an application + everything it needs into an **image**; a running image is a **container**.
- **Role here:** turns the frontend and backend into two portable images that run the same on the laptop and on EKS.
- **Files:** `docker/backend.Dockerfile`, `docker/frontend.Dockerfile`, `docker/frontend-nginx.conf`,
  `docker/docker-compose.yml`, `docker/gateway-nginx.conf`.
- **What it does in this project:**
  - **backend image:** Python 3.14 slim, installs requirements, copies code + SQLite database, runs as non-root
    user 10001, health check on `/api/health`.
  - **frontend image (multi-stage):** stage 1 Node builds the React files; stage 2 copies only the built files
    into a small unprivileged nginx (user 101). Result ~91 MB instead of ~1 GB.
  - **Docker Compose:** runs both containers + a gateway nginx locally at http://localhost:8088 (same `/` and
    `/api` routing as the Ingress in the cloud), with read-only containers.
- **Demo:** `docker images | grep mandi`, `docker compose -f docker/docker-compose.yml up`.
- **Viva Q:**
  - *Image vs container?* → image = template (read-only layers); container = a running instance of it.
  - *What is a multi-stage build?* → build in a big image, copy only the result into a small runtime image.
  - *Why non-root?* → if the app is hacked, the attacker is not root inside the container.

## 5. Amazon Web Services (AWS): the cloud

Account `094828274591`, region **eu-north-1 (Stockholm)**, IAM user **mandi-admin** (never root), logged in with
`aws login` = short-lived credentials, **no access keys** stored on disk.

| AWS service | What it is | Role here |
|---|---|---|
| **IAM** | users, roles, permissions | least-privilege roles for EKS cluster, nodes, LB controller, GitHub Actions |
| **VPC** | your private network in AWS | 10.20.0.0/16 with 2 public + 2 private subnets in 2 zones |
| **Internet Gateway** | door between VPC and internet | used by public subnets (Nagios EC2) |
| **NAT Gateway** | outbound-only internet for private subnets | worker nodes download images / call OpenRouter, but nobody can connect in |
| **Security Groups** | virtual firewalls | 80/443 public; SSH + Nagios UI only from the admin IP; NodePort only from the Nagios server |
| **EC2** | virtual machines | 2 worker nodes (c7i-flex.large) + Nagios server (t3.small) |
| **ECR** | private Docker image registry | repos `mandi-backend`, `mandi-frontend`; immutable tags, scan on push, keep last 10 |
| **EKS** | managed Kubernetes | AWS runs the control plane; we run 2 worker nodes |
| **NLB** | Network Load Balancer | created automatically by the AWS LB Controller in front of the NGINX Ingress |

- **Viva Q:** *Why private subnets for nodes?* → pods/nodes have no public IP, so they cannot be attacked directly;
  only the load balancer / proxy is public.

## 6. Terraform (Infrastructure as Code)

- **What it is:** you **describe** infrastructure in `.tf` files; Terraform compares that with reality and
  creates/changes/deletes resources to match. Declarative, repeatable, reviewable.
- **Role here:** creates the **whole AWS infrastructure: 48 resources** with one command.
- **Files (folder `terraform/`):**

| File | Creates |
|---|---|
| `provider.tf` | AWS provider (pinned version), region, profile, **account lock** (refuses any other account), default tags |
| `variables.tf` / `terraform.tfvars` | inputs: region, account ID, instance types, admin IP, GitHub repo IDs |
| `networking.tf` | VPC, 4 subnets, Internet Gateway, NAT Gateway + Elastic IP, route tables |
| `security-groups.tf` | firewall rules |
| `iam.tf` + `policies/` | roles + policies, GitHub OIDC provider and deploy role |
| `eks.tf` | EKS cluster `mandi-eks` (Kubernetes 1.37), node group 2 × c7i-flex.large, Pod Identity add-on, access entries |
| `ecr.tf` | 2 ECR repositories + lifecycle policy |
| `nagios-server.tf` | Nagios EC2 (Ubuntu 26.04, encrypted disk, IMDSv2) + SSH key pair |
| `outputs.tf` | prints cluster name, ECR URLs, Nagios IP, deploy role ARN |

- **Workflow:** `terraform init` (download provider) → `fmt`/`validate` → `plan` (preview, **reviewed and approved**)
  → `apply` → `output`. Later `destroy` removes everything.
- **State file** (`terraform.tfstate`, local, never in Git): Terraform's memory of what it created.
- **Real example from this project:** moving to a new AWS account = archive the old state, change the account ID,
  `plan` showed "48 to add", `apply` rebuilt everything. Changing the admin IP = "0 add, 3 change, 0 destroy".
- **Viva Q:**
  - *What is IaC?* → infrastructure written as code: versioned, reviewed, repeatable, no manual clicking.
  - *What is the state file and why keep it secret?* → mapping of code to real resource IDs; it can contain sensitive values.
  - *plan vs apply?* → plan only shows changes; apply makes them.
  - *Terraform vs Ansible?* → Terraform **creates** infrastructure (provisioning); Ansible **configures** what
    runs inside a server (configuration management).

## 7. Kubernetes (on Amazon EKS) and kubectl

- **What it is:** a container orchestrator: you declare "I want 2 backend pods" and Kubernetes keeps it true
  (restarts crashed pods, spreads them over nodes, does rolling updates).
- **kubectl:** the command-line tool to talk to Kubernetes (`aws eks update-kubeconfig` gives it access).
- **Role here:** runs and heals the application.
- **Our objects (folder `kubernetes/`):**

| Object | File | Purpose |
|---|---|---|
| Namespace `mandi` | `namespace.yml` | separate area for the app; Pod Security **restricted** |
| ConfigMap | `configmap.yml` | non-secret settings (AI model, timeouts) |
| Secret `mandi-openrouter` | created from the key file, never in Git | OpenRouter API key |
| Deployment ×2 | `backend-deployment.yml`, `frontend-deployment.yml` | 2 replicas each, rolling update, liveness/readiness probes, CPU/memory limits, non-root, read-only filesystem |
| Service ×2 | `backend-service.yml`, `frontend-service.yml` | stable internal address + load balancing over the pods (ClusterIP = not public) |
| Ingress | `ingress.yml` | HTTP routing: `/api` → backend, `/` → frontend |

- **Demo:** `kubectl get nodes`, `kubectl get pods -A`, delete a pod → watch it come back (self-healing).
- **Viva Q:**
  - *Pod vs Deployment vs Service?* → pod = running container(s); Deployment = keeps N pods running and updates
    them; Service = fixed address that load-balances to the pods.
  - *Liveness vs readiness probe?* → liveness fails → container restarted; readiness fails → no traffic sent to it.
  - *What is a rolling update?* → new pods start and become ready before old ones stop → zero downtime.
  - *Why EKS not plain EC2?* → AWS manages the control plane (API server, etcd), upgrades and availability.

## 8. Helm

- **What it is:** the package manager for Kubernetes. A **chart** = a ready-made bundle of Kubernetes YAML;
  a **values file** = our settings for it.
- **Role here:** installs three third-party add-ons (we write only the values files):

| Release | Chart (pinned) | Values file | What it adds |
|---|---|---|---|
| `aws-load-balancer-controller` | eks/aws-load-balancer-controller 3.7.0 | `kubernetes/helm-values/aws-load-balancer-controller-values.yml` | creates AWS load balancers for Kubernetes Services |
| `monitoring` | prometheus-community/kube-prometheus-stack 94.2.0 | `monitoring/prometheus/prometheus-stack-values.yml` | Prometheus, Grafana, Alertmanager, node-exporter, kube-state-metrics, alert rules |
| `nginx-ingress` | F5 nginx-ingress 2.9.1 | `kubernetes/helm-values/nginx-ingress-values.yml` | the Ingress Controller (2 pods, NodePort 31218) |

- **Demo:** `helm list -A`.
- **Viva Q:** *Why Helm instead of plain YAML?* → these add-ons are hundreds of YAML objects; Helm installs,
  upgrades and removes them as one versioned release.

## 9. F5 NGINX Ingress Controller

- **What it is:** the program that reads Ingress rules and actually routes HTTP traffic into the cluster.
- **Role here:** the single entry point: `/` → frontend Service, `/api` → backend Service; 120 s timeout for AI answers.
- **Why F5's version:** the community ingress-nginx project was retired in March 2026; F5's is maintained.
- **Exposed as:** NodePort **31218** on every node (used by the Apache proxy) and an AWS NLB (created by the LB controller).
- **Viva Q:** *Ingress vs Ingress Controller?* → Ingress = the rules (YAML); Ingress Controller = the software
  that enforces them.

## 10. AWS Load Balancer Controller

- **What it is:** a Kubernetes add-on that watches Services/Ingresses and creates AWS load balancers for them.
- **Role here:** creates the **Network Load Balancer** in front of the NGINX Ingress Controller.
- **Security:** its AWS permissions come through **EKS Pod Identity** (an IAM role bound to its Kubernetes
  service account only), not from the node.

## 11. Ansible (+ Ansible Vault)

- **What it is:** agentless configuration management: connects over **SSH** and runs **idempotent** tasks
  (running it twice gives the same result) described in YAML **playbooks**.
- **Role here:** turns the empty Nagios EC2 into a configured monitoring + HTTPS server.
- **Files (folder `ansible/`):** `ansible.cfg`, `inventory.ini` (server IP, generated from Terraform output),
  `site.yml` (playbook), `group_vars/nagios_servers/vars.yml` (settings), `vault.yml` (**encrypted** Nagios
  password), `roles/nagios/` (tasks, handlers, templates).
- **What the playbook does:** installs packages (nagios4, plugins, NRPE, apache2, certbot, node-exporter) →
  asks AWS/Kubernetes for the worker node IPs and NodePort → writes Nagios config from templates → **validates**
  it (`nagios4 -v`) before restarting → configures Apache: Nagios UI on 8080 with a password, public HTTPS reverse
  proxy on 443 → gets a **Let's Encrypt** certificate → enables auto-renewal.
- **Ansible Vault:** AES-256 encryption for secrets inside the repo (the Nagios admin password).
- **Viva Q:**
  - *What is idempotency?* → re-running changes nothing if already correct ("ok" instead of "changed").
  - *Agentless?* → nothing to install on the target; only SSH + Python.
  - *Handler?* → a task that runs only when notified, e.g. restart Apache only if its config changed.

## 12. Nagios (+ NRPE + plugins)

- **What it is:** classic infrastructure monitoring: runs **checks** every few minutes and shows
  OK / WARNING / CRITICAL; answers "**is it up right now?**".
- **Role here:** watches the system from **outside** the cluster, like a real user would.
- **Files:** `monitoring/nagios/commands.cfg`, `hosts.cfg.j2`, `services.cfg.j2`, `check_node_exporter.py`.
- **What it checks:** public HTTPS home page and `/api/health` (content must say healthy), HTTP→HTTPS redirect,
  certificate days left (warn 21 / critical 7), NodePort on each worker node, node CPU/memory/disk (from
  node-exporter), and the Nagios server itself via **NRPE** (agent for local checks).
- **Access:** `http://<nagios-ip>:8080/` (only from the admin IP), user `nagiosadmin`.
- **Viva Q:** *Nagios vs Prometheus?* → Nagios = state checks, alerts on up/down now; Prometheus = time-series
  metrics and trends. We use both: outside view + inside view.

## 13. Apache reverse proxy + Let's Encrypt + sslip.io (the public HTTPS link)

- **Apache (reverse proxy):** on the Nagios EC2, receives the public HTTPS requests and forwards them to the
  NGINX Ingress NodePort 31218 on both worker nodes (load balancing + failover).
- **Let's Encrypt (certbot):** free, trusted TLS certificate, renewed automatically by `certbot.timer`.
- **sslip.io:** free DNS that maps a name to an IP: `51-21-223-207.sslip.io` → `51.21.223.207`, so we get a real
  hostname (needed for a certificate) without buying a domain.
- **Why it exists:** in the first AWS account, AWS blocked load-balancer creation, so this was built as the
  fallback. It is kept because it gives free HTTPS.
- **Viva Q:** *Reverse proxy vs forward proxy?* → reverse proxy sits in front of servers (protects/balances them);
  forward proxy sits in front of clients.

## 14. Prometheus, Alertmanager, Grafana (and exporters)

| Tool | What it is | Role here |
|---|---|---|
| **Prometheus** | time-series database that **scrapes** (pulls) metrics every 30 s | stores 4 days of cluster/app metrics; evaluates alert rules |
| **node-exporter** | exposes machine metrics | CPU, memory, disk, network of each worker node (also used by Nagios) |
| **kube-state-metrics** | exposes Kubernetes object state | pods ready, restarts, replicas desired vs available |
| **Alertmanager** | receives fired alerts | groups/routes alerts |
| **Grafana** | dashboards | "Mandi-to-Market: Application Overview" (12 panels, `monitoring/grafana/dashboards/mandi-overview.json`) |

- **Our alert rules:** `MandiBackendDown`, `MandiFrontendDown`, `MandiBackendReplicasUnavailable`,
  `MandiPodRestartingOften` (tested: fired and cleared).
- **Access (not public):** `kubectl port-forward` → Grafana http://localhost:3001, Prometheus http://localhost:9091.
- **Viva Q:**
  - *Pull vs push?* → Prometheus pulls metrics from targets on a schedule.
  - *What is PromQL?* → Prometheus' query language, e.g. `kube_deployment_status_replicas_available`.

## 15. GitHub Actions (CI/CD) + OIDC

- **What it is:** automation that runs on GitHub's servers when something happens in the repo (e.g. a push).
- **Role here:** every push to `main` = automatic **test → build → push → deploy → verify**.
- **Files:** `.github/workflows/ci-cd.yml`, `.github/workflows/terraform-checks.yml`.
- **Pipeline stages (`ci-cd.yml`):**
  1. **Test:** backend tests (pytest) + frontend build.
  2. **Container checks:** build both images, security checks.
  3. **Login to AWS with OIDC:** GitHub proves its identity to AWS with a short-lived token; AWS lets only
     **this repository's `main` branch** assume the deploy role. **No AWS keys stored in GitHub.**
  4. **Push to ECR** with the commit SHA as the tag.
  5. **Deploy:** `kubectl set image` → Kubernetes rolling update.
  6. **Verify:** health check after the rollout.
- **`terraform-checks.yml`:** runs `terraform fmt` and `validate` on infrastructure changes.
- **Viva Q:**
  - *CI vs CD?* → CI = automatically build and test every change; CD = automatically deliver/deploy it.
  - *Why OIDC instead of access keys?* → nothing long-lived to leak; tokens expire in minutes; restricted to one repo + branch.

## 16. Security summary (examiners often ask)

- IAM user, never root; Terraform locked to one account; least-privilege roles everywhere.
- Nodes in private subnets; only 80/443 public; SSH and Nagios UI only from the admin IP.
- Containers: non-root, read-only filesystem, capabilities dropped, Pod Security "restricted".
- Secrets: Kubernetes Secrets (OpenRouter key, Grafana password), Ansible Vault (Nagios password); nothing secret
  in Git or Docker images; HTTPS with TLS 1.2/1.3.

## 17. Problems solved (show real DevOps experience)

| Problem | Fix |
|---|---|
| Free plan refused `t3.medium` | switched to Free-Tier-eligible `c7i-flex.large` |
| AWS blocked load balancers on the first account | Apache HTTPS reverse proxy + Let's Encrypt on the Nagios EC2 |
| First AWS account suspended (credits used up) | whole infrastructure rebuilt in a new account from code: change account ID → `terraform plan` (48 to add) → `apply` → same Helm/kubectl/Ansible steps. **This is the power of IaC.** |
| A network firewall (Sophos) intercepted HTTPS to AWS | identified with `openssl s_client` (certificate issuer = Sophos), deployed over a clean network instead of weakening security |
| Slow upload timed out an 800 MB image push | retry (Docker resumes finished layers) |
| NGINX redirected HTTP → HTTPS in a loop | Ingress annotation `nginx.org/ssl-redirect: "False"` |
| CI could not log in to AWS (OIDC) | used GitHub's immutable subject format (owner/repo IDs) in the trust policy |

## 18. Five-minute demo order

1. Open the **live link** → dashboard pages → ask the AI assistant a question.
2. `kubectl get nodes` / `kubectl get pods -A` → delete a backend pod → it comes back.
3. Show `terraform/` files + `terraform output`.
4. Nagios UI (all green) → Grafana dashboard (port-forward).
5. GitHub → Actions tab → a successful pipeline run.
