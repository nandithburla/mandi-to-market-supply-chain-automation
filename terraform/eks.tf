# =====================================================================================================
# eks.tf: the Kubernetes cluster
# -----------------------------------------------------------------------------------------------------
# WHAT: 1. the EKS cluster = Kubernetes control plane (API server, etcd, scheduler) run and patched by AWS
#       2. a managed node group = 2 EC2 worker nodes (c7i-flex.large) where our pods actually run
#       3. the EKS Pod Identity add-on + association that gives the load balancer controller its IAM role
#       4. access entries = which IAM identities may use kubectl, and with which rights
# WHY:  EKS removes the hardest part of Kubernetes (running the masters). A MANAGED node group lets AWS
#       create, update and replace the worker EC2 instances for us (approved architecture).
# HOW:  nodes sit in the private subnets (networking.tf), use the node role (iam.tf) and pull images
#       from ECR (ecr.tf). kubectl reaches the API server through its public, IAM-authenticated endpoint.
#
# Cost notes (eu-north-1): control plane $0.10/h; each c7i-flex.large $0.0908/h.
#   - No control-plane CloudWatch logging (would add log ingestion charges).
#   - No customer KMS key ($1/month): Kubernetes Secrets are still encrypted at rest by EKS with an
#     AWS-owned key (EKS default since 2023).
#   - upgrade_policy STANDARD: the cluster never moves into "extended support" (6x price, $0.60/h).
# =====================================================================================================

resource "aws_eks_cluster" "main" {
  name     = local.cluster_name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.eks_cluster.arn

  vpc_config {
    # The control plane places its network interfaces in the private subnets (it talks to the nodes there).
    subnet_ids = aws_subnet.private[*].id

    # D14: the API endpoint is reachable from the internet but EVERY request must be signed with valid IAM
    # credentials (kubectl from WSL and GitHub-hosted runners both need it; runners have changing IPs).
    endpoint_public_access = true
    # Nodes reach the API server privately inside the VPC (does not go through NAT).
    endpoint_private_access = true
  }

  # Authentication through EKS access entries (IAM-based), not the old aws-auth ConfigMap.
  access_config {
    authentication_mode = "API"
    # The IAM identity that creates the cluster (mandi-admin) becomes cluster administrator.
    bootstrap_cluster_creator_admin_permissions = true
  }

  # Never enter paid extended support; AWS upgrades the version at the end of standard support instead.
  upgrade_policy {
    support_type = "STANDARD"
  }

  tags = { Name = local.cluster_name }

  # The role's permissions must exist before EKS uses the role (and still exist while EKS is deleted).
  depends_on = [aws_iam_role_policy_attachment.eks_cluster_policy]
}

# ---------- Worker nodes ----------
resource "aws_eks_node_group" "main" {
  cluster_name    = aws_eks_cluster.main.name
  node_group_name = "${local.name_prefix}-nodes"
  node_role_arn   = aws_iam_role.eks_node.arn
  subnet_ids      = aws_subnet.private[*].id # private only: nodes get no public IPs

  ami_type       = "AL2023_x86_64_STANDARD" # Amazon Linux 2023 EKS-optimised image matching the cluster version
  capacity_type  = "ON_DEMAND"
  instance_types = [var.node_instance_type]
  disk_size      = var.node_disk_size_gb

  scaling_config {
    desired_size = var.node_desired_count
    min_size     = 1
    max_size     = var.node_desired_count
  }

  # During a node update AWS replaces one node at a time (needs 2 spare vCPUs: quota 8 = 4 nodes + 2 Nagios + 2).
  update_config {
    max_unavailable = 1
  }

  labels = { project = var.project_name }

  # Nodes need their IAM permissions to join the cluster (and to leave cleanly on destroy).
  depends_on = [aws_iam_role_policy_attachment.eks_node_policies]
}

# ---------- Pod Identity: IAM role for exactly one pod (the AWS Load Balancer Controller) ----------

# Agent (DaemonSet on every node) that hands out the role credentials to the right pod.
resource "aws_eks_addon" "pod_identity_agent" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "eks-pod-identity-agent"
  depends_on   = [aws_eks_node_group.main] # a DaemonSet needs nodes to run on
}

resource "aws_eks_pod_identity_association" "lb_controller" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "kube-system"
  service_account = "aws-load-balancer-controller" # must match kubernetes/helm-values/aws-load-balancer-controller-values.yml
  role_arn        = aws_iam_role.lb_controller.arn
}

# ---------- Access entry: GitHub Actions may deploy ONLY into namespace "mandi" ----------
resource "aws_eks_access_entry" "github_actions" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_iam_role.github_actions_deploy.arn
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "github_actions_edit_app_namespace" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_iam_role.github_actions_deploy.arn
  # AmazonEKSEditPolicy = create/update Deployments, Services, ... but not RBAC or cluster-wide objects
  policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSEditPolicy"

  access_scope {
    type       = "namespace"
    namespaces = [local.app_namespace]
  }

  depends_on = [aws_eks_access_entry.github_actions]
}
