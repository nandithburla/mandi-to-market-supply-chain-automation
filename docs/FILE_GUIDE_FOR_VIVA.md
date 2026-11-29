# File guide for the viva: where everything is and what to say about it

Project folder on Windows: **`D:\Mandi to market`** (copy of the working project
`~/projects/mandi-to-market-supply-chain-automation` in WSL Ubuntu). All paths below are relative to that folder.

## Open the project in VS Code (Windows)

```powershell
code "D:\Mandi to market"
```
If `code` is not recognised: open VS Code → **File → Open Folder…** → `D:\Mandi to market`.
Useful shortcuts: **Ctrl+P** (type a file name to open it), **Ctrl+Shift+F** (search the whole project),
**Ctrl+Shift+E** (file tree). The live app is at **https://51-20-121-119.sslip.io/**.

How the pieces fit (one sentence): the **React frontend** calls the **FastAPI backend** under `/api`; the backend
reads the **read-only SQLite database** inside its Docker image; the **AI assistant** picks one database tool and
explains the result; **Docker** packages it, **ECR** stores the images, **EKS** runs them behind the **F5 NGINX
Ingress**; **Terraform** built AWS, **Ansible** configured the **Nagios** server (which is also the public HTTPS
proxy), **Prometheus/Grafana** watch the cluster, and **GitHub Actions** is the CI/CD pipeline.

---

## 1. AI agent implementation: `app/backend/agent/`

| File | What it does | How it connects | What to say if asked |
|---|---|---|---|
| `agent/assistant.py` | **The orchestrator**: runs every question through conversation check → entities/dates → follow-up context → intent → date-coverage check → one tool → answer (AI or database template) | called by `agent/agent.py` ← `src/api/service.py` ← `POST /api/agent/query` | "The database answer is always computed first; the AI only rewrites it, so an AI failure can never give an empty or invented answer." |
| `agent/conversation.py` | Greetings, "how are you", thanks, goodbye, "who are you", "what can you do" | used first in `assistant.answer()` | "Small talk never reaches the database tools; 'what can you do' lists real capabilities read from the database." |
| `agent/entities.py` | Pulls crops (also local names and misspellings), mandis, states, districts, warehouses, seasons, **years and date ranges** out of the question; `apply_coverage()` compares the requested period with the database | used by `assistant.py`, `planner.py`, tests | "If you ask for 2025 and the data starts in 2026, the requested period is kept and the answer says it is not covered; it is never silently replaced." |
| `agent/fallback_router.py` | Keyword router: decides the intent (arrivals, turnover, prices, season, …, unsupported) without any AI | `assistant.py` | "Works with no internet/AI at all; the LLM only refines it." |
| `agent/planner.py` | The two LLM steps: `plan()` (choose ONE tool + filters, validated) and `explain()` (write the answer) | `prompts.py`, `llm_client.py`, `grounding.py` | "The LLM never sees SQL and never calculates; its plan is validated against the database catalog." |
| `agent/prompts.py` | The exact instructions given to the LLM (planner + explainer) | `planner.py` | "Rule 1: every number must come from the database results." |
| `agent/grounding.py` | **Number check**: rejects any AI answer that contains a number not in the database results | `assistant.py` | "This is our hallucination guard; a rejected answer is replaced by the exact database answer." |
| `agent/templates.py` | Database-only answers (used when the AI is off, fails or is rejected) | `assistant.py` | "Same structure as the AI answers: direct answer, bullet points, period." |
| `agent/catalog.py` | Loads valid names (crops, mandis, states, warehouses) and the **date coverage (MIN/MAX date)** from the database; opens the DB **read-only** | everything in `agent/` | "Coverage dates are read from the database, never hard-coded." |
| `agent/agent.py` | Small entry point `ask_agent(query, history)` | `src/api/service.py` | — |

### Analytics tools: `app/backend/agent/tools/` (each = one parameterised, read-only SQL query)

| File | Tools | Data used |
|---|---|---|
| `tools/registry.py` | the **fixed list** of tools the AI may choose (+ descriptions) | — |
| `tools/base.py` | `query()` (read-only, parameterised SQL), `where()` builds `WHERE ... = ?` safely, `period_text()` | `catalog.connect_readonly()` |
| `tools/arrivals.py` | `arrivals` (rank mandis), `arrivals_comparison` (mandi vs mandi, state vs state, crop vs crop), `arrivals_trend` (+ forecast) | `arrivals_features` |
| `tools/market_value.py` | `turnover` (estimated turnover/market value by mandi) | `market_value` (same table as the dashboard KPI) |
| `tools/prices.py` | `prices` (price vs MSP, below/above MSP), `price_trend` (+ forecast), `sell_advice` | `price_features` |
| `tools/season.py` | `season` (Rabi/Kharif/Zaid: general knowledge, clearly labelled, + real arrival patterns) | `arrivals_features` |
| `tools/dataset.py` | `data_coverage` (date range of each dataset), `crop_list` | all tables |
| `tools/weather.py` | `weather`, `weather_impact` (rainfall vs arrivals correlation) | `weather_clean`, `arrivals_features` |
| `tools/transport.py` | `transport` (transit times by warehouse) | `transport_clean` |
| `tools/risk.py` | `risk` (mandi risk score 0–100) | via `src/kpis.py` |
| `tools/profile.py` | `mandi_profile` (one mandi: crops available there, prices, risk, transport), `help` | several tables |

