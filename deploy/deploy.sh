#!/usr/bin/env bash
# Deploys the app to AWS (docs/cloud, TECH_SPEC D41, D43, D44). The Plan and Deploy
# workflows (.github/workflows/) run it; it also runs from your machine, in Git Bash:
#
#   deploy/deploy.sh prepare  first time only: the DNS zone and image registries; prints the
#                             name servers to delegate to
#   deploy/deploy.sh plan     show what Terraform would change; changes nothing
#   deploy/deploy.sh deploy   images, Terraform, the web app
#   deploy/deploy.sh infra    only Terraform, with the images already deployed (no builds)
#   deploy/deploy.sh site     only the web app
#
# Building runs other people's code (npm and pip packages, base images), so in GitHub it
# happens in jobs with no AWS access, and the deploy job only publishes what they built
# (review S16):
#
#   deploy/deploy.sh build-site          frontend/dist (APP_NAME from the environment)
#   deploy/deploy.sh build-images DIR    DIR/api.tar and DIR/proxy.tar (arm64)
#
# With IMAGES_DIR and SITE_BUILT=1 set, `deploy` and `site` publish those instead of building.
#
# On your machine the tools run in Docker (the `aws` and `terraform` compose services, with
# your AWS profile) and it asks before applying. In GitHub Actions (CI=true) they're the
# runner's own, and starting the workflow is the approval.
#
# Terraform's inputs (domain, app_name, admin_email, ...) come from TF_VAR_* in the
# workflow, or terraform/app/terraform.tfvars on your machine.
set -Eeuo pipefail # -E: the trap below also fires inside functions
# If a command fails, say which: tool errors can scroll out of sight in a long log.
trap 'echo "::error::deploy.sh stopped: \"$BASH_COMMAND\" failed (line $LINENO)" >&2' ERR
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash: leave /paths in docker arguments alone

NAME=${NAME:-teacher}
REGION=${AWS_REGION:-us-east-1}
PLAN=deploy.tfplan
IN_CI=${CI:-}
IMAGES=(api proxy backup)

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

# --- building (no AWS needed) ---

image_source() { # context and Dockerfile for an image
  case $1 in
    api) echo "backend backend/Dockerfile.prod" ;;
    proxy) echo "deploy/proxy deploy/proxy/Dockerfile" ;;
    backup) echo "deploy/backup deploy/backup/Dockerfile" ;;
  esac
}

build_images() {
  local dir=$1
  mkdir -p "$dir"
  for image in "${IMAGES[@]}"; do
    read -r context file <<<"$(image_source "$image")"
    say "Building $image (arm64)"
    docker buildx build --platform linux/arm64 -f "$file" -t "$NAME/$image:build" \
      --output "type=docker,dest=$dir/$image.tar" "$context"
  done
}

build_site() {
  local app_name=${APP_NAME:-}
  [[ -z $app_name ]] && app_name=$(tf output -raw app_name)
  # The commit, as in the image tag: error reports from browsers name it (TECH_SPEC D87).
  local version
  # In CI the build runs as root in a container, and git won't read a checkout another user
  # owns ("dubious ownership"): GitHub names the commit instead.
  if [[ -n ${GITHUB_SHA:-} ]]; then
    version=${GITHUB_SHA:0:12}
  else
    version=$(git rev-parse --short=12 HEAD)
  fi
  say "Building the web app"
  if [[ -n $IN_CI ]]; then
    # Install scripts are other people's code: not run here (review S16).
    (cd frontend && rm -rf dist && npm ci --ignore-scripts --no-audit --no-fund &&
      VITE_APP_NAME="$app_name" VITE_APP_VERSION="$version" npm run build)
  else
    docker compose run --rm -T --no-deps -e VITE_APP_NAME="$app_name" \
      -e VITE_APP_VERSION="$version" frontend sh -c "rm -rf dist && npm run build"
  fi
}

# --- publishing ---

# Each commit's images are pushed once: ECR tags are immutable, so a re-run reuses them.
publish_images() {
  local tag registry
  tag=$(commit_tag)
  registry="$(account).dkr.ecr.$REGION.amazonaws.com"
  aws ecr get-login-password | docker login --username AWS --password-stdin "$registry" >/dev/null
  for image in "${IMAGES[@]}"; do
    local target="$registry/$NAME/$image:$tag"
    if aws ecr describe-images --repository-name "$NAME/$image" \
      --image-ids imageTag="$tag" >/dev/null 2>&1; then
      say "$image:$tag is already pushed"
      continue
    fi
    if [[ -n ${IMAGES_DIR:-} ]]; then
      say "Pushing $image:$tag"
      docker load -i "$IMAGES_DIR/$image.tar" >/dev/null
      docker tag "$NAME/$image:build" "$target"
      docker push "$target" >/dev/null
    else
      read -r context file <<<"$(image_source "$image")"
      say "Building and pushing $image:$tag (arm64)"
      docker buildx build --platform linux/arm64 -f "$file" -t "$target" --push "$context"
    fi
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

publish_site() {
  local bucket distribution
  [[ ${SITE_BUILT:-} == 1 ]] || build_site
  bucket=$(tf output -raw site_bucket)
  distribution=$(tf output -raw distribution_id)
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
  build-site) build_site ;;
  build-images) build_images "${2:?Usage: deploy/deploy.sh build-images DIR}" ;;
  deploy)
    init
    publish_images
    infra
    publish_site
    say "Deployed: $(tf output -raw site_url)"
    ;;
  infra)
    init
    infra
    ;;
  site)
    init
    publish_site
    ;;
  *)
    echo "Usage: deploy/deploy.sh prepare|plan|deploy|infra|site|build-site|build-images DIR" >&2
    exit 2
    ;;
esac
