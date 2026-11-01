# The Deploy workflow sets these from the repository's variables and secrets (TECH_SPEC D43,
# docs/cloud). For a run from your machine, put them in terraform.tfvars (gitignored).
# Everything the app does once it's running is set in its admin dashboard, not here.

variable "domain" {
  description = "The site's address, e.g. tutor.example.com. A hosted zone for it is created here; delegate it from the parent domain (docs/cloud, first deployment step 9)."
  type        = string
}

variable "app_name" {
  description = "The product's name, shown in the UI and emails (APP_NAME)."
  type        = string
}

# The legal documents' details (TECH_SPEC D67; backend/app/legal/texts), from the
# repository's variables of the same names (upper case). Empty means the default below, in
# local.legal (ecs.tf): a workflow passes a variable that isn't set as "".
variable "privacy_email" {
  description = "Where privacy questions and data requests go (PRIVACY_EMAIL)."
  type        = string
  default     = ""
}

variable "legal_email" {
  description = "Where questions about the terms go (LEGAL_EMAIL)."
  type        = string
  default     = ""
}

variable "governing_law" {
  description = "The US state whose law governs the terms (GOVERNING_LAW)."
  type        = string
  default     = ""
}

variable "admin_email" {
  description = "The first admin (ADMIN_EMAIL): this account becomes an admin once Cognito has verified its email."
  type        = string
  sensitive   = true # kept out of plans: the workflow's logs may be public
}

variable "alert_email" {
  description = "Where budget alerts go, and Let's Encrypt's contact. Empty: admin_email."
  type        = string
  default     = ""
  sensitive   = true
}

# Not sensitive: the app shows it to anyone who needs to get in touch.
variable "support_email" {
  description = "Shown when someone needs to reach whoever runs the app, e.g. a locked account (SUPPORT_EMAIL). Empty: admin_email. The dashboard's Settings > Access overrides it."
  type        = string
  default     = ""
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

variable "backup_region" {
  description = "Where the nightly database dumps go: another region than the app's (D86)."
  type        = string
  default     = "us-west-2"
}

variable "backup_days" {
  description = "Nightly dumps kept, and locked against deletion, this many days (D86)."
  type        = number
  default     = 30
}

variable "monthly_budget_usd" {
  description = "AWS Budgets alerts at 80% (actual) and 100% (forecast) of this."
  type        = number
  default     = 25
}

variable "cognito_email_via_ses" {
  description = "Send Cognito's sign-up and reset codes through SES as the site's domain. Turn on once SES production access is granted (docs/cloud)."
  type        = bool
  default     = false
}

variable "enable_cloudtrail" {
  description = "An account trail. Turn off if the organization already has one covering this account."
  type        = bool
  default     = true
}

variable "enable_guardduty" {
  description = "GuardDuty threat detection (about $1-4/month). Turn off if the organization manages it."
  type        = bool
  default     = true
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "blocked_countries" {
  description = "Countries the site isn't offered in (ISO 3166-1 alpha-2). Default: the EU, the EEA and the UK, until the app meets the GDPR (docs/reviews/2026-10-19-gdpr-gap-assessment.md, option B)."
  type        = list(string)
  default = [
    # EU
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
    # EEA beyond the EU, and the UK
    "IS", "LI", "NO", "GB",
  ]
}
