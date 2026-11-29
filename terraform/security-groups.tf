# =====================================================================================================
# security-groups.tf: firewalls
# -----------------------------------------------------------------------------------------------------
# WHAT: a security group (SG) is a stateful firewall attached to a network interface. We define:
#   1. mandi-demo-nagios-sg : the Nagios server. Inbound SSH (22) and web UI (80) ONLY from your IP.
#   2. extra rules on the EKS cluster security group: the Nagios server may ping the worker nodes and
#      read node-exporter metrics (port 9100). Nothing else from outside reaches the nodes.
# WHY:  least exposure. SSH and the Nagios admin page are never open to the internet (0.0.0.0/0);
#       variables.tf even rejects 0.0.0.0/0 for admin_cidr. Worker nodes accept nothing from the internet.
# HOW:  EKS creates its own "cluster security group" and attaches it to the control plane and to every
#       managed node; nodes and pods talk to each other and to the control plane through it automatically.
#       The AWS Load Balancer Controller adds the rules the load balancer needs to reach the ingress pods.
#       So we only add the Nagios-specific rules here (keeps the file small and explainable).
# =====================================================================================================

resource "aws_security_group" "nagios" {
  name        = "${local.name_prefix}-nagios-sg"
  description = "Nagios server: SSH and web UI from the admin IP only"
  vpc_id      = aws_vpc.main.id
  tags        = { Name = "${local.name_prefix}-nagios-sg" }
}

# SSH, used by Ansible from WSL to configure the server. Your IP only.
resource "aws_vpc_security_group_ingress_rule" "nagios_ssh_from_admin" {
  security_group_id = aws_security_group.nagios.id
  description       = "SSH from the admin IP (Ansible)"
  cidr_ipv4         = var.admin_cidr
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

# Nagios web interface (Apache, password-protected). Your IP only.
resource "aws_vpc_security_group_ingress_rule" "nagios_http_from_admin" {
  security_group_id = aws_security_group.nagios.id
  description       = "Nagios web UI from the admin IP"
  cidr_ipv4         = var.admin_cidr
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

# ---------- Public entry point (Fallback B, approved 2026-11-29) ----------
# AWS refuses to create load balancers for this account ("OperationNotPermitted ... contact AWS Support"),
# so the Nagios server ALSO acts as the public HTTPS reverse proxy (Apache) in front of the EKS ingress.
# See docs/PUBLIC_ACCESS_PLAN.md. Only 80 and 443 become public; SSH and the Nagios UI stay admin-only.
# (The older rule "nagios_http_from_admin" above is kept unchanged: deleting existing resources was not
#  approved; it is now covered by the public port-80 rule and can be removed later.)

# Port 80 for everyone: Let's Encrypt HTTP-01 validation + redirect of http:// visitors to https://.
resource "aws_vpc_security_group_ingress_rule" "nagios_app_http_public" {
  security_group_id = aws_security_group.nagios.id
  description       = "Public HTTP: Lets Encrypt validation and redirect to HTTPS"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

# Port 443 for everyone: the public application URL https://51-20-121-119.sslip.io/
resource "aws_vpc_security_group_ingress_rule" "nagios_app_https_public" {
  security_group_id = aws_security_group.nagios.id
  description       = "Public HTTPS application access (Apache reverse proxy)"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

# Port 8080: the Nagios dashboard moved here so it is never served on the public ports. Your IP only.
resource "aws_vpc_security_group_ingress_rule" "nagios_ui_from_admin" {
  security_group_id = aws_security_group.nagios.id
  description       = "Nagios web UI (port 8080) from the admin IP only"
  cidr_ipv4         = var.admin_cidr
  ip_protocol       = "tcp"
  from_port         = 8080
  to_port           = 8080
}

# Outbound: the server must download packages (apt) and run checks against the application URL.
resource "aws_vpc_security_group_egress_rule" "nagios_all_outbound" {
  security_group_id = aws_security_group.nagios.id
  description       = "All outbound (apt updates, HTTP checks)"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# ---------- Rules added to the EKS cluster security group (applies to every worker node) ----------

# Nagios may ping the worker nodes (host UP/DOWN checks).
resource "aws_vpc_security_group_ingress_rule" "nodes_icmp_from_nagios" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  description                  = "ICMP echo from the Nagios server"
  referenced_security_group_id = aws_security_group.nagios.id
  ip_protocol                  = "icmp"
  from_port                    = 8 # ICMP type 8 = echo request
  to_port                      = -1
}

# The Apache reverse proxy on the Nagios server may reach the NGINX Ingress Controller's HTTP NodePort
# (31218) on the worker nodes. ONLY from the Nagios security group: the port is never open to the
# internet (nodes have no public IPs anyway), and kubelet (10250) / the Kubernetes API stay closed.
resource "aws_vpc_security_group_ingress_rule" "nodes_ingress_nodeport_from_nagios" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  description                  = "NGINX Ingress HTTP NodePort for the Apache reverse proxy"
  referenced_security_group_id = aws_security_group.nagios.id
  ip_protocol                  = "tcp"
  from_port                    = var.ingress_http_nodeport
  to_port                      = var.ingress_http_nodeport
}

# Nagios may read node-exporter (installed by the Prometheus Helm chart on every node, port 9100)
# to check real CPU, memory and disk of each worker node without installing an agent on EKS nodes (D6).
resource "aws_vpc_security_group_ingress_rule" "nodes_node_exporter_from_nagios" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  description                  = "node-exporter metrics for Nagios checks"
  referenced_security_group_id = aws_security_group.nagios.id
  ip_protocol                  = "tcp"
  from_port                    = 9100
  to_port                      = 9100
}
