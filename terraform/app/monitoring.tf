# Knowing when something's wrong (review S24, S25). Everything mails one SNS topic, which
# sends to alert_email: confirm the subscription from the first email AWS sends.
#
# - CloudTrail: the account's management events, kept in a private bucket.
# - GuardDuty: threat detection on the account, CloudTrail, DNS and VPC flow.
# - Alarms: admin changes in the app, unhandled errors, root sign-ins, GuardDuty findings,
#   and HIGH or CRITICAL findings in a pushed image.
#
# In an organization that already runs CloudTrail or GuardDuty centrally, set
# enable_cloudtrail / enable_guardduty to false.

resource "aws_sns_topic" "alerts" {
  name = "${var.name}-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = local.alert_email
}

# EventBridge and CloudWatch may publish to it.
resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = ["events.amazonaws.com", "cloudwatch.amazonaws.com"] }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
      },
    ]
  })
}

# --- CloudTrail ---

resource "aws_s3_bucket" "trail" {
  count         = var.enable_cloudtrail ? 1 : 0
  bucket        = "${var.name}-trail-${data.aws_caller_identity.current.account_id}"
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "trail" {
  count                   = var.enable_cloudtrail ? 1 : 0
  bucket                  = aws_s3_bucket.trail[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "trail" {
  count  = var.enable_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "trail" {
  count  = var.enable_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id
  rule {
    id     = "expire"
    status = "Enabled"
    filter {}
    expiration {
      days = 365
    }
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

resource "aws_s3_bucket_policy" "trail" {
  count  = var.enable_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "TrailReadsAcl"
        Effect    = "Allow"
        Principal = { Service = "cloudtrail.amazonaws.com" }
        Action    = "s3:GetBucketAcl"
        Resource  = aws_s3_bucket.trail[0].arn
        Condition = { StringEquals = { "aws:SourceArn" = local.trail_arn } }
      },
      {
        Sid       = "TrailWrites"
        Effect    = "Allow"
        Principal = { Service = "cloudtrail.amazonaws.com" }
        Action    = "s3:PutObject"
        Resource  = "${aws_s3_bucket.trail[0].arn}/AWSLogs/${data.aws_caller_identity.current.account_id}/*"
        Condition = {
          StringEquals = {
            "s3:x-amz-acl"  = "bucket-owner-full-control"
            "aws:SourceArn" = local.trail_arn
          }
        }
      },
      {
        Sid       = "TLSOnly"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.trail[0].arn, "${aws_s3_bucket.trail[0].arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
    ]
  })
}

locals {
  trail_name = "${var.name}-account"
  trail_arn  = "arn:aws:cloudtrail:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:trail/${local.trail_name}"
}

resource "aws_cloudtrail" "account" {
  count                         = var.enable_cloudtrail ? 1 : 0
  name                          = local.trail_name
  s3_bucket_name                = aws_s3_bucket.trail[0].id
  is_multi_region_trail         = true # sign-ins and IAM are global events
  include_global_service_events = true
  enable_log_file_validation    = true # tampering with the record shows
  depends_on                    = [aws_s3_bucket_policy.trail]
}

# --- GuardDuty ---

resource "aws_guardduty_detector" "main" {
  count                        = var.enable_guardduty ? 1 : 0
  enable                       = true
  finding_publishing_frequency = "FIFTEEN_MINUTES"
}

resource "aws_cloudwatch_event_rule" "guardduty" {
  count       = var.enable_guardduty ? 1 : 0
  name        = "${var.name}-guardduty-findings"
  description = "GuardDuty findings of medium severity and above"
  event_pattern = jsonencode({
    source        = ["aws.guardduty"]
    "detail-type" = ["GuardDuty Finding"]
    detail        = { severity = [{ numeric = [">=", 4] }] }
  })
}

resource "aws_cloudwatch_event_target" "guardduty" {
  count = var.enable_guardduty ? 1 : 0
  rule  = aws_cloudwatch_event_rule.guardduty[0].name
  arn   = aws_sns_topic.alerts.arn
}

# --- the root user signing in: in a member account, nobody should ---

resource "aws_cloudwatch_event_rule" "root_sign_in" {
  name        = "${var.name}-root-sign-in"
  description = "The account root user signed in"
  event_pattern = jsonencode({
    "detail-type" = ["AWS Console Sign In via CloudTrail"]
    detail        = { userIdentity = { type = ["Root"] } }
  })
}

resource "aws_cloudwatch_event_target" "root_sign_in" {
  rule = aws_cloudwatch_event_rule.root_sign_in.name
  arn  = aws_sns_topic.alerts.arn
}

# --- new ways in: principals and keys created, trusts changed (pentest S29) ---
# A stolen deploy run could leave a role or key behind; the boundary limits what it can do,
# and this says it happened. Deploys rarely create these, so an unexpected alert matters.

resource "aws_cloudwatch_event_rule" "iam_changes" {
  name        = "${var.name}-iam-principals"
  description = "An IAM role, user or access key was created, or a role's trust changed"
  event_pattern = jsonencode({
    source        = ["aws.iam"]
    "detail-type" = ["AWS API Call via CloudTrail"]
    detail = {
      eventName = ["CreateRole", "CreateUser", "CreateAccessKey", "UpdateAssumeRolePolicy"]
    }
  })
}

resource "aws_cloudwatch_event_target" "iam_changes" {
  rule = aws_cloudwatch_event_rule.iam_changes.name
  arn  = aws_sns_topic.alerts.arn
}

# --- authenticators changed at Cognito, in or outside the app (pentest S36, D48) ---
# The app's own setup also logs two_step_enabled; this one alone means it was done straight
# at Cognito, e.g. with a stolen token.

resource "aws_cloudwatch_event_rule" "two_step_changes" {
  name        = "${var.name}-two-step-changes"
  description = "An authenticator was associated, or two-step turned on or off, at Cognito"
  event_pattern = jsonencode({
    source        = ["aws.cognito-idp"]
    "detail-type" = ["AWS API Call via CloudTrail"]
    detail        = { eventName = ["AssociateSoftwareToken", "SetUserMFAPreference"] }
  })
}

resource "aws_cloudwatch_event_target" "two_step_changes" {
  rule = aws_cloudwatch_event_rule.two_step_changes.name
  arn  = aws_sns_topic.alerts.arn
}

# --- image scans: a pushed image with HIGH or CRITICAL findings ---

resource "aws_cloudwatch_event_rule" "image_scan" {
  name        = "${var.name}-image-findings"
  description = "ECR scan found HIGH or CRITICAL vulnerabilities"
  event_pattern = jsonencode({
    source        = ["aws.ecr"]
    "detail-type" = ["ECR Image Scan"]
    detail = {
      "finding-severity-counts" = {
        "$or" = [
          { CRITICAL = [{ numeric = [">", 0] }] },
          { HIGH = [{ numeric = [">", 0] }] },
        ]
      }
    }
  })
}

resource "aws_cloudwatch_event_target" "image_scan" {
  rule = aws_cloudwatch_event_rule.image_scan.name
  arn  = aws_sns_topic.alerts.arn
}

# --- the app's own log: admin changes and unhandled errors ---
# The API logs "security event: <kind>" for every security-log entry (backend
# app/accounts/security.py), "Unhandled error" for every 500, and "Client error" for every
# error a browser reports (app/api/client.py, TECH_SPEC D87). Each alarms on more than
# `threshold` in five minutes (default 0: any).

locals {
  log_alarms = {
    admin-changes = {
      pattern     = "\"security event: admin_\""
      description = "An admin changed settings or a model key in the dashboard"
    }
    two-step-enabled = {
      pattern     = "\"security event: two_step_enabled\""
      description = "Someone set up two-step sign-in"
    }
    unhandled-errors = {
      pattern     = "\"Unhandled error\""
      description = "The API answered 500"
    }
    client-errors = {
      pattern     = "\"Client error\""
      description = "Browsers reported 5 or more web app errors in five minutes"
      threshold   = 4 # one is a glitch; a burst is a broken release or a broken page
    }
  }
}

resource "aws_cloudwatch_log_metric_filter" "api" {
  for_each       = local.log_alarms
  name           = "${var.name}-${each.key}"
  log_group_name = aws_cloudwatch_log_group.service["api"].name
  pattern        = each.value.pattern
  metric_transformation {
    name          = each.key
    namespace     = var.name
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "api" {
  for_each            = local.log_alarms
  alarm_name          = "${var.name}-${each.key}"
  alarm_description   = each.value.description
  namespace           = var.name
  metric_name         = each.key
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = lookup(each.value, "threshold", 0)
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.api]
}
