#!/bin/sh
set -eu
umask 077

AWS_REGION="${AWS_REGION:-us-east-1}"
SOURCE="${LAMBDA_FUNCTION:-aurora-support}"
FUNCTION="${STREAM_FUNCTION:-aurora-support-stream}"
ORIGIN="${1:?pass the site origin, for example https://shopify-support-agent.vercel.app}"

if [ ! -f deploy/Dockerfile ]; then
  echo "run this from the repo root: sh deploy/create_stream_function.sh <origin>" >&2
  exit 1
fi
if aws lambda get-function --function-name "$FUNCTION" --region "$AWS_REGION" >/dev/null 2>&1; then
  echo "$FUNCTION already exists; deploy.sh keeps its image current and sync_lambda_env.py its settings" >&2
  exit 1
fi

ROLE=$(aws lambda get-function-configuration --function-name "$SOURCE" --region "$AWS_REGION" --query Role --output text)
MEMORY=$(aws lambda get-function-configuration --function-name "$SOURCE" --region "$AWS_REGION" --query MemorySize --output text)
TIMEOUT=$(aws lambda get-function-configuration --function-name "$SOURCE" --region "$AWS_REGION" --query Timeout --output text)
IMAGE=$(aws lambda get-function --function-name "$SOURCE" --region "$AWS_REGION" --query Code.ImageUri --output text)

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

aws lambda get-function-configuration --function-name "$SOURCE" --region "$AWS_REGION" \
  --query Environment --output json > "$WORK/source.json"
SOURCE_ENV="$WORK/source.json" STREAM_ENV="$WORK/env.json" ORIGIN="$ORIGIN" python3 -c '
import json, os
variables = json.load(open(os.environ["SOURCE_ENV"]))["Variables"]
variables["AWS_LWA_INVOKE_MODE"] = "response_stream"
variables["CORS_ORIGINS"] = os.environ["ORIGIN"]
fd = os.open(os.environ["STREAM_ENV"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as fh:
    json.dump({"Variables": variables}, fh)
'
rm -f "$WORK/source.json"

aws lambda create-function \
  --function-name "$FUNCTION" \
  --package-type Image \
  --code "ImageUri=$IMAGE" \
  --role "$ROLE" \
  --architectures arm64 \
  --memory-size "$MEMORY" \
  --timeout "$TIMEOUT" \
  --region "$AWS_REGION" \
  --environment "file://$WORK/env.json" \
  --query FunctionName --output text >/dev/null
aws lambda wait function-active-v2 --function-name "$FUNCTION" --region "$AWS_REGION"
echo "created $FUNCTION from the image $SOURCE runs, with its settings plus response streaming"
