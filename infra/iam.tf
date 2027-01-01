data "aws_iam_policy_document" "lambda_assume_role" {
  statement {
    sid     = "AllowLambdaAssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# ============== Dashboard Lambda ==============
data "aws_iam_policy_document" "dashboard" {
  statement {
    sid    = "AllowLambdaAccessDynamoDB"
    effect = "Allow"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:Query"
    ]
    resources = [aws_dynamodb_table.quotas.arn]
  }
  statement {
    sid    = "AllowLambdaWriteLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents"
    ]
    resources = ["${aws_cloudwatch_log_group.dashboard_lambda.arn}:*"]
  }
  statement {
    sid       = "AllowLambdaGetParameter"
    effect    = "Allow"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.dashboard_token.arn]
  }
  statement {
    sid       = "AllowLambdaInvokePoller"
    effect    = "Allow"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.poller.arn]
  }
}

resource "aws_iam_role" "dashboard" {
  name               = "${var.project_name}-dashboard"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy" "dashboard" {
  name   = "${var.project_name}-DashboardLambdaAccess"
  role   = aws_iam_role.dashboard.id
  policy = data.aws_iam_policy_document.dashboard.json
}

# ============== Poller Lambda ==============
data "aws_iam_policy_document" "poller_lambda" {
  statement {
    sid    = "AllowLambdaWriteDynamoDB"
    effect = "Allow"
    actions = [
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:GetItem"
    ]
    resources = [aws_dynamodb_table.quotas.arn]
  }
  statement {
    sid    = "AllowLambdaSessionsParameterAccess"
    effect = "Allow"
    actions = [
      "ssm:GetParameter",
      "ssm:PutParameter",
      "ssm:GetParametersByPath"
    ]
    resources = ["arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.this.account_id}:parameter/${var.project_name}/sessions/*"]
  }
  statement {
    sid    = "AllowLambdaWebhookParameterAccess"
    effect = "Allow"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParametersByPath"
    ]
    resources = ["arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.this.account_id}:parameter/${var.project_name}/webhooks/*"]
  }
  statement {
    sid    = "AllowLambdaWriteLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents"
    ]
    resources = ["${aws_cloudwatch_log_group.poller_lambda.arn}:*"]
  }
}

resource "aws_iam_role" "poller_lambda" {
  name               = "${var.project_name}-poller-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy" "poller_lambda" {
  name   = "${var.project_name}-PollerLambdaAccess"
  role   = aws_iam_role.poller_lambda.id
  policy = data.aws_iam_policy_document.poller_lambda.json
}

# ============== EventBridge Scheduler ==============
data "aws_iam_policy_document" "scheduler_assume_role" {
  statement {
    sid     = "AllowSchedulerAssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "poller_scheduler" {
  statement {
    sid       = "AllowLambdaInvoke"
    effect    = "Allow"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.poller.arn]
  }
}

resource "aws_iam_role" "poller_scheduler" {
  name               = "${var.project_name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume_role.json
}

resource "aws_iam_role_policy" "poller_scheduler" {
  name   = "${var.project_name}-SchedulerAccess"
  policy = data.aws_iam_policy_document.poller_scheduler.json
  role   = aws_iam_role.poller_scheduler.id
}

# ============== CI/CD ==============
resource "aws_iam_user" "cicd" {
  name = "${var.project_name}-cicd"
}

data "aws_iam_policy_document" "cicd" {
  statement {
    sid       = "AllowECRLogin"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid    = "AllowECRPushPoller"
    effect = "Allow"
    actions = [
      "ecr:BatchGetImage",
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage"
    ]
    resources = [aws_ecr_repository.poller.arn]
  }
  statement {
    sid    = "AllowDeployLambda"
    effect = "Allow"
    actions = [
      "lambda:GetFunctionConfiguration",
      "lambda:UpdateFunctionConfiguration",
      "lambda:UpdateFunctionCode",
      "lambda:GetFunction"
    ]
    resources = [
      aws_lambda_function.poller.arn, aws_lambda_function.dashboard.arn
    ]
  }
}

resource "aws_iam_user_policy" "cicd" {
  name   = "${var.project_name}-CICDAccess"
  user   = aws_iam_user.cicd.name
  policy = data.aws_iam_policy_document.cicd.json
}
