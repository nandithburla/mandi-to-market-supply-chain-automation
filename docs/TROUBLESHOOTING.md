# Troubleshooting

Problems that can realistically happen in this project, how to recognise them and how to fix them.
All commands: WSL, repository root, profile `mandi`.

| Symptom | Likely cause | Check | Fix |
|---|---|---|---|
| `Unable to locate credentials` / `ExpiredToken` from aws, terraform or kubectl | `aws login` session expired | `aws sts get-caller-identity --profile mandi` | `aws login --profile mandi --region eu-north-1 --remote` (sign in as `mandi-admin`, not root) |
| Terraform: `account ... is not in the allowed list` | wrong profile/account | same as above | use profile `mandi`; never an old account |
| Cannot SSH to Nagios / Nagios UI times out | your home IP changed (security group allows only `admin_cidr`) | `curl -s https://checkip.amazonaws.com` vs `terraform/terraform.tfvars` | update `admin_cidr`, `terraform plan` (only the 2 SG rules change), apply with approval |
| `kubectl`: `You must be logged in to the server` | kubeconfig missing or credentials expired | `kubectl config current-context` | `aws eks update-kubeconfig --name mandi-eks --region eu-north-1 --profile mandi --alias mandi-eks` |
| Pod `ImagePullBackOff` | image tag not in ECR, or typo | `kubectl describe pod -n mandi <pod>` | push the tag (docs/DEPLOYMENT.md §3); tags are immutable, so use a new tag for a new build |
| Pod `Pending` | not enough CPU/memory or too many pods on a c7i-flex.large (max 29 pods/node) | `kubectl describe pod`, `kubectl top`/Grafana | reduce replicas or requests; adding a node needs the vCPU quota (8) to allow it |
| Backend pod Running but not Ready | readiness probe: `/api/health` body does not contain `"status":"healthy"` (database unreadable) | `kubectl logs -n mandi deploy/mandi-backend`, `kubectl exec ... -- python -c ...` | rebuild/push a correct image; the old pods keep serving meanwhile |
| Pod rejected: `violates PodSecurity "restricted"` | a manifest lacks runAsNonRoot / drop ALL / seccomp | `kubectl get events -n mandi` | add the securityContext fields used in the existing Deployments |
| `curl http://<nlb>/` fails right after install | NLB DNS name needs 2-5 minutes; targets register after health checks | `aws elbv2 describe-target-health ...` | wait; check `kubectl get svc -n nginx-ingress` shows a hostname |
| NLB never appears (EXTERNAL-IP `<pending>`) | AWS Load Balancer Controller not running or no IAM | `kubectl logs -n kube-system deploy/aws-load-balancer-controller` | check the Pod Identity association and the controller pod; subnets need tag `kubernetes.io/role/elb=1` |
| AI answers take long / return database-only answers | no key, OpenRouter slow, or circuit breaker open after 3 failures (60 s) | `/api/health` → `ai.llm_configured` | add the Secret (kubernetes/examples/secret.example.yml); database mode is the designed fallback |
| `504 Gateway Timeout` on an AI question | request took longer than the ingress read timeout | ingress annotation `nginx.org/proxy-read-timeout` | must stay ≥ 120 s (worst case ≈ 104 s) |
| Nagios node checks UNKNOWN | worker node replaced (new IP) or node-exporter not reachable | Nagios UI host list vs `kubectl get nodes -o wide` | re-run `ansible-playbook site.yml` (re-discovers nodes) |
| Nagios config change not applied | validation failed, handler skipped | playbook output of "Validate the complete Nagios configuration" | fix the reported line; the old config keeps running until the new one is valid |
| Prometheus target DOWN | component not reachable on EKS | Prometheus UI → Status → Targets | etcd/scheduler/controller-manager/kube-proxy are intentionally disabled (AWS-managed / localhost only) |
| `terraform destroy` hangs on subnets/VPC | NLB or its security groups (created by Kubernetes) still exist | `aws elbv2 describe-load-balancers` | `helm uninstall nginx-ingress -n nginx-ingress` first, wait until the NLB is gone, then destroy again |
| GitHub Actions: `Not authorized to perform sts:AssumeRoleWithWebIdentity` | workflow not on `main` of this repo, or variable missing | repo variable `AWS_DEPLOY_ROLE_ARN` | run from `main`; the trust policy only allows `repo:nandithburla/mandi-to-market-supply-chain-automation:ref:refs/heads/main` |
| GitHub Actions deploy: `forbidden` in kubectl | role only has edit rights in namespace `mandi` (by design) | step log | deploy only into `mandi`; cluster-wide changes are done from WSL |
| WSL: Docker stops in the middle of a long test | WSL shuts the distro down when no terminal is attached | `docker info` | keep a WSL terminal open during long runs |

## Public HTTPS path (Apache reverse proxy on the Nagios EC2, docs/PUBLIC_ACCESS_PLAN.md)

| Symptom | Likely cause | Check | Fix |
|---|---|---|---|
| `CreateLoadBalancer ... OperationNotPermitted: This AWS account currently does not support creating load balancers` | account-level AWS restriction on new/Free-plan accounts | `kubectl describe svc nginx-ingress-controller -n nginx-ingress` (events) | AWS Support case (Account and billing); meanwhile the reverse proxy serves the public URL; the NLB appears automatically later |
| https://51-20-121-119.sslip.io/ does not open at all | Nagios EC2 stopped, or its public IP changed after stop/start | `aws ec2 describe-instances ... PublicIpAddress` | start it; if the IP changed: update `inventory.ini`, re-run `ansible-playbook site.yml` (new hostname + certificate) |
| `502 Proxy Error` | both NodePorts unreachable: nodes replaced (new IPs), ingress pods down, or SG rule 31218 missing | Nagios "Ingress NodePort 31218" checks; `curl http://<node-ip>:31218/api/health` from the Nagios server | re-run the playbook (re-discovers node IPs); `kubectl get pods -n nginx-ingress`; `terraform plan` |
| `504 Gateway Timeout` on an AI question | answer took longer than 120 s | `/var/log/apache2/mandi-public-error.log` | `ProxyTimeout 120` must stay at least the Ingress timeout (120 s) |
| Browser certificate warning | certificate expired / renewal failed, or the raw IP was used with https | Nagios "TLS certificate validity"; `sudo certbot certificates` | `sudo certbot renew` (needs port 80 open publicly); always use the sslip.io name |
| Let's Encrypt validation fails | port 80 not public, the name does not resolve to the IP, or a rate limit | playbook "Pre-check 1/2" tasks show which | fix the SG rule or name; wait for the rate-limit window (never bypass validation) |
| Nagios dashboard not reachable | it moved to port 8080 (admin IP only) | `http://51.20.121.119:8080/` | if your home IP changed: update `admin_cidr`, `terraform plan`, apply |
| `http://51.20.121.119/nagios4` redirects to the app | intended: Nagios is never served on the public ports | — | use port 8080 |
