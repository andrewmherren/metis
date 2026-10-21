# The site's own hosted zone. The parent domain (in another account) delegates to it with
# one NS record: the only manual DNS step (docs/cloud, first deployment). Everything else is created here.

locals {
  origin_domain = "origin.${var.domain}" # the server, behind CloudFront
  origin_port   = 8443                   # the proxy's; unprivileged, so it runs as non-root
}

resource "aws_route53_zone" "site" {
  name = var.domain
}

# The site's certificate (CloudFront requires us-east-1).
resource "aws_acm_certificate" "site" {
  provider          = aws.us_east_1
  domain_name       = var.domain
  validation_method = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "site_validation" {
  for_each = {
    for o in aws_acm_certificate.site.domain_validation_options : o.domain_name => o
  }
  zone_id         = aws_route53_zone.site.zone_id
  name            = each.value.resource_record_name
  type            = each.value.resource_record_type
  records         = [each.value.resource_record_value]
  ttl             = 300
  allow_overwrite = true
}

# Waits until the delegation is in place and the certificate is issued.
resource "aws_acm_certificate_validation" "site" {
  provider                = aws.us_east_1
  certificate_arn         = aws_acm_certificate.site.arn
  validation_record_fqdns = [for r in aws_route53_record.site_validation : r.fqdn]
}

# The sign-in pages' certificate (auth.<domain>; Cognito, like CloudFront, needs us-east-1).
resource "aws_acm_certificate" "auth" {
  provider          = aws.us_east_1
  domain_name       = local.auth_domain
  validation_method = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "auth_validation" {
  for_each = {
    for o in aws_acm_certificate.auth.domain_validation_options : o.domain_name => o
  }
  zone_id         = aws_route53_zone.site.zone_id
  name            = each.value.resource_record_name
  type            = each.value.resource_record_type
  records         = [each.value.resource_record_value]
  ttl             = 300
  allow_overwrite = true
}

resource "aws_acm_certificate_validation" "auth" {
  provider                = aws.us_east_1
  certificate_arn         = aws_acm_certificate.auth.arn
  validation_record_fqdns = [for r in aws_route53_record.auth_validation : r.fqdn]
}

resource "aws_route53_record" "auth" {
  zone_id = aws_route53_zone.site.zone_id
  name    = local.auth_domain
  type    = "A"
  alias {
    name                   = aws_cognito_user_pool_domain.main.cloudfront_distribution
    zone_id                = aws_cognito_user_pool_domain.main.cloudfront_distribution_zone_id
    evaluate_target_health = false
  }
}

resource "aws_route53_record" "site" {
  for_each = toset(["A", "AAAA"])
  zone_id  = aws_route53_zone.site.zone_id
  name     = var.domain
  type     = each.key
  alias {
    name                   = aws_cloudfront_distribution.site.domain_name
    zone_id                = aws_cloudfront_distribution.site.hosted_zone_id
    evaluate_target_health = false
  }
}

resource "aws_route53_record" "origin" {
  zone_id = aws_route53_zone.site.zone_id
  name    = local.origin_domain
  type    = "A"
  ttl     = 300
  records = [aws_eip.server.public_ip]
}

# Only these authorities may issue certificates for the domain and its subdomains (pentest
# S35): Amazon's (ACM: the site and auth.) and Let's Encrypt (the origin's proxy).
resource "aws_route53_record" "caa" {
  zone_id = aws_route53_zone.site.zone_id
  name    = var.domain
  type    = "CAA"
  ttl     = 3600
  records = [
    "0 issue \"amazon.com\"",
    "0 issue \"amazontrust.com\"",
    "0 issue \"awstrust.com\"",
    "0 issue \"amazonaws.com\"",
    "0 issue \"letsencrypt.org\"",
  ]
}
