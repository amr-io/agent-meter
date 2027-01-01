data "archive_file" "dashboard" {
  type        = "zip"
  source_dir  = "${path.module}/../src/lambdas/dashboard"
  excludes    = ["__pycache__/"]
  output_path = "${path.module}/.build/dashboard.zip"
}

resource "aws_cloudwatch_log_group" "dashboard_lambda" {
  name              = "/aws/lambda/${var.project_name}-dashboard"
  retention_in_days = 14
}
resource "aws_cloudwatch_log_group" "poller_lambda" {
  name              = "/aws/lambda/${var.project_name}-poller"
  retention_in_days = 14
}

resource "aws_lambda_function" "dashboard" {
  function_name = "${var.project_name}-dashboard"
  role          = aws_iam_role.dashboard.arn
  runtime       = "python3.14"
  architectures = ["arm64"]

  filename         = data.archive_file.dashboard.output_path
  handler          = "handler.lambda_handler"
  source_code_hash = data.archive_file.dashboard.output_base64sha256

  timeout     = 10
  memory_size = 128

  logging_config {
    log_format            = "JSON"
    application_log_level = "INFO"
    system_log_level      = "WARN"
  }

  environment {
    variables = {
      TABLE_NAME           = aws_dynamodb_table.quotas.name
      POLLER_FUNCTION_NAME = aws_lambda_function.poller.function_name
      TOKEN_PARAM_NAME     = aws_ssm_parameter.dashboard_token.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.dashboard_lambda]
}

resource "aws_lambda_function_url" "dashboard" {
  function_name      = aws_lambda_function.dashboard.function_name
  authorization_type = "NONE"
}

resource "aws_scheduler_schedule_group" "this" {
  name = "${var.project_name}-schedule-group"
}

resource "aws_scheduler_schedule" "poller" {
  name        = "${var.project_name}-poller-schedule"
  description = "Schedule to invoke the poller Lambda function every 30 minutes"
  group_name  = aws_scheduler_schedule_group.this.name

  schedule_expression = "cron(0/30 * * * ? *)"
  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.poller.arn
    role_arn = aws_iam_role.poller_scheduler.arn
    retry_policy {
      maximum_event_age_in_seconds = 600
      maximum_retry_attempts       = 2
    }
  }

  depends_on = [aws_iam_role_policy.poller_scheduler]
}

resource "aws_lambda_function" "poller" {
  function_name = "${var.project_name}-poller"
  role          = aws_iam_role.poller_lambda.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.poller.repository_url}:latest"
  architectures = ["arm64"]

  timeout     = 240
  memory_size = 512

  logging_config {
    log_format            = "JSON"
    application_log_level = "INFO"
    system_log_level      = "WARN"
  }

  environment {
    variables = {
      TABLE_NAME      = aws_dynamodb_table.quotas.name
      SESSIONS_PREFIX = "/${var.project_name}/sessions/agy"
      WEBHOOK_PARAM   = "/${var.project_name}/webhooks/discord" # Console-Managed
    }
  }

  lifecycle {
    ignore_changes = [image_uri]
  }

  depends_on = [aws_cloudwatch_log_group.poller_lambda]
}
