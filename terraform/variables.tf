variable "aws_region" {
  description = "Target AWS Region to provision resources within"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Target runtime deployment level"
  type        = string
  default     = "poc"
}

variable "db_password" {
  description = "Administrator password for PostgreSQL DB Instance"
  type        = string
  sensitive   = true
}
