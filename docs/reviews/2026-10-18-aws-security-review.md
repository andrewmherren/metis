# Security Review: AWS Deployment and Current Code (2026-10-18)

> **Who ran it:** Claude (Claude Code, the agent that builds this app), at Drew's request, on code it had largely written itself. By reading `terraform/`, `deploy/`, the workflows and the images, with pip-audit and npm audit. Not an independent assessment.

Scope: the repo as of 2026-10-18, after D43 (deploying from GitHub Actions). It covers `terraform/` (bootstrap and app), `deploy/`, both GitHub workflows, the prod images, and the backend and frontend as they stand after D38–D43 (admin dashboard, model-key vault, Cognito, CloudFront). Lenses: OWASP Top 10 (2021), OWASP LLM Top 10, AWS Well-Architected security pillar, and GitHub Actions hardening guidance.

Numbering continues from the [architecture and security review](2026-10-18-architecture-security-review.md) (S1–S15), so commits can cite "review S16".

---

## Summary

- **The earlier findings are fixed.** S1–S15, B1 and B2 were checked against the code: spend metering and caps, timeouts and in-flight limits, security headers and the CSP, refresh rotation, prompt fencing with `<untrusted>`, error codes, Standard-level redaction, the body cap, owner-scoped repositories, verified emails, non-root locked images, pip-audit and npm audit in CI, and safe links.
- **The infrastructure is well designed for its size.** Port 443 is open to CloudFront only and also needs a secret header. IMDSv2 is required, with metadata blocked for non-root users. There's no SSH, and no AWS keys are stored in GitHub (OIDC). Disks and state are encrypted, the state bucket is TLS-only and versioned, ECR tags are immutable, prod refuses unsafe settings, and invite-only is on at launch.
- **Biggest risk: the deploy pipeline.** The job that holds AdministratorAccess also runs third-party code: npm install scripts, and actions pinned to tags (S16). Anyone who can push to `main` can deploy too (S17). Either way, one compromised dependency or GitHub account means the whole AWS account.
- **Next: the admin account and the proxy.** One password protects every admin power, including where the model key is sent (S18). The proxy runs as root on the host network, so the metadata block doesn't apply to it (S19).

| #   | Finding                                                                   | Severity                     | OWASP     |
| --- | ------------------------------------------------------------------------- | ---------------------------- | --------- |
| S16 | Deploy job runs third-party code while holding admin AWS credentials      | **High**                     | A08       |
| S17 | Write access to `main` is enough to deploy, with no review gate           | Medium                       | A01, A08  |
| S18 | Admin is single-factor, and can send the stored OpenAI key to any host    | Medium                       | A07, A10  |
| S19 | Proxy runs as root on the host network, so the metadata block misses it   | Medium                       | A05       |
| S20 | One actor can use up the whole app's daily budget once sign-ups are open  | Medium (when open), Low now  | A04       |
| S21 | Requests with made-up tokens make the server re-fetch Cognito's keys      | Low                          | A04, A07  |
| S22 | The origin secret is likely written to the proxy's logs                   | Low                          | A09, A02  |
| S23 | Port 80 is open to the internet on the origin's public address            | Low                          | A05       |
| S24 | No account-level audit or threat detection                                | Low                          | A09       |
| S25 | Server OS and base images aren't patched automatically                    | Low                          | A06       |
| S26 | A feedback note without a map shows every learner's recent events         | Low                          | A01       |
| S27 | Backups live in the same account, deletable by the deploy role            | Low                          | —         |
| S28 | Small header and cookie gaps                                              | Info                         | A05       |

---

## High

### S16. The deploy job runs third-party code with admin credentials

- `configure-aws-credentials` exports `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_SESSION_TOKEN` to **every later step** of the job. The role has `AdministratorAccess` (`terraform/bootstrap/main.tf`).
- Later steps run code nobody reviewed:
  - `deploy.sh site` runs `npm ci` on the runner. Every package's `preinstall`/`postinstall` script runs with those variables in its environment. This is exactly how the 2025 npm worms (Shai-Hulud and others) harvested cloud credentials.
  - Five third-party actions are pinned to moving tags (`@v3`, `@v4`): `setup-terraform`, `setup-qemu`, `setup-buildx`, `setup-node`, `configure-aws-credentials`. A retagged release runs with the same credentials, as in the tj-actions/changed-files compromise (March 2025).
