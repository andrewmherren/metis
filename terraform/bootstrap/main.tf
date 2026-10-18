# Run once per AWS account, from your machine, before anything else: the bucket that holds
# terraform/app's state (TECH_SPEC D41) and the role GitHub Actions deploys with (D43). Its
# own state is local (terraform.tfstate here, gitignored): it manages only these, so losing
# it costs a few `import`s, nothing more.
#
#   docker compose run --rm -w /work/terraform/bootstrap terraform init
#   docker compose run --rm -w /work/terraform/bootstrap terraform apply

terraform {
  required_version = ">= 1.10" # S3-native state locking
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.69"
    }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
  default     = "teacher"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { app = var.name, stack = "bootstrap", managed_by = "terraform" }
  }
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "state" {
  # Bucket names are global: the account id keeps this one unique.
  bucket = "${var.name}-tfstate-${data.aws_caller_identity.current.account_id}"
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled" # every state ever written can be recovered
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}

# The state holds secrets (generated passwords), so only TLS connections are allowed.
resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "TLSOnly"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# --- GitHub Actions deploys (TECH_SPEC D43) ---
# The Deploy workflow signs in to AWS with GitHub's OIDC token: no AWS keys are stored in
# GitHub. Only runs on this repository's main branch may take the role.

variable "github_repository" {
  description = "owner/name of the repository whose Deploy workflow may deploy."
  type        = string
  default     = "andrewmherren/teacher"
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "deploy" {
  name = "${var.name}-deploy"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:ref:refs/heads/main"
        }
      }
    }]
  })
  max_session_duration = 7200 # a first deploy waits on certificates and CloudFront
}

# Terraform creates IAM roles, users and policies of its own (terraform/app), so a narrower
# policy would be most of AdministratorAccess anyway. What limits this role is who can take
# it: a run of this repository's workflow on main, started by someone with write access.
resource "aws_iam_role_policy_attachment" "deploy" {
  role       = aws_iam_role.deploy.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}

output "deploy_role" {
  description = "The role the Deploy workflow assumes (built from the AWS_ACCOUNT_ID secret)."
  value       = aws_iam_role.deploy.arn
}
