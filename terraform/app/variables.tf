# Set these in terraform.tfvars (gitignored; see terraform.tfvars.example).

variable "domain" {
  description = "The site's address, e.g. tutor.example.com. A hosted zone for it is created here; delegate it from the parent domain (docs/DEPLOY.md)."
  type        = string
}

variable "app_name" {
  description = "The product's name, shown in the UI and emails (APP_NAME)."
  type        = string
}

variable "admin_email" {
  description = "The first admin (ADMIN_EMAIL): this account becomes an admin once Cognito has verified its email."
  type        = string
}

variable "alert_email" {
  description = "Where budget alerts go."
  type        = string
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
  default     = "teacher"
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "instance_type" {
  description = "The one server (arm64). t4g.small: 2 vCPU, 2 GB, about $12/month."
  type        = string
  default     = "t4g.small"
}

variable "data_volume_gb" {
  description = "The disk for Postgres and the proxy's certificates."
  type        = number
  default     = 10
}

variable "snapshot_days" {
  description = "Daily snapshots of the data disk kept this many days."
  type        = number
  default     = 7
}

variable "monthly_budget_usd" {
  description = "AWS Budgets alerts at 80% (actual) and 100% (forecast) of this."
  type        = number
  default     = 25
}

variable "log_retention_days" {
  type    = number
  default = 30
}
