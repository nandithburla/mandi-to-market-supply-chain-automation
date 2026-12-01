# Mandi-to-Market Supply Chain Automation: the complete project, explained

DEVOPS 3 / INT 333 · Owner: Nandith Burla · Live: https://51-20-121-119.sslip.io/

---

## 0. Is the project complete?

| Part | Status |
|---|---|
| Application (data pipeline, database, backend API, React dashboard, AI assistant) | ✅ complete, 198 tests pass |
| Docker images + Docker Compose (local) | ✅ complete |
| Terraform: AWS infrastructure (VPC, EKS, ECR, IAM, Nagios EC2, …) | ✅ created and running |
| Kubernetes on EKS (app, ingress, Helm add-ons) | ✅ running, 39/39 end-to-end tests |
| Public HTTPS URL | ✅ https://51-20-121-119.sslip.io/ (via Apache reverse proxy, see §10.6) |
| Ansible + Nagios | ✅ 4 hosts UP, 19/19 checks OK |
| Prometheus + Grafana | ✅ 21/21 targets up, dashboard, real alert tested |
| AI assistant with OpenRouter LLM | ✅ live (free model, 50 calls/day, database fallback) |
| Documentation + viva guides + D:\ copy | ✅ complete |
| **GitHub Actions CI/CD** | ✅ pushed; pipeline run fully successful (tests → Docker checks → OIDC → ECR → EKS rollout → verified); the live pods run the CI-built images |
| **AWS Network Load Balancer** | ✅ AWS lifted the restriction; the NLB was created automatically: http://mandi-demo-nlb-624022b6948dd85c.elb.eu-north-1.amazonaws.com/ (HTTP). The HTTPS URL via the reverse proxy stays |
| **Git** | ✅ committed and pushed to GitHub (`72ada04`, `5fc7561`, docs) |
| Known small issue (N1) | the dashboard Weather page sums rainfall over sensors (correlation 0.61) while the assistant uses per-reading rainfall (−0.03); both are real calculations, different method |

So: **the project is complete: built, deployed, monitored, automated with CI/CD, tested and documented.**

---

## 1. Problem statement and motive

