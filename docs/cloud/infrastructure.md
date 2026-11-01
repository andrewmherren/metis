# Infrastructure

What's defined where, for changing it or reviewing it. The shape and the costs: [README.md](README.md).

## Two Terraform roots

| Root | Run by | Holds |
|---|---|---|
| `terraform/bootstrap` | Drew, from his machine, once (and for changes to the roles) | The state bucket (private, versioned, encrypted, TLS only), GitHub's OIDC provider, the `teacher-plan` role (read only) and the `teacher-deploy` role with its permissions boundary |
| `terraform/app` | The Deploy workflow (or `deploy/deploy.sh`) | Everything else |

The state bucket's name comes from the account id, so neither root needs a backend file.

## `terraform/app`, file by file

| File | What it creates |
|---|---|
| `versions.tf` | Providers and the state backend |
| `variables.tf` | Inputs (below). Everything the running app does is an admin setting, not a variable |
| `network.tf` | A small VPC with one public subnet and no NAT gateway (it would cost about $32/month) |
| `server.tf` | The t4g.small ECS container instance, its security group (CloudFront's ranges on 8443 only), its role (denied the app's SSM parameters), the data disk with daily snapshots (DLM), an Elastic IP |
| `user_data.sh` | The server's first boot: joins the cluster, mounts the data disk (formatting it only the first time), and lets only root (the ECS agent) reach the metadata service |
| `ecs.tf` | The cluster, log groups, the execution role, and the three task definitions and services (`proxy`, `api`, `db`). The API's environment is here (`api_environment`) |
| `secrets.tf` | The app's secrets in SSM Parameter Store (`/teacher/...`): the Postgres password and database URL, `SECRETS_KEY`, the origin header, the sign-up check's secret, the SMTP login. Reads the deployed image tag, which `deploy.sh` writes |
| `registry.tf` | The three ECR repositories (`api`, `proxy`, `backup`): immutable tags, scan on push, 3 images kept |
| `backups.tf` | Nightly dumps (D86): the bucket in `backup_region` (Object Lock, compliance mode, `backup_days`), the backup task and its role (write dumps, send the heartbeat), the 08:00 UTC schedule, the `backup-missed` alarm, the server's read access for restores |
| `site.tf` | The S3 bucket for the web app, CloudFront (two origins, the SPA routing function, security headers and CSP, country blocking) |
| `dns.tf` | The site's hosted zone, certificates for the site and `auth.`, and its records |
| `auth.tf` | The Cognito user pool, its domain, managed login branding and the web app's PKCE client |
| `branding/` | The sign-in pages' style: `settings.json`, assets, and `render.mjs`, which draws the background from the app (D46) |
| `sign_up.tf` | The pre sign-up Lambda (`lambda/`) and the API's task role: Comprehend, and signing out or deleting users in this pool |
| `auth_emails.tf` | The custom message Lambda (`lambda/custom_message.py`, packaged with `backend/app/accounts/emails.py` and its layout): Cognito's code emails in the app's design (D89) |
| `email.tf` | SES: the domain identity, DKIM and DMARC, and the SMTP user (may only send as the domain) |
| `monitoring.tf` | The alerts topic, CloudTrail, GuardDuty, and alarms (below) |
| `budget.tf` | An AWS Budgets email at 80% actual and 100% forecast of `monthly_budget_usd` |
| `outputs.tf` | What `deploy.sh` reads back (bucket, distribution, name servers, ...) |

## Inputs

The Deploy and Plan workflows set them from the repository's settings as `TF_VAR_*`. From a machine, they're in `terraform/app/terraform.tfvars` (git-ignored; see the `.example`).

