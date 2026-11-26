# Production Deployment Rehearsal (local, before AWS)

> **Status 2026-11-27: superseded as a deployment design.** The production target is now Amazon EKS
> (`docs/ARCHITECTURE.md`): the backend will run as a container, not as a systemd service, and Ansible will not
> deploy the application. The results below remain valid evidence that the pinned runtime installs cleanly on
> Python 3.14 and that the backend works as a non-root user with a read-only database; the same hardening is
> planned for the container (non-root, read-only root filesystem, health probes on `/api/health`).
> The rehearsal was re-run on commit `c18a86a` (after Rule A) with 26/26 checks, adding SQLite write
> attempts and the market-value label; see `PROJECT_STATUS.md` §5.

**Date:** 2026-11-25 · **Where:** WSL Ubuntu 26.04 LTS with systemd as PID 1 (same release as the planned EC2 image)
· **Python:** system `/usr/bin/python3` 3.14.4 · **Code:** `git archive` of the committed tree (no local files)

This rehearsal mirrors the planned Ansible *backend* role. Everything it created (user, `/opt/mandi-app`,
`/etc/mandi-app`, the systemd unit) was removed afterwards.

## Steps

1. System user `mandi` (no login shell, no home directory).
2. Application code from the committed tree only; `tests/`, `scripts/`, `run_server.py` and dev requirements excluded.
3. Fresh virtual environment from the system Python; **only** `app/backend/requirements.txt` installed, with
   `--no-cache-dir --only-binary=:all:` (every package from a prebuilt wheel; nothing compiled).
   Install time 80 s, venv 457 MB. `pip check`: no broken requirements.
4. Permissions: application files `root:mandi` 0640 / directories 0750 (read-only for the service),
   environment file `/etc/mandi-app/mandi-app.env` `root:root` 0600.
5. systemd unit below, started with `systemctl enable --now mandi-api`.

## Results: 21/21 checks passed

| Check | Result |
|---|---|
| Service active, enabled at boot | PASS |
| Process runs as `mandi` (not root) | PASS |
| Listens on 127.0.0.1:8000 only (not reachable from outside; Nginx will proxy) | PASS |
| `/api/health` reports `"status":"healthy"` | PASS |
| `/api/filters, /overview, /arrivals, /prices, /weather, /risk, /transport` → 200 | PASS (7/7) |
| Assistant answers in database mode | PASS |
| Risk page counts all 57 mandis, none "Unknown" | PASS |
| Service user cannot modify the database | PASS |
| Service user cannot read the secrets file | PASS |
| No errors in the journal | PASS |
| `kill -9` (crash) → systemd restarts it | PASS |
| `systemctl stop` → stays stopped (needed for the Nagios CRITICAL demo) | PASS |
| `systemctl start` → healthy again | PASS |

Memory (RSS) after start-up and checks: **280 MB**.

## systemd unit used (was planned as the Ansible template; superseded by the EKS Deployment)

```ini
[Unit]
Description=Mandi-to-Market FastAPI backend
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=mandi
Group=mandi
WorkingDirectory=/opt/mandi-app/backend
EnvironmentFile=-/etc/mandi-app/mandi-app.env
Environment=PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ExecStart=/opt/mandi-app/venv/bin/uvicorn src.api:app --host 127.0.0.1 --port 8000 --workers 1
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadOnlyPaths=/opt/mandi-app

[Install]
WantedBy=multi-user.target
```

## What this does not prove yet

- WSL is not a freshly booted EC2 machine: the OS packages (`python3-venv` etc.) were already present. The
  Ansible `common`/`backend` roles must install them explicitly; the first real proof on a clean machine is
  Phase 11 on EC2.
- Nginx, NRPE and Nagios are not part of this rehearsal (Phases 11–12).
