# Local Setup (Windows 11 + WSL Ubuntu 26.04)

All infrastructure and deployment work runs in the **WSL Ubuntu terminal**. The repository lives in the Linux
file system (`~/projects/mandi-to-market-supply-chain-automation`): Ansible ignores `ansible.cfg` in
world-writable Windows folders (`/mnt/c`, `/mnt/e`), and SSH key permissions also require the Linux file system.
From Windows the folder is reachable at `\\wsl$\Ubuntu\home\nandu\projects\mandi-to-market-supply-chain-automation`.

## Installed and verified (2026-11-25)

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

## Still to install (needs a decision first)

| Tool | Planned source | Notes |
|---|---|---|
| Docker Engine | Docker's official apt repository for Ubuntu (**decision D12 open**) | today `docker` resolves to the Windows Docker Desktop shim, with no engine in WSL |
| kind (optional, **decision D19 open**) | official release binary, checksum verified | free local cluster to test manifests |

Each install is explained before it runs; nothing is downloaded from unofficial sources.

## Not configured yet (by design)

- **AWS credentials:** configured in Phase 2 only after the account suspension is resolved with AWS Support. The
  owner types credentials into `aws configure` / `aws configure sso` personally; they are never shared in chat.
- **kubeconfig:** created in Phase 7 by `aws eks update-kubeconfig`.
- **OpenRouter key / Nagios password:** created by the owner locally (Kubernetes Secret / Ansible Vault).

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
