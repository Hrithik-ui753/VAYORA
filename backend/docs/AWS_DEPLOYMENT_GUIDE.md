# AWS Deployment Guide — Clear Air Window Backend

This guide prepares a controlled development deployment. It does not deploy
anything by itself. Do not run the deployment commands until the prerequisites
are complete.

## 1. Prerequisites

- Python 3.12.
- AWS account with permission to create the resources in this template.
- AWS CLI v2.
- AWS SAM CLI.
- A configured AWS named profile or environment credentials.
- Optional frontend origin for CORS.
- Optional CPCB secret in AWS Secrets Manager or SSM before enabling CPCB.

## 2. Install AWS CLI and SAM CLI on Windows

AWS CLI:

```powershell
msiexec.exe /i https://awscli.amazonaws.com/AWSCLIV2.msi
```

AWS SAM CLI:

```powershell
msiexec.exe /i https://github.com/aws/aws-sam-cli/releases/latest/download/AWSSAMCLI.msi
```

Alternative with pip (only if approved):

```powershell
python -m pip install --upgrade aws-sam-cli
```

Verify:

```bash
aws --version
sam --version
python --version
```

## 3. Configure AWS credentials

Do not print or commit credentials. Use a named profile:

```bash
aws configure --profile clear-air-window-dev
```

Set region to `ap-south-1`. Verify without showing secrets:

```bash
aws sts get-caller-identity --profile clear-air-window-dev
aws configure get region --profile clear-air-window-dev
```

## 4. Deployment-user permissions

The deploying user needs CloudFormation, S3, IAM, Lambda, API Gateway, DynamoDB,
SNS, EventBridge Scheduler and CloudWatch Logs permissions. Lambda runtime
permissions are separate and are defined in `infrastructure/template.yaml`.

Typical deployment-user actions include:

- `cloudformation:CreateChangeSet`, `cloudformation:DescribeChangeSet`,
  `cloudformation:ExecuteChangeSet`, `cloudformation:DescribeStacks`,
  `cloudformation:DeleteStack`
- `s3:CreateBucket`, `s3:PutObject`, `s3:GetObject`
- `iam:CreateRole`, `iam:AttachRolePolicy`, `iam:PassRole`, `iam:TagRole`
- `lambda:CreateFunction`, `lambda:UpdateFunctionCode`,
  `lambda:UpdateFunctionConfiguration`
- `apigateway:*` for the REST API
- `dynamodb:CreateTable`, `dynamodb:DescribeTable`
- `sns:CreateTopic`, `sns:Subscribe`
- `scheduler:CreateSchedule`, `scheduler:DeleteSchedule`
- `logs:CreateLogGroup`

## 5. Validate and build

From the project root:

```bash
cd clear-air-window-backend
python -m pytest -q
python -m compileall -q app scripts tests
python scripts/generate_samples.py
sam validate --lint
sam build
```

Expected:
- Tests pass.
- Compilation passes.
- Sample generation passes.
- SAM validation passes.
- SAM build creates `.aws-sam/build`.

## 6. First development deployment

Use guided deployment for the first run:

```bash
sam deploy --guided --profile clear-air-window-dev
```

Recommended answers:

- Stack Name: `clear-air-window-backend`
- AWS Region: `ap-south-1`
- Parameter StageName: `dev`
- Parameter IngestionScheduleEnabled: `false` for the first safe deployment
- Parameter CpcbEnabled: `false` until a secret is configured
- Parameter CorsOrigins: your exact frontend origin (for example `https://app.example.com`; required, no wildcard)
- Parameter EnableApiDocs: `false`
- Confirm changeset: `Y`
- Allow SAM CLI IAM role creation: `Y`
- Disable rollback: `N`
- Save arguments to samconfig.toml: `Y`

Non-guided equivalent:

```bash
sam deploy \
  --profile clear-air-window-dev \
  --stack-name clear-air-window-backend \
  --region ap-south-1 \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
  "StageName=dev IngestionScheduleEnabled=false CpcbEnabled=false CorsOrigins=https://your-frontend.example.com EnableApiDocs=false"
```

## 7. Retrieve outputs

```bash
aws cloudformation describe-stacks \
  --profile clear-air-window-dev \
  --region ap-south-1 \
  --stack-name clear-air-window-backend \
  --query "Stacks[0].Outputs" \
  --output table
```

Useful outputs include `ApiUrl`, `AlertsTopicArn`, table names and the ingestion
schedule name.

## 8. Seed grounds

```bash
python scripts/seed_grounds.py --stack-name clear-air-window-backend
```

The script reads table and topic names from CloudFormation outputs. It does not
use hardcoded resource names.

## 9. API smoke tests

```bash
curl "$(aws cloudformation describe-stacks --profile clear-air-window-dev --region ap-south-1 --stack-name clear-air-window-backend --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)/health"
```

Then test:

- `GET /grounds`
- `POST /grounds`
- `GET /grounds/compare?ground_ids=...`
- `GET /air-quality/{ground_id}`
- `GET /practice-windows/{ground_id}`
- `POST /notifications/subscribe`

Swagger/OpenAPI should be disabled in `dev` because `EnableApiDocs=false`.

## 10. Inspect Lambda logs

```bash
sam logs --profile clear-air-window-dev --region ap-south-1 -n clear-air-window-dev-api --tail
sam logs --profile clear-air-window-dev --region ap-south-1 -n clear-air-window-dev-ingest --tail
```

Function names come from the `ApiFunctionName` and `IngestFunctionName` outputs.

## 11. Enable scheduled ingestion later

After smoke tests pass, update the stack with:

```bash
sam deploy \
  --profile clear-air-window-dev \
  --region ap-south-1 \
  --parameter-overrides "StageName=dev IngestionScheduleEnabled=true CpcbEnabled=false CorsOrigins=https://your-frontend.example.com"
```

## 12. Enable CPCB observed data later

Create the secret first, then deploy with:

```bash
sam deploy \
  --profile clear-air-window-dev \
  --region ap-south-1 \
  --parameter-overrides \
  "StageName=dev CpcbEnabled=true CorsOrigins=https://your-frontend.example.com CpcbSecretProvider=secretsmanager CpcbApiKeySecretName=clear-air-window/dev/cpcb-api-key"
```

Do not put the API key in source code or template parameters unless using the
existing `CpcbApiKey` parameter for local-only testing.

## 13. Rollback

If a deployment fails, CloudFormation rolls back automatically. To delete the
stack:

```bash
aws cloudformation delete-stack \
  --profile clear-air-window-dev \
  --region ap-south-1 \
  --stack-name clear-air-window-backend
```

Wait for deletion:

```bash
aws cloudformation wait stack-delete-complete \
  --profile clear-air-window-dev \
  --region ap-south-1 \
  --stack-name clear-air-window-backend
```

## 14. Cleanup

After testing, delete the stack to avoid charges. DynamoDB tables use `Retain`,
so verify whether retained tables should also be deleted manually. Remove the S3
deployment bucket only if it is not used by other stacks.

## 15. Remaining blockers

- AWS CLI is not installed in the current environment.
- AWS SAM CLI is not installed in the current environment.
- AWS credentials are not configured in the current environment.
- SAM validation and build could not be run locally.
- No AWS resources have been created.