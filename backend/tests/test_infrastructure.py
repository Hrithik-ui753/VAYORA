"""Static checks on the SAM template and samconfig."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = PROJECT_ROOT / "infrastructure" / "template.yaml"
SAMCONFIG_PATH = PROJECT_ROOT / "samconfig.toml"


class CfnLoader(yaml.SafeLoader):
    """YAML loader that turns CloudFormation short tags into {Tag: value} dicts."""


def _construct_tag(loader: yaml.Loader, node: yaml.Node, tag: str) -> dict[str, Any]:
    if isinstance(node, yaml.ScalarNode):
        value: Any = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {tag: value}


CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: _construct_tag(loader, node, suffix))


@pytest.fixture(scope="module")
def template_text() -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def template(template_text: str) -> dict[str, Any]:
    data = yaml.load(template_text, Loader=CfnLoader)
    assert isinstance(data, dict)
    return data


def _resources(template: dict[str, Any]) -> dict[str, Any]:
    return template["Resources"]


def _by_type(template: dict[str, Any], resource_type: str) -> dict[str, Any]:
    return {
        name: resource
        for name, resource in _resources(template).items()
        if resource.get("Type") == resource_type
    }


def _iter_iam_statements(node: Any) -> list[dict[str, Any]]:
    """Collect IAM statement dicts from nested SAM Policies structures."""
    statements: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if "Effect" in node and "Action" in node:
            statements.append(node)
        for value in node.values():
            statements.extend(_iter_iam_statements(value))
    elif isinstance(node, list):
        for item in node:
            statements.extend(_iter_iam_statements(item))
    return statements


def _actions_for(function: dict[str, Any]) -> set[str]:
    actions: set[str] = set()
    for statement in _iter_iam_statements(function["Properties"].get("Policies", [])):
        action = statement["Action"]
        if isinstance(action, str):
            actions.add(action)
        else:
            actions.update(action)
    return actions


def test_template_files_exist() -> None:
    assert TEMPLATE_PATH.is_file()
    assert SAMCONFIG_PATH.is_file()


def test_global_settings_and_handlers(template: dict[str, Any]) -> None:
    assert template["Transform"] == "AWS::Serverless-2016-10-31"
    globals_env = template["Globals"]["Function"]["Environment"]["Variables"]
    function_globals = template["Globals"]["Function"]

    assert function_globals["Runtime"] == "python3.12"
    assert function_globals["Architectures"] == ["x86_64"]
    assert globals_env["MOCK_MODE"] == "false"
    assert globals_env["AUTO_SEED_MOCK"] == "false"
    assert globals_env["STORAGE_BACKEND"] == "dynamodb"
    assert globals_env["DEFAULT_TIMEZONE"] == "Asia/Kolkata"
    assert globals_env["CPCB_ENABLED"] == {"Ref": "CpcbEnabled"}
    assert globals_env["CPCB_API_KEY"] == {"Ref": "CpcbApiKey"}
    assert globals_env["FORECAST_HOURS"] == {"Ref": "ForecastHours"}
    assert globals_env["DEPLOYMENT_TARGET"] == "aws"
    assert globals_env["COGNITO_USER_POOL_ID"] == {"Ref": "UserPool"}
    assert globals_env["COGNITO_APP_CLIENT_ID"] == {"Ref": "UserPoolClient"}

    functions = _by_type(template, "AWS::Serverless::Function")
    assert set(functions) == {"ApiFunction", "IngestFunction"}

    ingest = functions["IngestFunction"]["Properties"]
    api = functions["ApiFunction"]["Properties"]
    assert ingest["Handler"] == "app.handlers.ingest_handler.handler"
    assert api["Handler"] == "app.handlers.recommendation_handler.handler"
    assert ingest["CodeUri"] == "../"
    assert api["CodeUri"] == "../"
    assert ingest["Timeout"] == 120
    assert api["Timeout"] == 29
    assert api["Events"]["ApiRoot"]["Properties"]["Path"] == "/"
    assert api["Events"]["ApiProxy"]["Properties"]["Path"] == "/{proxy+}"
    assert api["Events"]["UnsubscribeNotifications"]["Properties"]["Method"] == "DELETE"
    assert api["Events"]["UnsubscribeNotifications"]["Properties"]["Path"] == "/notifications/subscribe/{ground_id}"
    assert api["Events"]["UnsubscribeNotifications"]["Properties"]["Auth"]["Authorizer"] == "VayoraCognitoAuthorizer"
    for event_name in ("CreateGround", "SubscribeNotifications", "UnsubscribeNotifications"):
        assert api["Events"][event_name]["Properties"]["Auth"]["Authorizer"] == "VayoraCognitoAuthorizer"
    assert ingest.get("Events") is None


def test_globals_table_names_match_dynamodb_tables(template: dict[str, Any]) -> None:
    globals_env = template["Globals"]["Function"]["Environment"]["Variables"]
    tables = _by_type(template, "AWS::DynamoDB::Table")
    assert set(tables) == {
        "GroundsTable",
        "ForecastsTable",
        "ObservationsTable",
        "RecommendationsTable",
        "NotificationPreferencesTable",
    }

    expected_env = {
        "GROUNDS_TABLE": "GroundsTable",
        "FORECASTS_TABLE": "ForecastsTable",
        "OBSERVATIONS_TABLE": "ObservationsTable",
        "RECOMMENDATIONS_TABLE": "RecommendationsTable",
        "NOTIFICATIONS_TABLE": "NotificationPreferencesTable",
    }
    stage = {"Ref": "StageName"}
    for env_name, table_name in expected_env.items():
        assert globals_env[env_name] == tables[table_name]["Properties"]["TableName"]
        # Both must be "clear-air-window-${StageName}-<suffix>".
        assert "clear-air-window-${StageName}-" in str(globals_env[env_name])
        assert stage == {"Ref": "StageName"}


def test_dynamodb_keys_ttl_and_gsis(template: dict[str, Any]) -> None:
    tables = _by_type(template, "AWS::DynamoDB::Table")

    for name, table in tables.items():
        props = table["Properties"]
        assert props["BillingMode"] == "PAY_PER_REQUEST", name
        assert table.get("DeletionPolicy") == "Retain", name
        assert table.get("UpdateReplacePolicy") == "Retain", name
        key_schema = {(item["AttributeName"], item["KeyType"]) for item in props["KeySchema"]}
        defined = {item["AttributeName"] for item in props["AttributeDefinitions"]}
        for attribute_name, _ in key_schema:
            assert attribute_name in defined, f"{name} key attribute missing from AttributeDefinitions"
        for index in props.get("GlobalSecondaryIndexes", []):
            for item in index["KeySchema"]:
                assert item["AttributeName"] in defined, f"{name} GSI attribute missing"

    grounds = tables["GroundsTable"]["Properties"]
    assert {(k["AttributeName"], k["KeyType"]) for k in grounds["KeySchema"]} == {("ground_id", "HASH")}
    gsis = {index["IndexName"]: index for index in grounds["GlobalSecondaryIndexes"]}
    assert set(gsis) == {"city-index", "all-grounds-index"}
    assert [(k["AttributeName"], k["KeyType"]) for k in gsis["city-index"]["KeySchema"]] == [("city", "HASH")]
    assert [(k["AttributeName"], k["KeyType"]) for k in gsis["all-grounds-index"]["KeySchema"]] == [
        ("record_type", "HASH"),
        ("ground_id", "RANGE"),
    ]

    assert {(k["AttributeName"], k["KeyType"]) for k in tables["ForecastsTable"]["Properties"]["KeySchema"]} == {
        ("ground_id", "HASH"),
        ("forecast_at", "RANGE"),
    }
    assert {(k["AttributeName"], k["KeyType"]) for k in tables["ObservationsTable"]["Properties"]["KeySchema"]} == {
        ("ground_id", "HASH"),
        ("observed_at", "RANGE"),
    }
    assert {
        (k["AttributeName"], k["KeyType"]) for k in tables["RecommendationsTable"]["Properties"]["KeySchema"]
    } == {("recommendation_key", "HASH"), ("computed_at", "RANGE")}
    assert {
        (k["AttributeName"], k["KeyType"])
        for k in tables["NotificationPreferencesTable"]["Properties"]["KeySchema"]
    } == {("ground_id", "HASH"), ("subscription_id", "RANGE")}

    for ttl_table in ("ForecastsTable", "RecommendationsTable"):
        ttl = tables[ttl_table]["Properties"]["TimeToLiveSpecification"]
        assert ttl == {"AttributeName": "expires_at", "Enabled": True}
    for no_ttl_table in ("GroundsTable", "ObservationsTable", "NotificationPreferencesTable"):
        assert "TimeToLiveSpecification" not in tables[no_ttl_table]["Properties"]


def test_iam_scopes(template: dict[str, Any]) -> None:
    functions = _by_type(template, "AWS::Serverless::Function")
    tables = _by_type(template, "AWS::DynamoDB::Table")

    ingest_actions = _actions_for(functions["IngestFunction"])
    api_actions = _actions_for(functions["ApiFunction"])

    for required in ("dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:BatchWriteItem", "dynamodb:Query"):
        assert required in ingest_actions
    for required in ("dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query"):
        assert required in api_actions
    assert "dynamodb:BatchWriteItem" not in api_actions
    assert "sns:Publish" in ingest_actions
    assert "sns:Subscribe" in api_actions
    assert "sns:Unsubscribe" in api_actions
    assert "sns:ListSubscriptionsByTopic" in api_actions
    assert "sns:GetSubscriptionAttributes" in api_actions
    assert "sns:Publish" not in api_actions
    assert not any("Resource" == "*" or action == "*" for action in ingest_actions | api_actions)

    ingest_props = functions["IngestFunction"]["Properties"]
    assert {"Ref": "AlertsTopic"} == ingest_props["Environment"]["Variables"]["SNS_TOPIC_ARN"]
    globals_env = template["Globals"]["Function"]["Environment"]["Variables"]
    assert globals_env.get("SNS_TOPIC_ARN") == {"Ref": "AlertsTopic"}

    # Every table (and the grounds index ARNs) must be listed in both functions' resources.
    for function_name in ("IngestFunction", "ApiFunction"):
        rendered = yaml.dump(functions[function_name]["Properties"]["Policies"])
        for table_name in tables:
            assert f"GetAtt: {table_name}.Arn" in rendered or table_name in rendered, (
                f"{function_name} policy does not reference {table_name}"
            )
        assert "index/*" in rendered


def test_scheduler_and_email_subscription(template: dict[str, Any]) -> None:
    schedules = _by_type(template, "AWS::Scheduler::Schedule")
    assert set(schedules) == {"HourlyIngestionSchedule"}
    schedule = schedules["HourlyIngestionSchedule"]["Properties"]
    assert schedule["ScheduleExpression"] == {"Ref": "IngestionScheduleExpression"}
    assert schedule["FlexibleTimeWindow"] == {"Mode": "OFF"}
    assert schedule["Target"]["Arn"] == {"GetAtt": "IngestFunction.Arn"}
    assert schedule["Target"]["RoleArn"] == {"GetAtt": "SchedulerInvokeRole.Arn"}

    roles = _by_type(template, "AWS::IAM::Role")
    role = roles["SchedulerInvokeRole"]["Properties"]
    assert role["AssumeRolePolicyDocument"]["Statement"][0]["Principal"]["Service"] == "scheduler.amazonaws.com"
    statements = _iter_iam_statements(role["Policies"])
    assert statements and "lambda:InvokeFunction" in statements[0]["Action"]
    resources = yaml.dump(statements[0]["Resource"])
    assert "IngestFunction.Arn" in resources

    subscriptions = _by_type(template, "AWS::SNS::Subscription")
    assert set(subscriptions) == {"AlertEmailFilteredSubscription", "OpsAlarmEmailSubscription"}
    subscription = subscriptions["AlertEmailFilteredSubscription"]
    assert subscription["Properties"]["Protocol"] == "email"
    assert subscription["Condition"] == "HasFilteredEmailSubscription"
    assert subscription["Properties"].get("FilterPolicy", {}).get("ground_id") is not None
    assert template["Parameters"]["NotificationEmail"]["Default"] == ""
    assert template["Parameters"]["NotificationGroundIds"]["Default"] == ""
    assert "HasNotificationEmail" in template["Conditions"]
    assert "HasNotificationGroundsFilter" in template["Conditions"]
    assert "HasFilteredEmailSubscription" in template["Conditions"]

    ops_subscription = subscriptions["OpsAlarmEmailSubscription"]
    assert ops_subscription["Condition"] == "OperationalAlarmEmailEnabled"
    assert ops_subscription["Properties"]["TopicArn"] == {"Ref": "OpsAlarmTopic"}
    assert ops_subscription["Properties"]["Protocol"] == "email"
    assert ops_subscription["Properties"]["Endpoint"] == {"Ref": "AlarmNotificationEmail"}
    assert template["Parameters"]["AlarmNotificationEmail"]["Default"] == ""


def test_api_gateway_resources(template: dict[str, Any]) -> None:
    apis = _by_type(template, "AWS::Serverless::Api")
    assert set(apis) == {"ClearAirApi"}
    assert apis["ClearAirApi"]["Properties"]["StageName"] == {"Ref": "StageName"}
    outputs = template["Outputs"]
    for name in (
        "ApiUrl",
        "UserPoolId",
        "UserPoolClientId",
        "ApiFunctionName",
        "IngestFunctionName",
        "AlertsTopicArn",
        "OpsAlarmTopicArn",
        "IngestionScheduleName",
    ):
        assert name in outputs
    assert outputs["UserPoolId"]["Value"] == {"Ref": "UserPool"}
    assert outputs["UserPoolClientId"]["Value"] == {"Ref": "UserPoolClient"}
    tables = _by_type(template, "AWS::DynamoDB::Table")
    for table_name in tables:
        assert f"{table_name}Name" in outputs


def test_no_hardcoded_secrets_or_credentials(template: dict[str, Any], template_text: str) -> None:
    params = template["Parameters"]
    assert params["CpcbApiKey"]["NoEcho"] is True
    assert params["CpcbApiKey"]["Default"] == ""
    assert "AllowedPattern" not in params["CpcbApiKey"]

    # No long lowercase hex token (API keys) or AWS access key prefix anywhere in the template.
    assert not re.search(r"\b(?=[0-9a-f]*[0-9])[0-9a-f]{32,}\b", template_text)
    assert "AKIA" not in template_text
    assert "api-key=" not in template_text.lower()
    assert "aws_access_key_id" not in template_text.lower()
    assert "aws_secret_access_key" not in template_text.lower()

    # CORS origins come from the CorsOrigins parameter. The deployed default is
    # empty (fail closed) and wildcards are not allowed by application config.
    assert template["Globals"]["Function"]["Environment"]["Variables"]["CORS_ORIGINS"] == {"Ref": "CorsOrigins"}
    assert template["Parameters"]["CorsOrigins"]["Default"] == ""
    assert "wildcard" in template["Parameters"]["CorsOrigins"]["Description"].lower()
    assert template["Parameters"]["EnableApiDocs"]["Default"] == "false"
    assert template["Globals"]["Function"]["Environment"]["Variables"]["ENABLE_API_DOCS"] == {"Ref": "EnableApiDocs"}


def test_samconfig_targets_template() -> None:
    text = SAMCONFIG_PATH.read_text(encoding="utf-8")
    assert 'template = "infrastructure/template.yaml"' in text
    assert 'stack_name = "clear-air-window-backend"' in text
    assert 'capabilities = "CAPABILITY_IAM"' in text
    assert "region = " in text


def test_globals_tags_use_map_structure(template: dict[str, Any]) -> None:
    tags = template["Globals"]["Function"].get("Tags")
    assert isinstance(tags, dict), "Globals Function Tags must be a map"
    assert tags == {"Project": "clear-air-window", "Stage": {"Ref": "StageName"}}


def test_function_tags_use_map_structure(template: dict[str, Any]) -> None:
    functions = _by_type(template, "AWS::Serverless::Function")
    assert functions
    for name, function in functions.items():
        tags = function["Properties"].get("Tags")
        assert isinstance(tags, dict), f"{name} Tags must be a map"
        assert set(tags) == {"Project", "Stage"}, f"{name} Tags keys mismatch"
        assert tags["Project"] == "clear-air-window"
        assert tags["Stage"] == {"Ref": "StageName"}


def test_unsupported_tags_properties_absent(template: dict[str, Any]) -> None:
    # AWS::Scheduler::Schedule does not support Tags.
    schedules = _by_type(template, "AWS::Scheduler::Schedule")
    for name, schedule in schedules.items():
        assert "Tags" not in schedule.get("Properties", {}), f"{name} must not define Tags"


def test_conditions_are_used_or_removed(template: dict[str, Any], template_text: str) -> None:
    # Removed unused condition must stay removed.
    assert "HasNotificationGrounds" not in template.get("Conditions", {})
    # Every remaining condition must be referenced outside its own definition.
    for condition_name in template.get("Conditions", {}):
        assert template_text.count(condition_name) > 1, (
            f"Condition {condition_name} is defined but never used"
        )


def test_sns_encryption_enabled(template: dict[str, Any]) -> None:
    topics = _by_type(template, "AWS::SNS::Topic")
    assert topics
    for name, topic in topics.items():
        assert topic["Properties"].get("KmsMasterKeyId") == "alias/aws/sns", (
            f"{name} must keep SNS encryption enabled"
        )


def test_api_gateway_has_default_throttling(template: dict[str, Any]) -> None:
    apis = _by_type(template, "AWS::Serverless::Api")
    assert apis
    for name, api in apis.items():
        settings = api["Properties"].get("MethodSettings", [])
        assert any(
            item.get("ResourcePath") == "/*"
            and item.get("HttpMethod") == "*"
            and "ThrottlingRateLimit" in item
            and "ThrottlingBurstLimit" in item
            for item in settings
        ), f"{name} must define default API throttling"


def test_dynamodb_tables_enable_sse(template: dict[str, Any]) -> None:
    tables = _by_type(template, "AWS::DynamoDB::Table")
    assert tables
    for name, table in tables.items():
        sse = table["Properties"].get("SSESpecification")
        assert isinstance(sse, dict) and sse.get("SSEEnabled") is True, (
            f"{name} must enable encryption at rest"
        )


def test_dynamodb_protection_is_conditional_and_preserves_settings(template: dict[str, Any]) -> None:
    tables = _by_type(template, "AWS::DynamoDB::Table")
    assert set(tables) == {
        "GroundsTable",
        "ForecastsTable",
        "ObservationsTable",
        "RecommendationsTable",
        "NotificationPreferencesTable",
    }
    protection = {"If": ["DataProtectionEnabled", True, False]}
    for name, table in tables.items():
        props = table["Properties"]
        assert props.get("DeletionProtectionEnabled") == protection, name
        assert props.get("PointInTimeRecoverySpecification") == {
            "PointInTimeRecoveryEnabled": protection
        }, name
        assert props["BillingMode"] == "PAY_PER_REQUEST", name
        assert props["SSESpecification"]["SSEEnabled"] is True, name
        assert table.get("DeletionPolicy") == "Retain", name
        assert table.get("UpdateReplacePolicy") == "Retain", name

    assert template["Parameters"]["EnableDataProtection"]["Default"] == "false"
    assert template["Conditions"]["DataProtectionEnabled"] == {
        "Equals": [{"Ref": "EnableDataProtection"}, "true"]
    }


def test_safe_development_parameter_defaults(template: dict[str, Any]) -> None:
    params = template["Parameters"]
    expected_string_defaults = {
        "StageName": "dev",
        "IngestionScheduleEnabled": "false",
        "CpcbEnabled": "false",
        "CpcbApiKey": "",
        "CpcbApiKeySecretName": "",
        "CpcbSecretKmsKeyArn": "",
        "NotificationEmail": "",
        "NotificationGroundIds": "",
        "CorsOrigins": "",
        "EnableApiDocs": "false",
        "EnableDataProtection": "false",
        "EnableOperationalAlarms": "false",
        "AlarmNotificationEmail": "",
        "EnableBudget": "false",
        "BudgetAlertEmail": "",
    }
    for name, expected in expected_string_defaults.items():
        assert params[name]["Default"] == expected, name
    assert params["MonthlyBudgetAmount"]["Default"] == 20
    assert params["BudgetWarningThresholdPercent1"]["Default"] == 50
    assert params["BudgetWarningThresholdPercent2"]["Default"] == 80
    assert params["BudgetWarningThresholdPercent3"]["Default"] == 100
    assert params["LogRetentionDays"]["Default"] == 14

    globals_env = template["Globals"]["Function"]["Environment"]["Variables"]
    assert "AWS_REGION" not in globals_env  # Lambda runtime reserves and provides it.
    assert globals_env["DEPLOYMENT_TARGET"] == "aws"
    schedule = _by_type(template, "AWS::Scheduler::Schedule")["HourlyIngestionSchedule"]["Properties"]
    assert schedule["State"] == {"If": ["ScheduleEnabled", "ENABLED", "DISABLED"]}


def test_ops_alarm_topic_is_separate_and_encrypted(template: dict[str, Any]) -> None:
    topics = _by_type(template, "AWS::SNS::Topic")
    assert set(topics) == {"AlertsTopic", "OpsAlarmTopic"}
    alerts = topics["AlertsTopic"]["Properties"]
    ops = topics["OpsAlarmTopic"]
    assert ops["Condition"] == "OperationalAlarmsEnabled"
    assert ops["Properties"]["TopicName"] == {
        "Sub": "clear-air-window-${StageName}-ops-alarms"
    }
    assert ops["Properties"]["KmsMasterKeyId"] == "alias/aws/sns"
    assert alerts["TopicName"] != ops["Properties"]["TopicName"]
    assert template["Outputs"]["OpsAlarmTopicArn"]["Condition"] == "OperationalAlarmsEnabled"
    assert template["Outputs"]["OpsAlarmTopicArn"]["Value"] == {"Ref": "OpsAlarmTopic"}


def test_cloudwatch_alarm_definitions_and_conditions(template: dict[str, Any]) -> None:
    alarms = _by_type(template, "AWS::CloudWatch::Alarm")
    assert len(alarms) == 17
    required = {
        "AlarmName",
        "AlarmDescription",
        "Namespace",
        "MetricName",
        "Statistic",
        "Period",
        "EvaluationPeriods",
        "Threshold",
        "ComparisonOperator",
        "TreatMissingData",
        "AlarmActions",
    }
    for name, alarm in alarms.items():
        assert alarm.get("Condition") == "OperationalAlarmsEnabled", name
        props = alarm["Properties"]
        assert required <= set(props), name
        assert props["TreatMissingData"] == "notBreaching", name
        assert props["ComparisonOperator"] == "GreaterThanOrEqualToThreshold", name
        assert props["Period"] == 300, name
        assert props["EvaluationPeriods"] == 1, name
        assert props["AlarmActions"] == [{"Ref": "OpsAlarmTopic"}], name
        assert isinstance(props["Threshold"], dict) and "Ref" in props["Threshold"], name
        assert "${StageName}" in props["AlarmName"].get("Sub", ""), name
        assert "AlertsTopic" not in yaml.dump(props), name
        assert template["Parameters"][props["Threshold"]["Ref"]]["Default"] >= 0, name

    api_alarms = [a["Properties"] for a in alarms.values() if a["Properties"]["Namespace"] == "AWS/ApiGateway"]
    assert {a["MetricName"] for a in api_alarms} == {"5XXError", "4XXError"}
    for props in api_alarms:
        dims = {item["Name"]: item["Value"] for item in props["Dimensions"]}
        assert dims["ApiName"] == {"Sub": "clear-air-window-${StageName}-api"}
        assert dims["Stage"] == {"Ref": "StageName"}

    lambda_alarms = [a["Properties"] for a in alarms.values() if a["Properties"]["Namespace"] == "AWS/Lambda"]
    assert len(lambda_alarms) == 6
    assert {a["MetricName"] for a in lambda_alarms} == {"Errors", "Throttles", "Duration"}
    lambda_functions = {
        dims["FunctionName"]["Ref"]
        for a in lambda_alarms
        for dims in [{d["Name"]: d["Value"] for d in a["Dimensions"]}]
    }
    assert lambda_functions == {"ApiFunction", "IngestFunction"}
    duration_alarms = {
        a["Dimensions"][0]["Value"]["Ref"]: a["Threshold"]["Ref"]
        for a in lambda_alarms
        if a["MetricName"] == "Duration"
    }
    assert duration_alarms == {
        "ApiFunction": "ApiDurationAlarmThresholdMs",
        "IngestFunction": "IngestDurationAlarmThresholdMs",
    }

    dynamo_alarms = [a["Properties"] for a in alarms.values() if a["Properties"]["Namespace"] == "AWS/DynamoDB"]
    assert len(dynamo_alarms) == 5
    assert all(a["MetricName"] == "ThrottledRequests" for a in dynamo_alarms)
    table_refs = {
        dims["TableName"]["Ref"]
        for a in dynamo_alarms
        for dims in [{d["Name"]: d["Value"] for d in a["Dimensions"]}]
    }
    assert table_refs == {
        "GroundsTable",
        "ForecastsTable",
        "ObservationsTable",
        "RecommendationsTable",
        "NotificationPreferencesTable",
    }

    sns_alarms = [a["Properties"] for a in alarms.values() if a["Properties"]["Namespace"] == "AWS/SNS"]
    assert len(sns_alarms) == 1
    assert sns_alarms[0]["MetricName"] == "NumberOfNotificationsFailed"
    assert sns_alarms[0]["Dimensions"] == [
        {"Name": "TopicName", "Value": {"Sub": "clear-air-window-${StageName}-alerts"}}
    ]

    custom_alarms = sorted(
        a["Properties"]["MetricName"]
        for a in alarms.values()
        if a["Properties"]["Namespace"] == "Vayora/Operations"
    )
    assert custom_alarms == [
        "ForecastIngestionFailures",
        "IngestionRequestFailures",
        "NotificationPublishFailures",
    ]


def test_log_groups_metric_filters_and_custom_metrics(template: dict[str, Any]) -> None:
    log_groups = _by_type(template, "AWS::Logs::LogGroup")
    assert set(log_groups) == {"ApiFunctionLogGroup", "IngestFunctionLogGroup"}
    assert log_groups["ApiFunctionLogGroup"]["Properties"]["LogGroupName"] == {
        "Sub": "/aws/lambda/${ApiFunction}"
    }
    assert log_groups["IngestFunctionLogGroup"]["Properties"]["LogGroupName"] == {
        "Sub": "/aws/lambda/${IngestFunction}"
    }
    for group in log_groups.values():
        assert group["Properties"]["RetentionInDays"] == {"Ref": "LogRetentionDays"}

    filters = _by_type(template, "AWS::Logs::MetricFilter")
    assert len(filters) == 3
    metric_names = set()
    for name, metric_filter in filters.items():
        assert metric_filter["Condition"] == "OperationalAlarmsEnabled", name
        props = metric_filter["Properties"]
        assert props["LogGroupName"] == {"Ref": "IngestFunctionLogGroup"}
        transform = props["MetricTransformations"][0]
        assert transform["MetricNamespace"] == "Vayora/Operations"
        assert transform["MetricValue"] == "1"
        assert transform["DefaultValue"] == 0
        assert "$.event" in props["FilterPattern"]
        metric_names.add(transform["MetricName"])
    assert metric_names == {
        "IngestionRequestFailures",
        "ForecastIngestionFailures",
        "NotificationPublishFailures",
    }
    details = {
        name: (f["Properties"]["FilterPattern"], f["Properties"]["MetricTransformations"][0]["MetricName"])
        for name, f in filters.items()
    }
    assert details["IngestionRequestFailureMetricFilter"] == (
        '{ $.event = "ingestion_request_failed" }',
        "IngestionRequestFailures",
    )
    assert details["ForecastIngestionFailureMetricFilter"] == (
        '{ $.event = "forecast_ingestion_failed" }',
        "ForecastIngestionFailures",
    )
    assert details["NotificationPublishFailureMetricFilter"] == (
        '{ $.event = "notification_publish_failed" }',
        "NotificationPublishFailures",
    )


def test_budget_is_optional_and_thresholds_are_configurable(template: dict[str, Any]) -> None:
    budgets = _by_type(template, "AWS::Budgets::Budget")
    assert set(budgets) == {"MonthlyCostBudget"}
    budget_resource = budgets["MonthlyCostBudget"]
    assert budget_resource["Condition"] == "BudgetEnabled"
    budget = budget_resource["Properties"]["Budget"]
    assert budget["BudgetName"] == {"Sub": "clear-air-window-${StageName}-monthly-budget"}
    assert budget["BudgetType"] == "COST"
    assert budget["TimeUnit"] == "MONTHLY"
    assert budget["BudgetLimit"] == {"Amount": {"Ref": "MonthlyBudgetAmount"}, "Unit": "USD"}
    assert "NotificationsWithSubscribers" not in budget

    notifications = budget_resource["Properties"]["NotificationsWithSubscribers"]
    assert notifications["If"][0] == "BudgetEmailConfigured"
    assert notifications["If"][2] == {"Ref": "AWS::NoValue"}
    entries = notifications["If"][1]
    assert len(entries) == 3
    assert [entry["Notification"]["Threshold"] for entry in entries] == [
        {"Ref": "BudgetWarningThresholdPercent1"},
        {"Ref": "BudgetWarningThresholdPercent2"},
        {"Ref": "BudgetWarningThresholdPercent3"},
    ]
    for entry in entries:
        notification = entry["Notification"]
        assert notification["ComparisonOperator"] == "GREATER_THAN"
        assert notification["NotificationType"] == "ACTUAL"
        assert notification["ThresholdType"] == "PERCENTAGE"
        assert entry["Subscribers"] == [
            {"Address": {"Ref": "BudgetAlertEmail"}, "SubscriptionType": "EMAIL"}
        ]

    assert template["Conditions"]["BudgetEnabled"] == {"Equals": [{"Ref": "EnableBudget"}, "true"]}
    assert template["Conditions"]["BudgetEmailConfigured"] == {
        "Not": [{"Equals": [{"Ref": "BudgetAlertEmail"}, ""]}]
    }
    assert template["Parameters"]["BudgetAlertEmail"]["Default"] == ""


def test_cpcb_permissions_are_conditional_on_enabled_and_narrowed(template: dict[str, Any]) -> None:
    conditions = template["Conditions"]
    assert conditions["CpcbEnabledCondition"] == {"Equals": [{"Ref": "CpcbEnabled"}, "true"]}
    assert conditions["HasCpcbKmsKey"]["And"] == [
        {"Condition": "CpcbEnabledCondition"},
        {"Condition": "HasCpcbKmsKeyArn"},
    ]
    assert conditions["HasCpcbSecretsManagerSecret"]["And"] == [
        {"Condition": "CpcbEnabledCondition"},
        {"Condition": "HasCpcbSecretName"},
        {"Condition": "CpcbSecretsManager"},
    ]
    assert conditions["HasCpcbSsmSecret"]["And"] == [
        {"Condition": "CpcbEnabledCondition"},
        {"Condition": "HasCpcbSecretName"},
        {"Condition": "CpcbSsm"},
    ]

    functions = _by_type(template, "AWS::Serverless::Function")
    ingest_policies = functions["IngestFunction"]["Properties"]["Policies"]
    conditional_blocks = {
        block["If"][0]: block["If"][1]
        for block in ingest_policies
        if isinstance(block, dict) and "If" in block
    }
    assert set(conditional_blocks) == {
        "HasCpcbSecretsManagerSecret",
        "HasCpcbSsmSecret",
        "HasCpcbKmsKey",
    }
    secrets_statement = conditional_blocks["HasCpcbSecretsManagerSecret"]["Statement"][0]
    assert secrets_statement["Action"] == ["secretsmanager:GetSecretValue"]
    assert secrets_statement["Resource"] == {
        "Sub": "arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:${CpcbApiKeySecretName}-??????"
    }
    assert not secrets_statement["Resource"]["Sub"].endswith("*")
    ssm_statement = conditional_blocks["HasCpcbSsmSecret"]["Statement"][0]
    assert ssm_statement["Action"] == ["ssm:GetParameter"]
    assert ssm_statement["Resource"] == {
        "Sub": "arn:aws:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${CpcbApiKeySecretName}"
    }
    kms_statement = conditional_blocks["HasCpcbKmsKey"]["Statement"][0]
    assert kms_statement["Action"] == ["kms:Decrypt"]
    assert kms_statement["Resource"] == {"Ref": "CpcbSecretKmsKeyArn"}
    assert not _actions_for(functions["ApiFunction"]) & {
        "secretsmanager:GetSecretValue",
        "ssm:GetParameter",
        "kms:Decrypt",
    }