**Problem.** In India, farmers sell crops at **mandis** (government-regulated wholesale markets, APMCs). They often
do not know *where* and *when* to sell: prices differ between mandis, prices can fall **below the MSP** (the
government's Minimum Support Price), supply (arrivals) swings with seasons and weather, and transport to warehouses
is slow and unreliable. The data that could help exists, but it is **messy and scattered**: different units, Hindi
and Punjabi crop names, wrong dates, missing IDs, negative transit times.

**What the project does.**
1. **Cleans and combines** five messy datasets into one trustworthy database.
2. **Analyses** it: arrivals, prices vs MSP, estimated market value, risk scores, forecasts, weather impact, transport delays.
3. Shows it in a **web dashboard** and an **AI assistant** that answers questions in plain language using only real data.
4. **Deploys it like a real production system** with a complete DevOps toolchain (the main goal of INT 333):
   Docker, Terraform, AWS EKS, Kubernetes, Ansible, Nagios, Prometheus, Grafana, GitHub Actions.

**Motive.** Help farmers and traders make better selling decisions ("Where is mustard selling below MSP?",
"Which mandi has the most wheat?", "Should I sell now or wait?"), and demonstrate how such an application is
built, packaged, deployed, monitored and operated automatically and securely in the cloud.

---

## 2. Domain concepts (what the words mean)

| Term | Meaning in this project |
|---|---|
| **Mandi** | wholesale agricultural market (APMC). 57 mandis in the data, in Haryana, Punjab, Uttar Pradesh (some without a recorded state) |
| **Arrivals** | quantity of a crop brought into a mandi on a day, in **quintals** (1 quintal = 100 kg). This is the **supply** |
| **Modal price** | the most common trading price of the day (₹ per quintal); also min and max price |
| **MSP** | Minimum Support Price set by the government. In the data: Wheat ₹2,275 · Rice ₹2,183 · Basmati ₹2,183 · Maize ₹2,090 · Mustard ₹5,650 · Cotton ₹6,620 · Sugarcane ₹3,500 per quintal |
| **MSP gap** | modal price − MSP (negative = below MSP = farmer gets less than the support price) |
| **Crops** | 7: Wheat, Rice, Basmati, Maize, Mustard, Cotton, Sugarcane (raw names like kanak, gehun, makki, narma, dhaan, sarson, ganna merged into these) |
| **Seasons** | **Rabi** (sown Oct–Dec, harvested Mar–May: Wheat, Mustard) · **Kharif** (sown Jun–Jul with the monsoon, harvested Sep–Nov: Rice, Basmati, Maize, Cotton) · **Zaid** (Mar–Jun: watermelon, cucumber, moong; none in the data) · Sugarcane is long-duration (10–18 months). The database has **no season column**, so season membership is general knowledge, clearly labelled; arrival patterns come from the data |
| **Estimated market value / turnover** | arrival quantity × average modal price recorded at that mandi for that crop on that day ("Rule A"). Total **₹1,709,974,199**; only **9.08 %** of arrival quantity has a same-day price, so it is an estimate and always shown with its coverage |
| **Warehouses** | transport destinations: WH-North, WH-South, WH-East, WH-West, WH-Central, Export-Terminal |
| **Data period** | **1 January 2026 – 8 December 2026** (read from the database, never hard-coded) |

---

## 3. The data (input)

Source: synthetic "Track 3 AgriTech" datathon bundle in `app/backend/data/raw/` (+ `CHECKSUMS.sha256`).

| Raw file | Content | Problems that had to be fixed |
|---|---|---|
| `track3_mandi_arrivals.csv` | daily arrivals (~20,000 rows) | crop names in English/Hindi/Punjabi, units in quintal/kg/tonnes, messy dates |
| `track3_price_and_msp.json` | wholesale prices + MSP (12,000 records) | prices as text, mixed currency formats, missing mandi/district IDs |
| `track3_weather_sensors.xlsx` | IoT weather sensors (15,000 readings) | UTC vs IST time zones, °C vs °F, mm vs inches |
| `track3_transport_logistics.csv` | truck trips mandi → warehouse (10,000 trips) | negative transit times, km vs miles, messy vehicle numbers |
| `track3_mandi_master.csv` | list of mandis and districts | messy IDs, missing districts, inconsistent mandi types |

---

## 4. Data pipeline: from messy files to one database

Code: `app/backend/src/` → result: `app/backend/data/processed/mandi_market.db` (SQLite, 18 MB).

```
raw files ─► ingestion.py ─► cleaning.py ─► standardization.py ─► feature_engineering.py ─► validation.py ─► SQLite
            (read CSV/JSON/   (fix dates,   (crop names → 7      (MSP gap, below-MSP,       (checks: ranges,
             XLSX)             units, IDs,   crops, quintals,     daily features, market     duplicates, keys)
                               negatives)    °C, mm, km, IST)     value Rule A, views)
```
- Orchestrated by `pipeline.py`; SQL views in `app/backend/sql/`.
- Main tables: `mandis`, `arrivals_clean` / `arrivals_features`, `prices_clean` / `price_features`, `msp_reference`,
  `weather_clean` / `weather_daily`, `transport_clean`, `market_value`, views `vw_mandi_performance`, `vw_msp_comparison`, …
- **Reproducible:** `scripts/rebuild_and_validate.sh` rebuilds the database from the raw files and compares it with the
  committed one: **byte-identical** ("ALL MUST-MATCH CHECKS PASSED").
- At runtime the database is **read-only** (`mode=ro`): the app never writes to it.

---

## 5. Analytics, ML models and metrics

There is **no deep-learning model trained by us**. The project uses classical statistics/ML from **scikit-learn** and
**statsmodels**, plus an external **LLM** (via OpenRouter) only for understanding questions and writing explanations.

| Technique | Library | Where | What it does |
|---|---|---|---|
| **Holt's exponential smoothing** (additive trend, no seasonality) | statsmodels `ExponentialSmoothing` | `src/analytics.py` `forecast_series()` | **14-day forecast** of arrivals and prices (dashboard + assistant "forecast"); a statistical projection, not a guarantee |
| **K-Means clustering** (4 clusters, StandardScaler) | scikit-learn `KMeans` | `src/analytics.py` `cluster_mandis()` | groups mandis by total arrivals, arrival volatility and average price/MSP gap (similar market behaviour) |
| **Anomaly detection** (IQR rule, z-score > 3) | numpy/pandas | `detect_arrival_anomalies()`, `detect_price_anomalies()` | flags unusual arrival spikes/drops and price outliers |
| **Correlation** (Pearson) | pandas | `agent/tools/weather.py`, Weather page | rainfall/temperature vs daily arrivals (correlation ≠ causation) |
| **Mandi risk score** (weighted index) | pandas | `src/kpis.py` `compute_mandi_risk_scores()` | **35 % MSP pressure + 25 % price volatility + 20 % arrival variability + 20 % weather variability**, each min-max scaled 0–100; bands **Low 0–30, Medium >30–60, High >60–80, Critical >80–100** |

**KPIs / metrics** (`src/kpis.py`, Overview page): total arrivals (quintals) · estimated market value (₹) + coverage % ·
average modal price · average MSP · average MSP gap (₹ and %) · % of price records below MSP · active mandis and crops ·
price volatility · arrival growth rate · risk scores and categories.

**Monitoring metrics** (Prometheus): pod/node CPU, memory, disk, restarts, ready replicas, requests per second through
NGINX. **Nagios** metrics: up/down, HTTP status and content, response time, certificate days left, CPU/memory/disk.

---

## 6. Backend (FastAPI)

Folder `app/backend/` · start command `uvicorn src.api:app --port 8000` · Python 3.14.

| Endpoint | Returns |
|---|---|
| `GET /api/health` | status, database health (`"status":"healthy"` + row counts), AI configured yes/no |
| `GET /api/filters` | states, districts, mandis, crops, date range for the filter bar |
| `GET /api/overview` | KPIs + trends for the Overview page |
| `GET /api/arrivals`, `/api/prices`, `/api/weather`, `/api/risk`, `/api/transport` | data for each dashboard page (filters as query parameters) |
| `POST /api/agent/query` | AI assistant: `{"query": "...", "history": [...]}` → answer, intent, data, chart hint, source (AI/Database) |

`src/api/routes.py` = URL definitions and input validation (Pydantic, query ≤ 500 characters);
`src/api/service.py` = the logic (SQL/pandas, KPIs, forecasts, clustering, anomalies).

---

## 7. Frontend (React)

Folder `app/frontend/` · React 18 + Vite + Tailwind CSS + Recharts.

| Page | Shows |
|---|---|
| Executive Overview | KPI cards, daily arrivals trend, modal price vs MSP |
| Arrivals & Mandis | arrivals by mandi/crop/state, trends, forecast |
| Prices & MSP Monitor | price vs MSP, below-MSP mandis |
| Weather Dynamics | rainfall, temperature, humidity, weather vs arrivals |
| Transport & Logistics | transit times by warehouse, delays |
| Risk & Forecast | risk scores and categories, clusters, anomalies, forecasts |
| AI Agri Assistant | chat with the assistant (AI/Database badge, tables, charts) |
| System & Pipeline | system information |

`src/api/client.js` makes every call to **relative URLs** (`/api/...`), so the same build works on the laptop, behind
the local gateway and behind the Kubernetes Ingress without changes.

---

## 8. The AI Agri Assistant

Folder `app/backend/agent/`. Principle: **the database calculates, the LLM only understands and explains.**

```
question (+ recent questions)
 1. conversation.py   greeting / thanks / "what can you do"? → friendly reply, no database tool
 2. entities.py       crops (also local names, spelling mistakes), mandis, states, districts, warehouses,
                      seasons, years and date ranges
 3. follow-up?        "what about rice?" → keeps the previous topic
 4. intent            keyword router (fallback_router.py); LLM planner (planner.py) only when unsure
 5. date coverage     requested period vs database (1 Jan – 8 Dec 2026):
                      outside → honest explanation + offer; partial → clipped and stated
 6. clarify / unsupported   "compare two mandis" without names → asks which; off-topic → explains limits
 7. ONE tool          tools/*.py: parameterised, read-only SQL (arrivals, turnover, prices/MSP, price trend,
                      forecast, sell advice, risk, weather, weather impact, transport, season, crop list,
                      data coverage, mandi profile)
 8. answer            LLM writes it → grounding.py checks EVERY number is in the results →
                      accepted ("AI" badge) or replaced by the exact database template ("Database" badge)
```
- LLM: OpenRouter, model `baidu/ernie-5.5-flash-preview:free` (free tier, 50 calls/day); 1 call per clear question.
- Without a key, or when the AI fails or the limit is reached → the assistant still answers from the database.
- The key is a Kubernetes Secret (never in git, images, ConfigMap or frontend).

---

## 9. How frontend, backend and database are connected

```
Browser ──HTTPS──► Apache reverse proxy (Nagios EC2) ──► NodePort 31218 on an EKS node
        ──► F5 NGINX Ingress Controller pod ──► Ingress rule:
              "/"     ──► Service mandi-frontend ──► frontend pod (nginx serving the React files)
              "/api"  ──► Service mandi-backend  ──► backend pod (FastAPI) ──► SQLite file inside the same container
```
1. The browser loads the React app from the frontend pods.
2. React calls `/api/overview` etc. on the **same address**, so no CORS problems.
3. The Ingress sends `/api` to the backend Service, which load-balances over 2 backend pods.
4. FastAPI runs read-only SQL on the database file baked into its image, and returns JSON.
5. Only the AI assistant goes out to the internet (OpenRouter), through the NAT gateway.

Locally the same structure runs with Docker Compose: `docker/gateway-nginx.conf` plays the role of the Ingress
(http://localhost:8088).

---

## 10. DevOps: every tool, what it created, and the flow

### 10.1 Development environment: Windows 11 + WSL Ubuntu
All work happens in **WSL Ubuntu** (`~/projects/mandi-to-market-supply-chain-automation`): git, gh, Docker Engine,
Terraform, AWS CLI, kubectl, Helm, Ansible, Node, Python. AWS access: IAM user **mandi-admin** via `aws login`
(short-lived credentials, no access keys); account **889038136425**, region **eu-north-1 (Stockholm)**.

### 10.2 The flow, step by step

```
 WSL (laptop)
  │ 1. Docker builds 2 images (docker/*.Dockerfile)            → tested locally with Docker Compose
  │ 2. Terraform creates AWS infrastructure (terraform/*.tf)   → VPC, EKS, ECR, IAM, Nagios EC2, firewall rules
  │ 3. docker push → Amazon ECR (image registry)               → mandi-backend:1.1.1, mandi-frontend:1.1.0
  │ 4. aws eks update-kubeconfig → kubectl talks to EKS
  │ 5. Helm installs cluster add-ons                           → AWS LB Controller, Prometheus+Grafana, F5 NGINX Ingress
  │ 6. kubectl apply kubernetes/*.yml                          → namespace, config, deployments, services, ingress
  │ 7. Ansible (ansible/site.yml) configures the Nagios EC2    → Nagios, NRPE, Apache HTTPS proxy, Let's Encrypt
  │ 8. GitHub Actions (.github/workflows) automates 1,3,6 on every push (CI/CD) [ready, not yet run]
  ▼
 AWS eu-north-1: users → HTTPS → Apache (EC2) → EKS → pods → SQLite;  Nagios + Prometheus/Grafana watch everything
```

### 10.3 Which tool / file created what

| Tool | Files | What it created / does |
|---|---|---|
| **Docker** | `docker/backend.Dockerfile`, `frontend.Dockerfile`, `frontend-nginx.conf`, `docker-compose.yml`, `gateway-nginx.conf`, `*.dockerignore` | 2 images: backend (Python 3.14 slim, user 10001, database inside, health check) and frontend (Node build → unprivileged nginx, user 101); local stack with read-only containers |
| **Terraform** | `terraform/provider.tf`, `variables.tf`, `main.tf` | AWS provider 6.74, account lock (only 889038136425), tags, names |
| | `networking.tf` | VPC 10.20.0.0/16, 2 public + 2 private subnets in eu-north-1a/1b, Internet Gateway, 1 NAT gateway + Elastic IP, route tables |
| | `security-groups.tf` | firewalls: SSH + Nagios UI (8080) only from your IP, 80/443 public, NodePort 31218 only from the Nagios server, ping + node-exporter for Nagios |
| | `iam.tf` + `policies/` | roles: EKS cluster, worker nodes (pull-only ECR), AWS LB Controller (Pod Identity), GitHub Actions deploy role (OIDC, this repo's `main` branch only) |
| | `eks.tf` | EKS cluster **mandi-eks** (Kubernetes 1.37, standard support), managed node group **2 × c7i-flex.large**, Pod Identity add-on, GitHub access entry (namespace `mandi` only) |
| | `ecr.tf` | ECR repositories `mandi-frontend`, `mandi-backend` (immutable tags, scan on push, keep 10) |
| | `nagios-server.tf` | Nagios EC2 **t3.small** (Ubuntu 26.04, public IP 51.20.121.119, encrypted disk, IMDSv2) + SSH key pair |
| | `outputs.tf` | cluster name, ECR URLs, Nagios IP, deploy role ARN |
| | `terraform.tfstate` (local, git-ignored) | Terraform's record of the **49 resources** it manages (needed to change/destroy them) |
| **Amazon ECR** | — | stores the images; EKS nodes pull them with IAM |
| **Amazon EKS / Kubernetes** | `kubernetes/namespace.yml` | namespace `mandi` with Pod Security "restricted" |
| | `configmap.yml` | non-secret settings (AI model, timeouts) |
| | `backend-deployment.yml`, `frontend-deployment.yml` | 2 replicas each, rolling updates, health probes, non-root, read-only filesystem, CPU/memory limits |
| | `backend-service.yml`, `frontend-service.yml` | stable internal addresses (ClusterIP = not public) |
| | `ingress.yml` | routing `/api` → backend, `/` → frontend, 120 s timeout |
| | `examples/secret.example.yml` | how the OpenRouter key Secret is created (never committed) |
| **Helm** | `kubernetes/helm-values/aws-load-balancer-controller-values.yml` | AWS Load Balancer Controller (would create the NLB) |
| | `kubernetes/helm-values/nginx-ingress-values.yml` | **F5 NGINX Ingress Controller** (2 pods, NodePort 31218, metrics) |
| | `monitoring/prometheus/prometheus-stack-values.yml` | Prometheus, Grafana, Alertmanager, node-exporter, kube-state-metrics + alert rules |
| **Ansible** | `ansible/ansible.cfg`, `inventory.ini`, `site.yml`, `group_vars/…/vars.yml`, `vault.yml` (encrypted), `roles/nagios/tasks|handlers|templates` | configures the Nagios EC2: packages, Nagios + NRPE + plugins, Apache with password, **public HTTPS reverse proxy**, **Let's Encrypt certificate**, validates config before every restart |
| **Nagios** | `monitoring/nagios/commands.cfg`, `hosts.cfg.j2`, `services.cfg.j2`, `check_node_exporter.py` | 4 hosts, 19 checks: public HTTPS pages/API/certificate, redirect, node CPU/memory/disk, NodePort per node, Nagios server via NRPE |
| **Grafana** | `monitoring/grafana/dashboards/mandi-overview.json` | 12-panel "Mandi-to-Market: Application Overview" dashboard |
| **GitHub Actions** | `.github/workflows/ci-cd.yml`, `terraform-checks.yml` | CI/CD: tests → Docker build + security checks → OIDC login → push to ECR → rolling update on EKS → verify; infrastructure checks |

### 10.4 Network design
- **Public subnets:** Nagios EC2 (public IP), NAT gateway (would also hold the NLB).
- **Private subnets:** EKS worker nodes and all pods (**no public IPs**); they reach the internet only outward via NAT.
- The Kubernetes API is public but every request needs AWS IAM authentication.

### 10.5 What is running in the cluster (22 pods)
`mandi`: 2 backend + 2 frontend · `nginx-ingress`: 2 controller pods · `monitoring`: Prometheus, Grafana,
Alertmanager, operator, kube-state-metrics, 2 node-exporters · `kube-system`: LB controller, CoreDNS ×2,
VPC CNI ×2, kube-proxy ×2, Pod Identity agent ×2.

### 10.6 Why the site goes through the Nagios server (problem solved during deployment)
AWS refused to create the load balancer: *"This AWS account currently does not support creating load balancers"*
(a restriction on new accounts, lifted only by AWS Support). Instead of waiting, the existing public Nagios EC2 runs
an **Apache reverse proxy with a free Let's Encrypt certificate** for `51-20-121-119.sslip.io` (sslip.io maps the
name to the IP). Apache spreads requests over both worker nodes (port 31218), the certificate renews automatically,
and only ports 80 (redirect) and 443 are public. Trade-off: that EC2 is a single point of failure.

---

## 11. Monitoring: two views

| | **Nagios** (outside the cluster) | **Prometheus + Grafana** (inside the cluster) |
|---|---|---|
| Question | "Is it up **right now**?" | "How is it behaving **over time**?" |
| How | active checks every 1–5 min → OK/WARNING/CRITICAL | scrapes metrics every 30 s, stores 4 days |
| Examples | HTTPS home page, `/api/health` healthy, certificate expiry, node CPU/memory/disk, NodePort per node | pod CPU/memory, restarts, requests/s, node usage |
| Alerts | web UI states | `MandiBackendDown`, `MandiFrontendDown`, replicas unavailable, restarts (tested: fired and cleared) |
| Access | http://51.20.121.119:8080/ (your IP + password) | `kubectl port-forward` → http://localhost:3001 (Grafana), :9091 (Prometheus) |

---

## 12. Security

- No root use; IAM user with short-lived `aws login` credentials; Terraform refuses any other account.
- Least privilege: nodes can only pull images; LB controller role bound to one Kubernetes service account;
  GitHub role limited to this repo's `main` branch, 2 ECR repos and namespace `mandi`.
- Containers: non-root, read-only filesystem, all Linux capabilities dropped, seccomp, Pod Security "restricted".
- Network: nodes private; only 80/443 public; SSH and Nagios UI only from your IP; kubelet/NRPE never public.
- Secrets: OpenRouter key → Kubernetes Secret; Nagios password → Ansible Vault (AES-256); Grafana password →
  Kubernetes Secret; nothing secret in git or images; TLS 1.2/1.3 with HSTS.

---

## 13. Testing (all real results, details in docs/TESTING.md)

| Area | Result |
|---|---|
| Backend tests | **198/198** pass |
| Assistant evaluation | **34/34** |
| Database rebuild | byte-identical, all checks pass |
| Docker Compose stack | 22/22 |
| Terraform | fmt, validate, reviewed plans, apply complete |
| EKS end-to-end | **39/39** (pods, security, routing, APIs, self-healing with 0 failed requests) |
| Public HTTPS | **33/33** from outside AWS |
| Nagios | 19/19 checks OK; config validated with `nagios4 -v` |
| Prometheus/Grafana | 11/11 checks; 21/21 targets up; real alert fired and resolved |
| Live AI assistant | 7/7; real OpenRouter answers accepted by the number check |

---

## 14. Problems faced and how they were solved (good viva material)

| Problem | Solution |
|---|---|
| Community ingress-nginx was retired (March 2026) | used F5's maintained NGINX Ingress Controller |
| AWS Free plan refused `t3.medium` nodes ("not eligible for Free Tier") | switched to Free-Tier-eligible `c7i-flex.large` (same 4 GiB, more pods) |
| EC2 vCPU quota was 5, needed 6 | requested an increase to 8 (approved by AWS) |
| AWS blocked load balancer creation | Apache HTTPS reverse proxy on the Nagios EC2 + Let's Encrypt |
| F5 NGINX redirected HTTP→HTTPS by default (301 loop) | `nginx.org/ssl-redirect: "False"` on the Ingress |
| Nagios rejected service names with brackets | renamed; validated with the real `nagios4 -v` in a test container |
| AI gave generic answers to "hello" | conversation layer before any database tool |
| AI must not invent numbers | grounding check; the database answer is always the fallback |
| Free LLMs returned empty answers | picked a reliable free model, larger token budget |
| AI calculated differences itself (rejected) | tools now provide the gap between #1 and #2 |
| Spelling matcher turned "season" into "sarson" (mustard) | correct only toward English crop names + stop-word list |

---

## 15. Cost and how to stop it

Running ≈ **$0.38 per hour (~$9 per day)**: EKS control plane $0.10, 2 nodes $0.18, NAT gateway $0.05, Nagios EC2
$0.03, disks ~$0.01. Paid from the $100 AWS Free-plan credits. After the evaluation, stop everything with
`docs/DEPLOYMENT.md` → "Stop / destroy" (`terraform destroy`; ask before running it).

---

## 16. Links and where things are

| What | Where |
|---|---|
| Live app | https://51-20-121-119.sslip.io/ (HTTPS) and http://mandi-demo-nlb-624022b6948dd85c.elb.eu-north-1.amazonaws.com/ (AWS load balancer, HTTP) |
| Nagios | http://51.20.121.119:8080/ (user `nagiosadmin`; password: `ansible-vault view ansible/group_vars/nagios_servers/vault.yml`) |
| Grafana / Prometheus | `kubectl port-forward` (docs/DEPLOYMENT.md §7) → http://localhost:3001 / http://localhost:9091 (own ports, so another project on 3000/9090 does not clash) |
| Code on Windows | `D:\Mandi to market` (open with `code "D:\Mandi to market"`) |
| File-by-file guide | `docs/FILE_GUIDE_FOR_VIVA.md` |
| Viva questions + architecture | `docs/VIVA_GUIDE.md` |
| Deploy / destroy steps | `docs/DEPLOYMENT.md` |
