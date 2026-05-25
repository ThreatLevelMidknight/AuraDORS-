# AuraDORS Production Infrastructure Definition

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# --- VPC & NETWORKING ---
resource "aws_vpc" "auradors_vpc" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name        = "auradors-vpc"
    Environment = var.environment
  }
}

resource "aws_subnet" "public_subnet_a" {
  vpc_id            = aws_vpc.auradors_vpc.id
  cidr_block        = "10.0.1.0/24"
  availability_zone = "${var.aws_region}a"
  map_public_ip_on_launch = true

  tags = {
    Name = "auradors-public-subnet-a"
  }
}

resource "aws_subnet" "private_subnet_a" {
  vpc_id            = aws_vpc.auradors_vpc.id
  cidr_block        = "10.0.2.0/24"
  availability_zone = "${var.aws_region}a"

  tags = {
    Name = "auradors-private-subnet-a"
  }
}

resource "aws_subnet" "private_subnet_b" {
  vpc_id            = aws_vpc.auradors_vpc.id
  cidr_block        = "10.0.3.0/24"
  availability_zone = "${var.aws_region}b"

  tags = {
    Name = "auradors-private-subnet-b"
  }
}

# --- S3 STORAGE FOR TARGET INVENTORIES ---
resource "aws_s3_bucket" "inventory_bucket" {
  bucket        = "auradors-inventory-bucket-${var.environment}"
  force_destroy = false

  tags = {
    Name        = "AuraDORS Storage Inventory Bucket"
    Environment = var.environment
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "inventory_encrypt" {
  bucket = aws_s3_bucket.inventory_bucket.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# --- METADATA CATALOG DATABASE (RDS PostgreSQL) ---
resource "aws_db_subnet_group" "rds_subnet_group" {
  name       = "auradors-db-subnet-group"
  subnet_ids = [aws_subnet.private_subnet_a.id, aws_subnet.private_subnet_b.id]
}

resource "aws_security_group" "db_sg" {
  name        = "auradors-db-sg"
  description = "Access to catalog RDS postgres database"
  vpc_id      = aws_vpc.auradors_vpc.id

  ingress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.auradors_vpc.cidr_block]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_db_instance" "catalog_db" {
  identifier             = "auradors-catalog-db"
  allocated_storage      = 50
  engine                 = "postgres"
  engine_version         = "15.4"
  instance_class         = "db.t4g.medium"
  db_name                = "auradors_catalog"
  username               = "auradors_admin"
  password               = var.db_password
  db_subnet_group_name   = aws_db_subnet_group.rds_subnet_group.name
  vpc_security_group_ids = [aws_security_group.db_sg.id]
  skip_final_snapshot    = true

  tags = {
    Name        = "AuraDORS PostgreSQL Catalog Database"
    Environment = var.environment
  }
}

# --- COMPUTING CONTAINER ENDPOINT (AWS ECS Fargate Cluster) ---
resource "aws_ecs_cluster" "app_cluster" {
  name = "auradors-ecs-cluster"

  tags = {
    Environment = var.environment
  }
}
