# =====================================================================================================
# ecr.tf: private image registry (Amazon ECR)
# -----------------------------------------------------------------------------------------------------
# WHAT: two private repositories, mandi-frontend and mandi-backend (approved names).
# WHY:  EKS nodes pull images from here inside AWS (fast, private, IAM-controlled). Docker Hub would make
#       the images public or need registry passwords.
# HOW:  images are built from docker/*.Dockerfile, tagged with the git commit (e.g. mandi-backend:8b8b8b7),
#       pushed from WSL (first deployment) or by GitHub Actions; the Deployments in kubernetes/ reference them.
# Cost: $0.10 per GB-month of storage (our two images are < 0.5 GB compressed).
# =====================================================================================================

resource "aws_ecr_repository" "app" {
  for_each = toset(local.ecr_repositories)
  name     = each.value

  # IMMUTABLE: a tag such as :8b8b8b7 can never be overwritten, so every running pod can be traced to
  # exactly one commit, and a rollback really returns to the old image.
  image_tag_mutability = "IMMUTABLE"

  # Basic vulnerability scan of every pushed image (free with basic scanning).
  image_scanning_configuration {
    scan_on_push = true
  }

  # Allows `terraform destroy` to delete the repository even if it still contains images
  # (cleanup after the demo; images can always be rebuilt from git).
  force_delete = true

  tags = { Name = each.value }
}

# Keep only the 10 newest images per repository so storage cost cannot grow without limit.
resource "aws_ecr_lifecycle_policy" "keep_last_10" {
  for_each   = aws_ecr_repository.app
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep only the 10 most recent images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}
