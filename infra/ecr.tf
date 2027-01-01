resource "aws_ecr_repository" "poller" {
  name                 = "${var.project_name}-poller"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
}

resource "aws_ecr_lifecycle_policy" "poller" {
  repository = aws_ecr_repository.poller.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep the last 3 images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 3
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}
