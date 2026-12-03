resource "aws_ecr_repository" "secureship" {
  name                 = "secureship"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true # lab convenience so `terraform destroy` is clean

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
  }
}

resource "aws_ecr_lifecycle_policy" "secureship" {
  repository = aws_ecr_repository.secureship.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 20 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 20 }
      action       = { type = "expire" }
    }]
  })
}
