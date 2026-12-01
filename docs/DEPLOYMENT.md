# Deployment runbook (deploy, redeploy, stop, destroy)

All commands run in **WSL Ubuntu** from the repository root
`~/projects/mandi-to-market-supply-chain-automation`, with AWS CLI profile **`mandi`**
(IAM user `mandi-admin`, account `889038136425`, region `eu-north-1`). Never use root, never use old credentials.

## 0. Prerequisites (once)

| What | Command / check |
|---|---|
| AWS login (short-lived, no keys) | `aws login --profile mandi --region eu-north-1 --remote` → `aws sts get-caller-identity --profile mandi` shows `user/mandi-admin` |
| EC2 vCPU quota ≥ 8 | `aws service-quotas get-service-quota --profile mandi --region eu-north-1 --service-code ec2 --quota-code L-1216C47A --query Quota.Value` |
| SSH key for Ansible | `ssh-keygen -t ed25519 -N "" -C mandi-nagios-ansible -f ~/.ssh/mandi-nagios` (private key never leaves WSL) |
| Terraform input | `cp terraform/terraform.tfvars.example terraform/terraform.tfvars`; set `admin_cidr` to `$(curl -s https://checkip.amazonaws.com)/32` |
| Vault password | `~/.config/mandi/ansible-vault-pass` (mode 600) decrypts `ansible/group_vars/nagios_servers/vault.yml` |

## 1. Infrastructure: Terraform

```bash
cd terraform
terraform init                 # downloads the pinned AWS provider (lock file committed)
terraform fmt -check && terraform validate
terraform plan -out=tfplan     # REVIEW: resources, public exposure, IAM, cost. Owner approval required.
terraform apply tfplan         # ~15-20 min (EKS control plane ~10 min)
terraform output               # cluster name, ECR URLs, Nagios IP, deploy role ARN
cd ..
```

## 2. kubectl access

```bash
aws eks update-kubeconfig --name mandi-eks --region eu-north-1 --profile mandi --alias mandi-eks
kubectl get nodes -o wide      # 2 nodes Ready, version v1.37.x
```

## 3. Images → ECR (first deployment from WSL; later GitHub Actions does this)

```bash
REGISTRY=889038136425.dkr.ecr.eu-north-1.amazonaws.com
TAG=1.0.0                                            # immutable tag; CI uses the commit SHA
docker build -f docker/backend.Dockerfile  -t $REGISTRY/mandi-backend:$TAG  app/backend
docker build -f docker/frontend.Dockerfile -t $REGISTRY/mandi-frontend:$TAG .
aws ecr get-login-password --profile mandi --region eu-north-1 | docker login --username AWS --password-stdin $REGISTRY
docker push $REGISTRY/mandi-backend:$TAG && docker push $REGISTRY/mandi-frontend:$TAG
docker logout $REGISTRY                              # remove the 12-hour ECR token from ~/.docker/config.json
```

## 4. Cluster add-ons: Helm (order matters)

```bash
# 4a. AWS Load Balancer Controller (creates the NLB for the ingress controller)
helm repo add eks https://aws.github.io/eks-charts
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm install aws-load-balancer-controller eks/aws-load-balancer-controller --version 3.7.0 \
  -n kube-system -f kubernetes/helm-values/aws-load-balancer-controller-values.yml \
  --set vpcId=$(terraform -chdir=terraform output -raw vpc_id) --wait

# 4b. Monitoring stack (Grafana admin password: random, stored only in a Kubernetes Secret)
kubectl create namespace monitoring
kubectl create secret generic grafana-admin -n monitoring \
  --from-literal=admin-user=admin --from-literal=admin-password="$(openssl rand -base64 18)"
helm install monitoring prometheus-community/kube-prometheus-stack --version 94.2.0 \
  -n monitoring -f monitoring/prometheus/prometheus-stack-values.yml --wait --timeout 10m
kubectl create configmap mandi-grafana-dashboards -n monitoring --from-file=monitoring/grafana/dashboards/
kubectl label configmap mandi-grafana-dashboards -n monitoring grafana_dashboard=1

# 4c. F5 NGINX Ingress Controller (its Service becomes the public NLB)
helm install nginx-ingress oci://ghcr.io/nginx/charts/nginx-ingress --version 2.9.1 \
  -n nginx-ingress --create-namespace -f kubernetes/helm-values/nginx-ingress-values.yml --wait
kubectl get svc nginx-ingress-controller -n nginx-ingress   # EXTERNAL-IP = NLB DNS name
```

## 5. Application

```bash
kubectl apply -f kubernetes/namespace.yml
kubectl apply -f kubernetes/configmap.yml -f kubernetes/backend-deployment.yml -f kubernetes/backend-service.yml \
              -f kubernetes/frontend-deployment.yml -f kubernetes/frontend-service.yml -f kubernetes/ingress.yml
kubectl rollout status deployment/mandi-backend -n mandi
kubectl rollout status deployment/mandi-frontend -n mandi
APP=$(kubectl get svc nginx-ingress-controller -n nginx-ingress -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
curl -s http://$APP/api/health      # "status":"healthy"; the NLB DNS needs 2-5 minutes after creation
# NOTE 2026-11-29: AWS refuses to create load balancers for this account (OperationNotPermitted), so $APP is empty;
# public access goes through §6b until AWS Support lifts the restriction (the NLB then appears automatically).
```

Optional AI key (never committed): see `kubernetes/examples/secret.example.yml`.

