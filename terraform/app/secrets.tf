# Secrets the app needs, generated here and kept in SSM Parameter Store (SecureString,
# standard tier: free). ECS hands them to the containers as environment variables at start;
# they never appear in a task definition. Terraform's state holds them too, which is why the
# state bucket is private, encrypted and TLS-only (terraform/bootstrap).
#
# Not here: the model's API key. The admin enters it in the dashboard, where it's stored
# encrypted under SECRETS_KEY (TECH_SPEC D42).

resource "random_password" "postgres" {
  length  = 32
  special = false # it goes in a URL
}

resource "random_password" "secrets_key" {
  length = 48
}

resource "random_password" "origin" {
  length  = 40
  special = false # a header value
}

locals {
  parameters = {
    postgres_password = random_password.postgres.result
    database_url      = "postgresql+psycopg://app:${random_password.postgres.result}@127.0.0.1:5432/app"
    secrets_key       = random_password.secrets_key.result
    origin_secret     = random_password.origin.result
    internal_secret   = random_password.internal.result # the sign-up check (sign_up.tf)
    smtp_username     = aws_iam_access_key.smtp.id
    smtp_password     = aws_iam_access_key.smtp.ses_smtp_password_v4
  }
}

resource "aws_ssm_parameter" "secret" {
  for_each = local.parameters
  name     = "/${var.name}/${each.key}"
  type     = "SecureString"
  value    = each.value
}

# Written by deploy/deploy.sh, read here: which image tag the services run. Not managed by
# Terraform, so a plain `terraform apply` keeps whatever was last deployed.
data "aws_ssm_parameter" "image_tag" {
  name = "/${var.name}/deploy/image_tag"
}
