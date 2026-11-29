# =====================================================================================================
# variables.tf: every input the infrastructure needs, in one place
# -----------------------------------------------------------------------------------------------------
# WHAT: declares the settings that may differ between deployments (region, sizes, your IP, ...).
# WHY:  no value is hard-coded inside the resource files; the real values for this deployment live in
#       terraform.tfvars (git-ignored), and terraform.tfvars.example shows the format.
# HOW:  other files read these with var.<name>. Defaults are the approved values (decisions D7, D11, D20).
# =====================================================================================================

# ---------- Account and naming ----------

variable "aws_region" {
  description = "AWS region for all resources (D7 approved: Europe/Stockholm)."
  type        = string
  default     = "eu-north-1"
}

variable "aws_profile" {
  description = "AWS CLI profile in WSL that Terraform uses (IAM user mandi-admin via `aws login`)."
  type        = string
  default     = "mandi"
}

variable "aws_account_id" {
  description = "The only AWS account Terraform may touch (the new account). Guards against old accounts."
  type        = string
  default     = "889038136425"
}

variable "project_name" {
  description = "Short name used as a prefix in every resource name and in the Project tag."
  type        = string
  default     = "mandi"
}

variable "environment" {
  description = "Environment label used in tags."
  type        = string
  default     = "demo"
}

# ---------- Networking ----------

variable "vpc_cidr" {
  description = "Private IP range of the whole VPC (65,536 addresses)."
  type        = string
  default     = "10.20.0.0/16"
}

variable "availability_zones" {
  description = "Two Availability Zones (separate data centres). EKS requires subnets in at least two."
  type        = list(string)
  default     = ["eu-north-1a", "eu-north-1b"]
}

variable "public_subnet_cidrs" {
  description = "One public subnet per AZ: load balancer, NAT gateway and the Nagios server live here."
  type        = list(string)
  default     = ["10.20.0.0/24", "10.20.1.0/24"]
}

variable "private_subnet_cidrs" {
  description = "One private subnet per AZ: EKS worker nodes and pods live here (no public IPs)."
  type        = list(string)
  default     = ["10.20.10.0/24", "10.20.11.0/24"]
}

variable "admin_cidr" {
  description = "Your public IP as a /32 (e.g. 203.0.113.7/32). Only this address may reach SSH and the Nagios web UI. Set it in terraform.tfvars."
  type        = string

  validation {
    condition     = can(cidrhost(var.admin_cidr, 0)) && var.admin_cidr != "0.0.0.0/0"
    error_message = "admin_cidr must be a valid CIDR and must not be 0.0.0.0/0 (that would open SSH to the whole internet)."
  }
}

# ---------- EKS ----------

variable "kubernetes_version" {
  description = "EKS Kubernetes version (D11 approved: 1.37, in standard support until 2027-12-01)."
  type        = string
  default     = "1.37"
}

variable "node_instance_type" {
  # D20 (updated 2026-11-29): the AWS Free account plan refused t3.medium ("not eligible for Free Tier"),
  # so the owner approved c7i-flex.large: Free-Tier-eligible, 2 vCPU, 4 GiB (same as t3.medium),
  # up to 29 pods per node, $0.091/h in eu-north-1.
  description = "EC2 type of the worker nodes (must be Free-Tier-eligible while the account is on the Free plan)."
  type        = string
  default     = "c7i-flex.large"
}

variable "node_desired_count" {
  description = "How many worker nodes run normally (2 = the app keeps running if one node fails)."
  type        = number
  default     = 2
}

variable "node_disk_size_gb" {
  description = "Root disk of each worker node in GB (container images + Prometheus data)."
  type        = number
  default     = 20
}

variable "ingress_http_nodeport" {
  description = "Fixed NodePort of the NGINX Ingress Controller's HTTP port on every worker node (pinned in kubernetes/helm-values/nginx-ingress-values.yml). The Apache reverse proxy on the Nagios server sends public traffic here."
  type        = number
  default     = 31218
}

# ---------- Nagios server ----------

variable "nagios_instance_type" {
  description = "EC2 type of the separate Nagios monitoring server (t3.small = 2 vCPU, 2 GiB)."
  type        = string
  default     = "t3.small"
}

variable "nagios_ssh_public_key_path" {
  description = "Path to YOUR SSH public key in WSL. Only the public half is uploaded; the private key never leaves the laptop."
  type        = string
  default     = "~/.ssh/mandi-nagios.pub"
}

# ---------- GitHub Actions (CI/CD) ----------

variable "github_repository" {
  description = "owner/name of the GitHub repository allowed to deploy through OIDC."
  type        = string
  default     = "nandithburla/mandi-to-market-supply-chain-automation"
}

variable "github_deploy_branch" {
  description = "Only workflow runs on this branch may assume the deploy role."
  type        = string
  default     = "main"
}

# GitHub sends this repository's OIDC identity in the "immutable subject" format, which includes the
# numeric owner and repository IDs (seen in CloudTrail on 2026-11-29):
#   repo:nandithburla@150075721/mandi-to-market-supply-chain-automation@1472211529:ref:refs/heads/main
# IDs never change, so a deleted-and-recreated repository with the same name cannot use the role.
# Read them with: gh api repos/<owner>/<repo>/actions/oidc/customization/sub
variable "github_owner_id" {
  description = "Numeric GitHub account ID of the repository owner (part of the OIDC subject)."
  type        = string
  default     = "150075721"
}

variable "github_repository_id" {
  description = "Numeric GitHub repository ID (part of the OIDC subject)."
  type        = string
  default     = "1472211529"
}
