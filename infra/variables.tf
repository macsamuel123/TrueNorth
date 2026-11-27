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
  default     = 1
}