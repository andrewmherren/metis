# Three ECS services on the one server (TECH_SPEC D41), all in the server's network (host
# mode) so they talk over loopback:
#
#   proxy  (Caddy)    :8443       the only thing reachable from outside (security group)
#   api    (FastAPI)  127.0.0.1:8000
#   db     (Postgres) 127.0.0.1:5432, data on the data disk
#
# Moving on later: the db service gives way to RDS (DATABASE_URL changes), and the api
# service moves to Fargate behind a load balancer. The image and task definition carry over.
#
# Each service runs one task. On a deploy the old task stops before the new one starts (a
# few seconds' gap): two can't share the host's ports, and two Postgres on one data folder
# would corrupt it.

# The legal documents' details: the repository's variables, or these (TECH_SPEC D67).
locals {
  legal = {
    privacy_email = coalesce(var.privacy_email, "privacy@liminalspark.com")
    legal_email   = coalesce(var.legal_email, "legal@liminalspark.com")
    governing_law = coalesce(var.governing_law, "Tennessee")
  }
}

locals {
  image_tag = nonsensitive(data.aws_ssm_parameter.image_tag.value)
  site_url  = "https://${var.domain}"
  logs      = { for s in ["api", "db", "proxy", "backup"] : s => "/${var.name}/${s}" }

  api_environment = {
    ENVIRONMENT         = "prod"
    APP_NAME            = var.app_name
    APP_URL             = local.site_url
    HOST                = "127.0.0.1"
    ALLOWED_HOSTS       = "${local.origin_domain},127.0.0.1" # CloudFront's Host; health checks
    CLIENT_ADDRESS_FROM = "cloudfront"
    COOKIE_SECURE       = "true"
    INVITE_ONLY         = "true" # until the admin says otherwise (dashboard > Settings)
    ADMIN_EMAIL         = var.admin_email
    SUPPORT_EMAIL       = var.support_email # empty: the app uses ADMIN_EMAIL
    LLM_PROVIDER        = "anthropic"       # the key is entered in the dashboard (D42)
    AUTH_PROVIDER       = "cognito"
    OIDC_ISSUER         = local.cognito_issuer
    OIDC_CLIENT_ID      = aws_cognito_user_pool_client.web.id
    OIDC_USERINFO_URL   = "${local.cognito_url}/oauth2/userInfo"
    OIDC_LOGOUT_URL     = "${local.cognito_url}/logout"
    OIDC_SIGN_IN_URL    = local.cognito_url
    SMTP_HOST           = "email-smtp.${data.aws_region.current.region}.amazonaws.com"
    SMTP_PORT           = "587"
    SMTP_STARTTLS       = "true"
    EMAIL_FROM          = "no-reply@${var.domain}"
    APP_VERSION         = local.image_tag # release markers on the engagement charts (D70)
    PRIVACY_EMAIL       = local.legal.privacy_email
    LEGAL_EMAIL         = local.legal.legal_email
    GOVERNING_LAW       = local.legal.governing_law
    # Layer 2 of the personal-info check (D62): runs only for learners with its flag.
    PERSONAL_INFO_DEEP_CHECK = "comprehend"
    AWS_REGION               = data.aws_region.current.region # where boto3 calls Comprehend
  }
}

resource "aws_ecs_cluster" "main" {
  name = var.name
  setting {
    name  = "containerInsights"
    value = "disabled" # about $3/month per service; turn on when there's traffic to watch
  }
}

resource "aws_cloudwatch_log_group" "service" {
  for_each          = local.logs
  name              = each.value
  retention_in_days = var.log_retention_days
}

# --- what ECS uses to start tasks: pull images, write logs, read the SSM secrets ---

resource "aws_iam_role" "task_execution" {
  name                 = "${var.name}-task-execution"
  permissions_boundary = local.deploy_boundary
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "task_execution" {
  role       = aws_iam_role.task_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "task_execution_secrets" {
  name = "read-secrets"
  role = aws_iam_role.task_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["ssm:GetParameters"]
        Resource = [for p in aws_ssm_parameter.secret : p.arn]
      },
      {
        Effect    = "Allow"
        Action    = ["kms:Decrypt"]
        Resource  = "*" # the AWS-managed aws/ssm key, only through SSM
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${data.aws_region.current.region}.amazonaws.com" } }
      },
    ]
  })
}

# --- task definitions ---

locals {
  log_options = {
    for s, group in local.logs : s => {
      logDriver = "awslogs"
      options = {
        awslogs-group         = group
        awslogs-region        = data.aws_region.current.region
        awslogs-stream-prefix = s
      }
    }
  }
}

