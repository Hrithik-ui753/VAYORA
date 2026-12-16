# Phase 9 - AWS Development Deployment Readiness

Project: Clear Air Window backend
Directory: `D:\PERSONAL-PROJECTS\VAYORA\backend`

## AWS environment verification

- AWS CLI: installed (`aws-cli/2.44.1`).
- SAM CLI: installed (`1.175.0`) but not on the shell `PATH`; use the full path or add it to `PATH`.
- Python: 3.12.10.
- AWS credentials: not configured in this environment.
- AWS region: not configured in this environment.
- Caller identity: not available because credentials are missing.
- No AWS resources were created and no deployment was performed.

Do not print or commit credentials. Configure a named profile before deployment.

## Configuration review

- Cognito User Pool, app client and admin group are defined in the template.
- API Gateway protects only `POST /grounds` and `POST /notifications/subscribe`.
- Public read endpoints remain public.
- CORS origins come from the `CorsOrigins` parameter.
- CPCB is disabled by default (`CpcbEnabled=false`).
- The ingestion schedule can be disabled with `IngestionScheduleEnabled=false`.
- API documentation is disabled by default (`EnableApiDocs=false`).
- SNS topic encryption uses `alias/aws/sns`.
- SNS subscription filters use `ground_id`.
- IAM permissions are split by function and remain least-privilege.
- DynamoDB tables use pay-per-request billing and retain on deletion.
- DynamoDB encryption at rest is explicitly enabled.

## Configuration gaps

- AWS credentials and region are missing locally.
- SAM CLI is not on `PATH`.
- No frontend origin has been chosen for production-like CORS.
- No CPCB secret has been created in AWS.
- Point-in-time recovery and deletion protection are not enabled on DynamoDB tables.
- No CloudWatch alarms or budget alerts are defined.
- Admin users must be added to the Cognito `admin` group after deployment.

## Potential costs and resources

Expected development resources:
- Two Lambda functions.
- One API Gateway REST API.
- Five DynamoDB tables.
- One SNS topic and email subscriptions.
- One EventBridge Scheduler schedule.
- One Cognito User Pool and app client.
- CloudWatch Logs and an S3 deployment bucket.

Costs should stay low for development if the stack is deleted after testing. DynamoDB
tables are retained on stack deletion and may need manual cleanup.

## Deployment blockers

- Missing AWS credentials.
- Missing AWS region configuration.
- SAM CLI not on `PATH`.
- No user approval to deploy.

## Exact deployment commands

Configure credentials first:

```bash
aws configure --profile clear-air-window-dev
```

Verify without exposing secrets:

```bash
aws sts get-caller-identity --profile clear-air-window-dev
aws configure get region --profile clear-air-window-dev
```

Validate, build and test:

```bash
cd D:\PERSONAL-PROJECTS\VAYORA\backend
python -m pytest -q
python -m compileall -q app scripts tests
"/c/Program Files/Amazon/AWSSAMCLI/bin/sam.cmd" validate --lint --template infrastructure/template.yaml
"/c/Program Files/Amazon/AWSSAMCLI/bin/sam.cmd" build --template infrastructure/template.yaml
```

First development deployment, after approval:

```bash
"/c/Program Files/Amazon/AWSSAMCLI/bin/sam.cmd" deploy --guided --profile clear-air-window-dev
```

Recommended guided answers:
- Stack Name: `clear-air-window-backend`
- AWS Region: `ap-south-1`
- StageName: `dev`
- IngestionScheduleEnabled: `false`
- CpcbEnabled: `false`
- CorsOrigins: your frontend origin or `http://localhost:3000`
- EnableApiDocs: `false`
- Confirm changeset: `Y`
- Allow SAM CLI IAM role creation: `Y`
- Disable rollback: `N`
- Save arguments to samconfig.toml: `Y`

Non-guided equivalent:

```bash
"/c/Program Files/Amazon/AWSSAMCLI/bin/sam.cmd" deploy \
  --profile clear-air-window-dev \
  --stack-name clear-air-window-backend \
  --region ap-south-1 \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
  "StageName=dev IngestionScheduleEnabled=false CpcbEnabled=false CorsOrigins=http://localhost:3000 EnableApiDocs=false"
```

Retrieve outputs:

```bash
aws cloudformation describe-stacks \
  --profile clear-air-window-dev \
  --region ap-south-1 \
  --stack-name clear-air-window-backend \
  --query "Stacks[0].Outputs" \
  --output table
```

Seed grounds after deployment:

```bash
python scripts/seed_grounds.py --stack-name clear-air-window-backend
```

## Rollback instructions

If deployment fails, CloudFormation rolls back automatically. To delete the stack:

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

Check for retained DynamoDB tables after deletion and delete them manually if needed.

## Deployment checklist

- [ ] AWS profile configured.
- [ ] Region set to `ap-south-1`.
- [ ] SAM CLI available on `PATH` or full path used.
- [ ] Tests pass.
- [ ] Compile check passes.
- [ ] SAM validation passes.
- [ ] SAM build passes.
- [ ] Frontend origin chosen.
- [ ] Cognito admin users planned.
- [ ] CPCB secret plan documented.
- [ ] Cost and cleanup plan understood.
- [ ] Explicit user approval received.

## Test results

- `sam validate --lint --template infrastructure/template.yaml`: valid SAM template, no lint errors.
- `sam build --template infrastructure/template.yaml`: build succeeded.
- `python -m pytest -q`: 218 passed, 1 warning.
- `python -m compileall -q app scripts tests`: passed.

Deployment was not performed. Approval is required before any AWS resource creation.
