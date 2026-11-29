# =====================================================================================================
# provider.tf: which Terraform version and which cloud provider this project uses
# -----------------------------------------------------------------------------------------------------
# WHAT: pins Terraform itself and the official AWS provider plugin, and tells the provider which AWS
#       account profile and region to use.
# WHY:  pinning versions makes every `terraform init` download the same plugin, so a plan made today
#       behaves the same next week (the exact build is recorded in .terraform.lock.hcl, which is committed).
# HOW:  every other .tf file in this folder creates AWS resources through this provider.
# =====================================================================================================

terraform {
  # Terraform CLI installed in WSL is 1.17.x; anything older may not understand this code.
  required_version = ">= 1.17.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74" # 6.74 or newer 6.x; never jumps to 7.x without us changing this line
    }
  }

  # STATE: no "backend" block, so Terraform keeps its state in terraform/terraform.tfstate on this laptop.
  # This is the approved arrangement (project rule 9). The state file is git-ignored because it can
  # contain sensitive values. A remote S3 backend needs a separate approval.
}

provider "aws" {
  # Region and CLI profile come from variables.tf; the profile "mandi" is the IAM user mandi-admin
  # signed in with `aws login` (short-lived credentials, no access keys stored anywhere).
  region  = var.aws_region
  profile = var.aws_profile

  # Safety net: Terraform refuses to run against any other AWS account (e.g. an old account).
  allowed_account_ids = [var.aws_account_id]

  # These tags are added to EVERY resource Terraform creates, so the AWS console and the bill can
  # show exactly what belongs to this project, and leftovers are easy to find before cleanup.
  default_tags {
    tags = {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "Terraform"
      Owner       = "nandithburla"
    }
  }
}
