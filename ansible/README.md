# Ansible: configures the Nagios monitoring server

Ansible configures **only** the separate Nagios EC2 server created by Terraform (`terraform/nagios-server.tf`).
It does not touch EKS, the worker nodes or the application (approved scope).

## Files

| File | Purpose |
|---|---|
| `ansible.cfg` | Inventory, roles path, SSH user/key (`ubuntu`, `~/.ssh/mandi-nagios`), vault password file location |
| `inventory.example.ini` | Example inventory (committed). The real `inventory.ini` is git-ignored because the IP changes |
| `site.yml` | Play 1 discovers targets (load balancer DNS name via `kubectl`, worker-node IPs via the EC2 API); play 2 applies role `nagios` |
| `group_vars/nagios_servers/vars.yml` | Non-secret settings (packages, paths, cluster name) |
| `group_vars/nagios_servers/vault.yml` | **Encrypted** (Ansible Vault, AES-256): `vault_nagios_admin_password` |
| `roles/nagios/tasks/main.yml` | Install packages, secure the web UI, NRPE, plugin, config, **validate**, start services, prove login works |
| `roles/nagios/handlers/main.yml` | Restart Nagios/Apache/NRPE only when something changed |

The Nagios object configuration itself has one source: `monitoring/nagios/` (`commands.cfg`, `hosts.cfg.j2`,
`services.cfg.j2`, `check_node_exporter.py`).

## Secrets

- Vault password: `~/.config/mandi/ansible-vault-pass` (outside the repository, mode 600, generated randomly).
- Nagios admin password: inside the encrypted `vault.yml`. Show it only on your own screen:
  `ansible-vault view group_vars/nagios_servers/vault.yml`
- Change it: `ansible-vault edit group_vars/nagios_servers/vault.yml`, then re-run the playbook.

## Run

```bash
cd ~/projects/mandi-to-market-supply-chain-automation/ansible
# 1. inventory with the current server IP (after terraform apply)
printf '[nagios_servers]\nnagios-server ansible_host=%s\n' "$(terraform -chdir=../terraform output -raw nagios_public_ip)" > inventory.ini
# 2. checks without changing anything
ansible-playbook site.yml --syntax-check
ansible-lint site.yml
# 3. configure (kubectl must point at the cluster; works with or without the AWS load balancer)
ansible-playbook site.yml
```

Re-run step 3 whenever worker nodes are replaced (their IPs change). The playbook is idempotent.

Dashboard: `http://<nagios_public_ip>:8080/` (only from the IP in `terraform.tfvars`, user `nagiosadmin`).
The same role also runs the **public HTTPS reverse proxy** (templates in `roles/nagios/templates/`):
`https://<ip-with-dashes>.sslip.io/` → both worker nodes:31218 → NGINX Ingress (docs/PUBLIC_ACCESS_PLAN.md).
