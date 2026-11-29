# =====================================================================================================
# iam.tf: who is allowed to do what (IAM roles and policies)
# -----------------------------------------------------------------------------------------------------
# WHAT: four roles, each with only the permissions its job needs.
#   1. mandi-demo-eks-cluster-role   : used by the EKS control plane (AWS-managed Kubernetes masters)
#   2. mandi-demo-eks-node-role      : used by the worker node EC2 instances
#   3. mandi-demo-lb-controller-role : used by ONE pod, the AWS Load Balancer Controller (via EKS Pod Identity)
#   4. mandi-demo-github-actions-deploy : assumed by GitHub Actions through OIDC (no stored AWS keys)
# WHY:  a role is an identity without a password or keys. AWS services (and GitHub) "assume" it and get
#       short-lived credentials automatically. Least privilege: each role can do its own job and nothing else.
# HOW:  a role = trust policy (WHO may assume it) + permission policies (WHAT it may do).
# =====================================================================================================

# ---------- 1. EKS cluster role ----------
# Trust: only the EKS service may assume it. Permission: the AWS-managed EKS cluster policy, which lets the
# control plane manage network interfaces, load balancer integration, etc. inside our VPC.
resource "aws_iam_role" "eks_cluster" {
  name = "${local.name_prefix}-eks-cluster-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })
}

resource "aws_iam_role_policy_attachment" "eks_cluster_policy" {
  role       = aws_iam_role.eks_cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

# ---------- 2. Worker node role ----------
# Trust: EC2 instances. Permissions (all AWS-managed, the documented minimum for EKS nodes):
#   - AmazonEKSWorkerNodePolicy        : node joins the cluster and reports its status
#   - AmazonEKS_CNI_Policy             : the VPC CNI gives every pod a real VPC IP address
#   - AmazonEC2ContainerRegistryPullOnly: pull images from ECR, cannot push or delete (read-only)
resource "aws_iam_role" "eks_node" {
  name = "${local.name_prefix}-eks-node-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "eks_node_policies" {
  for_each = toset([
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPullOnly",
  ])
  role       = aws_iam_role.eks_node.name
  policy_arn = each.value
}

# ---------- 3. AWS Load Balancer Controller role (D3) ----------
# The controller runs as a pod in kube-system. When the NGINX Ingress Controller asks for a Service of type
# LoadBalancer, this controller creates the Network Load Balancer, target groups and security group rules.
# Trust: EKS Pod Identity (pods.eks.amazonaws.com); the association in eks.tf binds the role to exactly one
#        Kubernetes service account: kube-system/aws-load-balancer-controller. No other pod can use it.
# Permissions: the official policy published with controller v3.7.0 (file in terraform/policies/,
#        unchanged from the upstream project; it only covers ELB, EC2 security groups/describe, ACM, WAF, Shield).
resource "aws_iam_role" "lb_controller" {
  name = "${local.name_prefix}-lb-controller-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })
}

resource "aws_iam_policy" "lb_controller" {
  name        = "${local.name_prefix}-lb-controller-policy"
  description = "Official AWS Load Balancer Controller v3.7.0 policy"
  policy      = file("${path.module}/policies/aws-load-balancer-controller-iam-policy.json")
}

resource "aws_iam_role_policy_attachment" "lb_controller" {
  role       = aws_iam_role.lb_controller.name
  policy_arn = aws_iam_policy.lb_controller.arn
}

# ---------- 4. GitHub Actions deploy role (OIDC) ----------
# OIDC = GitHub signs a short-lived token for each workflow run; AWS checks the signature and, if the token
# says "repo nandithburla/mandi-to-market-supply-chain-automation, branch main", hands out temporary
# credentials for this role (valid ~1 hour). No AWS access keys are ever stored in GitHub.

# Registers GitHub as a trusted identity provider in this AWS account (one per account).
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "github_actions_deploy" {
  name                 = "${local.name_prefix}-github-actions-deploy"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          # the token must be meant for AWS STS ...
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          # ... and come from THIS repository's main branch only (forks and other branches are refused).
          # Immutable-subject format: owner@ownerID/repo@repoID (see variables.tf github_owner_id).
          "token.actions.githubusercontent.com:sub" = format("repo:%s@%s/%s@%s:ref:refs/heads/%s",
            split("/", var.github_repository)[0], var.github_owner_id,
          split("/", var.github_repository)[1], var.github_repository_id, var.github_deploy_branch)
        }
      }
    }]
  })
}

# What the pipeline may do in AWS: log in to ECR, push to the two project repositories, and look up
# the EKS cluster (to build a kubeconfig). Changing Kubernetes objects is controlled separately by the
# EKS access entry in eks.tf (edit rights in namespace "mandi" only).
resource "aws_iam_role_policy" "github_actions_deploy" {
  name = "ecr-push-and-eks-describe"
  role = aws_iam_role.github_actions_deploy.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EcrLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken" # this action cannot be limited to a repository
        Resource = "*"
      },
      {
        Sid    = "PushProjectImages"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
          "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:DescribeImages",
        ]
        Resource = [for repo in aws_ecr_repository.app : repo.arn]
      },
      {
        Sid      = "FindCluster"
        Effect   = "Allow"
        Action   = "eks:DescribeCluster"
        Resource = aws_eks_cluster.main.arn
      },
    ]
  })
}
