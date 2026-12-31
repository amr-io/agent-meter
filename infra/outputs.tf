output "dashboard_url" {
  description = "Lambda Function Dashboard URL"
  value       = aws_lambda_function_url.dashboard.function_url
  sensitive   = true

}

output "instance_id" {
  description = "EC2 Instance ID"
  value       = aws_instance.main.id
}

output "ssm_connect_cmd" {
  description = "Command to connect to the EC2 instance"
  value       = "aws ssm start-session --target ${aws_instance.main.id} --region ${var.aws_region}"
}
