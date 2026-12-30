data "aws_availability_zones" "azs" { state = "available" }

resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"

  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.project_name}-vpc"
  }
}

resource "aws_default_security_group" "default" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public_subnet" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.0.0/24"
  availability_zone       = data.aws_availability_zones.azs.names[0]

  tags = {
    Name = "${var.project_name}-public-subnet-${data.aws_availability_zones.azs.names[0]}"
  }
}

resource "aws_internet_gateway" "igw" {
  vpc_id = aws_vpc.main.id
  tags = {
    Name = "${var.project_name}-igw"
  }
}

resource "aws_route_table" "public_rtb" {
  vpc_id = aws_vpc.main.id
  tags = {
    Name = "${var.project_name}-public-rtb"
  }
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.public_rtb.id
  gateway_id             = aws_internet_gateway.igw.id
  destination_cidr_block = "0.0.0.0/0"
}

resource "aws_route_table_association" "public_subnet_association" {
  subnet_id      = aws_subnet.public_subnet.id
  route_table_id = aws_route_table.public_rtb.id
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.aws_region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public_rtb.id]
  tags = {
    Name = "${var.project_name}-s3-endpoint"
  }
}

resource "aws_security_group" "sg" {
  name        = "${var.project_name}-sg"
  description = "Security group for ${var.project_name} VM, no inbound, 80/443-outbound"
  vpc_id      = aws_vpc.main.id
  tags = {
    Name = "${var.project_name}-sg"
  }
}

resource "aws_vpc_security_group_egress_rule" "egress" {
  description       = "Allow HTTPS outbound traffic"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  security_group_id = aws_security_group.sg.id
  from_port         = 443
  to_port           = 443
}
