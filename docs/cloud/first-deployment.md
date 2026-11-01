# First deployment

Setting the app up in a new AWS account. Four parts, in this order: A and B are one-time setup, C deploys, D sets up the running app. Expect about an hour and a half, most of it waiting for DNS and certificates. What gets built: [README.md](README.md) and [infrastructure.md](infrastructure.md).

## A. GitHub (10 minutes, in the browser and one command)

Deploy rights follow from GitHub access, so lock GitHub down first.

1. **2FA on your GitHub account:** github.com > Settings > Password and authentication. Use an authenticator app or a passkey, not SMS.
2. **A ruleset on `main`:** the repository > Settings > Rules > Rulesets > New branch ruleset.
   - Target: the default branch.
   - Turn on: Restrict deletions, Block force pushes, Require status checks to pass (add the `checks` and `production-images` jobs from CI).
3. **Let AWS see which workflow is asking.** AWS trusts the Plan and Deploy workflows by their file names, which GitHub only puts in its sign-in token once this repository setting is changed. There's no page for it, so use the GitHub CLI (`winget install GitHub.cli`, then `gh auth login`):
   ```bash
   echo '{"use_default":false,"include_claim_keys":["repo","context","job_workflow_ref"]}' \
     | gh api -X PUT repos/andrewmherren/teacher/actions/oidc/customization/sub --input -
   gh api repos/andrewmherren/teacher/actions/oidc/customization/sub   # check: use_default false
   ```
4. **Secrets and variables:** the repository > Settings > Secrets and variables > Actions.

   | Kind | Name | Value |
   |---|---|---|
   | Secret | `AWS_ACCOUNT_ID` | the new account's 12-digit id |
   | Secret | `ADMIN_EMAIL` | the first admin: you |
   | Secret | `ALERT_EMAIL` | optional: alarms, budget alerts and Let's Encrypt (default: `ADMIN_EMAIL`) |
   | Variable | `APP_NAME` | the product's name |
   | Variable | `DOMAIN` | the site's full address, e.g. `tutor.example.com` |
   | Variable | `AWS_REGION` | optional (default `us-east-1`) |
   | Variable | `COGNITO_EMAIL_VIA_SES` | leave unset for now (step 14) |
   | Variable | `PRIVACY_EMAIL` | optional: privacy questions and data requests, in the privacy policy (default `privacy@liminalspark.com`) |
   | Variable | `LEGAL_EMAIL` | optional: questions about the terms (default `legal@liminalspark.com`) |
   | Variable | `GOVERNING_LAW` | optional: the US state whose law governs the terms (default `Tennessee`) |
   | Variable | `SUPPORT_EMAIL` | optional: shown to a locked account, to get in touch (default: `ADMIN_EMAIL`) |

   The emails are secrets because anyone with access to the repository can see workflow logs. Terraform keeps them out of plans too.

## B. AWS access from your machine (15 minutes)

Your organization signs in through IAM Identity Center, which lives in the **management (primary) account**. You give yourself access to the new account there, then make a CLI profile for it. Everything runs in Docker; the profile is saved in your `~/.aws` folder.

5. **Give yourself access to the new account** (AWS console, signed in to the management account):
   1. Open **IAM Identity Center**. From its dashboard (Settings summary), note the **AWS access portal URL** (like `https://d-1234567890.awsapps.com/start`) and the **Region** Identity Center is in.
   2. If there's no `AdministratorAccess` permission set yet: Permission sets > Create permission set > Predefined > AdministratorAccess > Next > Create.
   3. AWS accounts > tick the new account > **Assign users or groups** > choose yourself > Next > choose `AdministratorAccess` > Next > Submit.
6. **Make a CLI profile called `teacher`.** In Git Bash, from the repository folder:
   ```bash
   docker compose run --rm aws configure sso --use-device-code
   ```
   Answer its questions:

   | Prompt | Answer |
   |---|---|
   | SSO session name | `teacher` |
   | SSO start URL | the access portal URL from step 5 |
   | SSO region | Identity Center's Region from step 5 |
   | SSO registration scopes | press Enter (the default) |

   It then prints a web address and a code. Open the address, sign in as you normally do, check that the code matches, and approve. Back in the terminal:

   | Prompt | Answer |
   |---|---|
   | account | choose the new account (if there's only one, it's chosen for you) |
   | role | `AdministratorAccess` |
   | Default client Region | `us-east-1` (or your `AWS_REGION`) |
   | CLI default output format | `json` |
   | Profile name | `teacher` |

   Then add this line to `.env`, so the Docker tools use the profile. It's `DEPLOY_AWS_PROFILE`, not `AWS_PROFILE`, because the backend reads all of `.env` and would look for a profile it doesn't have. Only these tools use it; the GitHub workflows don't read `.env`.
   ```
   DEPLOY_AWS_PROFILE=teacher
   ```
   Check it. The `Account` it shows must be the new account's id, not the management account's:
   ```bash
   docker compose run --rm aws sts get-caller-identity
   ```
   The sign-in lasts a working day. When a command later says the token has expired: `docker compose run --rm aws sso login --use-device-code`.
