#!/bin/sh
set -eu

AWS_REGION="${AWS_REGION:-us-east-1}"
FUNCTION="${LAMBDA_FUNCTION:-aurora-support}"
STREAM_FUNCTION="${STREAM_FUNCTION:-aurora-support-stream}"
REPOSITORY="${ECR_REPOSITORY:-aurora-support}"
API_BASE="${API_BASE:-$(sed -n 's/.*name="api-base" content="\([^"]*\)".*/\1/p' frontend/index.html)}"
STREAM_BASE="${STREAM_BASE:-$(sed -n 's/.*name="api-stream" content="\([^"]*\)".*/\1/p' frontend/index.html)}"

if [ ! -f deploy/Dockerfile ]; then
  echo "run this from the repo root: sh deploy/deploy.sh" >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "start Docker first: the image is built locally" >&2
  exit 1
fi
if [ -n "$(git status --porcelain)" ]; then
  echo "commit first: images are tagged with the commit they were built from" >&2
  exit 1
fi

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com"
SHA=$(git rev-parse --short=12 HEAD)
IMAGE="$REGISTRY/$REPOSITORY:$SHA"

aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker buildx build --platform linux/arm64 --provenance=false -f deploy/Dockerfile --build-arg GIT_SHA="$SHA" -t "$IMAGE" --push .

for name in "$FUNCTION" "$STREAM_FUNCTION"; do
  if ! aws lambda get-function --function-name "$name" --region "$AWS_REGION" >/dev/null 2>&1; then
    echo "skipped $name: it does not exist yet (see deploy/README.md)"
    continue
  fi
  aws lambda update-function-code --function-name "$name" --image-uri "$IMAGE" --region "$AWS_REGION" >/dev/null
  aws lambda wait function-updated --function-name "$name" --region "$AWS_REGION"
  echo "deployed $IMAGE to $name"
done

warm() {
  for attempt in 1 2 3 4 5 6; do
    result=$(curl -s -o /dev/null -w "%{http_code} %{time_total}" --max-time 40 "$1/health") || true
    code=${result% *}
    echo "warm-up $attempt for $1: HTTP $code in ${result#* }s"
    if [ "$code" = "200" ]; then
      return 0
    fi
    sleep 5
  done
  echo "the new image did not answer $1/health after 6 tries" >&2
  return 1
}

warm "$API_BASE"
if [ -n "$STREAM_BASE" ]; then
  warm "$STREAM_BASE"
fi