## 2. LLM configuration

| File | What to show |
|---|---|
| `app/backend/agent/llm_client.py` | OpenRouter URL, reads **`OPENROUTER_API_KEY`** and **`OPENROUTER_MODEL`** from environment variables, timeouts, one retry, circuit breaker (after 3 failures the AI is skipped for 60 s) |
| `kubernetes/configmap.yml` | the model in use (`baidu/ernie-5.5-flash-preview:free`) and timeouts, **no key** |
| `kubernetes/examples/secret.example.yml` | how the key is given to the cluster: Kubernetes Secret `mandi-openrouter` created from a local file |
| `kubernetes/backend-deployment.yml` | `env: OPENROUTER_API_KEY ← secretKeyRef mandi-openrouter (optional: true)`: without the Secret the app runs in database-only mode |

*Where is the real key?* Only in WSL at `~/.config/mandi/openrouter.key` (owner-only) and inside the cluster Secret.
It is **not** in this folder, git, Docker images, the ConfigMap or the frontend.

## 3. Database connection and SQL

| File | What it does |
|---|---|
| `app/backend/src/config.py` | `SQLITE_DB_PATH = data/processed/mandi_market.db`, crop name mapping, settings |
| `app/backend/agent/catalog.py` | `connect_readonly()`: `sqlite3.connect("file:...?mode=ro")`: the assistant can never write |
| `app/backend/src/api/service.py` | SQL/pandas used by the dashboard endpoints (overview, arrivals, prices, weather, risk, transport) |
| `app/backend/agent/tools/*.py` | the assistant's SQL (parameterised `?` placeholders, never string-built from user text) |
| `app/backend/sql/` | SQL used to build views/tables in the pipeline |
| `app/backend/src/pipeline.py`, `cleaning.py`, `standardization.py`, `feature_engineering.py`, `validation.py` | the data pipeline that **builds** the database from `data/raw/` (cleaning, crop-name merges, market value Rule A) |
| `app/backend/data/processed/mandi_market.db` | **the database** (SQLite, read-only at runtime, baked into the backend image) |
| `app/backend/data/raw/` | original datasets (+ checksums); the database can be rebuilt byte-identically from them |

## 4. API endpoints: `app/backend/src/api/routes.py`

`GET /api/health` · `/api/filters` · `/api/overview` · `/api/arrivals` · `/api/prices` · `/api/weather` · `/api/risk` ·
`/api/transport` · **`POST /api/agent/query`** (`{"query": "...", "history": ["previous question", ...]}`).
`service.py` contains the logic behind each endpoint. Start command (in the Docker image): `uvicorn src.api:app --port 8000`.

## 5. Frontend pages: `app/frontend/src/`

| File | Page |
|---|---|
| `pages/OverviewPage.jsx` | Executive overview (KPIs, arrivals trend, price vs MSP) |
| `pages/ArrivalsPage.jsx`, `PricesPage.jsx`, `WeatherPage.jsx`, `TransportPage.jsx`, `RiskPage.jsx` | analytics pages |
| `pages/AssistantPage.jsx` | **AI Agri Assistant chat** (sends the question + recent questions, shows AI/Database badge, notices, tables, charts) |
| `pages/SettingsPage.jsx` | system/pipeline page |
| `api/client.js` | every call to the backend (relative `/api/...` URLs, so it works behind the Ingress) |
| `components/` | header, sidebar, filter bar, KPI cards, loading/error states |

## 6. Docker: `docker/`

| File | What to say |
|---|---|
| `backend.Dockerfile` | Python 3.14 slim, pinned wheels, non-root user 10001, database copied in read-only, HEALTHCHECK on `/api/health` |
| `frontend.Dockerfile` | two stages: Node builds React → unprivileged nginx serves the files (user 101) |
| `frontend-nginx.conf` | SPA routing (deep links), caching, security headers, `/api` returns 404 (the Ingress routes it) |
| `docker-compose.yml` + `gateway-nginx.conf` | the whole app on the laptop: read-only containers, all capabilities dropped, only `127.0.0.1:8088` published |
| `*.dockerignore` | keep secrets, tests and caches out of the images |

## 7. Terraform: `terraform/`

`provider.tf` (AWS provider, account lock, tags) · `variables.tf` (inputs) · `main.tf` (names) · `networking.tf`
(VPC, subnets, IGW, NAT, routes) · `security-groups.tf` (who may connect: admin IP, public 80/443, NodePort only from
Nagios) · `iam.tf` (roles: cluster, nodes, LB controller, GitHub OIDC) · `eks.tf` (cluster 1.37, node group 2 ×
c7i-flex.large) · `ecr.tf` (image repositories) · `nagios-server.tf` (Nagios EC2) · `outputs.tf` ·
`terraform.tfvars.example` · `policies/` (official LB-controller IAM policy) · `.terraform.lock.hcl` (provider version lock).
Local, git-ignored: `terraform.tfstate` (**needed to manage/destroy the infrastructure**), `terraform.tfvars` (your IP).

