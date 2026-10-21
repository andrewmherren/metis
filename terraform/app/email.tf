# Email from the app (TECH_SPEC D38): invites and verification links, sent through Amazon
# SES's SMTP endpoint (the app speaks SMTP everywhere; Mailpit in development).
#
# New SES accounts start in the sandbox (mail only to verified addresses). Request
# production access once, by hand: docs/cloud, first deployment.

resource "aws_sesv2_email_identity" "site" {
  email_identity = var.domain
}

# DKIM signs every email for the domain: what DMARC checks, so mail isn't marked as spam.
resource "aws_route53_record" "dkim" {
  count   = 3
  zone_id = aws_route53_zone.site.zone_id
  name    = "${aws_sesv2_email_identity.site.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.domain}"
  type    = "CNAME"
  ttl     = 1800
  records = ["${aws_sesv2_email_identity.site.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}

resource "aws_route53_record" "dmarc" {
  zone_id = aws_route53_zone.site.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  ttl     = 1800
  records = ["v=DMARC1; p=quarantine; adkim=r; aspf=r"]
}

# Cognito may send its codes as the domain, once cognito_email_via_ses is on (review S20).
resource "aws_sesv2_email_identity_policy" "cognito" {
  email_identity = aws_sesv2_email_identity.site.email_identity
  policy_name    = "cognito"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "cognito-idp.amazonaws.com" }
      Action    = ["ses:SendEmail", "ses:SendRawEmail"]
      Resource  = aws_sesv2_email_identity.site.arn
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
    }]
  })
}

# SMTP credentials are an IAM user's access key, converted (the SMTP password is derived
# from the secret key). The user may only send, only as no-reply@ this domain, and only from
# the server's address, so a leaked key is no use elsewhere (pentest S34). The key never
# expires: replace it yearly (docs/cloud/operations.md).
resource "aws_iam_user" "smtp" {
  name                 = "${var.name}-smtp"
  permissions_boundary = local.deploy_boundary
}

resource "aws_iam_user_policy" "smtp" {
  name = "send-email"
  user = aws_iam_user.smtp.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = ["ses:SendRawEmail"]
      # Every identity in the account, not just the domain: in SES's sandbox, sending is also
      # checked against the recipient's verified identity, so invites to verified addresses
      # failed. The sender is still only no-reply@ this domain.
      Resource = "arn:aws:ses:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:identity/*"
      Condition = {
        StringEquals = { "ses:FromAddress" = "no-reply@${var.domain}" }
        IpAddress    = { "aws:SourceIp" = "${aws_eip.server.public_ip}/32" }
      }
    }]
  })
}

resource "aws_iam_access_key" "smtp" {
  user = aws_iam_user.smtp.name
}
