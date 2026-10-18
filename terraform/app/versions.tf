terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.69"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.8"
    }
  }

  # State lives in the bootstrap bucket, named after the account: deploy/deploy.sh passes
  # `bucket` to init, so the account id isn't written into the code.
  backend "s3" {
    key          = "app/terraform.tfstate"
    encrypt      = true
    use_lockfile = true # S3-native locking: no DynamoDB table
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { app = var.name, stack = "app", managed_by = "terraform" }
  }
}

# CloudFront's certificate must be in us-east-1, whatever region the rest is in.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
  default_tags {
    tags = { app = var.name, stack = "app", managed_by = "terraform" }
  }
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
