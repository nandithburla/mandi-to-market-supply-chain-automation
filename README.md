<div align="center">

# 🌾 Mandi-to-Market Supply Chain Automation

**Agricultural market analytics for Indian mandis, with an AI assistant,
deployed on AWS through a complete, automated DevOps pipeline.**

[![CI/CD](https://github.com/nandithburla/mandi-to-market-supply-chain-automation/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/nandithburla/mandi-to-market-supply-chain-automation/actions/workflows/ci-cd.yml)
[![Infrastructure checks](https://github.com/nandithburla/mandi-to-market-supply-chain-automation/actions/workflows/terraform-checks.yml/badge.svg)](https://github.com/nandithburla/mandi-to-market-supply-chain-automation/actions/workflows/terraform-checks.yml)

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![SQLite](https://img.shields.io/badge/SQLite-read--only-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-images-2496ED?logo=docker&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-1.17-844FBA?logo=terraform&logoColor=white)
![AWS EKS](https://img.shields.io/badge/AWS-EKS%201.37-FF9900?logo=amazonwebservices&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-Helm-326CE5?logo=kubernetes&logoColor=white)
![Ansible](https://img.shields.io/badge/Ansible-Nagios-EE0000?logo=ansible&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-Grafana-E6522C?logo=prometheus&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-OIDC-2088FF?logo=githubactions&logoColor=white)

**[🌐 Live demo (now offline)](#-live-demo)** ·
[📖 Project explained](docs/PROJECT_EXPLAINED.md) ·
[🚀 Deployment guide](docs/DEPLOYMENT.md) ·
[🧪 Test results](docs/TESTING.md) ·
[🎓 Viva guide](docs/VIVA_GUIDE.md)

<sub>DEVOPS 3 (INT 333) university project · Author: <b>Nandith Burla</b> (<a href="https://github.com/nandithburla">@nandithburla</a>)</sub>

</div>

> [!NOTE]
> **Project status: completed. The AWS deployment was deleted on 11 December 2026 to stop cloud charges.**
> The project ran live on AWS (EKS, Nagios, Prometheus/Grafana, public HTTPS link) and passed all end-to-end
> checks. Running it cost about $10 per day, so after the project was completed I removed every AWS resource
> (`helm uninstall` for the add-ons, then `terraform destroy` for all 48 resources) and turned off the GitHub
> Actions workflows. The live links below no longer respond.
> All code, Dockerfiles, Terraform, Kubernetes, Ansible and monitoring files are still in this repository, so the
> whole system can be rebuilt in about 30–40 minutes with [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
> (it would get a new public IP, so a new link).

---

## 📑 Table of contents

1. [The problem](#-the-problem)
2. [What the project does](#-what-the-project-does)
3. [Live demo](#-live-demo)
4. [Architecture](#-architecture)
5. [Tech stack](#-tech-stack)
6. [Features](#-features)
7. [The AI Agri Assistant](#-the-ai-agri-assistant)
8. [Data and analytics](#-data-and-analytics)
9. [Repository structure](#-repository-structure)
10. [Run it locally](#-run-it-locally)
11. [Deploy to AWS](#-deploy-to-aws)
12. [CI/CD pipeline](#-cicd-pipeline)
13. [Monitoring](#-monitoring)
14. [Security](#-security)
15. [Testing](#-testing)
16. [Cost and clean-up](#-cost-and-clean-up)
17. [Challenges solved](#-challenges-solved)
18. [Documentation](#-documentation)

---

## 🎯 The problem

Farmers in India sell their crops at **mandis**, government-regulated wholesale markets (APMCs).
Deciding *where* and *when* to sell is hard:

- 📉 prices differ from mandi to mandi and can fall **below the MSP** (the government's Minimum Support Price);
- 🌦️ supply (arrivals) changes with seasons and weather;
- 🚚 transport to warehouses is slow and unreliable;
- 🧩 the data that could help is **messy**: crop names in English, Hindi and Punjabi, mixed units, wrong dates,
  missing IDs and impossible values.

## 💡 What the project does

| | |
|---|---|
| 🧹 **Cleans** | five messy datasets into one validated, reproducible SQLite database |
| 📊 **Analyses** | arrivals, prices vs MSP, estimated market value, risk scores, forecasts, weather impact, transport delays |
| 🖥️ **Shows** | a React dashboard and an **AI assistant** that answers in plain language using only real data |
| ☁️ **Deploys** | the whole system on **AWS** with Docker, Terraform, EKS, Kubernetes, Ansible, Nagios, Prometheus, Grafana and GitHub Actions |

> **Goal:** help farmers and traders make better selling decisions, and show how a real application is built,
> packaged, deployed, monitored and updated automatically and securely in the cloud.

## 🌐 Live demo

> **Offline since 11 December 2026.** These links worked while the project was deployed; the AWS resources behind
> them have been deleted to stop charges (see [Cost and clean-up](#-cost-and-clean-up)).

| What | Link (no longer active) |
|---|---|
| **Web application (HTTPS)** | https://51-21-223-207.sslip.io/ |
| AWS Network Load Balancer (HTTP) | http://mandi-demo-nlb-af22c2b6233f678b.elb.eu-north-1.amazonaws.com/ |
| API health | https://51-21-223-207.sslip.io/api/health |
| Nagios / Grafana / Prometheus | private (owner's IP / `kubectl port-forward`), see [Monitoring](#-monitoring) |

> The demo ran on paid AWS resources during the project period and was switched off after completion.

---

## 🏗️ Architecture

```mermaid
flowchart TB
    dev["💻 Developer<br/>Windows 11 + WSL Ubuntu"]
    gh["🐙 GitHub repository"]
    gha["⚙️ GitHub Actions<br/>test · build · deploy"]
    user["👤 User's browser"]

    subgraph aws["☁️ AWS · eu-north-1 (Stockholm)"]
        ecr["📦 Amazon ECR<br/>mandi-frontend · mandi-backend"]
        subgraph vpc["VPC 10.20.0.0/16 · 2 Availability Zones"]
            subgraph pub["Public subnets"]
                nlb["⚖️ Network Load Balancer"]
                nagios["🖥️ Nagios EC2<br/>Apache HTTPS proxy · Nagios Core"]
                nat["🔁 NAT gateway"]
            end
            subgraph priv["Private subnets · EKS managed node group (2 nodes)"]
                ingress["🚦 F5 NGINX Ingress Controller"]
                fe["🎨 Frontend pods ×2<br/>React on nginx"]
                be["🐍 Backend pods ×2<br/>FastAPI + SQLite + AI agent"]
                mon["📈 Prometheus · Grafana<br/>Alertmanager · node-exporter"]
            end
        end
    end

    dev -- "git push" --> gh --> gha
    dev -- "Terraform · Helm · kubectl · Ansible" --> aws
    gha -- "OIDC (no stored keys) · push images" --> ecr
    gha -- "rolling update" --> ingress
    ecr -. "pull images" .-> fe & be
    user -- "HTTPS :443" --> nagios -- "NodePort 31218" --> ingress
    user -- "HTTP :80" --> nlb --> ingress
    ingress -- "/" --> fe
    ingress -- "/api" --> be
    be -- "outbound only" --> nat -. "AI requests" .-> openrouter["🤖 OpenRouter LLM"]
    nagios -. "health checks" .-> ingress
    mon -. "metrics" .-> be
```

### How a request travels

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant P as Apache proxy / NLB
    participant I as NGINX Ingress
    participant F as Frontend pod
    participant A as Backend pod (FastAPI)
    participant D as SQLite (read-only, inside the image)
    B->>P: GET https://…/  (TLS)
    P->>I: forward to NodePort 31218
    I->>F: path "/"
    F-->>B: React app (HTML, JS, CSS)
    B->>P: GET /api/overview
    P->>I: forward
    I->>A: path "/api"
    A->>D: parameterised, read-only SQL
    D-->>A: rows
    A-->>B: JSON → charts and KPI cards
```

The frontend calls **relative** URLs (`/api/...`), so the same build works on a laptop, behind the local
gateway and behind the Kubernetes Ingress. Users never reach the backend directly; worker nodes have no public IPs.

---

## 🧰 Tech stack

| Layer | Technology | Role |
|---|---|---|
| **Frontend** | React 18, Vite, Tailwind CSS, Recharts | dashboard pages and the assistant chat |
| **Backend** | Python 3.14, FastAPI, Uvicorn, pandas | REST API and analytics |
| **Database** | SQLite (read-only, baked into the backend image) | single source of truth, rebuilt reproducibly from raw data |
| **Analytics / ML** | statsmodels, scikit-learn, numpy | forecasting, clustering, anomaly detection, risk scoring |
| **AI** | OpenRouter LLM + database-grounded tools | plain-language Q&A with a number check |
| **Containers** | Docker, Docker Compose | two hardened images; local stack |
| **Infrastructure as Code** | Terraform (AWS provider 6.x) | VPC, subnets, NAT, security groups, IAM, EKS, ECR, EC2 |
| **Orchestration** | Amazon EKS (Kubernetes 1.37), kubectl, Helm | runs and heals the app; installs add-ons |
| **Ingress / load balancing** | F5 NGINX Ingress Controller, AWS Load Balancer Controller | routing `/` and `/api`; Network Load Balancer |
| **Configuration management** | Ansible (+ Ansible Vault) | configures the monitoring server |
| **Monitoring** | Nagios Core + NRPE, Prometheus, Grafana, Alertmanager | uptime checks, metrics, dashboards, alerts |
| **CI/CD** | GitHub Actions with AWS OIDC | test → build → push → deploy → verify |
| **TLS** | Apache + Let's Encrypt (Certbot) | free HTTPS certificate, automatic renewal |

---

## ✨ Features

<table>
<tr>
<td width="50%" valign="top">

**📊 Dashboard**
- Executive overview with KPI cards
- Arrivals by mandi, crop, state and district
- Prices vs **MSP** and below-MSP alerts
- Weather dynamics and weather–arrival relationship
- Transport times by warehouse
- Mandi **risk scores**, clusters, anomalies and 14-day forecasts

</td>
<td width="50%" valign="top">

**⚙️ DevOps**
- One-command local stack (Docker Compose)
- Whole AWS environment from code (Terraform)
- Zero-downtime rolling updates and self-healing pods
- Automated CI/CD with keyless AWS access (OIDC)
- Uptime checks (Nagios) + metrics and alerts (Prometheus/Grafana)
- HTTPS with automatic certificate renewal

</td>
</tr>
</table>

---

## 🤖 The AI Agri Assistant

> **The database calculates; the LLM only understands the question and explains the result.**

```mermaid
flowchart LR
    Q["❓ Question"] --> C{"Greeting /<br/>small talk?"}
    C -- yes --> R1["💬 Friendly reply<br/>(no database)"]
    C -- no --> E["🔎 Extract crops, mandis,<br/>places, seasons, years"]
    E --> T["🧭 Choose ONE tool<br/>keywords → LLM if unsure"]
    T --> V{"Period inside<br/>the data?"}
    V -- no --> R2["📅 Explain real coverage<br/>(never swap the year)"]
    V -- yes --> S["🗄️ Parameterised,<br/>read-only SQL"]
    S --> L["✍️ LLM writes answer"]
    L --> G{"Every number in<br/>the results?"}
    G -- yes --> R3["✅ AI answer"]
    G -- no --> R4["📋 Exact database answer"]
```

- **Understands:** greetings, follow-ups ("what about rice?"), spelling mistakes ("wheet"), local crop names (kanak, sarson, makki…).
- **Tools:** arrivals ranking and comparison, turnover (estimated market value), prices vs MSP, price and arrival trends
  with forecasts, sell-or-wait data, risk, weather, weather impact, transport, seasons, crop list, data coverage, mandi profile.
- **Honest about dates:** asking for 2025 when the data covers 1 Jan – 8 Dec 2026 gives an explanation, never a silent substitution.
- **Safe:** the number check (`agent/grounding.py`) rejects any AI answer with a figure that is not in the database results;
  without an API key, or when the AI fails, the assistant still answers from the database.

<details>
<summary><b>Example questions</b></summary>

```text
Hello
Which mandi has the highest wheat arrivals?
what about rice?
Which mandi has the highest turnover?
Which mandi had the highest turnover in 2025?
Which mandis sell mustard below MSP?
Which crops belong to the Rabi season?
Show the maize price trend and forecast the next two weeks
Does rainfall affect arrivals?
Which warehouse has the longest transit time?
What is the latest date available in your database?
```
</details>

---

## 📊 Data and analytics

**Input:** synthetic AgriTech datathon data, in [`app/backend/data/raw/`](app/backend/data/raw/) (with SHA-256 checksums).

| Dataset | Records | Problems fixed |
|---|---|---|
| Mandi arrivals (CSV) | ~20,000 | multilingual crop names, kg/quintal/tonne units, messy dates |
| Prices and MSP (JSON) | 12,000 | prices as text, currency formats, missing IDs |
| Weather sensors (XLSX) | 15,000 | UTC vs IST, °C vs °F, mm vs inches |
| Transport logistics (CSV) | 10,000 | negative transit times, km vs miles |
| Mandi master (CSV) | 57 mandis | messy IDs, missing districts |

**Pipeline:** `ingestion → cleaning → standardization → feature_engineering → validation → SQLite`
(`app/backend/src/`). `scripts/rebuild_and_validate.sh` rebuilds the database **byte-identically** from the raw files.

| Concept | In this project |
|---|---|
| **Crops** | Wheat, Rice, Basmati, Maize, Mustard, Cotton, Sugarcane |
| **MSP (₹/quintal)** | Wheat 2,275 · Rice/Basmati 2,183 · Maize 2,090 · Mustard 5,650 · Cotton 6,620 · Sugarcane 3,500 |
| **Seasons** | Rabi (Wheat, Mustard) · Kharif (Rice, Basmati, Maize, Cotton) · Sugarcane long-duration; season membership is general knowledge, arrival patterns come from the data |
| **Coverage** | 1 January 2026 – 8 December 2026, 57 mandis in Haryana, Punjab and Uttar Pradesh |

| Method | Library | Used for |
|---|---|---|
| Holt's exponential smoothing | statsmodels | 14-day arrival and price forecasts |
| K-Means (4 clusters) | scikit-learn | grouping mandis with similar behaviour |
| IQR and z-score rules | pandas/numpy | arrival and price anomalies |
| Pearson correlation | pandas | rainfall/temperature vs arrivals |
| Weighted risk index | pandas | **35 % MSP pressure + 25 % price volatility + 20 % arrival variability + 20 % weather variability**; Low ≤30 · Medium ≤60 · High ≤80 · Critical >80 |

---

## 📁 Repository structure

```text
mandi-to-market-supply-chain-automation/
├── app/
│   ├── backend/                  FastAPI API, AI agent, data pipeline, SQLite database, tests
│   │   ├── agent/                AI assistant: orchestrator, entities, router, LLM, number check
│   │   │   └── tools/            one read-only SQL tool per question type
│   │   ├── src/                  data pipeline, KPIs, analytics, API (routes.py, service.py)
│   │   ├── data/raw/             original datasets + checksums
│   │   ├── data/processed/       mandi_market.db (read-only at runtime)
│   │   ├── scripts/              rebuild + validate, assistant evaluation, API checks
│   │   └── tests/                198 automated tests
│   └── frontend/                 React dashboard (pages/, components/, api/client.js)
├── docker/                       Dockerfiles, nginx configs, docker-compose.yml
├── terraform/                    AWS infrastructure as code (VPC, IAM, EKS, ECR, EC2, …)
├── kubernetes/                   namespace, deployments, services, ingress, Helm values
├── ansible/                      monitoring-server configuration (role "nagios", encrypted vault)
├── monitoring/                   Nagios checks, Prometheus stack values, Grafana dashboard
├── .github/workflows/            CI/CD pipeline and infrastructure checks
└── docs/                         architecture, deployment, testing, viva guides
```

<details>
<summary><b>Where to look for what</b></summary>

| Topic | Start here |
|---|---|
| AI assistant flow | [`app/backend/agent/assistant.py`](app/backend/agent/assistant.py) |
| An analytics tool (SQL) | [`app/backend/agent/tools/market_value.py`](app/backend/agent/tools/market_value.py) |
| API endpoints | [`app/backend/src/api/routes.py`](app/backend/src/api/routes.py) |
| Assistant chat page | [`app/frontend/src/pages/AssistantPage.jsx`](app/frontend/src/pages/AssistantPage.jsx) |
| Backend image | [`docker/backend.Dockerfile`](docker/backend.Dockerfile) |
| Kubernetes cluster | [`terraform/eks.tf`](terraform/eks.tf) |
| Network | [`terraform/networking.tf`](terraform/networking.tf) |
| App deployment | [`kubernetes/backend-deployment.yml`](kubernetes/backend-deployment.yml) |
| Monitoring server | [`ansible/roles/nagios/tasks/main.yml`](ansible/roles/nagios/tasks/main.yml) |
| CI/CD | [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) |
| Every file explained | [`docs/FILE_GUIDE_FOR_VIVA.md`](docs/FILE_GUIDE_FOR_VIVA.md) |
</details>

---

## 🖥️ Run it locally

**Requirements:** Docker Engine with the Compose plugin (WSL Ubuntu or Linux).

```bash
git clone https://github.com/nandithburla/mandi-to-market-supply-chain-automation.git
cd mandi-to-market-supply-chain-automation
docker compose -f docker/docker-compose.yml up -d --build --wait
```

Open **http://localhost:8088**. Stop it with `docker compose -f docker/docker-compose.yml down`.

<details>
<summary><b>Optional: enable the AI explanations locally</b></summary>

The assistant works without a key (database answers). To use an LLM, export your own OpenRouter key in the
shell before starting the stack. Never commit it:

```bash
export OPENROUTER_API_KEY="$(cat ~/.config/mandi/openrouter.key)"
export OPENROUTER_MODEL="baidu/ernie-5.5-flash-preview:free"
docker compose -f docker/docker-compose.yml up -d --build --wait
```
</details>

<details>
<summary><b>Run without Docker (development)</b></summary>

```bash
# backend
cd app/backend
python3 -m venv ~/venvs/app && ~/venvs/app/bin/pip install -r requirements-dev.txt
~/venvs/app/bin/python -m pytest -q                 # 198 tests
~/venvs/app/bin/uvicorn src.api:app --port 8000

# frontend (second terminal)
cd app/frontend && npm ci && npm run dev
```
</details>

---

## 🚀 Deploy to AWS

```mermaid
flowchart LR
    A["1 · Terraform<br/>VPC, EKS, ECR,<br/>IAM, Nagios EC2"] --> B["2 · Docker<br/>build + push<br/>to ECR"]
    B --> C["3 · Helm<br/>LB controller,<br/>NGINX Ingress,<br/>Prometheus/Grafana"]
    C --> D["4 · kubectl<br/>app manifests"]
    D --> E["5 · Ansible<br/>Nagios + HTTPS<br/>proxy"]
    E --> F["6 · GitHub Actions<br/>every later change"]
```

```bash
cd terraform && terraform init && terraform plan -out=tfplan && terraform apply tfplan
aws eks update-kubeconfig --name mandi-eks --region eu-north-1 --profile mandi
# images, Helm add-ons, manifests and Ansible: see docs/DEPLOYMENT.md (exact commands, in order)
```

**What Terraform creates** (about 49 resources): a VPC with public and private subnets in two Availability Zones,
an Internet Gateway, one NAT gateway, route tables, security groups, IAM roles (cluster, nodes, load-balancer
controller via Pod Identity, GitHub OIDC deploy role), the **EKS cluster `mandi-eks`** with a managed node group
(2 × `c7i-flex.large`), two **ECR** repositories, and the **Nagios EC2** server.

The full step-by-step guide, including costs and the safe destroy order, is in **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

---

## 🔄 CI/CD pipeline

```mermaid
flowchart LR
    P["git push<br/>to main"] --> T["🧪 Tests<br/>198 backend tests<br/>assistant eval<br/>frontend build"]
    P --> K["🐳 Container checks<br/>build images · non-root<br/>no secrets · smoke test"]
    T & K --> O["🔐 AWS login<br/>via OIDC"]
    O --> R["📦 Push images<br/>tag = commit SHA"]
    R --> U["☸️ Rolling update<br/>on EKS"]
    U --> V["✅ Verify<br/>website + API healthy"]
```

- **No stored AWS keys:** GitHub's signed OIDC token is exchanged for 1-hour credentials; the role trusts only this
  repository's `main` branch and may only push two ECR repositories and update namespace `mandi`.
- **Traceable:** every image is tagged with the commit that built it; ECR tags are immutable.
- **Infrastructure checks** (`terraform-checks.yml`): `terraform fmt`/`validate`, Ansible syntax and lint.
- One-time setup: repository variable `AWS_DEPLOY_ROLE_ARN` = `terraform output -raw github_actions_role_arn`.

---

## 📈 Monitoring

| | **Nagios** (outside the cluster) | **Prometheus + Grafana** (inside the cluster) |
|---|---|---|
| Answers | "Is it up **right now**?" | "How is it behaving **over time**?" |
| Checks / metrics | HTTPS pages, API health (database readable), TLS certificate expiry, HTTP→HTTPS redirect, load balancer, CPU / memory / disk of every node, ingress port per node, Nagios server via NRPE (**5 hosts, 23 checks**) | pod and node CPU, memory, disk, restarts, ready replicas, requests per second (**21 scrape targets**) |
| Alerts | OK / WARNING / CRITICAL states | `MandiBackendDown`, `MandiFrontendDown`, replicas unavailable, frequent restarts |
| Access | `http://<nagios-ip>:8080/` from the admin IP only (password in Ansible Vault) | `kubectl port-forward` → Grafana `localhost:3001`, Prometheus `localhost:9091` |
| Configured by | Ansible ([`ansible/`](ansible/), [`monitoring/nagios/`](monitoring/nagios/)) | Helm ([`monitoring/prometheus/`](monitoring/prometheus/), [`monitoring/grafana/`](monitoring/grafana/)) |

---

## 🔒 Security

- 🔑 **No long-lived credentials:** `aws login` for people, OIDC for GitHub Actions; Terraform refuses any other AWS account.
- 🛡️ **Least-privilege IAM:** nodes can only *pull* images; the load-balancer role is bound to one service account; the CI role is limited to one repo, two registries and one namespace.
- 📦 **Hardened containers:** non-root users, read-only filesystems, all Linux capabilities dropped, seccomp, Pod Security "restricted".
- 🌐 **Private network:** worker nodes have no public IPs; only ports 80/443 are public; SSH and the Nagios UI only from the admin IP.
- 🤐 **Secrets never in git or images:** OpenRouter key and Grafana password in Kubernetes Secrets, Nagios password in Ansible Vault (AES-256).
- 🔏 **HTTPS:** Let's Encrypt certificate, TLS 1.2/1.3 only, HSTS, automatic renewal.
- 🤖 **AI safety:** read-only database access, parameterised SQL, fixed tool list, number check on every AI answer.

---

## 🧪 Testing

| Area | Result |
|---|---|
| Backend unit and API tests (`pytest`) | **198 / 198 passed** |
| AI assistant evaluation (intent + filters) | **34 / 34** |
| Database rebuild from raw data | byte-identical, all checks pass |
| Docker Compose stack | 22 / 22 |
| EKS end-to-end (pods, security, routing, self-healing with 0 failed requests) | **39 / 39** |
| Public HTTPS, tested from outside AWS | **33 / 33** |
| Nagios | 23 / 23 checks OK |
| Prometheus / Grafana (targets, dashboard, real alert fired and resolved) | 11 / 11 |
| GitHub Actions | ✅ green |

```bash
cd app/backend && python -m pytest -q          # unit + API tests
python scripts/eval_assistant.py               # assistant evaluation (add --llm for the real AI)
bash scripts/rebuild_and_validate.sh <python> <original-repo>   # reproducible database
```

Full evidence: **[docs/TESTING.md](docs/TESTING.md)**.

---

## 💰 Cost and clean-up

Running cost is about **$0.41 per hour (~$10 per day)** in eu-north-1:

| Resource | ≈ $/hour |
|---|---|
| EKS control plane | 0.100 |
| 2 × c7i-flex.large worker nodes | 0.182 |
| NAT gateway + Elastic IP | 0.051 |
| Network Load Balancer + public IPs | ~0.034 |
| Nagios EC2 t3.small + public IP | 0.027 |
| EBS disks | 0.007 |

To stop all charges, uninstall the ingress controller (removes the load balancer) and then run `terraform destroy`;
the exact order is in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#stop--destroy-after-the-demonstration-owner-approval-required).

**Done on 11 December 2026 (project completed):**

1. `helm uninstall nginx-ingress`: the AWS Network Load Balancer was deleted first, so it could not be left behind.
2. `helm uninstall monitoring` and `helm uninstall aws-load-balancer-controller`.
3. `terraform destroy`: all 48 resources removed (EKS cluster and nodes, Nagios EC2, NAT gateway, VPC, ECR
   repositories with their images, IAM roles and the GitHub OIDC deploy role).
4. Checked in the AWS account: no clusters, instances, NAT gateways, load balancers, disks or public IPs left.
5. GitHub Actions workflows disabled, because there is no cluster to deploy to any more.

**Current running cost: $0.** To bring the project back, follow [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and
re-enable the workflows in the repository's Actions tab.

---

## 🧗 Challenges solved

| Challenge | Solution |
|---|---|
| The community ingress-nginx project was retired | used F5's maintained **NGINX Ingress Controller** |
| AWS Free plan refused `t3.medium` nodes | switched to Free-Tier-eligible **`c7i-flex.large`** |
| vCPU quota too low (5) | quota increase to 8 vCPUs |
| AWS temporarily blocked load-balancer creation | **Apache HTTPS reverse proxy + Let's Encrypt** on the monitoring server; the NLB appeared automatically once allowed |
| HTTP→HTTPS redirect loop on a host-less Ingress | disabled the controller's default SSL redirect |
| GitHub OIDC login refused | trust policy updated to GitHub's **immutable subject** (owner and repository IDs) |
| AI could invent numbers | grounding check with automatic database fallback |
| Free LLMs returned empty answers | selected a reliable free model and larger token budget |

---

## 📚 Documentation

| Document | Content |
|---|---|
| [PROJECT_EXPLAINED.md](docs/PROJECT_EXPLAINED.md) | the whole project in plain language |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | target architecture and design decisions |
| [DEPLOYMENT.md](docs/DEPLOYMENT.md) | deploy, operate, cost, stop and destroy |
| [PUBLIC_ACCESS_PLAN.md](docs/PUBLIC_ACCESS_PLAN.md) | HTTPS reverse proxy: why and how |
| [TESTING.md](docs/TESTING.md) | every test and its real result |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | common problems and fixes |
| [VIVA_GUIDE.md](docs/VIVA_GUIDE.md) | architecture walkthrough and likely questions |
| [FILE_GUIDE_FOR_VIVA.md](docs/FILE_GUIDE_FOR_VIVA.md) | every important file explained |
| [DECISIONS.md](docs/DECISIONS.md) | decision log |
| [SETUP_LOCAL.md](docs/SETUP_LOCAL.md) | local tools and environment |

---

<div align="center">

**Mandi-to-Market Supply Chain Automation** · DEVOPS 3 (INT 333)

Built by **Nandith Burla** · [@nandithburla](https://github.com/nandithburla)

<sub>Data: synthetic AgriTech datathon dataset, used for academic purposes.</sub>

</div>