## 6. Nagios server: Ansible

```bash
cd ansible
printf '[nagios_servers]\nnagios-server ansible_host=%s\n' "$(terraform -chdir=../terraform output -raw nagios_public_ip)" > inventory.ini
ansible-playbook site.yml
cd ..
```
The same playbook also configures the **public HTTPS entry point** (Apache reverse proxy + Let's Encrypt), see §6b.
Nagios dashboard: `http://<nagios_public_ip>:8080/` (admin IP only), user `nagiosadmin`, password:
`ansible-vault view ansible/group_vars/nagios_servers/vault.yml`.

## 6b. Public HTTPS access (Fallback B while AWS blocks load balancers; docs/PUBLIC_ACCESS_PLAN.md)

Prerequisites (already in the code): Terraform rules 80/443 public, 8080 admin, 31218 Nagios SG → nodes;
Helm value `controller.service.httpPort.nodePort: 31218`.

```bash
cd ansible && ansible-playbook site.yml      # Apache proxy + Let's Encrypt certificate (first run requests it)
H=$(terraform -chdir=../terraform output -raw nagios_public_ip | tr . -).sslip.io
curl -sI http://$H/ | head -3                 # 301 → https://$H/
curl -s https://$H/api/health                 # "status":"healthy" (certificate verified by curl)
ssh -i ~/.ssh/mandi-nagios ubuntu@$(terraform -chdir=../terraform output -raw nagios_public_ip) sudo certbot renew --dry-run
cd ..
```
**Public URL: https://51-20-121-119.sslip.io/** (name = public IP with dashes + `.sslip.io`).
Certificate renewal is automatic (`certbot.timer`); Nagios alerts 21/7 days before expiry.
If the Nagios instance is stopped/started its public IP (and therefore the URL) changes: re-run the playbook.

## 7. Grafana / Prometheus (not public, D9)

```bash
# Local ports 3001/9091 (not 3000/9090) so this project never clashes with another project's Grafana/Prometheus on the same PC: http://localhost:3000 shows whichever program holds port 3000.
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80          # http://localhost:3001
kubectl get secret grafana-admin -n monitoring -o jsonpath='{.data.admin-password}' | base64 -d; echo
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9091:9090   # http://localhost:9091/targets
```

## 8. CI/CD (GitHub Actions)

Repository variable (Settings → Secrets and variables → Actions → **Variables**):
`AWS_DEPLOY_ROLE_ARN = $(terraform -chdir=terraform output -raw github_actions_role_arn)`.
A push to `main` then tests, builds, pushes `:<commit-sha>` images and rolls them out to EKS.
(Each push needs the owner's approval.)

---

## What costs money while the app is idle

Everything below is billed **per hour whether or not anybody uses the app** (eu-north-1 on-demand):

| Resource | Created by | ≈ $/hour |
|---|---|---|
| EKS control plane | Terraform | 0.100 |
| 2 × c7i-flex.large worker nodes (Free-Tier-eligible) | Terraform (node group) | 0.182 |
| NAT gateway + its Elastic IP | Terraform | 0.051 (+ $0.046/GB processed) |
| Network Load Balancer + 2 public IPv4 | AWS LB Controller (Helm) | ~0.034 |
| Nagios t3.small + public IPv4 | Terraform | 0.027 |
| EBS gp3 60 GB (2 node disks + Nagios) | Terraform | 0.007 |
| ECR storage (< 1 GB) | Terraform + pushes | ~0.0001 |
| **Total** | | **≈ 0.41 / hour ≈ $9.70 / day** |

Free: VPC, subnets, route tables, internet gateway, security groups, IAM roles/policies, OIDC provider.

## Stop / destroy (after the demonstration; owner approval required)

Order matters: the NLB is created by Kubernetes, not Terraform. If the cluster is destroyed first, the NLB
(and its security groups) stays behind, keeps charging, and blocks deletion of the VPC.

```bash
# 0. (public proxy) nothing extra: the 4 SG rules and the Nagios EC2 are deleted by terraform destroy below
# 1. Delete the load balancer by removing the ingress controller, then wait until it is gone
helm uninstall nginx-ingress -n nginx-ingress
aws elbv2 describe-load-balancers --profile mandi --region eu-north-1 --query 'LoadBalancers[].LoadBalancerName'   # until []
# 2. Remove the remaining Helm releases (optional; destroying the cluster removes them anyway)
helm uninstall monitoring -n monitoring
helm uninstall aws-load-balancer-controller -n kube-system
# 3. Destroy everything Terraform created (shows the plan and asks "yes")
terraform -chdir=terraform destroy
# 4. Verify nothing billable is left
aws eks list-clusters --profile mandi --region eu-north-1
aws ec2 describe-instances --profile mandi --region eu-north-1 --filters Name=instance-state-name,Values=running,pending,stopped --query 'Reservations[].Instances[].InstanceId'
aws ec2 describe-nat-gateways --profile mandi --region eu-north-1 --query 'NatGateways[?State!=`deleted`].NatGatewayId'
aws ec2 describe-addresses --profile mandi --region eu-north-1 --query 'Addresses[].PublicIp'
aws elbv2 describe-load-balancers --profile mandi --region eu-north-1 --query 'LoadBalancers[].LoadBalancerArn'
aws ec2 describe-volumes --profile mandi --region eu-north-1 --query 'Volumes[].VolumeId'
```

To deploy again later, repeat sections 1–6 (about 30 minutes in total).
