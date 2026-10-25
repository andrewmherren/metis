# Sign-in (TECH_SPEC D27, D41): a Cognito user pool with its hosted sign-in pages, and a
# public PKCE client for the web app. Sign-up is open; invite-only mode (D38) decides who may
# use the app. Cognito verifies emails itself, which is what lets invites and ADMIN_EMAIL
# trust them. Free up to 10,000 monthly users.

resource "aws_cognito_user_pool" "main" {
  name                = var.name
  user_pool_tier      = "ESSENTIALS" # managed login and refresh rotation; free to 10,000 users
  username_attributes = ["email"]
  # Drew@x and drew@x are one user (pentest S35). Changing this replaces the pool, and with it
  # every sign-in account: app/accounts/relink.py moves an account's history to its new user.
  username_configuration {
    case_sensitive = false
  }
  auto_verified_attributes = ["email"]
  deletion_protection      = "ACTIVE" # the accounts: delete by hand, deliberately
  # Optional: whoever sets up an authenticator is asked for a code at every sign-in. Admin
  # tools require it (review S18); learners choose.
  mfa_configuration = "OPTIONAL"

  software_token_mfa_configuration {
    enabled = true
  }

  password_policy {
    minimum_length                   = 10
    require_lowercase                = false
    require_uppercase                = false
    require_numbers                  = false
    require_symbols                  = false
    temporary_password_validity_days = 7
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"] # a changed email isn't proven
  }

  admin_create_user_config {
    allow_admin_create_user_only = false
  }

  # Cognito's own sender allows 50 emails a day: enough for the alpha, but scripted sign-ups
  # could use it up (review S20). Once SES is out of its sandbox, cognito_email_via_ses sends
  # codes from the site's own domain, with SES's limits.
  email_configuration {
    email_sending_account = var.cognito_email_via_ses ? "DEVELOPER" : "COGNITO_DEFAULT"
    source_arn            = var.cognito_email_via_ses ? aws_sesv2_email_identity.site.arn : null
    from_email_address    = var.cognito_email_via_ses ? "${var.app_name} <no-reply@${var.domain}>" : null
  }

  # Only emails the app allows may sign up (invite only, D45); the code emails in the app's
  # design (D89; the template below is the fallback if that trigger fails).
  lambda_config {
    pre_sign_up    = aws_lambda_function.pre_sign_up.arn
    custom_message = aws_lambda_function.custom_message.arn
  }

  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
    email_subject        = "Your ${var.app_name} code"
    email_message        = "Your ${var.app_name} verification code is {####}."
  }
}

# Sign-in lives at auth.<domain>, beside the app, with Cognito's managed login pages, which
# take a branding style (TECH_SPEC D46).
resource "aws_cognito_user_pool_domain" "main" {
  domain                = local.auth_domain
  certificate_arn       = aws_acm_certificate_validation.auth.certificate_arn
  user_pool_id          = aws_cognito_user_pool.main.id
  managed_login_version = 2
  depends_on            = [aws_route53_record.site] # Cognito needs the parent name to resolve
}

# The sign-in pages' look (D46): the app's colors (frontend styles/base.css), light and
# dark following the browser, the app's name as the form's logo, and the start page's brain
# behind the form. settings.json overrides keys from the defaults Cognito generates (read
# back with describe-managed-login-branding-by-client); Cognito ignores keys it doesn't know.
# The backgrounds are rendered from the app by branding/render.mjs.
resource "aws_cognito_managed_login_branding" "web" {
  user_pool_id = aws_cognito_user_pool.main.id
  client_id    = aws_cognito_user_pool_client.web.id
  settings     = jsonencode(jsondecode(file("${path.module}/branding/settings.json")))

  dynamic "asset" {
    for_each = { LIGHT = "light", DARK = "dark" }
    content {
      category   = "PAGE_BACKGROUND"
      color_mode = asset.key
      extension  = "PNG"
      bytes      = filebase64("${path.module}/branding/background-${asset.value}.png")
    }
  }

  # The tab icon: the app's own (frontend/public/favicon.svg), which follows light and dark
  # by itself.
  asset {
    category   = "FAVICON_SVG"
    color_mode = "DYNAMIC"
    extension  = "SVG"
    bytes      = filebase64("${path.module}/../../frontend/public/favicon.svg")
  }

  dynamic "asset" {
    # --accent, light and dark. Cognito wants logos between 1:1 and 4:1 wide (280x72).
    for_each = { LIGHT = "#2f6f5e", DARK = "#5fb39a" }
    content {
      category   = "FORM_LOGO"
      color_mode = asset.key
      extension  = "SVG"
      bytes = base64encode(templatefile("${path.module}/branding/logo.svg.tftpl", {
        app_name = var.app_name
        color    = asset.value
      }))
    }
  }
}

resource "aws_cognito_user_pool_client" "web" {
  name                                 = "${var.name}-web"
  user_pool_id                         = aws_cognito_user_pool.main.id
  generate_secret                      = false # a browser can't keep one: PKCE instead
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  # aws.cognito.signin.user.admin: the learner's token may manage their own account, which
  # is how the app sets up two-step sign-in (backend app/accounts/two_step.py, review S18).
  allowed_oauth_scopes         = ["openid", "email", "profile", "aws.cognito.signin.user.admin"]
  supported_identity_providers = ["COGNITO"]
  callback_urls                = ["${local.site_url}/auth/callback"]
  logout_urls                  = [local.site_url]
  # No ALLOW_REFRESH_TOKEN_AUTH: with rotation on, refreshing is part of rotation itself.
  explicit_auth_flows           = ["ALLOW_USER_SRP_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # Short access tokens, like the local realm: a stolen one is soon useless.
  access_token_validity  = 5
  id_token_validity      = 5
  refresh_token_validity = 14 # days; the app also limits a sign-in to 14 days (D75)
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }

  # A used refresh token is replaced; a stolen one stops working once the learner refreshes.
  refresh_token_rotation {
    feature                    = "ENABLED"
    retry_grace_period_seconds = 10
  }
}

locals {
  cognito_issuer      = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.main.id}"
  cognito_issuer_host = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com"
  auth_domain         = "auth.${var.domain}"
  cognito_url         = "https://${local.auth_domain}"
}
