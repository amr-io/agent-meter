# ============== EC2 ==============
data "aws_iam_policy_document" "poller_assume_role" {
  statement {
    sid     = "AllowEC2AssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "poller" {
  statement {
    sid    = "AllowEC2WriteDynamoDB"
    effect = "Allow"
    actions = [
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:GetItem"
    ]
    resources = [aws_dynamodb_table.quotas.arn]
  }
  statement {
    sid    = "AllowEC2SessionsParameterAccess"
    effect = "Allow"
    actions = [
      "ssm:GetParameter",
      "ssm:PutParameter",
      "ssm:GetParametersByPath"
    ]
    resources = ["arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.this.account_id}:parameter/${var.project_name}/sessions/*"]
  }
  statement {
    sid    = "AllowEC2WebhookParameterAccess"
    effect = "Allow"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParametersByPath"
    ]
    resources = ["arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.this.account_id}:parameter/${var.project_name}/webhooks/*"]
  }
}

resource "aws_iam_role" "poller" {
  name               = "${var.project_name}-poller"
  assume_role_policy = data.aws_iam_policy_document.poller_assume_role.json
}

resource "aws_iam_role_policy" "poller" {
  name   = "${var.project_name}-PollerAccess"
  role   = aws_iam_role.poller.id
  policy = data.aws_iam_policy_document.poller.json
}

resource "aws_iam_role_policy_attachment" "poller_ssm" {
  role       = aws_iam_role.poller.id
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "poller" {
  name = "${var.project_name}-poller"
  role = aws_iam_role.poller.name
}


# ============== lambda ==============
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

data "aws_iam_policy_document" "lambda" {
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
}

resource "aws_iam_role" "lambda" {
  name               = "${var.project_name}-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy" "lambda" {
  name   = "${var.project_name}-LambdaAccess"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}
