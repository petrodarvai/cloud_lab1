variable "aws_region" {
  description = "AWS region for deployment"
  type        = string
  default     = "eu-north-1"
}

variable "project_name" {
  description = "Prefix for naming resources"
  type        = string
  default     = "lpnu-library"
}

variable "container_port" {
  description = "Port exposed by the API container"
  type        = number
  default     = 8000
}

variable "db_name" {
  description = "PostgreSQL database name"
  type        = string
  default     = "library_db"
}

variable "db_username" {
  description = "PostgreSQL master username"
  type        = string
  default     = "library_user"
}

variable "db_password" {
  description = "PostgreSQL master password"
  type        = string
  sensitive   = true
}

variable "image_tag" {
  description = "Docker image tag in ECR"
  type        = string
  default     = "latest"
}

variable "github_repo" {
  description = "GitHub repository in format owner/repo allowed to deploy via OIDC"
  type        = string
}