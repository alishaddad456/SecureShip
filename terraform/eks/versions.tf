terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }

  # Recommended once you have an account: remote state with locking.
  # backend "s3" {
  #   bucket       = "secureship-tfstate-ACCOUNT_ID"
  #   key          = "eks/terraform.tfstate"
  #   region       = "me-central-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = "secureship"
      Env       = var.environment
      ManagedBy = "terraform"
    }
  }
}
