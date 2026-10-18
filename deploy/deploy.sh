#!/usr/bin/env bash
# Deploys the app to AWS (docs/DEPLOY.md, TECH_SPEC D41). From the repo root, in Git Bash:
#
#   deploy/deploy.sh          everything: build and push images, apply Terraform, upload the site
#   deploy/deploy.sh images   build and push the images, and record their tag
#   deploy/deploy.sh infra    terraform plan, ask, apply; wait for the services to settle
#   deploy/deploy.sh site     build the web app and upload it
#
# Everything runs in Docker (the `aws` and `terraform` services in docker-compose.yml) with
# your AWS profile. Images are tagged with the commit they're built from, so a deploy needs
# a clean working tree.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash: leave /paths in docker arguments alone

NAME=${NAME:-teacher}
REGION=${AWS_REGION:-us-east-1}
PLAN=deploy.tfplan

aws() { docker compose run --rm -T aws --region "$REGION" "$@"; }
tf() { docker compose run --rm -T terraform "$@"; }
say() { printf '\n== %s\n' "$*"; }

tag() {
  if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Commit first: a deploy is tagged with the commit it was built from." >&2
    exit 1
  fi
  git rev-parse --short=12 HEAD
}

images() {
  local tag account registry
  tag=$(tag)
  account=$(aws sts get-caller-identity --query Account --output text | tr -d '\r')
  registry="$account.dkr.ecr.$REGION.amazonaws.com"
  say "Building and pushing $tag (arm64) to $registry"
  aws ecr get-login-password | tr -d '\r' |
    docker login --username AWS --password-stdin "$registry" >/dev/null
  docker buildx build --platform linux/arm64 -f backend/Dockerfile.prod \
    -t "$registry/$NAME/api:$tag" --push backend
  docker buildx build --platform linux/arm64 \
    -t "$registry/$NAME/proxy:$tag" --push deploy/proxy
  aws ssm put-parameter --name "/$NAME/deploy/image_tag" --type String \
    --value "$tag" --overwrite >/dev/null
}

infra() {
  say "Planning"
  tf plan -input=false -out="$PLAN"
  read -r -p "Apply this plan? [y/N] " answer
  if [[ ! $answer =~ ^[Yy] ]]; then
    tf_rm_plan
    echo "Nothing applied."
    exit 1
  fi
  tf apply -input=false "$PLAN"
  tf_rm_plan
  say "Waiting for the services to settle"
  aws ecs wait services-stable --cluster "$(tf output -raw cluster | tr -d '\r')" \
    --services db api proxy
}

tf_rm_plan() { rm -f "terraform/app/$PLAN"; }

site() {
  local app_name bucket distribution
  app_name=$(tf output -raw app_name | tr -d '\r')
  bucket=$(tf output -raw site_bucket | tr -d '\r')
  distribution=$(tf output -raw distribution_id | tr -d '\r')
  say "Building the web app"
  docker compose run --rm -T --no-deps -e VITE_APP_NAME="$app_name" frontend \
    sh -c "rm -rf dist && npm run build"
  say "Uploading to $bucket"
  # Hashed file names never change: cache them for a year. Old ones stay, so a page loaded
  # just before the deploy still finds its files. index.html is always revalidated.
  aws s3 sync frontend/dist/assets "s3://$bucket/assets" \
    --cache-control "public, max-age=31536000, immutable"
  aws s3 sync frontend/dist "s3://$bucket" --exclude "assets/*" --cache-control "no-cache"
  aws cloudfront create-invalidation --distribution-id "$distribution" \
    --paths "/index.html" "/" >/dev/null
}

case "${1:-all}" in
  images) images ;;
  infra) infra ;;
  site) site ;;
  all) images && infra && site && say "Deployed: $(tf output -raw site_url | tr -d '\r')" ;;
  *)
    echo "Usage: deploy/deploy.sh [all|images|infra|site]" >&2
    exit 2
    ;;
esac
