# Testing: what was tested, how, and the real results

Every result below was produced by actually running the command (dates in UTC). Nothing is simulated.
Re-run commands are given so each test can be repeated during the viva.

## 1. Application (local, before deployment), 2026-11-28 22:2x UTC

| Test | Command (from `app/backend`) | Result |
|---|---|---|
| Backend unit/API tests | `~/venvs/app/bin/python -m pytest -q` | **162 passed** |
| AI assistant evaluation (database mode) | `~/venvs/app/bin/python scripts/eval_assistant.py` | **26/26** intent + filter accuracy |
| Database rebuild and validation | `bash scripts/rebuild_and_validate.sh ~/venvs/app/bin/python ~/reference/mandi-original` | **ALL MUST-MATCH CHECKS PASSED**; rebuilt DB byte-identical (0 changes in `app/`) |

## 2. Docker (local), 2026-11-28

| Test | Result |
|---|---|
| Both images build from `docker/*.Dockerfile` | PASS (`mandi-backend` 798 MB, `mandi-frontend` 91.2 MB) |
| Non-root users | PASS (backend uid 10001, frontend uid 101) |
| HEALTHCHECK defined | PASS (both) |
| No API key in image env, no `.env/.pem/.key` files | PASS (0 found in both) |
| Compose stack suite (`docker compose ... up --wait`, routing, health, AI database mode, port isolation, logs, cleanup) | **22/22 PASS** |
| Release images `:1.0.0` vs tested images | filesystem layers identical (only Compose labels differ) |

## 3. Infrastructure code (local), 2026-11-28

| Test | Result |
|---|---|
| `terraform init` | PASS (hashicorp/aws v6.74.0, signed) |
| `terraform fmt -check -recursive` | PASS |
| `terraform validate` | PASS |
| `terraform plan` review | 44 to create, 0 change, 0 destroy; no KMS key, CloudWatch log group, S3 bucket or extra load balancer; SSH/80 only from admin /32; egress-only 0.0.0.0/0 |
| Helm render with our values (`helm template`) | PASS: nginx-ingress 2.9.1 (2 replicas, `-allow-empty-ingress-host=true`, NLB annotations), aws-load-balancer-controller 3.7.0 (service account matches Pod Identity), kube-prometheus-stack 94.2.0 (109 objects, app alert rules present, Grafana password from Secret) |
| Ansible `--syntax-check` + `ansible-lint` | PASS (profile `production`, 0 failures) |
| Nagios config: templates rendered with sample values, then real `nagios4 -v` in an Ubuntu 26.04 container with the Ubuntu packages | **0 errors, 0 warnings** (4 hosts, 15 services). First run found 5 illegal characters in service names → fixed |
| `check_node_exporter` plugin vs a real node-exporter | cpu/memory/disk OK (exit 0); forced threshold → WARNING (exit 1); dead port → UNKNOWN (exit 3). First run found an argparse bug (`%` in help) → fixed |
| GitHub workflows parse; CI Ansible step simulated with an empty HOME | PASS (first attempt found the vault-password-file issue → placeholder file in CI) |
| Grafana dashboard JSON | valid JSON, 12 panels |

## 4. AWS / EKS deployment, 2026-11-29 (UTC)

### 4.1 Terraform apply

| Step | Result |
|---|---|
| Apply 1 (44 resources) | 43 created; **node group CREATE_FAILED**: `InvalidParameterCombination - The specified instance type is not eligible for Free Tier` (t3.medium on the AWS Free plan) |
| Apply 2 (owner approved c7i-flex.large) | `Apply complete! Resources: 2 added, 0 changed, 1 destroyed` (failed group replaced, Pod Identity add-on). Node group ACTIVE in 1 m 19 s |
| EKS | `mandi-eks` ACTIVE, version **1.37**, 2 nodes `c7i-flex.large` Ready (eu-north-1a, eu-north-1b), kubelet v1.37.1 |
| ECR | `mandi-backend:1.0.0` (sha256:12bff576…, 180 MB compressed), `mandi-frontend:1.0.0` (sha256:be95d4eb…, 26 MB) |

### 4.2 Helm add-ons

| Release | Result |
|---|---|
| aws-load-balancer-controller 3.7.0 | Running (Pod Identity credentials work: it reaches the ELB API) |
| monitoring (kube-prometheus-stack 94.2.0) | all pods Running |
| nginx-ingress 2.9.1 (F5 NGINX IC 5.8.1) | 2 pods Running; **Service EXTERNAL-IP `<pending>`: AWS refuses the load balancer**: `OperationNotPermitted: This AWS account currently does not support creating load balancers. For more information, please contact AWS Support.` (BLOCKED, account-level; needs AWS Support) |

