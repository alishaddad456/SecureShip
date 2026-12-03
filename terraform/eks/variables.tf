variable "region" {
  description = "AWS region. me-central-1 = UAE, me-south-1 = Bahrain. Use us-east-1 for the cheapest lab."
  type        = string
  default     = "me-central-1"
}

variable "environment" {
  type    = string
  default = "lab"
}

variable "cluster_name" {
  type    = string
  default = "secureship-eks"
}

variable "cluster_version" {
  description = "Pick a version in STANDARD support (extended support costs ~6x more). Check: aws eks describe-cluster-versions"
  type        = string
  default     = "1.35"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "node_instance_types" {
  type    = list(string)
  default = ["t3.medium"]
}

variable "node_capacity_type" {
  description = "SPOT is ~60-70% cheaper and fine for a lab"
  type        = string
  default     = "SPOT"
}

variable "node_desired" {
  type    = number
  default = 2
}

variable "admin_cidrs" {
  description = "CIDRs allowed to reach the public EKS API endpoint - set to YOUR_IP/32"
  type        = list(string)
}