resource "aws_ecs_task_definition" "db" {
  family                   = "${var.name}-db"
  network_mode             = "host"
  requires_compatibilities = ["EC2"]
  execution_role_arn       = aws_iam_role.task_execution.arn
  volume {
    name      = "data"
    host_path = "/data/postgres"
  }
  container_definitions = jsonencode([{
    name              = "db"
    user              = "70:70" # postgres, from the start: no root step (review S19)
    image             = "postgres:18.6-alpine@sha256:10a5c69a83035ab5239f5620d708520e8b28f5aa1f2b20143e6024532edadfb5"
    essential         = true
    memoryReservation = 256
    memory            = 512
    command           = ["postgres", "-c", "listen_addresses=127.0.0.1", "-c", "shared_buffers=128MB"]
    environment = [
      { name = "POSTGRES_USER", value = "app" },
      { name = "POSTGRES_DB", value = "app" },
    ]
    secrets = [{ name = "POSTGRES_PASSWORD", valueFrom = aws_ssm_parameter.secret["postgres_password"].arn }]
    # Postgres 18's layout (D93): its files in /data/postgres/18/docker. 17's stay in
    # /data/postgres/pgdata, untouched, until they're deleted after the cutover.
    mountPoints      = [{ sourceVolume = "data", containerPath = "/var/lib/postgresql" }]
    stopTimeout      = 30 # time to shut down cleanly
    healthCheck      = { command = ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U app -d app"], interval = 10, timeout = 5, retries = 5, startPeriod = 30 }
    logConfiguration = local.log_options["db"]
  }])
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.name}-api"
  network_mode             = "host"
  requires_compatibilities = ["EC2"]
  execution_role_arn       = aws_iam_role.task_execution.arn
  task_role_arn            = aws_iam_role.api.arn # deleting accounts at Cognito (sign_up.tf)
  container_definitions = jsonencode([{
    name              = "api"
    image             = "${aws_ecr_repository.image["api"].repository_url}:${local.image_tag}"
    essential         = true
    memoryReservation = 512
    memory            = 1024
    environment       = [for k, v in local.api_environment : { name = k, value = v }]
    secrets = [
      for env, param in {
        DATABASE_URL    = "database_url"
        SECRETS_KEY     = "secrets_key"
        SMTP_USERNAME   = "smtp_username"
        SMTP_PASSWORD   = "smtp_password"
        INTERNAL_SECRET = "internal_secret"
      } : { name = env, valueFrom = aws_ssm_parameter.secret[param].arn }
    ]
    # A deploy lets requests in progress finish: a model call can take up to two minutes.
    # The most ECS allows; uvicorn's own limit is 110s (backend/Dockerfile.prod, D66).
    stopTimeout      = 120
    healthCheck      = { command = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"], interval = 30, timeout = 5, retries = 3, startPeriod = 90 }
    logConfiguration = local.log_options["api"]
  }])
}

# The proxy's own role: only the TXT record that proves the origin's name to Let's Encrypt
# (review S23). It reaches it through the ECS agent, not the server's metadata service.
resource "aws_iam_role" "proxy" {
  name                 = "${var.name}-proxy"
  permissions_boundary = local.deploy_boundary
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "proxy_acme" {
  name = "acme-dns-challenge"
  role = aws_iam_role.proxy.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["route53:ChangeResourceRecordSets"]
        Resource = aws_route53_zone.site.arn
        Condition = {
          "ForAllValues:StringEquals" = {
            "route53:ChangeResourceRecordSetsNormalizedRecordNames" = ["_acme-challenge.${local.origin_domain}"]
            "route53:ChangeResourceRecordSetsRecordTypes"           = ["TXT"]
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["route53:ListResourceRecordSets"]
        Resource = aws_route53_zone.site.arn
      },
      {
        Effect   = "Allow"
        Action   = ["route53:GetChange"]
        Resource = "arn:aws:route53:::change/*"
      },
    ]
  })
}

resource "aws_ecs_task_definition" "proxy" {
  family                   = "${var.name}-proxy"
  network_mode             = "host"
  requires_compatibilities = ["EC2"]
  execution_role_arn       = aws_iam_role.task_execution.arn
  task_role_arn            = aws_iam_role.proxy.arn
  volume {
    name      = "certificates"
    host_path = "/data/caddy"
  }
  container_definitions = jsonencode([{
    name              = "proxy"
    image             = "${aws_ecr_repository.image["proxy"].repository_url}:${local.image_tag}"
    essential         = true
    memoryReservation = 64
    memory            = 192
    environment = [
      { name = "ORIGIN_DOMAIN", value = local.origin_domain },
      { name = "HOSTED_ZONE_ID", value = aws_route53_zone.site.zone_id },
      { name = "AWS_REGION", value = data.aws_region.current.region },
      { name = "ACME_EMAIL", value = local.alert_email },
    ]
    secrets          = [{ name = "ORIGIN_SECRET", valueFrom = aws_ssm_parameter.secret["origin_secret"].arn }]
    mountPoints      = [{ sourceVolume = "certificates", containerPath = "/data" }]
    logConfiguration = local.log_options["proxy"]
  }])
}

# --- services: one task each, the old one stopped before the new one starts ---

resource "aws_ecs_service" "service" {
  for_each = {
    db    = aws_ecs_task_definition.db.arn
    api   = aws_ecs_task_definition.api.arn
    proxy = aws_ecs_task_definition.proxy.arn
  }
  name                               = each.key
  cluster                            = aws_ecs_cluster.main.id
  task_definition                    = each.value
  desired_count                      = 1
  launch_type                        = "EC2"
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  enable_execute_command             = false
  deployment_circuit_breaker {
    enable   = true
    rollback = true # a build that won't start goes back to the last one that did
  }
  depends_on = [aws_volume_attachment.data]
}
