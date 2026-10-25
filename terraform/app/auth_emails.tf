# Cognito's code emails in the app's design (TECH_SPEC D89). Cognito writes them itself
# (confirming an email, a password reset, a sign-in code); a custom message trigger gives
# them the same look as the app's other emails, from the same template: backend/app/accounts
# emails.py and email_layout.html, packaged beside the handler. If the trigger fails, the
# plain text in auth.tf goes out instead. Free at this size (Lambda's free tier).

data "archive_file" "custom_message" {
  type        = "zip"
  output_path = "${path.module}/.build/custom_message.zip"
  source {
    filename = "custom_message.py"
    content  = file("${path.module}/lambda/custom_message.py")
  }
  source {
    filename = "emails.py"
    content  = file("${path.module}/../../backend/app/accounts/emails.py")
  }
  source {
    filename = "email_layout.html"
    content  = file("${path.module}/../../backend/app/accounts/email_layout.html")
  }
}

resource "aws_iam_role" "custom_message" {
  name                 = "${var.name}-custom-message"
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

resource "aws_iam_role_policy" "custom_message" {
  name = "logs"
  role = aws_iam_role.custom_message.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.custom_message.arn}:*"
    }]
  })
}

resource "aws_cloudwatch_log_group" "custom_message" {
  name              = "/aws/lambda/${var.name}-custom-message"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "custom_message" {
  function_name    = "${var.name}-custom-message"
  role             = aws_iam_role.custom_message.arn
  runtime          = "python3.14"
  architectures    = ["arm64"]
  handler          = "custom_message.handler"
  filename         = data.archive_file.custom_message.output_path
  source_code_hash = data.archive_file.custom_message.output_base64sha256
  timeout          = 5 # Cognito waits at most 5 seconds for a trigger
  memory_size      = 128
  environment {
    variables = {
      APP_NAME = var.app_name
      APP_URL  = local.site_url # links, and the brain image served from the site
    }
  }
  depends_on = [aws_cloudwatch_log_group.custom_message]
}

resource "aws_lambda_permission" "cognito_custom_message" {
  statement_id  = "cognito-custom-message"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.custom_message.function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = aws_cognito_user_pool.main.arn
}
