# Run once per AWS account, from your machine, before anything else: the bucket that holds
# terraform/app's state (TECH_SPEC D41) and the roles GitHub Actions plans and deploys with
# (D43, D44). Its own state is local (in this folder, gitignored): it manages only these, so
# losing it costs a few `import`s, nothing more. Changes to these roles are made here, from
# your machine: the deploy role can't change them (its boundary).
#
#   docker compose run --rm -w /work/terraform/bootstrap terraform init
#   docker compose run --rm -w /work/terraform/bootstrap terraform apply

terraform {
  required_version = ">= 1.10" # S3-native state locking
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.70"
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

# --- GitHub Actions (TECH_SPEC D43, D44) ---
# The workflows sign in to AWS with GitHub's OIDC token: no AWS keys are stored in GitHub.
#
# Two roles, each trusted for one workflow file on main (review S16, S17):
# - teacher-plan, for plan.yml: reads everything, *including every secret* (the state and the
#   SecureString parameters, which a plan refreshes), and changes nothing but Terraform's
#   lock. "Read-only" isn't "harmless": never let anything less trusted than a run on main,
#   such as a pull request's preview, assume it (review S31).
# - teacher-deploy, for deploy.yml: changes things, inside a permissions boundary.
#
# The trust names the workflow file, which GitHub only puts in the token's subject once the
# repository's OIDC subject template includes job_workflow_ref (a one-time setting:
# docs/cloud, first deployment step 3). Without it, nothing can assume either role.

variable "github_repository" {
  description = "owner/name of the repository whose workflows may plan and deploy."
  type        = string
  default     = "andrewmherren/metis"
}

# GitHub names the repository in the token's subject with its owner's and its own numeric
# ids, so a deleted and re-created repository (or a renamed account) with the same name
# can't take these roles. The ids aren't secret; the failed sign-in in CloudTrail shows them.
variable "github_repository_ids" {
  description = "The repository as GitHub's OIDC subject names it: owner@<id>/name@<id>."
  type        = string
  # The repository's id: gh api repos/andrewmherren/metis --jq .id
  default = "andrewmherren@9617845/metis@REPLACE_WITH_REPOSITORY_ID"
}

locals {
  # repo:<owner@id/name@id>:ref:refs/heads/main:job_workflow_ref:<owner/name>/.github/workflows/<file>@refs/heads/main
  workflow_subject = {
    for file in ["plan.yml", "deploy.yml"] : file =>
    "repo:${var.github_repository_ids}:ref:refs/heads/main:job_workflow_ref:${var.github_repository}/.github/workflows/${file}@refs/heads/main"
  }
  state_bucket_arn = aws_s3_bucket.state.arn
  # Built from its name: the boundary names itself in its own conditions.
  deploy_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.name}-deploy-boundary"
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "trust" {
  for_each = local.workflow_subject
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [each.value]
    }
  }
}

# --- plan: read only ---

resource "aws_iam_role" "plan" {
  name                 = "${var.name}-plan"
  assume_role_policy   = data.aws_iam_policy_document.trust["plan.yml"].json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "plan_read" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

# Planning reads the state and takes its lock, and reads the SecureString parameters
# Terraform manages (so a plan can see whether they changed).
resource "aws_iam_role_policy" "plan_state" {
  name = "state-and-parameters"
  role = aws_iam_role.plan.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${local.state_bucket_arn}/app/terraform.tfstate.tflock"
      },
      {
        Effect    = "Allow"
        Action    = ["kms:Decrypt"]
        Resource  = "*"
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${var.region}.amazonaws.com" } }
      },
    ]
  })
}

# --- deploy: changes things, within a boundary ---

resource "aws_iam_role" "deploy" {
  name                 = "${var.name}-deploy"
  assume_role_policy   = data.aws_iam_policy_document.trust["deploy.yml"].json
  max_session_duration = 7200 # a first deploy waits on certificates and CloudFront
  permissions_boundary = aws_iam_policy.deploy_boundary.arn
}

# Terraform creates IAM roles, users and policies of its own (terraform/app), so the role's
# policy is AdministratorAccess. The boundary takes back what the app never needs, and what
# would let a stolen deploy run outlast itself or hide (review S16). A boundary isn't passed
# on to the roles and users its holder creates, so it makes them carry it too (pentest S29):
# otherwise a run could leave behind an unbounded admin role trusted by another account.
resource "aws_iam_role_policy_attachment" "deploy" {
  role       = aws_iam_role.deploy.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}

