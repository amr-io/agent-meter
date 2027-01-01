data "aws_caller_identity" "this" {}
resource "aws_ssm_parameter" "dashboard_token" {
  name             = "/${var.project_name}/dashboard_token"
  type             = "SecureString"
  value_wo         = var.dashboard_token
  value_wo_version = 1
}
