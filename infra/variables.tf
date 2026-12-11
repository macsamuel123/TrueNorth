variable "aws_region" {
  type        = string
  default     = "us-east-1"
  description = "AWS region for ECS Fargate deployment"
}

variable "container_image" {
  type        = string
  description = "URI of the Docker image stored in ECR"
}

variable "desired_count" {
  description = "Number of API tasks to run (0 to stop, 1 to run)"
  type        = number
  default     = 0
}

variable "public_demo" {
  description = "Create the public HTTPS demo (CloudFront + load balancer). Costs about $16/month while on"
  type        = bool
  default     = false
}

variable "daily_ask_limit" {
  description = "Most /ask requests the API answers per day (caps LLM spend for the public demo)"
  type        = number
  default     = 300
}

variable "alert_email" {
  description = "Email for AWS budget alerts. Empty means no budget is created"
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly AWS budget in USD"
  type        = string
  default     = "30"
}