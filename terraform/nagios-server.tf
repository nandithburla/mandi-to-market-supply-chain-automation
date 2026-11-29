# =====================================================================================================
# nagios-server.tf: the separate monitoring server (EC2)
# -----------------------------------------------------------------------------------------------------
# WHAT: one Ubuntu 26.04 LTS EC2 instance (t3.small) in a public subnet, reachable by SSH and HTTP from
#       your IP only. Terraform creates the empty server; Ansible (ansible/) installs and configures
#       Nagios Core, plugins and Apache on it.
# WHY:  monitoring should live OUTSIDE the thing it monitors: if the EKS cluster breaks, Nagios still runs
#       and reports CRITICAL. Terraform = "build the server"; Ansible = "configure what runs on it".
# HOW:  Ansible connects over SSH with the key pair below; Nagios checks the public application URL,
#       pings the worker nodes and reads node-exporter (rules in security-groups.tf).
# Cost: t3.small $0.0216/h + public IPv4 $0.005/h + 20 GB gp3 disk (~$1.67/month).
# =====================================================================================================

# Latest official Canonical Ubuntu 26.04 LTS image for this region (looked up at plan time from AWS's public
# parameter store, so we never hard-code an AMI id). Same Ubuntu release as WSL, so packages match.
data "aws_ssm_parameter" "ubuntu_2604_ami" {
  name = "/aws/service/canonical/ubuntu/server/26.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

# Uploads only YOUR PUBLIC key (generated in WSL with ssh-keygen). The private key stays in ~/.ssh.
resource "aws_key_pair" "nagios" {
  key_name   = "${local.name_prefix}-nagios-key"
  public_key = file(pathexpand(var.nagios_ssh_public_key_path))
}

resource "aws_instance" "nagios" {
  ami                         = data.aws_ssm_parameter.ubuntu_2604_ami.value
  instance_type               = var.nagios_instance_type
  subnet_id                   = aws_subnet.public[0].id
  vpc_security_group_ids      = [aws_security_group.nagios.id]
  key_name                    = aws_key_pair.nagios.key_name
  associate_public_ip_address = true # needed for SSH/HTTP from your laptop (no Elastic IP: one less paid resource)

  # IMDSv2 only: protects the instance metadata service against SSRF-style credential theft.
  metadata_options {
    http_tokens   = "required"
    http_endpoint = "enabled"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true # encrypted at rest with the AWS-managed EBS key (no extra cost)
    delete_on_termination = true
  }

  # A new Ubuntu image published later must not replace the running server on the next apply.
  lifecycle {
    ignore_changes = [ami]
  }

  tags = { Name = "${local.name_prefix}-nagios-server", Role = "nagios" }
}