7. **Bootstrap the account:** Terraform's state bucket, and the two roles GitHub uses. `teacher-plan` is read only; `teacher-deploy` has a permissions boundary.
   ```bash
   docker compose run --rm -w /work/terraform/bootstrap terraform init
   docker compose run --rm -w /work/terraform/bootstrap terraform apply
   ```
   Type `yes` when it asks. Each role trusts one workflow file on `main` of `andrewmherren/teacher`, which is why step 3 comes first. GitHub names the repository by its numeric ids in that check (`github_repository_ids` in `terraform/bootstrap/main.tf`); a failed sign-in in CloudTrail shows the exact name it sent. This is the only Terraform you run from your machine.

## C. Deploy (about an hour, mostly waiting)

From here on it's GitHub: Actions > choose the workflow > Run workflow (branch `main`). **Plan** shows what would change; **Deploy** changes it.

8. **Deploy with `prepare`.** It creates the site's DNS zone and the image registries. Its log ends with four name servers, like `ns-123.awsdns-45.com`.
9. **Delegate the subdomain**, in the account that owns the parent domain's Route 53 zone (manual):
   - Route 53 > Hosted zones > the parent domain > Create record. Record name: your subdomain (e.g. `tutor`). Type: **NS**. Value: the four name servers from step 8, one per line.
   - If the parent zone has **CAA** records, add `0 issue "amazon.com"` and `0 issue "letsencrypt.org"` too.
10. **Deploy with `deploy`.**
    - Two jobs with no AWS access build the web app and the images (arm64). The last job pushes the images (tagged with the commit), applies Terraform and uploads the web app.
    - The first run takes 30-60 minutes: it waits for the certificate (which needs step 9), CloudFront and the server.
    - The site may answer with errors for a few minutes afterwards, while the server gets its own certificate.

## D. Set the app up (20 minutes)

11. **Sign up, and set up two-step sign-in at once.**
    - Open the site and create an account with `ADMIN_EMAIL`. Cognito emails a code; enter it.
    - Agree to the terms when the app asks.
    - Account menu (top right) > Two-step sign-in > **Set up**. Scan the QR code with an authenticator app (Google Authenticator, 1Password, ...), or type the key, then enter the 6-digit code it shows. Afterwards it lives under Account and security.
    - Setting it up signs you out everywhere. Sign in again with a code: admin tools only open in a session that used one (TECH_SPEC D48).
    - Do this before anything else. The admin tools stay locked until you do, and until then your password alone would let someone else set one up first.
12. **Admin dashboard** (account menu). What each tab does: [product/admin.md](../product/admin.md).
    - **Model keys:** paste your Anthropic (or OpenAI) API key.
    - **Settings:** the provider, models, limits, teaching and retention. Everything the running app does is set here, not in deployment settings.
    - **Invites:** add your friends. The app starts invite only, and only invited emails can sign up.
13. **Alerts and spend:**
    - AWS emails `ALERT_EMAIL` once, asking you to confirm the alerts subscription. Until you click it, no alarm reaches you.
    - In the model provider's console, set a monthly spend limit and an email alert. AWS Budgets already emails you at 80% of `monthly_budget_usd` (default $25).
14. **Email for everyone (manual, takes about a day):**
    - New AWS accounts can only email addresses verified in SES (its "sandbox"). SES console > Account dashboard > **Request production access**. Describe it as "transactional: invites and email verification for a small invite-only app."
    - Until it's approved, invite emails only reach addresses you verify in SES yourself.
    - Once approved, add the repository variable `COGNITO_EMAIL_VIA_SES` = `true` and run Deploy (`deploy`) again. Cognito then sends sign-up codes from your domain through SES, instead of its own sender, which allows only 50 a day.