- Impact: full control of the AWS account, including the database disk, every secret, Cognito users and billing.
- D43 already defers SHA pinning. It's listed here as High because of what the job holds.
- Fix, in order of value:
  1. **Build the web app in its own job with no `id-token` permission.** Upload `frontend/dist` as an artifact, and let the deploy job only download it and `aws s3 sync`. Also add `--ignore-scripts` to `npm ci` (check whether esbuild still installs; if it doesn't, run `npm rebuild esbuild`).
  2. Pin every action to a full commit SHA, with the tag as a comment. Let Dependabot's `github-actions` ecosystem keep them current.
  3. Narrow what any one run can do. Split the role into **plan** (`ReadOnlyAccess` plus the state bucket) and **apply** (admin). Most runs are `plan`. Add a permissions boundary to the apply role that denies `iam:CreateUser`, `iam:CreateAccessKey` outside `teacher-*`, `organizations:*` and `account:*`.

---

## Medium

### S17. Write access to `main` is enough to deploy

- The OIDC trust allows `repo:andrewmherren/teacher:ref:refs/heads/main`. That matches **any** workflow running on `main` that asks for `id-token: write`, not just `deploy.yml`. Today only `deploy.yml` asks, but a future workflow, or one edited in a direct push, would get admin too.
- Nothing in the repo shows branch protection or a ruleset. So "someone with write access" (the limit the bootstrap comment relies on) includes a stolen GitHub session or personal access token, with no second person involved.
- Fix:
  - Pin the trust to the workflow file. Set the repo's OIDC subject template to include `job_workflow_ref` (`PUT /repos/{owner}/{repo}/actions/oidc/customization/sub`), and match `…:job_workflow_ref:andrewmherren/teacher/.github/workflows/deploy.yml@refs/heads/main`.
  - Add a `production` **environment** to the deploy job and trust `repo:…:environment:production`. Required reviewers are free on public repos. On a private repo, a deployment-branch rule plus wait timers still help.
  - Add a ruleset on `main`: no force-push, no deletion, and status checks required (CI). Turn on 2FA for the GitHub account if it isn't already.

### S18. The admin is single-factor and can send the OpenAI key anywhere

- Cognito MFA is `OPTIONAL`, and the app can't tell whether an admin used it: Cognito access tokens carry no `amr`.
- The `openai_base_url` setting is editable from the dashboard (`app/runtime.py` KNOBS) and accepts any URL. An admin, or whoever has the admin's password, can:
  - set provider = openai with base URL = `https://attacker.example/v1`, and the stored OpenAI key goes there in the `Authorization` header with the next lesson (key theft, despite the write-only design of D42)
  - point it at internal addresses (SSRF from the API process; the metadata service is blocked for it, see S19)
- The other powers are large too: invite-only off, budgets raised, the feedback and audit timelines.
- Fix:
  - **Turn on TOTP for the admin account now** (a manual step).
  - Then enforce it. Either set `mfa_configuration = "ON"` (every account; TOTP needs no SMS cost), or put admins in a Cognito group with an MFA-required app client. Check the `cognito:groups` claim in `promote_admin` / `Admin.__init__`.
  - Take `openai_base_url` out of the dashboard (env/Terraform only), or tie the stored key to the host it was saved for: changing the host clears the key, so it must be re-entered.
  - Require `https://` for base URLs in prod (a `Settings` validator).

### S19. The proxy runs as root on the host network

- `user_data.sh` blocks `169.254.169.254` with `-m owner ! --uid-owner 0`. The API runs as uid 10001, so the block covers it. But the official `caddy` image runs as **root**. In host network mode, root inside the container is uid 0 to iptables, so **Caddy can reach the metadata service**.
- The server role includes `AmazonSSMManagedInstanceCore`, which grants `ssm:GetParameters` on `*`. The AWS-managed `aws/ssm` key lets account principals decrypt through SSM. So a Caddy compromise reads `/teacher/*`:
  - the database password
  - `SECRETS_KEY` (which unlocks the stored model keys)
  - the SMTP credentials: DKIM-signed mail as `no-reply@<domain>`, which is a phishing kit
- Caddy is the internet-facing process (port 80 is open to everyone, S23). The chance of an exploit is low (Go, well maintained). The impact is the app's whole secret set.
- Fix (cheap):
  - Run Caddy as non-root. In `deploy/proxy/Dockerfile`, `setcap cap_net_bind_service=+ep /usr/bin/caddy`, then `USER` a fixed uid that owns `/data/caddy` (chown in `user_data.sh`). Or set `user` in the task definition.
  - Optionally, deny the server role `ssm:GetParameter*` on `/teacher/*`: ECS reads them with the execution role, so the instance role doesn't need them.

### S20. One actor can use up the whole app's daily budget once sign-ups are open

- Invite-only blocks this today. When the admin turns it off:
  - The per-address write limit keys on the full `CloudFront-Viewer-Address`. An IPv6 client controls a /64 (2^64 addresses), so the limit doesn't hold. Reads aren't limited at all.
  - Each new anonymous learner gets `anonymous_daily_usd` ($0.50). Fifty of them use up the $20 `daily_budget_usd`, and then **every** learner is refused until midnight UTC. The cost cap works as designed, but it hands an attacker a cheap denial of service.
  - Cognito sign-up is open and uses Cognito's own sender (50 emails/day). Scripted sign-ups use up the quota, and real learners can't get codes or reset passwords.
- Fix (before turning invite-only off):
  - Key the limiter on the /64 for IPv6 (and the full address for IPv4).
  - Add a cap on new anonymous learners per address per day, and a separate (smaller) app-wide budget for anonymous spend, so accounts keep working when anonymous use is exhausted.
  - Switch Cognito to SES (`email_sending_account = "DEVELOPER"`), and consider AWS WAF on the Cognito pool and CloudFront with a rate-based rule (~$8/month, already noted in the deployment guide). That's the point where it pays off.

---

## Low

### S21. Requests with made-up tokens make the server re-fetch Cognito's keys

- `PyJWKClient.get_signing_key` **re-fetches the JWKS** whenever a token's `kid` isn't in the cache (default timeout 30 s). Any request with a garbage bearer token, including `GET /api/me`, which isn't rate-limited, costs an outbound HTTPS call and a threadpool worker.
- Each rejection also does a SELECT + UPDATE + commit on the single newest `TOKEN_REJECTED` row. That's one hot row, so floods serialize on its lock.
- Fix:
  - Read the unverified header first and reject a `kid` outside the cached set without refetching more than once per few minutes (wrap `PyJWKClient`, or set `lifespan` and handle misses yourself).
  - Count rejections per address in memory and write the aggregate once a minute.
  - Apply the address limiter to requests that carry a bad token, whatever the method.

### S22. The origin secret is likely written to the proxy's logs

- Caddy's access log records request headers, and redacts only `Cookie`, `Set-Cookie`, `Authorization` and `Proxy-Authorization` by default. `request_header -X-Origin-Verify` strips the header from the request **sent upstream**, but the log entry is written from the original request. So `X-Origin-Verify` probably appears in `/teacher/proxy` on every request. Confirm by looking at one entry in that log group.
- Anyone who can read the logs, plus their own CloudFront distribution pointed at `origin.<domain>`, gets past the origin check. Today that gains little, because there's no WAF to get around. It matters once there is one.
- Fix:
  - Filter the header out in the Caddyfile: `log { format filter { wrap console; request>headers>X-Origin-Verify delete } }`. Drop `request>headers>Cloudfront-Viewer-Address` too if IPs shouldn't be in logs (privacy).
  - Rotate the secret after the fix: `terraform apply -replace=random_password.origin`.

### S23. Port 80 is open to the internet on the origin's public address

- It's there for the Let's Encrypt HTTP-01 challenge. `origin.<domain>` is public DNS, so anyone can reach Caddy directly on :80 and skip CloudFront (and any future WAF or rate limit) to flood it.
- Fix: use the DNS-01 challenge through Route 53 (a Caddy build with the `route53` DNS module and a small IAM policy for the zone), then remove the :80 rule. Or drop Let's Encrypt and use a long-lived self-signed or private CA cert: CloudFront accepts it if the origin hostname matches and the CA is public. So in practice, use DNS-01.

### S24. No account-level audit or threat detection

- No CloudTrail trail: Event history covers 90 days of management events but can't be alerted on. No GuardDuty. CloudFront access logs are off. No alarms on API 5xx, `TOKEN_REJECTED` spikes or `ADMIN_*` security events.
- Fix (each is a few lines of Terraform):
  - one CloudTrail trail to a locked S3 bucket (management events are free for the first trail)
  - GuardDuty (about $1–4/month at this size)
  - a CloudWatch metric filter plus alarm on the API log group for `ADMIN_SECRET_CHANGED` / `ADMIN_SETTINGS_CHANGED`, mailed to `alert_email`
  - an alarm on `AWS:SignIn` for the root user

### S25. Server OS and base images aren't patched automatically

- `ignore_changes = [ami]`, plus "updates arrive by replacing the server" (the deployment guide), means the OS stays on its launch image until someone remembers.
- Base images are tags, not digests: `python:3.12-slim-bookworm`, `ghcr.io/astral-sh/uv:…`, `caddy:2.10.2-alpine`, `postgres:17.6-alpine`. ECR basic scanning reports findings, but nothing reads them.
- Fix:
  - a monthly calendar step to `-replace` the server (or SSM Patch Manager on a maintenance window)
  - pin images by digest, with Dependabot's `docker` ecosystem to bump them
  - an EventBridge rule that emails on ECR scan findings of HIGH and above

### S26. A feedback note without a map shows every learner's recent events

- `Admin.timeline` (`app/admin/service.py`) filters by `curriculum_id` only when the note has one. A full-context note sent from the home page or the courses page returns **every learner's** audit events in the 15 minutes before it.
- D29 says context is what the sender chose to share. Other learners didn't choose anything.
- Fix: always filter by the note's `learner_id` too (full-context notes always have one), and add a test.

### S27. Backups live in the same account, deletable by the deploy role

- DLM snapshots stay in the same account and region. Any admin principal, including the deploy role (S16, S17), can delete the volume's snapshots along with everything else. Ransomware-style deletion is the main threat to a one-server design.
- Fix (when there's real learner data): AWS Backup with a vault lock (compliance mode) for the data volume, or a cross-region copy in the DLM policy. Also test a restore once and write it in the deployment guide.

---

## Info

### S28. Small header and cookie gaps

- The middleware order: `audit_requests` is registered last, so it's outermost. Its early 413/429 responses, and the 500 handler (which runs in `ServerErrorMiddleware`), skip `security_headers`. These are JSON bodies, so the risk is minimal; register `security_headers` last to cover them.
- `/api/health` names the model provider to anyone. Return it only when not `is_prod`, or only to loopback.
- Name the anonymous cookie `__Host-learner`, so a subdomain can't set it over it.
- CSP: `img-src https:` allows image beacons to any host. Narrow it to `'self' data:` unless model output renders remote images. Add a `Permissions-Policy` (camera, microphone, geolocation off), and `report-to` once there's somewhere to send reports.

---

## OWASP Top 10 (2021) at a glance

| Category                           | Status                                                                                                                                                                                                                                                                                                   |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A01 Broken Access Control          | Good: ownership is structural (owner-scoped `Repository`), and `Admin` checks admin rights in its constructor for every route. S3 bucket private through OAC; CloudFront only. Gaps: S17, S26                                                                                                            |
| A02 Cryptographic Failures         | Good: TLS 1.2+ at both hops, HSTS, encrypted EBS and state, SecureString parameters, Fernet vault, 256-bit anonymous tokens hashed at rest. Note: `SECRETS_KEY` is in Terraform state; acceptable while state access equals admin                                                                        |
| A03 Injection                      | Good: no SQL built from strings; React text rendering with no `dangerouslySetInnerHTML`; links scheme-checked; `EmailMessage` refuses header injection; prompt fences can't be closed from inside                                                                                                        |
| A04 Insecure Design                | Good: spend caps, in-flight limits, body cap, invite-only start. Gaps: S20, S21                                                                                                                                                                                                                           |
| A05 Security Misconfiguration      | Good: prod refuses unsafe settings; docs off; `ALLOWED_HOSTS`; default SG emptied; no SSH; `enable_execute_command = false`. Gaps: S19, S23, S28                                                                                                                                                         |
| A06 Vulnerable Components          | Good: locked installs, pip-audit and npm audit in CI, ECR scan on push. Gap: S25                                                                                                                                                                                                                          |
| A07 Identification & Auth Failures | Good: RS256 only; iss/exp/iat/sub required; client claim and `token_use` checked; 5-minute access tokens; refresh rotation and revocation; `prevent_user_existence_errors`; verified email required for admin and invites. Gaps: S18, S21                                                                |
| A08 Software & Data Integrity      | **Weakest area:** S16, S17. Good: OIDC instead of stored keys, immutable ECR tags, a deploy is tied to its commit                                                                                                                                                                                         |
| A09 Logging & Monitoring           | Good: the app's security log and audit trail with retention; CloudWatch logs. Gaps: S22, S24                                                                                                                                                                                                              |
| A10 SSRF                           | Learners control no outbound URLs. Gap: S18 (admin-set base URL)                                                                                                                                                                                                                                          |

**LLM Top 10:** LLM01 prompt injection is fenced (S5 fixed). LLM02 output is rendered as text, links are checked. LLM10 unbounded consumption is metered and capped (S1 fixed; S20 is what's left). LLM06 excessive agency: none, since the only tool is Anthropic-hosted web search.

---

## Suggested order

1. Manual, today: TOTP on the admin account, a branch ruleset and 2FA on GitHub ([First deployment, part A](../cloud/first-deployment.md#a-github-10-minutes-in-the-browser-and-one-command)).
2. S16 and S17 together: split the web-app build into its own job, pin actions to SHAs, add the `production` environment, and pin the OIDC trust to `deploy.yml`.
3. S19 and S22: non-root Caddy and the log filter, one proxy change. Then rotate the origin secret.
4. S18: take `openai_base_url` out of the dashboard, and enforce MFA for admins.
5. Before turning invite-only off: S20 and S21.
6. Then S24–S27 as the beta grows.

---

## Resolution (2026-10-18)

Fixed the same day, before the first deploy; recorded as TECH_SPEC D44.

| # | Status | What changed |
|---|---|---|
| S16 | Fixed | The web app and images build in jobs with no AWS access (`npm ci --ignore-scripts`). Every action is pinned to a commit, with Dependabot. Separate plan (read-only) and deploy roles; the deploy role has a permissions boundary. |
| S17 | Fixed (repository settings: Drew) | Each role trusts one workflow file on `main` (`job_workflow_ref` in the OIDC subject). No `production` environment with a reviewer yet. 2FA and a ruleset on `main` are manual. |
| S18 | Fixed | Admin tools require an enrolled authenticator (Cognito `GetUser`), set up from the account menu. `OPENAI_BASE_URL` is infrastructure only, and every URL setting must be https in prod. |
| S19 | Fixed | Caddy runs as uid 10002 on 8443, and Postgres as its own user. The server role is denied `/teacher/*` parameters. |
| S20 | Fixed (WAF deferred) | IPv6 /64 keying, new anonymous learners per address per day, a separate anonymous budget, and Cognito email through SES once SES is out of its sandbox. |
| S21 | Fixed | Unknown `kid`s re-read the keys at most every 5 minutes, rejections are aggregated in memory, and 10 rejected tokens a minute per address are refused. |
| S22 | Fixed | Caddy's log filter drops `X-Origin-Verify`, `Cloudfront-Viewer-Address`, `Cookie` and `Authorization`. No rotation needed: never deployed. |
| S23 | Fixed | DNS-01 through Route 53 with a task role scoped to the challenge record. Port 80 is closed. |
| S24 | Fixed | CloudTrail, GuardDuty, an SNS topic, and alarms for admin changes, two-step enrolments, 500s, root sign-ins, GuardDuty findings and image findings. |
| S25 | Fixed | Digests pinned, Dependabot added, and a monthly server replacement ([operations](../cloud/operations.md)). |
| S26 | Fixed | Audit events carry `learner_id`, and a note's timeline is limited to its sender. |
| S27 | Partly (D86) | Nightly dumps go to a bucket in another region, locked against deletion for 30 days. It's in the same account, so a stolen account can still read them. |
| S28 | Fixed | Header middleware order, health hides the provider in prod, the `__Host-learner` cookie, CSP `img-src 'self' data:`, and a `Permissions-Policy`. |

