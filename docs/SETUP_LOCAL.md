# Local Setup (Windows 11 + WSL Ubuntu 26.04)

All infrastructure and deployment work runs in the **WSL Ubuntu terminal**. The repository lives in the Linux
file system (`~/projects/mandi-to-market-supply-chain-automation`): Ansible ignores `ansible.cfg` in
world-writable Windows folders (`/mnt/c`, `/mnt/e`), and SSH key permissions also require the Linux file system.
From Windows the folder is reachable at `\\wsl$\Ubuntu\home\nandu\projects\mandi-to-market-supply-chain-automation`.

## Installed and verified (2026-11-25, updated 2026-11-29)

| Tool | Version | Source |
|---|---|---|
| Git | 2.53.0 | Ubuntu; identity `Nandith Burla <nandithburla8341@gmail.com>` |
| GitHub CLI | 2.105.0 | official `cli.github.com` apt repository; logged in as `nandithburla` |
| Terraform | 1.17.2 | official HashiCorp apt repository |
| Ansible core / ansible-lint | 2.20.1 / 26.1.1 | Ubuntu |
| AWS CLI | 2.42.3 | official Amazon download, GPG signature verified |
| Python | 3.14.4 | Ubuntu (`python3-venv`) |
| Node.js / npm | 22.22.1 / 9.2.0 | Ubuntu (frontend builds) |
| sqlite3, jq, rsync, unzip | — | Ubuntu |
| kubectl | v1.37.3 (installed 2026-11-27) | official binary from `dl.k8s.io`, SHA-256 verified, `/usr/local/bin/kubectl`; kubectl supports clusters within ±1 minor version, so re-install a matching version once the EKS version is chosen (D11) |
| Helm | v4.3.2 (installed 2026-11-27) | official release from `get.helm.sh` (latest stable per `helm/helm` GitHub releases), SHA-256 verified, `/usr/local/bin/helm` |
| Docker Engine | 29.10.1 (installed 2026-11-29, decision D12) | Docker's official apt repository (`/etc/apt/sources.list.d/docker.sources`), release key fingerprint `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88` verified; packages `docker-ce`, `docker-ce-cli`, `containerd.io`; service enabled at WSL start (systemd) |
| Docker Compose plugin / Buildx | v5.8.1 / v0.39.1 | `docker-compose-plugin`, `docker-buildx-plugin` (use `docker compose`, not the old `docker-compose`) |

### Docker notes
- Verified 2026-11-29 as user `nandu` without sudo: `docker --version`, `docker compose version`,
  `docker run hello-world` ("Hello from Docker!"); storage driver overlayfs, cgroup v2, context `default` →
  `unix:///var/run/docker.sock`.
- **`docker` group = root-equivalent:** `nandu` is in the `docker` group so Docker works without `sudo`. Anyone in
  this group can start a container that mounts the whole Linux filesystem, so treat it like `sudo` access inside
  WSL (it does not grant Windows admin rights). Undo with `sudo gpasswd -d nandu docker`.
- **Docker Desktop** 4.98.0 stays installed on Windows, **not** used: its WSL integration is off and WSL Docker does
  not depend on it. Do not enable both at once (two engines would compete for the `docker` command).
- **WSL idle shutdown:** WSL stops the Ubuntu distro shortly after the last terminal/process detaches, which also
  stops Docker and all containers (observed 2026-11-29). With an Ubuntu terminal open this does not happen; when WSL
  starts again, containers with `restart: unless-stopped` come back by themselves.
- **Port 8080 on Windows is taken** by a Jenkins server (Java/Jetty, another lab). The local Compose gateway therefore
  uses `http://localhost:8088`.
- `C:\Windows\System32\docker` is an empty 0-byte Windows file. In WSL it is no longer used because
  `/usr/bin/docker` comes first on the PATH. (Earlier versions of this guide wrongly called it a "Docker Desktop shim".)

## Still to install (needs a decision first)

| Tool | Planned source | Notes |
|---|---|---|
| kind (optional, **decision D19 open**) | official release binary, checksum verified | free local cluster to test manifests |

Each install is explained before it runs; nothing is downloaded from unofficial sources.

## Cloud access and local secrets (configured 2026-11-29)

| Item | Where | Notes |
|---|---|---|
| AWS CLI profile `mandi` | `~/.aws/config` (+ `aws login` cache) | IAM user `mandi-admin`, account `889038136425`, region `eu-north-1`; short-lived credentials from `aws login --profile mandi --region eu-north-1 --remote`; **no access keys**, no `~/.aws/credentials`; root and old accounts never used |
| kubeconfig | `~/.kube/config` (context `mandi-eks`) | `aws eks update-kubeconfig --name mandi-eks --region eu-north-1 --profile mandi --alias mandi-eks` (token via `aws eks get-token`, nothing stored long-term) |
| SSH key for Ansible | `~/.ssh/mandi-nagios` (600) + `.pub` | ed25519; only the public key is uploaded by Terraform |
| Terraform inputs | `terraform/terraform.tfvars` (git-ignored) | `admin_cidr` = your public IP /32 |
| Terraform state | `terraform/terraform.tfstate` (git-ignored, local) | back it up before deleting the folder; no remote backend (rule 9) |
| Ansible Vault password | `~/.config/mandi/ansible-vault-pass` (600) | decrypts `ansible/group_vars/nagios_servers/vault.yml` (Nagios admin password) |
| Helm repositories | `eks`, `prometheus-community` (+ OCI `ghcr.io/nginx/charts`) | charts pinned: LB controller 3.7.0, kube-prometheus-stack 94.2.0, nginx-ingress 2.9.1 |
| OpenRouter key (optional) | local file → Kubernetes Secret | see `kubernetes/examples/secret.example.yml`; never in git/images |

Old Windows `C:\Users\nandu\.aws` and `C:\Users\nandu\.kube` are never read (project rule 14).

## Everyday commands

```bash
cd ~/projects/mandi-to-market-supply-chain-automation

# backend tests (dev venv)
cd app/backend && ~/venvs/app/bin/python -m pytest -q

# assistant evaluation (database mode)
~/venvs/app/bin/python scripts/eval_assistant.py

# rebuild + validate the database against the original repository (read-only clone)
bash scripts/rebuild_and_validate.sh ~/venvs/app/bin/python ~/reference/mandi-original

# frontend build
cd ../frontend && npm ci && npx vite build

# run the whole app locally (API + built React) on http://127.0.0.1:8800
cd ../backend && HOST=127.0.0.1 PORT=8800 ~/venvs/app/bin/python run_server.py
```

Python environments (outside the repo): `~/venvs/app` (dev + tests), `~/venvs/runtime` (runtime only).
Read-only reference clone of the original repository: `~/reference/mandi-original` (write-protected).