resource "aws_iam_policy" "deploy_boundary" {
  name        = "${var.name}-deploy-boundary"
  description = "The most the deploy role may ever do"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Sid = "Everything", Effect = "Allow", Action = "*", Resource = "*" },
      {
        Sid      = "NotTheOrganizationOrAccount"
        Effect   = "Deny"
        Action   = ["organizations:*", "account:*", "billing:*", "iam:CreateAccountAlias", "iam:DeleteAccountAlias"]
        Resource = "*"
      },
      {
        Sid    = "OnlyTheAppsUsersAndKeys"
        Effect = "Deny"
        Action = [
          "iam:CreateUser", "iam:CreateAccessKey", "iam:UpdateAccessKey",
          "iam:CreateLoginProfile", "iam:UpdateLoginProfile",
          "iam:AttachUserPolicy", "iam:PutUserPolicy", "iam:AddUserToGroup",
        ]
        NotResource = "arn:aws:iam::*:user/${var.name}-*"
      },
      {
        Sid    = "WhatItMakesIsBoundedToo"
        Effect = "Deny"
        Action = [
          "iam:CreateRole", "iam:CreateUser",
          "iam:PutRolePermissionsBoundary", "iam:PutUserPermissionsBoundary",
        ]
        Resource  = "*"
        Condition = { StringNotEquals = { "iam:PermissionsBoundary" = local.deploy_boundary_arn } }
      },
      {
        Sid      = "BoundariesStay"
        Effect   = "Deny"
        Action   = ["iam:DeleteRolePermissionsBoundary", "iam:DeleteUserPermissionsBoundary"]
        Resource = "*"
      },
      {
        Sid      = "NoReadyMadeAdminPolicies"
        Effect   = "Deny"
        Action   = ["iam:AttachRolePolicy", "iam:AttachUserPolicy", "iam:AttachGroupPolicy"]
        Resource = "*"
        Condition = {
          ArnLike = {
            "iam:PolicyARN" = [
              "arn:aws:iam::aws:policy/AdministratorAccess",
              "arn:aws:iam::aws:policy/PowerUserAccess",
              "arn:aws:iam::aws:policy/IAMFullAccess",
            ]
          }
        }
      },
      {
        Sid    = "NotTheseRolesOrThisBoundary"
        Effect = "Deny"
        Action = [
          "iam:UpdateAssumeRolePolicy", "iam:AttachRolePolicy", "iam:DetachRolePolicy",
          "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:DeleteRole",
          "iam:PutRolePermissionsBoundary",
        ]
        Resource = [
          "arn:aws:iam::*:role/${var.name}-deploy",
          "arn:aws:iam::*:role/${var.name}-plan",
        ]
      },
      {
        Sid    = "NotTheBoundaryOrTheTrust"
        Effect = "Deny"
        Action = [
          "iam:CreatePolicyVersion", "iam:DeletePolicy", "iam:DeletePolicyVersion",
          "iam:SetDefaultPolicyVersion",
        ]
        Resource = "arn:aws:iam::*:policy/${var.name}-deploy-boundary"
      },
      {
        Sid      = "NotTheGitHubTrust"
        Effect   = "Deny"
        Action   = ["iam:*OpenIDConnectProvider*"]
        Resource = "*"
      },
      {
        Sid      = "KeepTheRecord"
        Effect   = "Deny"
        Action   = ["cloudtrail:StopLogging", "cloudtrail:DeleteTrail", "cloudtrail:PutEventSelectors", "guardduty:DeleteDetector"]
        Resource = "*"
      },
      {
        Sid      = "KeepTheStateHistory"
        Effect   = "Deny"
        Action   = ["s3:DeleteBucket", "s3:PutBucketVersioning", "s3:PutLifecycleConfiguration", "s3:DeleteObjectVersion"]
        Resource = [local.state_bucket_arn, "${local.state_bucket_arn}/*"]
      },
    ]
  })
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}

output "roles" {
  description = "The roles the Plan and Deploy workflows assume (built from the AWS_ACCOUNT_ID secret)."
  value       = { plan = aws_iam_role.plan.arn, deploy = aws_iam_role.deploy.arn }
}
