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

resource "aws_lambda_function" "dashboard" {
  function_name = "${var.project_name}-dashboard"
  role          = aws_iam_role.lambda.arn
  runtime       = "python3.14"
  architectures = ["arm64"]

  filename         = data.archive_file.dashboard.output_path
  handler          = "handler.lambda_handler"
  source_code_hash = data.archive_file.dashboard.output_base64sha256

  timeout     = 10
  memory_size = 128

  environment {
    variables = {
      TABLE_NAME       = aws_dynamodb_table.quotas.name
      INSTANCE_ID      = aws_instance.main.id
      TOKEN_PARAM_NAME = aws_ssm_parameter.dashboard_token.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.dashboard_lambda]
}

resource "aws_lambda_function_url" "dashboard" {
  function_name      = aws_lambda_function.dashboard.function_name
  authorization_type = "NONE"
}
