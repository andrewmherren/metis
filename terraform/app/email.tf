# Email from the app (TECH_SPEC D38): invites and verification links, sent through Amazon
# SES's SMTP endpoint (the app speaks SMTP everywhere; Mailpit in development).
#
# New SES accounts start in the sandbox (mail only to verified addresses). Request
# production access once, by hand: docs/DEPLOY.md.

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

# SMTP credentials are an IAM user's access key, converted (the SMTP password is derived
# from the secret key). The user may only send, and only as this domain.
resource "aws_iam_user" "smtp" {
  name = "${var.name}-smtp"
}

resource "aws_iam_user_policy" "smtp" {
  name = "send-email"
  user = aws_iam_user.smtp.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ses:SendRawEmail"]
      Resource = aws_sesv2_email_identity.site.arn
    }]
  })
}

resource "aws_iam_access_key" "smtp" {
  user = aws_iam_user.smtp.name
}
