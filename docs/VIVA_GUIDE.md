# Viva guide: Mandi-to-Market Supply Chain Automation (DEVOPS 3 / INT 333)

Plain-English explanation of the whole project, for the practical examination.

## 1. The project in one paragraph

A React website and a FastAPI backend help traders compare mandi (market) prices, arrivals, weather and
transport risk for crops. The backend reads a SQLite database that is packaged read-only inside its container
image, and an optional AI assistant (OpenRouter) explains answers using only numbers from the database.
The DevOps part takes this application from a laptop to AWS automatically and reproducibly:
**Terraform** builds the AWS infrastructure, **Docker** packages the app, **ECR** stores the images,
**EKS (Kubernetes)** runs and heals it, the **F5 NGINX Ingress Controller** routes traffic, **Ansible**
configures a **Nagios** server that checks everything from outside, **Prometheus + Grafana** collect and
show metrics from inside, and **GitHub Actions** tests, builds and deploys every change using **OIDC**
(no stored passwords or keys).

## 2. Architecture

```
 Developer (Windows 11 + WSL Ubuntu): git, docker, terraform, kubectl, helm, ansible, aws (profile mandi)
     │ git push (owner-approved)                         │ terraform / kubectl / helm / ansible
     ▼                                                    ▼
 GitHub ──► GitHub Actions ──(OIDC, temporary creds)──► AWS account 889038136425, eu-north-1 (Stockholm)
            test → build → push → deploy
 ┌──────────────────────────────── VPC 10.20.0.0/16 (2 Availability Zones) ─────────────────────────────┐
 │ PUBLIC subnets 10.20.0.0/24, 10.20.1.0/24          PRIVATE subnets 10.20.10.0/24, 10.20.11.0/24      │
 │  ┌ Network Load Balancer ◄── users (HTTP :80)       ┌ EKS managed node group: 2 × c7i-flex.large ──┐ │
 │  │   (made by AWS LB Controller)  ─────────────────►│ nginx-ingress: F5 NGINX Ingress Controller ×2 │ │
 │  ├ NAT gateway (outbound for private nodes) ◄───────│ mandi: frontend ×2, backend ×2 (SQLite in img)│ │
 │  └ Nagios EC2 t3.small ──HTTP checks via NLB,       │ monitoring: Prometheus, Grafana, Alertmanager, │ │
 │      ping + node-exporter:9100 to nodes ───────────►│   node-exporter, kube-state-metrics           │ │
 │   Internet Gateway                                  │ kube-system: LB controller, CoreDNS, VPC CNI  │ │
 └─────────────────────────────────────────────────────└───────────────────────────────────────────────┘─┘
   EKS control plane (run by AWS)     ECR: mandi-frontend, mandi-backend     IAM roles (least privilege)
```

## 3. Why each tool

| Tool | Why we use it | What it would be without it |
|---|---|---|
| **Terraform** | Infrastructure as Code: the whole AWS setup (44 resources) is described in files, reviewed with `plan`, created with `apply`, deleted with `destroy`. Repeatable and version-controlled. | Clicking in the console: slow, error-prone, impossible to reproduce exactly |
| **Docker** | Packages each part with its exact runtime (Python 3.14 / nginx) so it runs the same on the laptop, in CI and on EKS. Images are non-root and read-only. | "Works on my machine" problems |
| **Amazon ECR** | Private image registry inside AWS; nodes pull with IAM (no passwords); immutable tags give traceability; scan on push. | Public Docker Hub images or registry passwords |
| **Kubernetes / EKS** | Runs 2 replicas of each part, restarts crashed pods, rolls out new versions with zero downtime, spreads pods over nodes. EKS = AWS runs the control plane for us. | Manually starting containers on servers, no self-healing |
| **F5 NGINX Ingress Controller** | One public entry: `/api` → backend, everything else → frontend. Backend never exposed directly. (The community ingress-nginx was retired in March 2026.) | Two public load balancers, CORS problems |
| **AWS Load Balancer Controller** | Turns the ingress controller's Service into a real AWS Network Load Balancer in the public subnets. | Legacy Classic Load Balancer |
| **Ansible** | Configures the Nagios server: packages, Apache security, Nagios config from templates, validation, restarts. Idempotent and repeatable. | SSH in and type commands by hand |
| **Nagios** | External "is it up right now?" checks with OK/WARNING/CRITICAL: website, API health (database readable), node CPU/memory/disk, its own server via NRPE. Runs outside the cluster, so it still reports when the cluster fails. | Nobody notices outages |
| **Prometheus + Grafana** | Internal "how is it behaving over time?": pod/node CPU, memory, restarts, request rate; alert rules; dashboards. | No history, no trends |
| **GitHub Actions + OIDC** | Every change is tested (162 tests + AI eval + build + container checks) before deployment; deploys use temporary AWS credentials, no stored keys. | Manual, untested deployments; leaked access keys |

## 4. How a request travels (traffic flow)

### 4a. Live path today: https://51-20-121-119.sslip.io/ (Fallback B)

