#!/usr/bin/env bash
# Deploys the app to AWS (docs/DEPLOY.md, TECH_SPEC D41, D43). The Deploy workflow
# (.github/workflows/deploy.yml) runs it; it also runs from your machine, in Git Bash:
#
#   deploy/deploy.sh prepare  first time only: the DNS zone and image registries; prints the
#                             name servers to delegate to
#   deploy/deploy.sh plan     show what Terraform would change; changes nothing
#   deploy/deploy.sh deploy   build and push images, apply Terraform, upload the site
#   deploy/deploy.sh site     only build and upload the web app
#
# On your machine the tools run in Docker (the `aws` and `terraform` compose services, with
# your AWS profile) and it asks before applying. In GitHub Actions (CI=true) they're the
# runner's own, and starting the workflow is the approval.
#
# Terraform's inputs (domain, app_name, admin_email, ...) come from TF_VAR_* in the
# workflow, or terraform/app/terraform.tfvars on your machine.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash: leave /paths in docker arguments alone

NAME=${NAME:-teacher}
REGION=${AWS_REGION:-us-east-1}
PLAN=deploy.tfplan
IN_CI=${CI:-}

if [[ -n $IN_CI ]]; then
  aws() { command aws --region "$REGION" "$@"; }
  tf() { terraform -chdir=terraform/app "$@"; }
else
  aws() { docker compose run --rm -T aws --region "$REGION" "$@" | tr -d '\r'; }
  tf() { docker compose run --rm -T terraform "$@" | tr -d '\r'; }
fi
say() { printf '\n== %s\n' "$*"; }

confirm() {
  [[ -n $IN_CI ]] && return 0
  read -r -p "$1 [y/N] " answer
  [[ $answer =~ ^[Yy] ]]
}

commit_tag() {
  if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Commit first: a deploy is tagged with the commit it was built from." >&2
    exit 1
  fi
  git rev-parse --short=12 HEAD
}

account() { aws sts get-caller-identity --query Account --output text; }

# The state bucket is named after the account (terraform/bootstrap), so nothing about the
# backend needs configuring.
init() {
  say "Terraform init"
  tf init -input=false -reconfigure \
    -backend-config="bucket=$NAME-tfstate-$(account)" -backend-config="region=$REGION" >/dev/null
}

prepare() {
  init
  say "The DNS zone and image registries"
  tf apply -input=false -auto-approve \
    -target=aws_route53_zone.site -target=aws_ecr_repository.image
  say "Delegate the domain: an NS record in the parent zone with these name servers"
  tf output name_servers
}

plan() {
  init
  tf plan -input=false
}

# Each commit is built once: ECR tags are immutable, so a re-run reuses the images.
images() {
  local tag registry
  tag=$(commit_tag)
  registry="$(account).dkr.ecr.$REGION.amazonaws.com"
  aws ecr get-login-password | docker login --username AWS --password-stdin "$registry" >/dev/null
  for image in api proxy; do
    if aws ecr describe-images --repository-name "$NAME/$image" \
      --image-ids imageTag="$tag" >/dev/null 2>&1; then
      say "$image:$tag is already built"
      continue
    fi
    say "Building $image:$tag (arm64)"
    local context=backend file=backend/Dockerfile.prod
    [[ $image == proxy ]] && context=deploy/proxy file=deploy/proxy/Dockerfile
    docker buildx build --platform linux/arm64 -f "$file" \
      -t "$registry/$NAME/$image:$tag" --push "$context"
  done
  aws ssm put-parameter --name "/$NAME/deploy/image_tag" --type String \
    --value "$tag" --overwrite >/dev/null
}

infra() {
  say "Planning"
  tf plan -input=false -out="$PLAN"
  if ! confirm "Apply this plan?"; then
    rm -f "terraform/app/$PLAN"
    echo "Nothing applied."
    exit 1
  fi
  tf apply -input=false "$PLAN"
  rm -f "terraform/app/$PLAN"
  say "Waiting for the services to settle"
  aws ecs wait services-stable --cluster "$(tf output -raw cluster)" --services db api proxy
}

site() {
  local app_name bucket distribution
  app_name=$(tf output -raw app_name)
  bucket=$(tf output -raw site_bucket)
  distribution=$(tf output -raw distribution_id)
  say "Building the web app"
  if [[ -n $IN_CI ]]; then
    (cd frontend && rm -rf dist && npm ci --no-audit --no-fund && VITE_APP_NAME="$app_name" npm run build)
  else
    docker compose run --rm -T --no-deps -e VITE_APP_NAME="$app_name" frontend \
      sh -c "rm -rf dist && npm run build"
  fi
  say "Uploading to $bucket"
  # Hashed file names never change: cache them for a year. Old ones stay, so a page loaded
  # just before the deploy still finds its files. index.html is always revalidated.
  aws s3 sync frontend/dist/assets "s3://$bucket/assets" \
    --cache-control "public, max-age=31536000, immutable"
  aws s3 sync frontend/dist "s3://$bucket" --exclude "assets/*" --cache-control "no-cache"
  aws cloudfront create-invalidation --distribution-id "$distribution" \
    --paths "/index.html" "/" >/dev/null
}

case "${1:-}" in
  prepare) prepare ;;
  plan) plan ;;
  deploy)
    init
    images
    infra
    site
    say "Deployed: $(tf output -raw site_url)"
    ;;
  site)
    init
    site
    ;;
  *)
    echo "Usage: deploy/deploy.sh prepare|plan|deploy|site" >&2
    exit 2
    ;;
esac
