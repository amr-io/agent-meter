resource "aws_dynamodb_table" "quotas" {
  name         = "${var.project_name}-quotas"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk" # provider#email
  range_key    = "sk"

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
  tags = {
    Name = "${var.project_name}-quotas"
  }
}
