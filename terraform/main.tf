# =====================================================================================================
# main.tf: shared names used by all the other files
# -----------------------------------------------------------------------------------------------------
# WHAT: builds the common names once (e.g. "mandi-eks", "mandi-vpc") so every file uses the same ones.
# WHY:  consistent, descriptive names make the AWS console readable and the viva explanation simple.
# HOW:  files refer to local.cluster_name, local.name_prefix, ... instead of repeating strings.
#
# File map (one topic per file):
#   networking.tf       VPC, subnets, internet gateway, NAT gateway, route tables
#   security-groups.tf  firewalls: Nagios server, and what Nagios may reach on the EKS nodes
#   iam.tf              roles/policies: EKS cluster, worker nodes, load balancer controller, GitHub Actions
#   eks.tf              EKS cluster (control plane), managed node group (workers), add-ons, access entries
#   ecr.tf              image repositories mandi-frontend and mandi-backend
#   nagios-server.tf    the separate Nagios EC2 server (configured later by Ansible)
#   outputs.tf          values printed after apply (cluster name, ECR URLs, Nagios IP, role ARNs)
# =====================================================================================================

locals {
  name_prefix  = "${var.project_name}-${var.environment}" # e.g. mandi-demo
  cluster_name = "${var.project_name}-eks"                # EKS cluster name: mandi-eks

  # Names of the two image repositories (approved 2026-11-27). The CI/CD workflow pushes here.
  ecr_repositories = ["mandi-frontend", "mandi-backend"]

  # Kubernetes namespace of the application (kubernetes/namespace.yml). GitHub Actions may deploy only here.
  app_namespace = "mandi"
}

# Current account details, used to build ARNs in IAM policies without hard-coding the account number twice.
data "aws_caller_identity" "current" {}
