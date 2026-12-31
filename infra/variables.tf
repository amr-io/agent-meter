variable "aws_region" {
  type        = string
  description = "Region to deploy infrastructure"
}

variable "project_name" {
  type        = string
  description = "Project name for resources names prefix"
  default     = "agent-meter"
}