AWS refuses to create load balancers for this new account (`OperationNotPermitted ... contact AWS Support`,
an account-level restriction for accounts with little billing history). So the existing Nagios EC2, the only
machine with a public IP, also works as the **public HTTPS reverse proxy** (decision and comparison:
docs/PUBLIC_ACCESS_PLAN.md):

1. Browser opens `https://51-20-121-119.sslip.io/`. The free DNS service sslip.io answers `51.20.121.119`
   (the name is the IP with dashes), which lets Let's Encrypt issue a real certificate without buying a domain.
2. Security group: ports 80/443 are open to everyone, 8080 (Nagios) and 22 (SSH) only to the owner's IP.
3. **Apache** terminates TLS with the Let's Encrypt certificate (renewed automatically by `certbot.timer`).
   Plain `http://` gets a 301 redirect to `https://`.
4. Apache's **mod_proxy_balancer** forwards the request (path unchanged, `X-Forwarded-*` headers added, 120 s
   timeout for slow AI answers) to **both worker nodes** on port **31218**, the fixed NodePort of the
   NGINX Ingress Controller. That port is open **only** to the Nagios security group.
5. From here it is the normal Kubernetes path: Ingress rules → `/api` to the backend Service, `/` to the
   frontend Service → pods (steps 4–8 below).

*Viva point:* the EKS + Ingress design is unchanged; only the "front door" differs (Apache on EC2 instead of
an AWS NLB). The trade-off: the Nagios EC2 is now a single point of failure for public access, and its
public IP must not change.

### 4b. Preferred path (once AWS allows load balancers): Network Load Balancer

1. Browser opens `http://<NLB DNS name>/`.
2. DNS returns the public IPs of the **Network Load Balancer** (public subnets).
3. The NLB forwards TCP port 80 straight to one of the **NGINX Ingress Controller pods** (target type `ip`).
4. NGINX applies `kubernetes/ingress.yml`: path `/` → Service **mandi-frontend** → a frontend pod (nginx on
   8080) returns `index.html` + JavaScript.
5. The React app calls the relative URL `/api/overview`; the browser sends it to the same NLB.
6. NGINX matches `/api` → Service **mandi-backend:8000** → a backend pod (uvicorn/FastAPI).
7. FastAPI runs a read-only SQL query on `data/processed/mandi_market.db` inside its own container and
   returns JSON. The AI assistant (if a key is configured) calls OpenRouter **outbound** through the NAT gateway.
8. The response goes back the same way. Services are ClusterIP: pods are never reachable from the internet directly.

## 5. How the database is accessed (decision D1)

- The SQLite file is **built from the raw data in git** (byte-identical rebuild, `scripts/rebuild_and_validate.sh`)
  and **copied into the backend image** (`docker/backend.Dockerfile`).
- The app opens it **read-only** (`mode=ro`); the container root filesystem is **read-only** too.
- Every backend replica has an identical copy, so 2 replicas are safe (no writes, no conflicts).
- No EBS volume, no PostgreSQL. A data update = rebuild the image = new immutable tag = rolling update.

## 6. Security summary

- Root user not used; IAM user `mandi-admin` via `aws login` (temporary credentials, no access keys).
- Terraform refuses any account except 889038136425 (`allowed_account_ids`).
- Nodes and pods in private subnets; the only public entry is HTTPS on the reverse proxy (ports 80/443;
  80 only redirects); SSH (22) and the Nagios dashboard (8080, password) only from the owner's IP; the
  NodePort 31218 only from the proxy's security group; kubelet and NRPE never reachable from the internet.
- TLS: Let's Encrypt certificate (TLS 1.2/1.3 only, HSTS), automatic renewal, Nagios warns before expiry.
- Least-privilege IAM: node role can only **pull** from ECR; LB controller role bound to one service account
  (EKS Pod Identity); GitHub role limited to this repo's `main` branch, two ECR repos and namespace `mandi`.
- Containers: non-root, read-only filesystem, all Linux capabilities dropped, seccomp, namespace enforces
  Pod Security "restricted".
- Secrets: OpenRouter key only in an optional Kubernetes Secret; Grafana password in a Secret; Nagios password
  in Ansible Vault (AES-256); vault password outside the repository; nothing secret in git or images.
- EKS stays on standard support (no 6× extended-support price); no CloudWatch log or KMS key charges.

## 7. File-by-file reference

