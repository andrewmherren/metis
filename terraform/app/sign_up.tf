# Who may sign up (TECH_SPEC D45). Cognito's sign-up page can't be hidden, so a pre sign-up
# Lambda asks the app: while it's invite only, only invited emails and ADMIN_EMAIL get an
# account. It follows the live setting in the admin dashboard, so turning invite only off
# opens sign-up with no deploy. Free at this size (Lambda's free tier).

resource "random_password" "internal" {
  length  = 40
  special = false # a header value
}

data "archive_file" "pre_sign_up" {
  type        = "zip"
  source_file = "${path.module}/lambda/pre_sign_up.py"
  output_path = "${path.module}/.build/pre_sign_up.zip"
}

resource "aws_iam_role" "pre_sign_up" {
  name                 = "${var.name}-pre-sign-up"
  permissions_boundary = local.deploy_boundary
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "pre_sign_up" {
  name = "logs-and-secret"
  role = aws_iam_role.pre_sign_up.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.pre_sign_up.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = aws_ssm_parameter.secret["internal_secret"].arn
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

resource "aws_cloudwatch_log_group" "pre_sign_up" {
  name              = "/aws/lambda/${var.name}-pre-sign-up"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "pre_sign_up" {
  function_name    = "${var.name}-pre-sign-up"
  role             = aws_iam_role.pre_sign_up.arn
  runtime          = "python3.14"
  architectures    = ["arm64"]
  handler          = "pre_sign_up.handler"
  filename         = data.archive_file.pre_sign_up.output_path
  source_code_hash = data.archive_file.pre_sign_up.output_base64sha256
  timeout          = 5 # Cognito waits at most 5 seconds for a trigger
  memory_size      = 128
  environment {
    variables = {
      CHECK_URL        = "${local.site_url}/api/internal/sign-up-check"
      SECRET_PARAMETER = aws_ssm_parameter.secret["internal_secret"].name
    }
  }
  depends_on = [aws_cloudwatch_log_group.pre_sign_up]
}

resource "aws_lambda_permission" "cognito" {
  statement_id  = "cognito-pre-sign-up"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.pre_sign_up.function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = aws_cognito_user_pool.main.arn
}

# --- the API's own role: deleting an account at Cognito too (D45) ---

resource "aws_iam_role" "api" {
  name                 = "${var.name}-api"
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

# The deep personal-info check (TECH_SPEC D62). DetectPiiEntities takes no resource ARN.
# It's only called for learners with the feature flag, which starts off.
resource "aws_iam_role_policy" "api_comprehend" {
  name = "detect-personal-info"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "comprehend:DetectPiiEntities"
      Resource = "*"
    }]
  })
}

resource "aws_iam_role_policy" "api_cognito" {
  name = "delete-accounts"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["cognito-idp:AdminUserGlobalSignOut", "cognito-idp:AdminDeleteUser"]
      Resource = aws_cognito_user_pool.main.arn
    }]
  })
}
