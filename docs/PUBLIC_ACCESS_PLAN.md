# Public access: why, what was built, how to operate and roll back

**Status (2026-11-29 ~01:45 UTC): IMPLEMENTED.** The owner approved **Fallback B + HTTPS**.
**Public URL: https://51-20-121-119.sslip.io/** · Nagios dashboard: http://51.20.121.119:8080/ (admin IP only).
Sections 1–4 below are the investigation and the decision; section 5 is what was implemented and tested.

## 1. What exactly is blocked (evidence)

| Fact | Evidence (read-only) |
|---|---|
| Only **creating** load balancers is refused | CloudTrail: `CreateLoadBalancer` → `OperationNotPermittedException` ×10 (first 2026-11-29 01:01:45 UTC, caller = AWS Load Balancer Controller via Pod Identity); `DescribeLoadBalancers/TargetGroups/Tags` all succeed |
| Message | `This AWS account currently does not support creating load balancers. For more information, please contact AWS Support.` |
| Not a quota problem | `describe-account-limits`: 50 NLBs / 50 ALBs allowed; 0 exist |
| Applies to all ELB types | the restriction is account-level (community reports: ALB, NLB and Classic all refused on new accounts with little billing history; lifted by AWS Support) |
| IAM is fine | the call reached ELB and was refused by ELB itself, not by IAM (`AccessDenied` would appear otherwise) |
| Side effects so far | the controller created 2 security groups (`k8s-nginxing-…` with 80 from 0.0.0.0/0, `k8s-traffic-mandieks-…`) that are attached to **0 network interfaces** → expose nothing, cost nothing; they will be used by the NLB once allowed |
| Auto-recovery | the controller keeps retrying with back-off; the NLB is created **automatically** (≤ ~15 min) once AWS lifts the restriction |

**Support case status:** cannot be read from the CLI on the Basic plan (`DescribeCases` → `SubscriptionRequiredException`).
No case was created by this project. Check **AWS console → Support Center → Your support cases** before opening one.

## 2. Current network (checked)

| Item | Value |
|---|---|
| Public subnets 10.20.0.0/24, 10.20.1.0/24 | route `0.0.0.0/0 → igw`; no auto public IPs |
| Private subnets 10.20.10.0/24, 10.20.11.0/24 | route `0.0.0.0/0 → NAT`; worker nodes 10.20.10.231, 10.20.11.37 (**no public IPs**) |
| Nagios EC2 | t3.small, public subnet, **public IP 51.20.121.119**, Apache already installed, 2 vCPU, ~1.4 GiB free RAM |
| Nagios SG | 22 and 80 from 117.251.86.155/32 only |
| EKS cluster SG (nodes) | all traffic between members; from Nagios SG only ICMP + 9100 (node-exporter) |
| Ingress Service | type LoadBalancer (pending), **NodePort 31218** (HTTP), `externalTrafficPolicy: Local`, 1 ingress pod on **each** node |
| Reachability from Nagios today | node:9100 open; node:31218 **blocked**; kubelet 10250 **blocked** (correct) |
| EKS API | public endpoint, IAM-authenticated (unchanged by any option below) |

## 3. Options compared