### 4.3 End-to-end suite on EKS (`eks_e2e_test.sh`): **39/39 PASS**

Because no public NLB exists, the HTTP tests go through `kubectl port-forward` to the NGINX Ingress Controller
Service, i.e. the same Ingress rules → Services → pods path, without the NLB hop.

- Cluster: 2 nodes Ready, version 1.37; every pod Running/Ready in `mandi`, `nginx-ingress`, `monitoring`, `kube-system`;
  backend 2/2 and frontend 2/2, backend replicas on different nodes.
- Images: pods run exactly the ECR digests of tag 1.0.0.
- Security: backend uid 10001, frontend uid 101; root filesystems and the database file read-only; no key in the
  ConfigMap; namespace enforces Pod Security `restricted`; app Services ClusterIP only; DNS works in-cluster.
- Application: `/`, deep link `/risk`, JS bundle, `/api/health` (database healthy), `/api/filters`, `/api/overview`,
  `/api/risk` → 200; assistant answers in database mode; 600-character query → 422; malformed JSON → 422;
  unknown path → 404; NGINX version hidden.
- Resilience: deleted a backend pod → 2/2 again after 9 s; then a rolling restart; **25 health requests during both,
  0 failed**. No tracebacks / `[emerg]` in logs.
- Found and fixed during testing: F5 NGINX redirected HTTP→HTTPS by default (`301`) on host-less Ingresses →
  annotation `nginx.org/ssl-redirect: "False"` (D15, HTTP only).

### 4.4 Ansible + Nagios

| Test | Result |
|---|---|
| `ansible-playbook site.yml` (1st run) | ok=22, changed=15, failed=0; `nagios4 -v`: 0 warnings, 0 errors; UI anonymous → 401, admin login → 200 |
| 2nd run (idempotency) | ok=19, **changed=0**, failed=0 |
| Real checks (forced, read from Nagios `status.dat`) | **3 hosts UP, 11/11 services OK**: eks-node-1/2 PING, CPU (1.5 % / 4.0 %), memory (31 % / 42 %), disk (24 % / 31 %) via node-exporter; nagios-server load/disk/processes via NRPE, memory, web UI 401 |
| Public website checks (4 services) | not configured: no load balancer yet (added automatically by re-running the playbook) |

### 4.5 Prometheus / Grafana (`monitoring_test.sh`): **11/11 PASS**

- Prometheus: **21/21 targets up** (apiserver, coredns, kubelet ×6, kube-state-metrics, node-exporter ×2,
  nginx-ingress ×2, Grafana, Alertmanager, operator, Prometheus).
- Real values: mandi deployments 2/2; ingress 0.56 req/s during test traffic; pod CPU per pod; node memory 42.5 % / 31.3 %.
- Grafana: login with the Secret password works, anonymous API → 401, Prometheus data source health OK,
  dashboard `mandi-overview` provisioned and its queries return real data (26 dashboards in total).
- **Real alert**: backend scaled to 0 at 00:59:15 → `MandiBackendDown` pending 00:59:57 → **firing 01:01:00** →
  Alertmanager `active`; scaled back to 2/2 → alert cleared at 01:02:03.

### 4.6 CI/CD

The fallback verification commands (in-cluster `wget` from a frontend pod to the backend and frontend Services) were tested
against the live cluster: both OK. Workflow run results: see `docs/reports/PROJECT_STATUS.md`.

## 5. Public HTTPS access (Fallback B), 2026-11-29 ~01:40 UTC, tested from the laptop (outside AWS)

| Stage | Result |
|---|---|
| Terraform plan | exactly 4 SG rules to add, 0 change, 0 destroy → **Apply complete! 4 added, 0 changed, 0 destroyed** |
| Helm | nginx-ingress revision 2, `nodePort=31218` pinned, pods not restarted |
| NodePort from the Nagios server | both nodes `:31218/api/health` answer; kubelet `:10250` still blocked |
| Container pre-test (ubuntu:26.04) | `apache2ctl configtest`: Syntax OK; `nagios4 -v`: 4 hosts, 19 services, 0 errors |
| Ansible (1st run) | ok=42, changed=18, failed=0: Nagios validated, Apache configtest, DNS + HTTP-01 pre-checks, certificate issued, HTTPS proof from the internet |
| Ansible (2nd run) | ok=39, **changed=0** (idempotent) |
| Certificate | CN/SAN `51-20-121-119.sslip.io`, Let's Encrypt YE1, 2026-11-29 → **2027-02-27**, `Verify return code: 0 (ok)` |
| Renewal | `certbot renew --dry-run`: all simulated renewals succeeded; `certbot.timer` enabled + active; renew hook reloads Apache |

