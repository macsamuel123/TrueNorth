output "ecs_cluster_name" {
  value       = aws_ecs_cluster.cluster.name
  description = "The name of the ECS cluster"
}

output "vpc_id" {
  value = aws_vpc.main.id
}

output "demo_url" {
  value       = var.public_demo ? "https://${aws_cloudfront_distribution.demo[0].domain_name}" : null
  description = "Public HTTPS address of the demo (only when public_demo is true)"
}
