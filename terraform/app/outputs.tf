output "name_servers" {
  description = "Add these as an NS record for var.domain in the parent domain's zone."
  value       = aws_route53_zone.site.name_servers
}

output "site_url" {
  value = local.site_url
}

output "server_id" {
  description = "For a shell on the server: aws ssm start-session --target <this>."
  value       = aws_instance.server.id
}

# What deploy/deploy.sh reads.
output "app_name" {
  value = var.app_name
}

output "site_bucket" {
  value = aws_s3_bucket.site.bucket
}

output "distribution_id" {
  value = aws_cloudfront_distribution.site.id
}

output "cluster" {
  value = aws_ecs_cluster.main.name
}