## 8. Ansible: `ansible/`

`ansible.cfg` · `inventory.example.ini` (real `inventory.ini` git-ignored) · `site.yml` (discovers nodes/load balancer,
then applies role `nagios`) · `group_vars/nagios_servers/vars.yml` · `group_vars/nagios_servers/vault.yml`
(**encrypted** Nagios password) · `roles/nagios/tasks/main.yml` (packages, Nagios, Apache, HTTPS certificate, validation)
· `roles/nagios/handlers/main.yml` (restarts) · `roles/nagios/templates/mandi-public-proxy.conf.j2` (public HTTPS
reverse proxy) · `roles/nagios/templates/nagios-ui.conf.j2` (dashboard on port 8080) · `README.md`.

## 9. Kubernetes: `kubernetes/`

`namespace.yml` (Pod Security "restricted") · `configmap.yml` · `backend-deployment.yml` / `frontend-deployment.yml`
(2 replicas, probes, non-root, read-only filesystem, image tags 1.1.1 / 1.1.0) · `backend-service.yml` /
`frontend-service.yml` (ClusterIP) · `ingress.yml` (`/api` → backend, `/` → frontend, 120 s timeout) ·
`helm-values/nginx-ingress-values.yml` (F5 NGINX IC, NodePort 31218) · `helm-values/aws-load-balancer-controller-values.yml`
· `examples/secret.example.yml`.

## 10. Nagios: `monitoring/nagios/`

`commands.cfg` (how each check runs) · `hosts.cfg.j2` (what is monitored: public site, Nagios server, each EKS node)
· `services.cfg.j2` (19 checks: HTTPS pages/API/certificate, node CPU/memory/disk, NodePort per node, NRPE) ·
`check_node_exporter.py` (our plugin: real CPU/memory/disk from node-exporter, exit codes 0/1/2/3).

## 11. Prometheus and Grafana: `monitoring/`

`prometheus/prometheus-stack-values.yml` (kube-prometheus-stack: Prometheus, Grafana, Alertmanager, node-exporter,
kube-state-metrics; 4-day retention; app alert rules such as `MandiBackendDown`) ·
`grafana/dashboards/mandi-overview.json` (12-panel dashboard with real PromQL queries).

## 12. CI/CD: `.github/workflows/`

`ci-cd.yml` (tests → Docker build/security checks → OIDC login to AWS → push to ECR → rolling update on EKS → verify) ·
`terraform-checks.yml` (terraform fmt/validate, Ansible syntax/lint).

## 13. Tests: `app/backend/tests/` (198 tests, `pytest -q`)

`test_agent_conversation.py` (greetings, date coverage, new tools, follow-ups, LLM routing) ·
`test_agent_understanding.py` (entities + router) · `test_agent_tools.py` (tool results vs independent pandas
calculations) · `test_agent_llm.py` (OpenRouter fully simulated: retries, timeouts, invented numbers, key never
leaked) · `test_agent_api.py`, `test_api.py` (HTTP endpoints) · `test_kpis.py`, `test_market_value.py`,
`test_risk_bands.py`, `test_cleaning.py`, `test_validation.py`, `test_data_integrity.py` (data pipeline).
Also `app/backend/scripts/eval_assistant.py` (34 questions, intent accuracy; `--llm` for the real AI).

## 14. Deployment and project documentation: `docs/`

`ARCHITECTURE.md` · `DEPLOYMENT.md` (deploy, costs, **stop/destroy**) · `PUBLIC_ACCESS_PLAN.md` (why HTTPS runs on
the Nagios server) · `TESTING.md` (all real test results) · `TROUBLESHOOTING.md` · `VIVA_GUIDE.md` (architecture
explanation + likely questions) · `DECISIONS.md` · `DEVELOPMENT_PLAN.md` · `SETUP_LOCAL.md` ·
`reports/PROJECT_STATUS.md` (current status) · this file. Project rules: the project rules file.

---

## Demo script (5 minutes)

1. Open **https://51-20-121-119.sslip.io/** → Executive Overview (real KPIs from the database).
2. AI Agri Assistant: "Hello" → "Which mandi has the highest wheat arrivals?" → "what about rice?" →
   "Which mandi had the highest turnover in 2025?" (honest coverage answer) → "yes".
   Point at the **AI / Database** badge and explain the number check (`agent/grounding.py`).
3. VS Code: `app/backend/agent/assistant.py` (the flow), `agent/tools/market_value.py` (one parameterised SQL tool).
4. Infrastructure: `terraform/eks.tf`, `kubernetes/backend-deployment.yml`, `ansible/roles/nagios/tasks/main.yml`.
5. Monitoring: Nagios http://51.20.121.119:8080/ (your IP), Grafana via `kubectl port-forward` (docs/DEPLOYMENT.md §7).
