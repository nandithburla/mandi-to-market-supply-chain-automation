# =====================================================================================================
# networking.tf: the private network (VPC) everything runs in
# -----------------------------------------------------------------------------------------------------
# WHAT: a VPC with 2 public + 2 private subnets in two Availability Zones, an Internet Gateway,
#       ONE NAT gateway (D4) and the route tables that connect them.
#
#   Internet
#      │
#   Internet Gateway ── public route table (0.0.0.0/0 → IGW)
#      │
#   ┌──┴─────────── public subnets (10.20.0.0/24 AZ-a, 10.20.1.0/24 AZ-b) ─────────────┐
#   │  Network Load Balancer (created later by the AWS Load Balancer Controller)       │
#   │  NAT gateway (AZ-a, with an Elastic IP)      Nagios EC2 server (public IP)       │
#   └──┬────────────────────────────────────────────────────────────────────────────────┘
#      │ private route table (0.0.0.0/0 → NAT gateway)
#   ┌──┴─────────── private subnets (10.20.10.0/24 AZ-a, 10.20.11.0/24 AZ-b) ──────────┐
#   │  EKS worker nodes and all pods (frontend, backend, ingress, monitoring)          │
#   └────────────────────────────────────────────────────────────────────────────────────┘
#
# WHY:
#  - A VPC is our own isolated network inside AWS; nothing can reach it unless we allow it.
#  - PUBLIC subnets route to the Internet Gateway, so things there can have public IPs: the load balancer
#    (the only entry point for users), the NAT gateway and the Nagios server.
#  - PRIVATE subnets have no route from the internet. Worker nodes and pods live there, so the
#    application containers can never be reached directly; users must come through the load balancer.
#  - NAT gateway: private nodes still need OUTBOUND internet (pull images from ECR, reach the EKS API,
#    call OpenRouter). NAT lets them start connections out while nothing can start a connection in.
#    One NAT gateway (not one per AZ) is the approved cost compromise (~$0.046/h); if AZ-a fails, the
#    nodes in AZ-b lose outbound internet but keep serving users.
#  - Two AZs: EKS refuses to create a cluster with subnets in only one AZ.
# HOW: eks.tf places the control plane ENIs and nodes in the private subnets; the load balancer
#      controller finds the subnets through the kubernetes.io/role/* tags below.
# =====================================================================================================

resource "aws_vpc" "main" {
  cidr_block = var.vpc_cidr

  # DNS support is required by EKS (nodes resolve the cluster endpoint and AWS service names).
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "${local.name_prefix}-vpc" }
}

# ---------- Internet Gateway: the door between the VPC and the internet ----------
resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${local.name_prefix}-igw" }
}

# ---------- Subnets ----------
# count = 2 creates one subnet per Availability Zone (index 0 = eu-north-1a, index 1 = eu-north-1b).

resource "aws_subnet" "public" {
  count             = length(var.availability_zones)
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.public_subnet_cidrs[count.index]
  availability_zone = var.availability_zones[count.index]

  # Instances do NOT get a public IP automatically; only resources that need one ask for it
  # (the Nagios server sets associate_public_ip_address itself).
  map_public_ip_on_launch = false

  tags = {
    Name = "${local.name_prefix}-public-${var.availability_zones[count.index]}"
    # Tells the AWS Load Balancer Controller: internet-facing load balancers go in THESE subnets.
    "kubernetes.io/role/elb" = "1"
  }
}

resource "aws_subnet" "private" {
  count             = length(var.availability_zones)
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.private_subnet_cidrs[count.index]
  availability_zone = var.availability_zones[count.index]

  tags = {
    Name = "${local.name_prefix}-private-${var.availability_zones[count.index]}"
    # Internal (non-public) load balancers would go here; also marks these as the cluster's subnets.
    "kubernetes.io/role/internal-elb" = "1"
  }
}

# ---------- NAT gateway (single, in the first public subnet) ----------

# The NAT gateway needs a fixed public IP address (Elastic IP). Charged as a public IPv4 ($0.005/h).
resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${local.name_prefix}-nat-eip" }
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id # NAT must sit in a PUBLIC subnet to reach the IGW

  tags = { Name = "${local.name_prefix}-nat" }

  # The NAT gateway only works once the internet gateway exists.
  depends_on = [aws_internet_gateway.main]
}

# ---------- Route tables: where traffic for "anywhere else" goes ----------

# Public subnets: send internet-bound traffic straight to the Internet Gateway.
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${local.name_prefix}-public-rt" }
}

# Private subnets: send internet-bound traffic to the NAT gateway (outbound only).
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main.id
  }

  tags = { Name = "${local.name_prefix}-private-rt" }
}

# Attach each subnet to its route table (traffic inside the VPC, 10.20.0.0/16, is always routed locally).
resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table_association" "private" {
  count          = length(aws_subnet.private)
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
