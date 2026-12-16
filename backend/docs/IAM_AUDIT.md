# AWS IAM Audit — Clear Air Window Backend

Scope: `infrastructure/template.yaml`, application AWS clients, repository
operations, notification delivery and CPCB secret resolution. No deployment was
performed.

## 1. Permission-to-operation mapping

| Operation | AWS service | IAM action | Lambda / principal | Resource | Conditional | Present |
|---|---|---|---|---|---|---|
| Read ground | DynamoDB | `dynamodb:GetItem` | API, Ingestion | Grounds table ARN | No | Yes |
| Create/update ground | DynamoDB | `dynamodb:PutItem` | API, Ingestion | Grounds table ARN | No | Yes |
| List grounds by city/all | DynamoDB | `dynamodb:Query` | API, Ingestion | Grounds table + index ARNs | No | Yes |
| Replace forecast slots | DynamoDB | `dynamodb:Query`, `dynamodb:BatchWriteItem` | Ingestion | Forecasts table ARN | No | Yes |
| Read forecast | DynamoDB | `dynamodb:Query` | API, Ingestion | Forecasts table ARN | No | Yes |
| Store observed record | DynamoDB | `dynamodb:PutItem` | Ingestion | Observations table ARN | No | Yes |
| Read latest observed | DynamoDB | `dynamodb:Query` | API, Ingestion | Observations table ARN | No | Yes |
| Cache recommendation | DynamoDB | `dynamodb:PutItem` | API, Ingestion | Recommendations table ARN | No | Yes |
| Read cached recommendation | DynamoDB | `dynamodb:Query` | API, Ingestion | Recommendations table ARN | No | Yes |
| Create subscription | DynamoDB | `dynamodb:PutItem` | API, Ingestion | Notification preferences table ARN | No | Yes |
| Update subscription (CAS) | DynamoDB | `dynamodb:PutItem` | API, Ingestion | Notification preferences table ARN | No | Yes |
| Read subscription | DynamoDB | `dynamodb:GetItem` | API, Ingestion | Notification preferences table ARN | No | Yes |
| List subscriptions | DynamoDB | `dynamodb:Query` | API, Ingestion | Notification preferences table ARN | No | Yes |
| Publish alert | SNS | `sns:Publish` | Ingestion | Alerts topic ARN | No | Yes |
| Create filtered email subscription | SNS | `sns:Subscribe` | API | Alerts topic ARN | No | Yes |
| Read CPCB secret (Secrets Manager) | Secrets Manager | `secretsmanager:GetSecretValue` | Ingestion | Secret ARN (with suffix wildcard) | Yes (`CpcbSecretsManager` and name present) | Yes |
| Read CPCB secret (SSM) | SSM | `ssm:GetParameter` | Ingestion | Parameter ARN | Yes (`CpcbSsm` and name present) | Yes |
| Decrypt custom KMS key | KMS | `kms:Decrypt` | Ingestion | Configured KMS key ARN | Yes (`HasCpcbKmsKey`) | Yes |
| Invoke ingestion Lambda | Lambda | `lambda:InvokeFunction` | EventBridge Scheduler role | Ingestion function ARN | No | Yes |
| Write logs | CloudWatch Logs | `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` | Both Lambdas | Auto-generated log groups | No | Via SAM basic execution role |
| Describe stack for seeding | CloudFormation | `cloudformation:DescribeStacks` | Operator / seed script | Stack ARN | No | Operator permission, not Lambda |

No use of `Scan`, `DeleteItem`, `UpdateItem`, `BatchGetItem`, `sns:Unsubscribe`,
`sns:ListSubscriptionsByTopic`, `ssm:GetParameters`, or `secretsmanager:*` was
found in application code.

## 2. Lambda-by-Lambda IAM mapping

### ApiFunction
- DynamoDB: `GetItem`, `PutItem`, `Query` on all five tables and the Grounds GSI.
- SNS: `sns:Subscribe` on the Alerts topic (used by the notification registrar).
- No `sns:Publish`, no `BatchWriteItem`, no secret access.

### IngestFunction
- DynamoDB: `GetItem`, `PutItem`, `Query`, `BatchWriteItem` on all five tables and
  the Grounds GSI.
- SNS: `sns:Publish` on the Alerts topic.
- Secrets Manager / SSM / KMS: conditional on CPCB configuration, restricted to
  the configured secret or parameter ARN.

### SchedulerInvokeRole
- `sts:AssumeRole` trust: `scheduler.amazonaws.com`.
- `lambda:InvokeFunction` on the ingestion function ARN and its qualified ARN.

## 3. DynamoDB verification

All repository operations use `GetItem`, `PutItem`, `Query` or `BatchWriteItem`.
No `Scan` or single-item `DeleteItem` is used. Conditional writes are used for
ground creation, observed records and subscription CAS. Index ARNs are included
through `${GroundsTable.Arn}/index/*`.

## 4. SNS verification

- `sns:Publish` is only on the ingestion Lambda.
- `sns:Subscribe` is only on the API Lambda.
- Filter policies are set in the `Subscribe` request via `Attributes`, so
  `sns:SetSubscriptionAttributes` is not needed at runtime.
- The topic ARN is injected into both Lambda environments as `SNS_TOPIC_ARN`.
- SNS topic uses `alias/aws/sns` encryption.

## 5. Secrets Manager and SSM verification

- Secrets Manager path uses `secretsmanager:GetSecretValue` only.
- SSM path uses `ssm:GetParameter` with `WithDecryption=True`.
- `ssm:GetParameters` is not used.
- `kms:Decrypt` is granted only when `CpcbSecretKmsKeyArn` is supplied.
- Secret ARNs are restricted to the configured name. The Secrets Manager ARN
  includes the standard generated suffix wildcard because AWS appends six random
  characters to the secret ARN.

## 6. Other AWS permissions

- CloudWatch Logs come from the SAM-generated basic execution role.
- API Gateway integration is managed by SAM through `AWS::Serverless::Api` events.
- EventBridge Scheduler permissions are isolated in `SchedulerInvokeRole`.
- Deployment-time operator permissions (CloudFormation, DynamoDB, Lambda, SNS,
  IAM role creation) are separate from Lambda runtime permissions.

## 7. Missing permissions

None identified for the current application code paths.

## 8. Excessive permissions removed

- Removed `dynamodb:BatchWriteItem` from the API Lambda. The API repository
  layer does not use batch writes; only ingestion does.
- Split the CPCB secret permission so Secrets Manager and SSM actions are not
  both granted when only one provider is selected.
- Secret permissions remain conditional on `CpcbApiKeySecretName` being set.

## 9. Changes made

- `infrastructure/template.yaml`: split secret permissions; removed unnecessary
  API batch-write permission; retained resource ARN restrictions and tags.
- `tests/test_infrastructure.py`: API IAM expectation updated to exclude
  `BatchWriteItem`.

## 10. Remaining IAM risks

- The Secrets Manager ARN uses a name-prefix wildcard for the generated suffix.
- The ingestion Lambda still receives both table-level and index-level DynamoDB
  access for all five tables because it performs cross-table ingestion.
- CloudWatch log permissions rely on SAM's basic execution role.
- No authentication or rate limiting is implemented at the API layer, so IAM is
  not a substitute for application-level access control.
- Live AWS permissions were not tested; this audit is static.
}