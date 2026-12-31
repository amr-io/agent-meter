variable "aws_region" {
  type        = string
  description = "Region to deploy infrastructure"
}

variable "project_name" {
  type        = string
  description = "Project name for resources names prefix"
  default     = "agent-meter"
}

variable "dashboard_token" {
  type        = string
  sensitive   = true
  ephemeral   = true
  description = "Token for the dashboard"
}