| | **A. Preferred: AWS lifts the restriction → NLB** | **B. Fallback (recommended now): reverse proxy on the existing Nagios EC2** | C. Separate proxy EC2 (t3.micro) | D. Nodes in public subnets / NodePort on the internet |
|---|---|---|---|---|
| What changes | nothing (open a Support case) | 3 new SG rules + Apache proxy config via Ansible | new EC2 + public IP + SG + Apache | recreate node group in public subnets, public IPs on nodes |
| Public URL | `http://<nlb>.elb.eu-north-1.amazonaws.com/` | `http://51.20.121.119/` | `http://<new IP>/` | `http://<node IP>:31218/` |
| Extra cost | NLB ≈ $0.034/h | **$0** (existing instance/IP; SG rules free) | ≈ $0.016/h | ≈ $0.01/h |
| Time to live | unknown (Basic support: hours to days) | ~15 min after approval | ~25 min | ~15 min, but recreates resources |
| Security | best (managed, 2 AZs) | good: only port 80 public; Nagios UI moved to port 8080 for your IP only; nodes accept 31218 **only from the Nagios SG**; kubelet/API not exposed | good, and monitoring separated from the entry point | **poor**: nodes directly on the internet |
| Reliability | 2-AZ managed LB | single EC2 (SPOF); IP changes if the instance is stopped; node replacement → re-run Ansible (already needed for Nagios) | single EC2 (SPOF) | node replacement changes the URL |
| Architecture impact | none (approved design) | temporary extra path; EKS + F5 NGINX Ingress unchanged (proxy targets the ingress controller's NodePort, so all Ingress rules still apply) | adds a server | violates the private-node design: **rejected** |

Not chosen: Cloudflare/ngrok tunnels (third-party service, outside the approved tools); CloudFront/API Gateway
(both need a load balancer or a public EC2 origin anyway; new service).

## 4. Proposed change for option B (exact; nothing applied)

**Terraform (`terraform/security-groups.tf`): 3 new rules, no existing resource changed or recreated**

| New rule | Where | Port | Source |
|---|---|---|---|
| `nagios_app_http_public` | Nagios SG | TCP 80 | `0.0.0.0/0` (the public application URL) |
| `nagios_ui_from_admin` | Nagios SG | TCP 8080 | `admin_cidr` (Nagios UI moves here) |
| `nodes_ingress_nodeport_from_nagios` | EKS cluster SG | TCP 31218 | Nagios SG only (ingress controller HTTP NodePort; not kubelet, not API) |

The old rule "80 from admin IP" stays (now redundant, harmless; can be removed later with approval).
Expected plan: **3 to add, 0 to change, 0 to destroy.**

**Helm (`kubernetes/helm-values/nginx-ingress-values.yml`)**: pin `controller.service.httpPort.nodePort: 31218`
(the value it already has) so the port can never change → `helm upgrade` with no effective change.

**Ansible (role `nagios`)**
- enable Apache modules `proxy`, `proxy_http`, `proxy_balancer`, `lbmethod_byrequests`, `headers`;
- `Listen 8080`; Nagios UI only on `*:8080` (password + your IP via SG);
- public vhost `*:80`: `ProxyPass / balancer://mandi-ingress/` with one `BalancerMember http://<node-ip>:31218`
  per discovered worker node (`retry=10`, `connectiontimeout=3`), `ProxyTimeout 120` (AI worst case), `X-Forwarded-*`
  headers, `ServerTokens Prod`; `/nagios4` not served on port 80;
- Nagios checks: web UI on 8080; the 4 website checks point to the public URL `http://51.20.121.119/`;
- automatically switches the website checks to the NLB once it exists.

**Optional HTTPS (separate approval):** free certificate from Let's Encrypt for the name `51-20-121-119.sslip.io`
(a public DNS service that maps the name to the IP) with `certbot --apache` → `https://51-20-121-119.sslip.io/`.
Needs one more SG rule (443 public), the `certbot` package, and depends on two external free services.

**Tests after applying:** public URL from the internet (`/`, `/risk`, `/api/health`, assistant), port 8080
refused from other IPs, node ports 31218/10250 not reachable from the internet, Nagios 15/15 checks OK,
e2e suite re-run, failover by stopping one ingress pod.

**Rollback:** remove the 3 rules (`terraform apply` of the previous code) and the Apache proxy vhost; the NLB path is
unaffected throughout. When the NLB appears, the fallback can be removed or kept as a second entry point.

## 5. Implemented (2026-11-29), Fallback B + HTTPS

### Traffic flow

```
Visitor (anywhere) ──HTTPS 443──► Nagios EC2 51.20.121.119 (public subnet, Apache)
                                   │  TLS ends here (Let's Encrypt certificate for 51-20-121-119.sslip.io)
                                   │  mod_proxy_balancer: round-robin, 120 s timeout, X-Forwarded-* headers
                                   ├──HTTP──► 10.20.10.231:31218 (worker node AZ-a) ─┐  NodePort of the
                                   └──HTTP──► 10.20.11.37:31218  (worker node AZ-b) ─┤  F5 NGINX Ingress
                                                                                       ▼  Controller pod on that node
                                                           Ingress rules: /api → mandi-backend:8000 (FastAPI + SQLite)
                                                                          /    → mandi-frontend:80 (React)
Visitor ──HTTP 80──► same Apache: 301 redirect to https:// (only Let's Encrypt validation files are served on 80)
Admin IP ──8080──► same Apache: Nagios dashboard (password); not served on 80/443
```

### Security-group changes (Terraform, `terraform/security-groups.tf`): `Apply complete! 4 added, 0 changed, 0 destroyed`

| Rule (resource name) | Security group | Port | Source |
|---|---|---|---|
| `nagios_app_http_public` | mandi-demo-nagios-sg | TCP 80 | 0.0.0.0/0 |
| `nagios_app_https_public` | mandi-demo-nagios-sg | TCP 443 | 0.0.0.0/0 |
| `nagios_ui_from_admin` | mandi-demo-nagios-sg | TCP 8080 | admin /32 |
| `nodes_ingress_nodeport_from_nagios` | EKS cluster SG (worker nodes) | TCP 31218 | mandi-demo-nagios-sg only |

Unchanged: SSH 22 from the admin /32 only; the old rule "80 from admin /32" (kept because deleting resources
was not approved; it is now covered by the public port-80 rule and can be removed later). Kubelet 10250, NRPE
5666, node-exporter 9100 (from outside) and the NodePort are not reachable from the internet; worker nodes still
have no public IPs.

### Kubernetes
`kubernetes/helm-values/nginx-ingress-values.yml`: `controller.service.httpPort.nodePort: 31218` (pinned; it was
already 31218 by chance). `helm upgrade` → revision 2, pods not restarted. F5 NGINX IC, Ingress rules and the app are unchanged.

### Apache (Ansible role `nagios`)
| File on the server | Source in the repo | Purpose |
|---|---|---|
| `/etc/apache2/sites-available/mandi-public-proxy.conf` | `ansible/roles/nagios/templates/mandi-public-proxy.conf.j2` | port 80 redirect + ACME webroot; port 443 TLS + reverse proxy to both nodes |
| `/etc/apache2/sites-available/nagios-ui.conf` | `ansible/roles/nagios/templates/nagios-ui.conf.j2` | `Listen 8080`, Nagios dashboard with Basic auth |
| disabled: `conf-enabled/nagios4-cgi.conf`, `sites-enabled/000-default.conf` | | Ubuntu defaults that would serve Nagios/a welcome page on port 80 |

Modules: proxy, proxy_http, proxy_balancer, lbmethod_byrequests, slotmem_shm, rewrite, headers, ssl, socache_shmcb
(+ cgid/auth for Nagios). `ServerTokens Prod`. `apache2ctl configtest` runs before every restart.

### HTTPS: Let's Encrypt
- Hostname `51-20-121-119.sslip.io` (sslip.io: free public DNS that maps the name to the IP; checked by Ansible before requesting).
- `certbot certonly --webroot` (HTTP-01; Ansible first proves port 80 is reachable from the internet), no e-mail sent,
  deploy hook `systemctl reload apache2`.
- Certificate: CN/SAN `51-20-121-119.sslip.io`, issuer Let's Encrypt **YE1**, valid **2026-11-29 → 2027-02-27**.
- Renewal: `certbot.timer` (twice daily; renews within 30 days of expiry) enabled + active; **`certbot renew --dry-run`: all simulated renewals succeeded**.
- Nagios warns 21 days / goes critical 7 days before expiry.

### Test results (from the laptop, outside AWS): 33/33 PASS, details in docs/TESTING.md §5

### Known limitations
- **Single point of failure:** if the Nagios EC2 stops, the public site AND Nagios stop. (EKS keeps running.)
- **IP-bound hostname:** no Elastic IP; a stop/start gives a new public IP → new sslip.io name → re-run Ansible
  (new certificate) and update `admin`-side bookmarks. Do not stop the instance during the evaluation.
- **Node replacement:** new node IPs → re-run `ansible-playbook site.yml` (updates proxy members and Nagios hosts).
- Depends on two free external services: sslip.io (DNS) and Let's Encrypt (certificates).
- The app sees the proxy as the client; the visitor IP is in `X-Forwarded-For` (backend does not trust it, N8).
- HSTS max-age is only 1 day (temporary hostname).

### Rollback (back to "private only")
1. `ansible`: `sudo a2dissite mandi-public-proxy && sudo systemctl reload apache2` on the server (or revert the role).
2. Terraform: remove the four rules from `security-groups.tf` → `terraform plan` (expect 4 to destroy) → apply with approval.
3. Optional: `sudo certbot delete --cert-name 51-20-121-119.sslip.io`.
The NLB path (preferred design) is independent: once AWS allows load balancers, the NLB is created automatically and
can replace this proxy.
