# Images built by deploy/deploy.sh: the API and the proxy. Tags are git commits and never
# change once pushed, so a task definition always means one exact build.

resource "aws_ecr_repository" "image" {
  for_each             = toset(["api", "proxy", "backup"]) # backup: backups.tf
  name                 = "${var.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  image_scanning_configuration {
    scan_on_push = true # basic scanning: free
  }
}

# The newest three pushes: the one deployed and two to roll back to. An older commit deployed
# again is just rebuilt (deploy/deploy.sh). ECR applies this within a day, not at push.
resource "aws_ecr_lifecycle_policy" "image" {
  for_each   = aws_ecr_repository.image
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the deployed build and the two before it"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 3 }
      action       = { type = "expire" }
    }]
  })
}
