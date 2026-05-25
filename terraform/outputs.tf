output "vpc_id" {
  description = "Assigned VPC Identifier"
  value       = aws_vpc.auradors_vpc.id
}

output "inventory_bucket_name" {
  description = "AuraDORS S3 Inventory Raw Bucket Name"
  value       = aws_s3_bucket.inventory_bucket.id
}

output "db_endpoint" {
  description = "Address endpoint of the Postgres database catalog"
  value       = aws_db_instance.catalog_db.endpoint
}

output "ecs_cluster_name" {
  description = "AWS ECS compute cluster name"
  value       = aws_ecs_cluster.app_cluster.name
}
