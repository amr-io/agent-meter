output "dashboard_url" {
  description = "Lambda Function Dashboard URL"
  value       = aws_lambda_function_url.dashboard.function_url
  sensitive   = true

}

output "poller_ecr_url" {
  description = "ECR repository URL for the poller Lambda image"
  value       = aws_ecr_repository.poller.repository_url
}