Stage 6 suite (`stage6_e2e.sh`): **33/33 PASS**: HTTP→HTTPS 301 (path + query kept, also for the raw IP); HTTPS with
a verified certificate; React root + JS bundle; routes `/risk`, `/prices`, `/assistant`; `/api/filters`, `/api/overview`,
`/api/risk` 200; unknown path 404; 600-char query 422; database `healthy`; assistant answers (database mode:
**no OpenRouter key is configured, so the LLM path was not tested**); **30 public requests split 15/15 over the two
worker nodes**; dashboard on :8080 → 401 without / 200 with the vault password; Nagios not served on 80/443; all
Nagios hosts UP and 19/19 services OK (6 public HTTPS checks); pods Ready; HSTS present; Apache version hidden; only
80/443 open to 0.0.0.0/0; 5666/9100 closed from outside; nodes without public IPs; 31218 only from the Nagios SG.
Real browser (built-in browser pane): dashboard renders KPIs and charts over HTTPS, no console errors.

## 6. Improved AI assistant, 2026-11-29

| Test | Before | After |
|---|---|---|
| Backend test suite (`pytest -q`) | 162 passed | **198 passed** (36 new in `tests/test_agent_conversation.py`; 3 expectations updated for intended changes: "capital of France" → `unsupported`, OpenRouter call counts) |
| Assistant evaluation (`scripts/eval_assistant.py`, database mode) | 26/26 | **34/34** ("Hello" → `conversation`; 8 new cases) |
| The owner's 16 test conversations (database mode) | 8 of 16 fell into the generic dataset description | all 16 routed correctly: conversation ×4, arrivals, turnover, out_of_range (2025), clarify, crop_list, season, prices, price_trend, weather_impact, transport, data_coverage, unsupported |
| Same 16 with the real OpenRouter key (`baidu/ernie-5.5-flash-preview:free`) | — | AI-written answers accepted by the number check for season, prices, price trend, weather impact, transport, data coverage, turnover and crop list; AI drafts with self-calculated differences were rejected and replaced by the database answer, then fixed by giving the gap from the database |
| Live public URL (`live_agent_check.py`) | — | **7/7**: Hello, Thank you, 2025 out-of-range, clarification, unsupported, wheat arrivals, follow-up "what about rice?" (history); live turnover answer written by the AI (`source=llm`) |
| Key exposure | — | 0 occurrences of the key pattern in test output, API responses and pod logs |
| Compose regression with the new images | 22/22 | 21/22 (the only "failure" is the guard "app/ has no uncommitted changes", expected after changing the agent) |

Known limits: the free OpenRouter tier allows 50 AI calls per day (1,000 after a one-time $10 credit purchase);
when it is used up or the model fails, the assistant automatically answers from the database (a notice is shown).
The number check guarantees every figure exists in the database results; it cannot fully guarantee that the AI
attributes each figure correctly, which is why the exact database answer is always available as the fallback.

## 7. GitHub Actions CI/CD, 2026-11-29

| Run | Commit | Result |
|---|---|---|
| Infrastructure checks #1 | `72ada04` | **success** (Terraform fmt/validate, Ansible syntax/lint) |
| CI/CD #1 | `72ada04` | tests ✅, container checks ✅, deploy ❌ at "Get temporary AWS credentials through OIDC": `Not authorized to perform sts:AssumeRoleWithWebIdentity` (immutable OIDC subject, see DECISIONS) |
| Infrastructure checks #2 | `5fc7561` | **success** |
| CI/CD #2 | `5fc7561` | **success**: backend tests + frontend build ✅, Docker build + security checks + Compose smoke test ✅, OIDC login → ECR push → rolling update on EKS → "Deployment verified: website and API healthy" through the NLB ✅ |

After every successful run the pods run the CI-built images tagged with the full ID of the commit that
triggered the run (check with `kubectl get pods -n mandi -o wide`).

Note: commit IDs in this document are the IDs after the 2026-11-29 history clean-up (commit messages
rewritten). The GitHub Actions run history still lists the original IDs: 61b004e = 72ada04, 1068b15 = 5fc7561.
Load balancer: `http://mandi-demo-nlb-624022b6948dd85c.elb.eu-north-1.amazonaws.com/` → 200, `/api/health` database healthy; the HTTPS URL https://51-20-121-119.sslip.io/ → 200.
Nagios after re-running Ansible: **5 hosts UP, 23/23 services OK** (4 new checks through the NLB).
