#!/bin/sh
set -eu

AWS_REGION="${AWS_REGION:-us-east-1}"
FUNCTION="${STREAM_FUNCTION:-aurora-support-stream}"
API_NAME=aurora-support-stream-api
STAGE=prod
TEMPLATE=deploy/stream-api.json

if [ ! -f "$TEMPLATE" ]; then
  echo "run this from the repo root: sh deploy/create_stream_api.sh" >&2
  exit 1
fi

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
FUNCTION_ARN=$(aws lambda get-function --function-name "$FUNCTION" --region "$AWS_REGION" --query Configuration.FunctionArn --output text)
URI="arn:aws:apigateway:$AWS_REGION:lambda:path/2021-11-15/functions/$FUNCTION_ARN/response-streaming-invocations"

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
sed "s#STREAM_URI#$URI#g" "$TEMPLATE" > "$WORK/api.json"

API_ID=$(aws apigateway get-rest-apis --region "$AWS_REGION" --query "items[?name=='$API_NAME'].id | [0]" --output text)
if [ -z "$API_ID" ] || [ "$API_ID" = "None" ]; then
  API_ID=$(aws apigateway import-rest-api --region "$AWS_REGION" --parameters endpointConfigurationTypes=REGIONAL \
    --body "fileb://$WORK/api.json" --query id --output text)
  echo "created $API_NAME"
else
  aws apigateway put-rest-api --region "$AWS_REGION" --rest-api-id "$API_ID" --mode overwrite \
    --body "fileb://$WORK/api.json" >/dev/null
  echo "updated $API_NAME"
fi

aws apigateway create-deployment --region "$AWS_REGION" --rest-api-id "$API_ID" --stage-name "$STAGE" \
  --description "streaming routes" >/dev/null
aws apigateway update-stage --region "$AWS_REGION" --rest-api-id "$API_ID" --stage-name "$STAGE" \
  --patch-operations "op=replace,path=/*/*/throttling/burstLimit,value=5" "op=replace,path=/*/*/throttling/rateLimit,value=0.5" >/dev/null
echo "stage $STAGE: a burst of 5 requests, then 0.5 per second"

aws lambda remove-permission --function-name "$FUNCTION" --statement-id stream-api-invoke --region "$AWS_REGION" >/dev/null 2>&1 || true
aws lambda add-permission --function-name "$FUNCTION" --statement-id stream-api-invoke \
  --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:$AWS_REGION:$ACCOUNT:$API_ID/*" --region "$AWS_REGION" >/dev/null
echo "the API may invoke $FUNCTION"
echo "base URL for the api-stream meta tag: https://$API_ID.execute-api.$AWS_REGION.amazonaws.com/$STAGE"
