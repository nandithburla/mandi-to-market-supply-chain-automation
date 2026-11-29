# =====================================================================================================
# outputs.tf: values printed after `terraform apply` (read again any time with `terraform output`)
# -----------------------------------------------------------------------------------------------------
# WHAT/WHY: the next tools need these values: kubectl (cluster name), docker push (ECR URLs),
#           Ansible (Nagios IP), Helm (VPC id, controller role), GitHub Actions (deploy role ARN).
# None of them are secrets.
# =====================================================================================================

output "aws_region" {
  description = "Region of all resources."
  value       = var.aws_region
}

output "vpc_id" {
  description = "VPC id (the AWS Load Balancer Controller Helm values need it)."
  value       = aws_vpc.main.id
}

output "eks_cluster_name" {
  description = "EKS cluster name."
  value       = aws_eks_cluster.main.name
}

output "eks_cluster_version" {
  description = "Kubernetes version actually running."
  value       = aws_eks_cluster.main.version
}

output "eks_cluster_endpoint" {
  description = "Kubernetes API server URL (IAM authentication required)."
  value       = aws_eks_cluster.main.endpoint
}

output "kubeconfig_command" {
  description = "Run this in WSL to point kubectl at the new cluster."
  value       = "aws eks update-kubeconfig --name ${aws_eks_cluster.main.name} --region ${var.aws_region} --profile ${var.aws_profile} --alias ${aws_eks_cluster.main.name}"
}

output "ecr_repository_urls" {
  description = "Where docker push sends the images."
  value       = { for name, repo in aws_ecr_repository.app : name => repo.repository_url }
}

output "nagios_public_ip" {
  description = "Public IP of the Nagios server (SSH for Ansible, http://<ip>/nagios4 for the web UI)."
  value       = aws_instance.nagios.public_ip
}

output "nagios_private_ip" {
  description = "Private IP of the Nagios server inside the VPC."
  value       = aws_instance.nagios.private_ip
}

output "github_actions_role_arn" {
  description = "Put this ARN into the GitHub repository variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.github_actions_deploy.arn
}

output "nat_gateway_public_ip" {
  description = "Outbound public IP of the worker nodes (all traffic leaving the private subnets)."
  value       = aws_eip.nat.public_ip
}