| File | Purpose | Key points to explain |
|---|---|---|
| `terraform/provider.tf` | Terraform + AWS provider versions, region, profile | pinned `~> 6.74`; `allowed_account_ids`; `default_tags`; local state |
| `terraform/variables.tf` | All inputs with defaults | approved values D7/D11/D20; `admin_cidr` validation rejects 0.0.0.0/0 |
| `terraform/main.tf` | Shared names | `mandi-eks`, `mandi-demo-*`, ECR names, namespace |
| `terraform/networking.tf` | VPC, 2 public + 2 private subnets, IGW, 1 NAT, routes | why public/private, why NAT, ELB subnet tags |
| `terraform/security-groups.tf` | Nagios SG; Nagios → nodes ICMP + 9100 | admin IP only; EKS cluster SG handles node↔control plane |
| `terraform/iam.tf` | 4 roles + OIDC provider | trust policy vs permission policy; OIDC `sub` condition |
| `terraform/policies/aws-load-balancer-controller-iam-policy.json` | Official LB controller policy v3.7.0 | unchanged upstream file |
| `terraform/eks.tf` | Cluster, node group, Pod Identity, access entries | private nodes, public IAM-auth endpoint, STANDARD support, GitHub edit only in `mandi` |
| `terraform/ecr.tf` | 2 repositories + lifecycle | IMMUTABLE tags, scan on push, keep 10 |
| `terraform/nagios-server.tf` | Nagios EC2 | Ubuntu 26.04 from SSM, IMDSv2, encrypted disk, key pair |
| `terraform/outputs.tf` | Values for next steps | kubeconfig command, ECR URLs, Nagios IP, role ARN |
| `docker/backend.Dockerfile` | Backend image | slim Python, wheels only, uid 10001, DB baked in, HEALTHCHECK |
| `docker/frontend.Dockerfile` | Frontend image | multi-stage: Node build → nginx-unprivileged |
| `docker/frontend-nginx.conf` | nginx inside the frontend image | SPA fallback, cache headers, security headers, `/api` 404 |
| `docker/docker-compose.yml` + `gateway-nginx.conf` | Local stack with an Ingress stand-in | read-only, cap_drop ALL, only 127.0.0.1:8088 published |
| `kubernetes/namespace.yml` | Namespace `mandi` | Pod Security "restricted" |
| `kubernetes/configmap.yml` | Non-secret AI settings | timeouts → 120 s ingress timeout |
| `kubernetes/backend-deployment.yml` | Backend pods | replicas 2, rolling update, probes (body check), securityContext, resources |
| `kubernetes/frontend-deployment.yml` | Frontend pods | same pattern, `/healthz` probes |
| `kubernetes/*-service.yml` | Stable internal addresses | ClusterIP = not public |
| `kubernetes/ingress.yml` | Routing rules | `/api` → backend, `/` → frontend, 120 s read timeout |
| `kubernetes/helm-values/*.yml` | NGINX IC + LB controller settings | NLB annotations, 2 replicas, metrics; Pod Identity service account |
| `kubernetes/examples/secret.example.yml` | Shape of the AI key Secret | created from a local file, never committed |
| `ansible/*` | Nagios server configuration | discovery play, role, vault, validate-then-restart |
| `ansible/roles/nagios/templates/mandi-public-proxy.conf.j2` | Public HTTPS reverse proxy (Apache) | port 80 → 301 + Let's Encrypt webroot; 443: TLS, `balancer://` with both nodes:31218, `ProxyTimeout 120` |
| `ansible/roles/nagios/templates/nagios-ui.conf.j2` | Nagios dashboard on port 8080 | `Listen 8080`, Basic auth; never on 80/443 |
| `docs/PUBLIC_ACCESS_PLAN.md` | Why and how public access works without a load balancer | evidence of the AWS block, options compared, rollback |
| `monitoring/nagios/*` | Nagios commands, host/service templates, node-exporter plugin | real checks, exit codes 0/1/2/3 |
| `monitoring/prometheus/prometheus-stack-values.yml` | Prometheus/Grafana/Alertmanager | 4-day retention, EKS-unreachable targets disabled, app alert rules |
| `monitoring/grafana/dashboards/mandi-overview.json` | Grafana dashboard | 12 panels, real PromQL |
| `.github/workflows/ci-cd.yml` | CI/CD | test → container checks → OIDC → ECR → rollout → verify |
| `.github/workflows/terraform-checks.yml` | IaC checks | fmt/validate/Ansible lint; no plan/apply in CI (D10) |

## 8. Likely viva questions

- *Why private subnets for nodes?* So application containers can never be reached directly from the internet.
- *Why a NAT gateway?* Private nodes must still pull images and call OpenRouter; NAT allows outbound only.
- *Why 2 replicas if SQLite?* The database is read-only and identical in every image, so replicas never conflict.
- *What happens if a pod crashes?* The Deployment controller creates a new one; the Service only sends traffic to Ready pods.
- *How does GitHub deploy without a password?* OIDC: AWS trusts GitHub's signed token for this repo's main branch and issues 1-hour credentials.
- *Difference between Nagios and Prometheus?* Nagios: active checks, current state, alerts from outside. Prometheus: time-series metrics from inside, trends and dashboards.
- *Why Terraform and Ansible both?* Terraform creates infrastructure (the server); Ansible configures software inside it.
- *Why is the site behind the Nagios server and not a load balancer?* AWS blocked load balancer creation for
  the new account; Apache on the existing public EC2 gives HTTPS today at no extra cost; the NLB design stays
  ready and appears automatically once AWS Support lifts the block.
- *How does HTTPS work without buying a domain?* sslip.io maps `51-20-121-119.sslip.io` to the IP; Let's Encrypt
  proves control over HTTP port 80 (HTTP-01) and issues a 90-day certificate; `certbot.timer` renews it.
- *How do you stop the cost?* `helm uninstall nginx-ingress` (removes the NLB), then `terraform destroy` (docs/DEPLOYMENT.md).
