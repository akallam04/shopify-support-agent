#!/bin/sh
set -eu

AWS_REGION="${AWS_REGION:-us-east-1}"
ROLE_NAME="${KEEP_WARM_ROLE:-aurora-keep-warm-scheduler}"
TARGETS="${KEEP_WARM_TARGETS:-aurora-support=aurora-keep-warm aurora-support-stream=aurora-stream-keep-warm}"
EVENT=deploy/keep-warm-event.json

if [ ! -f "$EVENT" ]; then
  echo "run this from the repo root: sh deploy/keep_warm.sh" >&2
  exit 1
fi

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
GROUP_ARN="arn:aws:scheduler:$AWS_REGION:$ACCOUNT:schedule-group/default"
ROLE_ARN="arn:aws:iam::$ACCOUNT:role/$ROLE_NAME"

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

: > "$WORK/targets"
for pair in $TARGETS; do
  function=${pair%%=*}
  if arn=$(aws lambda get-function --function-name "$function" --region "$AWS_REGION" --query Configuration.FunctionArn --output text 2>/dev/null); then
    echo "$pair=$arn" >> "$WORK/targets"
  else
    echo "skipped $function: it does not exist yet"
  fi
done
if [ ! -s "$WORK/targets" ]; then
  echo "no functions to keep warm" >&2
  exit 1
fi

cat > "$WORK/trust.json" <<JSON
{"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "scheduler.amazonaws.com"}, "Action": "sts:AssumeRole",
  "Condition": {"StringEquals": {"aws:SourceAccount": "$ACCOUNT", "aws:SourceArn": "$GROUP_ARN"}}}]}
JSON
TARGETS_FILE="$WORK/targets" POLICY="$WORK/invoke.json" python3 -c '
import json, os
arns = [line.strip().split("=", 2)[2] for line in open(os.environ["TARGETS_FILE"]) if line.strip()]
resources = [r for arn in arns for r in (arn, arn + ":*")]
policy = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": resources}]}
json.dump(policy, open(os.environ["POLICY"], "w"))
'

if ! aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document "file://$WORK/trust.json" \
    --description "Lets EventBridge Scheduler call the health check" >/dev/null
  echo "created role $ROLE_NAME"
  sleep 10
else
  aws iam update-assume-role-policy --role-name "$ROLE_NAME" --policy-document "file://$WORK/trust.json"
fi
aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name invoke-health-check --policy-document "file://$WORK/invoke.json"

while IFS="=" read -r function schedule arn; do
  FUNCTION_ARN="$arn" ROLE_ARN="$ROLE_ARN" EVENT="$EVENT" TARGET="$WORK/target.json" python3 -c '
import json, os
event = json.load(open(os.environ["EVENT"]))
target = {
    "Arn": os.environ["FUNCTION_ARN"],
    "RoleArn": os.environ["ROLE_ARN"],
    "Input": json.dumps(event),
    "RetryPolicy": {"MaximumRetryAttempts": 0, "MaximumEventAgeInSeconds": 60},
}
json.dump(target, open(os.environ["TARGET"], "w"))
' </dev/null
  action=create-schedule
  if aws scheduler get-schedule --name "$schedule" --region "$AWS_REGION" </dev/null >/dev/null 2>&1; then
    action=update-schedule
  fi
  done_ok=no
  for attempt in 1 2 3 4 5 6; do
    if aws scheduler "$action" --name "$schedule" --region "$AWS_REGION" \
      --schedule-expression "rate(5 minutes)" --flexible-time-window Mode=OFF --state ENABLED \
      --description "Calls GET /health on the Lambda every 5 minutes; no model call" \
      --target "file://$WORK/target.json" </dev/null >/dev/null; then
      echo "$action: $schedule calls GET /health on $function every 5 minutes"
      done_ok=yes
      break
    fi
    echo "waiting for the role to reach the scheduler ($attempt)"
    sleep 10
  done
  [ "$done_ok" = yes ] || exit 1
done < "$WORK/targets"
