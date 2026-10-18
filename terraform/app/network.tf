# A small VPC with one public subnet. No NAT gateway (about $32/month): the server has a
# public address for its outbound calls (the model's API, ECR, SSM), and its security group
# lets in only CloudFront and Let's Encrypt (server.tf).
#
# One subnet means one availability zone: the server and its data disk live there. Moving to
# RDS and several tasks later (docs/DEPLOY.md) adds subnets in other zones.

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  zone = data.aws_availability_zones.available.names[0]
}

resource "aws_vpc" "main" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = var.name }
}

resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.40.0.0/24"
  availability_zone = local.zone
  tags              = { Name = "${var.name}-public" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${var.name}-public" }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# The default security group allows traffic between its members; nothing should use it.
resource "aws_default_security_group" "default" {
  vpc_id = aws_vpc.main.id
}
