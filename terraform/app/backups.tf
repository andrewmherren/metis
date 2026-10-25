# Nightly database dumps in another region (TECH_SPEC D86). The data disk's snapshots
# (server.tf) restore a dead disk quickly, but they sit in the same account and region as the
# database: a region's trouble, or a stolen deploy role, could take both. These go to a
# bucket in `backup_region` with Object Lock in compliance mode, so nobody, the deploy role
# and the account's root included, can delete one before `backup_days` are up.
#
#   backup task   pg_dump on the server -> s3://<bucket>/nightly/<time>.dump, then a metric
#   schedule      every day at 08:00 UTC (3 or 4 a.m. Eastern)
#   alarm         no successful dump for a day -> ALERT_EMAIL
#
# Before the production release the bucket moves to a separate account
# (next-steps/deployment). Restoring: docs/cloud/operations.md.

resource "aws_s3_bucket" "backups" {
  provider            = aws.backup
  bucket              = "${var.name}-backups-${data.aws_caller_identity.current.account_id}"
  object_lock_enabled = true
  force_destroy       = false
  lifecycle {
    prevent_destroy = true # the backups: delete by hand, deliberately
  }
}

resource "aws_s3_bucket_versioning" "backups" {
  provider = aws.backup
  bucket   = aws_s3_bucket.backups.id
  versioning_configuration {
    status = "Enabled" # Object Lock needs it
  }
}

resource "aws_s3_bucket_object_lock_configuration" "backups" {
  provider = aws.backup
  bucket   = aws_s3_bucket.backups.id
  rule {
    default_retention {
      mode = "COMPLIANCE"
      days = var.backup_days
    }
  }
  depends_on = [aws_s3_bucket_versioning.backups]
}

# Gone after backup_days: the dump's lock has run out, so expiry may delete it.
resource "aws_s3_bucket_lifecycle_configuration" "backups" {
  provider = aws.backup
  bucket   = aws_s3_bucket.backups.id
  rule {
    id     = "expire"
    status = "Enabled"
    filter {}
    expiration {
      days = var.backup_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
  depends_on = [aws_s3_bucket_versioning.backups]
}

resource "aws_s3_bucket_public_access_block" "backups" {
  provider                = aws.backup
  bucket                  = aws_s3_bucket.backups.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "backups" {
  provider = aws.backup
  bucket   = aws_s3_bucket.backups.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "backups" {
  provider = aws.backup
  bucket   = aws_s3_bucket.backups.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "TLSOnly"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.backups.arn, "${aws_s3_bucket.backups.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.backups]
}

# --- the backup task: write a dump, send the heartbeat, nothing else ---

resource "aws_iam_role" "backup" {
  name                 = "${var.name}-backup"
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

resource "aws_iam_role_policy" "backup" {
  name = "write-dumps"
  role = aws_iam_role.backup.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # GetObject: the size check after the upload (HeadObject) needs it.
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject"]
        Resource = "${aws_s3_bucket.backups.arn}/nightly/*"
      },
      {
        Effect    = "Allow"
        Action    = ["cloudwatch:PutMetricData"]
        Resource  = "*" # PutMetricData takes no resource; the namespace is the limit
        Condition = { StringEquals = { "cloudwatch:namespace" = var.name } }
      },
    ]
  })
}

resource "aws_ecs_task_definition" "backup" {
  family                   = "${var.name}-backup"
  network_mode             = "host" # Postgres listens on the server's loopback (ecs.tf)
  requires_compatibilities = ["EC2"]
  execution_role_arn       = aws_iam_role.task_execution.arn
  task_role_arn            = aws_iam_role.backup.arn
  container_definitions = jsonencode([{
    name              = "backup"
    image             = "${aws_ecr_repository.image["backup"].repository_url}:${local.image_tag}"
    essential         = true
    memoryReservation = 128
    memory            = 512
    environment = [
      { name = "BACKUP_BUCKET", value = aws_s3_bucket.backups.id },
      { name = "BACKUP_REGION", value = var.backup_region },
      { name = "METRIC_NAMESPACE", value = var.name },
      { name = "AWS_REGION", value = data.aws_region.current.region }, # the metric's region
    ]
    secrets          = [{ name = "PGPASSWORD", valueFrom = aws_ssm_parameter.secret["postgres_password"].arn }]
    logConfiguration = local.log_options["backup"]
  }])
}

# --- every night ---

resource "aws_iam_role" "backup_schedule" {
  name                 = "${var.name}-backup-schedule"
  permissions_boundary = local.deploy_boundary
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "backup_schedule" {
  name = "run-the-backup"
  role = aws_iam_role.backup_schedule.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Action    = ["ecs:RunTask"]
        Resource  = "arn:aws:ecs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:task-definition/${aws_ecs_task_definition.backup.family}:*"
        Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.main.arn } }
      },
      {
        Effect   = "Allow"
        Action   = ["iam:PassRole"]
        Resource = [aws_iam_role.task_execution.arn, aws_iam_role.backup.arn]
      },
    ]
  })
}

resource "aws_scheduler_schedule" "backup" {
  name                         = "${var.name}-backup"
  schedule_expression          = "cron(0 8 * * ? *)"
  schedule_expression_timezone = "UTC" # the same hour every day, so the alarm's window fits
  flexible_time_window {
    mode = "OFF"
  }
  target {
    arn      = aws_ecs_cluster.main.arn
    role_arn = aws_iam_role.backup_schedule.arn
    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.backup.arn_without_revision # the latest
      launch_type         = "EC2"
      task_count          = 1
    }
    retry_policy {
      maximum_retry_attempts       = 3
      maximum_event_age_in_seconds = 3600
    }
  }
}

# --- the alarm: a day without a successful dump ---
# Hourly sums of the heartbeat over the last 24 hours; with no heartbeat in any of them (no
# data counts as breaching), the night was missed. Right after the first deploy it's in
# alarm until a dump runs: run one by hand then (operations.md).

resource "aws_cloudwatch_metric_alarm" "backup_missed" {
  alarm_name          = "${var.name}-backup-missed"
  alarm_description   = "No database dump reached the backup bucket in the last day"
  namespace           = var.name
  metric_name         = "backup-succeeded"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 24
  datapoints_to_alarm = 24
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn] # and say when it's fixed
}

# --- reading a dump back, for a restore (docs/cloud/operations.md) ---
# Through the server's own role, so only root on the server (Session Manager, sudo) can.

resource "aws_iam_role_policy" "server_read_backups" {
  name = "read-backups"
  role = aws_iam_role.server.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.backups.arn}/nightly/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.backups.arn
      },
    ]
  })
}
