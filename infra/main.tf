data "aws_caller_identity" "this" {}
resource "aws_ssm_parameter" "dashboard_token" {
  name             = "/${var.project_name}/dashboard_token"
  type             = "SecureString"
  value_wo         = var.dashboard_token
  value_wo_version = 1
}
data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-resolute-26.04-arm64-server-*"]
  }

  filter {
    name   = "architecture"
    values = ["arm64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_instance" "main" {
  ami                                  = data.aws_ami.ubuntu.id
  instance_type                        = "t4g.micro"
  instance_initiated_shutdown_behavior = "stop"
  vpc_security_group_ids               = [aws_security_group.sg.id]
  subnet_id                            = aws_subnet.public_subnet.id
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 8
    iops                  = 3000
    throughput            = 125
    encrypted             = true
    delete_on_termination = true
  }

  associate_public_ip_address = true

  iam_instance_profile = aws_iam_instance_profile.poller.name

  metadata_options {
    http_tokens = "required"
  }
  tags = {
    Name = "${var.project_name}-poller"
  }

  lifecycle {
    ignore_changes = [ami, associate_public_ip_address]
  }
}