| Repository setting | Terraform variable | Notes |
|---|---|---|
| Secret `AWS_ACCOUNT_ID` | (the role's ARN) | |
| Secret `ADMIN_EMAIL` | `admin_email` | The first admin; `sensitive` |
| Secret `ALERT_EMAIL` | `alert_email` | Empty: `admin_email` |
| Variable `APP_NAME` | `app_name` | Shown in the app, emails and sign-in pages |
| Variable `DOMAIN` | `domain` | e.g. `tutor.example.com` |
| Variable `AWS_REGION` | `region` | Default `us-east-1` |
| Variable `COGNITO_EMAIL_VIA_SES` | `cognito_email_via_ses` | `true` once SES is out of its sandbox |
| Variables `PRIVACY_EMAIL`, `LEGAL_EMAIL`, `GOVERNING_LAW` | same names, lower case | The legal documents' details; defaults in `ecs.tf` |
| Variable `SUPPORT_EMAIL` | `support_email` | Shown to a locked account; empty: `ADMIN_EMAIL`. The dashboard (Settings > Access) overrides it |

Only in Terraform (defaults in `variables.tf`): `instance_type`, `data_volume_gb`, `snapshot_days`, `backup_region` (default `us-west-2`), `backup_days` (default 30), `monthly_budget_usd`, `enable_cloudtrail`, `enable_guardduty`, `log_retention_days`, `blocked_countries` (default: the EU, the EEA and the UK, D69; an empty list opens it).

## The API's settings in production

`api_environment` in `ecs.tf` holds only infrastructure facts and two starting values (D43):
- `ENVIRONMENT=prod`, which refuses to start on unsafe settings (`app/config.py`).
- Addresses (`APP_URL`, `ALLOWED_HOSTS`), sign-in (`AUTH_PROVIDER=cognito`, the issuer and URLs), SMTP, the region, `APP_VERSION` (the image tag, for release markers, D70), the legal details.
- Starting values: `INVITE_ONLY=true`, `LLM_PROVIDER=anthropic` and `SUPPORT_EMAIL` (the repository variable). An admin changes them in the dashboard.
- Secrets come from SSM at start: the database URL, `SECRETS_KEY`, the sign-up check's secret, the SMTP login.

Everything else (limits, models, teaching, retention, model keys) is an admin setting in the database (`app/runtime.py`, D38, D42).

## Roles

| Role | Who uses it | May |
|---|---|---|
| `teacher-plan` | `plan.yml` on `main` | Read everything (ReadOnlyAccess) and the state |
| `teacher-deploy` | `deploy.yml` on `main` | AdministratorAccess, within a boundary: no organization or billing, no IAM users or keys outside `teacher-*`, no changes to its own role, the plan role, the boundary or the GitHub trust, no stopping CloudTrail or GuardDuty, no removing the state's history |
| Execution role | ECS | Pull images, write logs, read the app's SSM parameters |
| API task role | The `api` container | Comprehend (deep personal-info check), and `AdminUserGlobalSignOut` / `AdminDeleteUser` on this pool |
| Proxy task role | The `proxy` container | Write its certificate's TXT record in Route 53 |
| Server role | The ECS agent | Join the cluster; denied the app's SSM parameters |

Each GitHub role trusts exactly one workflow file on `main`, through the repository's OIDC subject template with `job_workflow_ref` and the repository's numeric ids (D44).

## Alarms

All go to one SNS topic, which emails `ALERT_EMAIL` (confirm the subscription first).

| Alarm | Fires on |
|---|---|
| `admin-changes` | The API logging `security event: admin_*`: an admin changed settings, a key, a feature, a group or someone's rights |
| `two-step-enabled` | The API logging `security event: two_step_enabled`: someone set up two-step sign-in in the app |
| `two-step-changes` | Cognito `AssociateSoftwareToken` or `SetUserMFAPreference`. Without `two-step-enabled` at the same time, it was done outside the app (D48) |
| `iam-principals` | An IAM role, user or access key created, or a role's trust changed. Deploys rarely do this |
| `unhandled-errors` | The API answered 500 |
| `client-errors` | Browsers reported 5 or more web app errors in five minutes (D87) |
| `backup-missed` | No nightly dump reached the backup bucket in a day (D86). Also emails when it's OK again |
| Root sign-in | The account's root user signing in |
| GuardDuty | Any finding |
| Image scan | HIGH or CRITICAL findings in a pushed image |

What to do about each: [support/troubleshooting.md](../support/troubleshooting.md#alarms).

## Workflows and scripts

| File | What it does |
|---|---|
| `.github/workflows/ci.yml` | On every pull request, not again after the merge (D91; a branch without a pull request isn't checked). Update the branch with `main` before merging, so what was checked is what lands. `checks`: backend and frontend lint, types and tests, the API types up to date, pip-audit and npm audit, Terraform fmt and validate, e2e. `production-images`: builds the production images, checks the API's Python imports the app and Caddy has its Route 53 module (D71); runs after `checks`, only when the change touches the images' inputs (Dockerfiles, `pyproject.toml`, `uv.lock`, `ci.yml`) or while the repository variable `PRODUCTION_IMAGES_CHECK` is `true`. A skipped run still passes the required check |
| `.github/workflows/plan.yml` | By hand: `terraform plan` with `teacher-plan` |
| `.github/workflows/deploy.yml` | By hand, `main` only, one at a time: `deploy`, `infra`, `site` or `prepare`. Building happens in jobs with no AWS access; only the last job has the role (D44) |
| `.github/dependabot.yml` | Monthly pull requests: actions, base images, uv, npm, Terraform. No majors (D71) |
| `deploy/deploy.sh` | What the workflows run, and what runs from a machine: build the web app and the arm64 images, push the images, record the tag in SSM, apply Terraform, upload the web app |
| `deploy/backup/` | The backup task's image: Postgres 18's `pg_dump` and the AWS CLI, and `backup.sh` (dump to the bucket, check its size, send the heartbeat) |
| `deploy/proxy/` | Caddy's image (with the `caddy-dns/route53` module) and `Caddyfile`: TLS by DNS-01, the origin-secret check, "updating" for its own errors (D66), log scrubbing |
| `backend/Dockerfile.prod` | The API's image: multi-stage, non-root, OS packages upgraded at build |

Merging never deploys: Plan and Deploy only run when started from the Actions tab.
