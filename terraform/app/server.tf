# The one server (TECH_SPEC D41): an ECS container instance running the API, Postgres and
# the proxy (ecs.tf). Postgres keeps its data on a separate disk that outlives the server,
# with daily snapshots. No SSH: shell access is through SSM Session Manager.
#
# Replacing the server (a newer ECS image, a bigger size) keeps the data disk:
#   terraform apply -replace=aws_instance.server

data "aws_ssm_parameter" "ecs_ami" {
  name = "/aws/service/ecs/optimized-ami/amazon-linux-2023/arm64/recommended/image_id"
}

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "server" {
  name        = "${var.name}-server"
  description = "HTTPS from CloudFront only; HTTP for Let's Encrypt"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "https_from_cloudfront" {
  security_group_id = aws_security_group.server.id
  description       = "CloudFront to the proxy"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
}

resource "aws_vpc_security_group_ingress_rule" "http_for_acme" {
  security_group_id = aws_security_group.server.id
  description       = "Let's Encrypt HTTP-01; Caddy redirects anything else to HTTPS"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.server.id
  description       = "Model APIs, ECR, SSM, SES, Cognito, Let's Encrypt"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# --- the server's own role: join the ECS cluster, Session Manager ---

resource "aws_iam_role" "server" {
  name = "${var.name}-server"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "server" {
  for_each = toset([
    "arn:aws:iam::aws:policy/service-role/AmazonEC2ContainerServiceforEC2Role",
    "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore",
  ])
  role       = aws_iam_role.server.name
  policy_arn = each.value
}

resource "aws_iam_instance_profile" "server" {
  name = "${var.name}-server"
  role = aws_iam_role.server.name
}

# --- the data disk: Postgres and the proxy's certificates ---

resource "aws_ebs_volume" "data" {
  availability_zone = local.zone
  size              = var.data_volume_gb
  type              = "gp3"
  encrypted         = true
  tags              = { Name = "${var.name}-data", snapshots = "daily" }
  lifecycle {
    prevent_destroy = true # the database: delete by hand, deliberately
  }
}

resource "aws_instance" "server" {
  ami                    = data.aws_ssm_parameter.ecs_ami.value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.server.id]
  iam_instance_profile   = aws_iam_instance_profile.server.name

  metadata_options {
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 1
    # Containers share the server's network (host mode), so this alone doesn't keep them from
    # the server's credentials: user_data.sh also blocks the metadata address for non-root
    # users, and the API runs as one.
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 30 # the ECS image's minimum
    encrypted   = true
  }

  user_data = templatefile("${path.module}/user_data.sh", {
    cluster   = aws_ecs_cluster.main.name
    volume_id = replace(aws_ebs_volume.data.id, "-", "")
  })

  tags = { Name = "${var.name}-server" }

  lifecycle {
    # A new recommended image shouldn't replace the server by surprise: replace it on purpose.
    ignore_changes = [ami, user_data]
  }
}

resource "aws_volume_attachment" "data" {
  device_name = "/dev/sdf"
  volume_id   = aws_ebs_volume.data.id
  instance_id = aws_instance.server.id
}

# A fixed address for the origin's DNS name.
resource "aws_eip" "server" {
  domain   = "vpc"
  instance = aws_instance.server.id
  tags     = { Name = "${var.name}-server" }
}

# --- daily snapshots of the data disk ---

resource "aws_iam_role" "snapshots" {
  name = "${var.name}-snapshots"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "dlm.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "snapshots" {
  role       = aws_iam_role.snapshots.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSDataLifecycleManagerServiceRole"
}

resource "aws_dlm_lifecycle_policy" "data" {
  description        = "${var.name} data disk, daily"
  execution_role_arn = aws_iam_role.snapshots.arn
  state              = "ENABLED"

  policy_details {
    resource_types = ["VOLUME"]
    target_tags    = { app = var.name, snapshots = "daily" }

    schedule {
      name = "daily"
      create_rule {
        interval      = 24
        interval_unit = "HOURS"
        times         = ["07:00"] # UTC: the middle of the night in the Americas
      }
      retain_rule {
        count = var.snapshot_days
      }
      copy_tags = true
    }
  }
}
