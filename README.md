# AutoHeal: Automated Server Monitoring and Self-Healing System

**AutoHeal** implements an end-to-end **Observe – Detect – Recover – Enforce – Verify** DevOps loop integrating **Terraform**, **Nagios**, **Ansible**, **SQLite**, and a **Flask** observability dashboard.

---

## Architecture

1. **Terraform (`terraform/`)** — *Infrastructure as Code*
   - `terraform/main.tf` provisions the managed environment manifest (`config/terraform_manifest.json`), renders the Ansible inventory (`ansible/inventory.ini`), generates Nagios host & service definitions (`nagios/hosts.cfg`, `nagios/services.cfg`), establishes the golden web configuration (`target_web/desired_index.html`), and invokes Ansible bootstrap (`ansible/playbooks/bootstrap_web.yml`).
   - `terraform/docker/` provides multi-container Docker infrastructure provisioning (`kreuzwerker/docker`) for `autoheal-target` and `autoheal-nagios`.

2. **Nagios Monitoring & Event Handler (`nagios/`, `monitor.py`, `handlers/`)** — *Observe & Detect*
   - Active checks for `HTTP`, `CONFIG_DRIFT`, `CPU_LOAD`, `MEMORY_USAGE`, and `DISK_USAGE` (`nagios/services.cfg`, `nagios/commands.cfg`, `nagios/nrpe.cfg`).
   - Tracks Nagios state transitions (`OK`, `WARNING`, `CRITICAL`, `SOFT` 1/3 → 2/3 → `HARD` 3/3) and writes a standard `nagios/status.dat` file.
   - On `CRITICAL HARD` for a whitelisted service, Nagios triggers `handlers/autoheal_handler.sh`, which verifies host reachability (`ping`), runs the fixed Ansible recovery playbook, re-verifies HTTP `200 OK`, and records the outcome via `handlers/log_incident.py`.

3. **Ansible Automation (`ansible/`)** — *Recover & Enforce*
   - `playbooks/bootstrap_web.yml`: Initializes the target web root and starts the managed target web server (`target_web/server.py` on port `8081`).
   - `playbooks/recover_local_web.yml`: Restarts the failed target web service, waits for port `8081`, and verifies HTTP `200 OK`.
   - `playbooks/recover_web.yml`: Production recovery playbook for Apache (`apache2`) on an Ubuntu VM (`192.168.56.11`).
   - `playbooks/enforce_config.yml`: Remediates configuration drift by restoring `target_web/index.html` from Terraform's golden template.
   - `playbooks/test_fail.yml`: Deliberately fails to verify that failed recoveries are logged truthfully as `FAILED`.

4. **Flask Dashboard & SQLite Audit Trail (`app.py`, `models/database.py`, `templates/index.html`)**
   - Displays live Nagios service status (`nagios/status.dat`), Terraform state resources, KPI metrics (MTTD/MTTR, success rate), an interactive 5-case Fault-Injection Lab, and the SQLite incident log (`dashboard/autoheal.db`).

---

## Quick Start (Local Lab)

```bash
# 1. Provision infrastructure & bootstrap target web service with Terraform + Ansible
cd terraform
terraform init
terraform apply -auto-approve
cd ..

# 2. Create Python virtual environment & install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Start the AutoHeal Dashboard & Nagios Monitoring Engine
python app.py
```

- **AutoHeal Dashboard:** http://127.0.0.1:5050
- **Managed Target Web Server:** http://127.0.0.1:8081

---

## Fault-Injection Test Cases

All five test scenarios can be triggered from the dashboard's **Fault-Injection & Ansible Self-Healing Lab**:

| # | Test Case | Trigger | Expected Behavior |
|---|-----------|---------|-------------------|
| 1 | **Web Service Outage** | Stop Target Web / Full Loop Test | Nagios moves `HTTP` `1/3 SOFT` → `3/3 HARD CRITICAL`, invokes `autoheal_handler.sh` → `recover_local_web.yml`, restarts service, verifies `200 OK`. |
| 2 | **Configuration Drift** | Inject Drift | Modifies `index.html`; Nagios detects checksum mismatch (`CONFIG_DRIFT CRITICAL`); `enforce_config.yml` restores Terraform's golden file. |
| 3 | **Host Unreachable** | Toggle Unreachable | Nagios marks host `DOWN`; handler ping check fails and records `skipped / host unreachable` (no unsafe restart). |
| 4 | **High Disk Threshold** | Toggle High Disk | Nagios raises `DISK_USAGE CRITICAL` alert without triggering web restart. |
| 5 | **Recovery Failure** | Run Failing Recovery | Executes `test_fail.yml` via handler; logs `failed / FAILED` truthfully instead of false success. |

---

## Project Structure

```
autoheal_project/
├── app.py                          # Flask dashboard & REST API
├── monitor.py                      # Nagios-compatible check engine & status.dat writer
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── terraform/
│   ├── versions.tf                 # Terraform provider requirements
│   ├── variables.tf                # Infrastructure variables
│   ├── main.tf                     # Renders Ansible/Nagios configs & triggers Ansible bootstrap
│   ├── outputs.tf                  # Provisioned endpoints & file paths
│   └── docker/                     # Docker provider multi-container IaC setup
├── nagios/
│   ├── nagios.cfg                  # Nagios Core main configuration
│   ├── commands.cfg                # Check commands & autoheal_handler command
│   ├── hosts.cfg                   # Terraform-generated host definitions
│   ├── services.cfg                # Terraform-generated service definitions
│   └── nrpe.cfg                    # NRPE agent config for target VM
├── handlers/
│   ├── autoheal_handler.sh         # Restricted Nagios event handler -> Ansible
│   └── log_incident.py             # SQLite incident logger CLI & module
├── ansible/
│   ├── ansible.cfg
│   ├── inventory.ini               # Terraform-generated inventory
│   └── playbooks/
│       ├── bootstrap_web.yml
│       ├── recover_local_web.yml
│       ├── recover_web.yml
│       ├── enforce_config.yml
│       └── test_fail.yml
├── target_web/
│   ├── server.py                   # Managed target HTTP server (:8081)
│   └── ctl.sh                      # Service start/stop/restart/status script
├── models/
│   └── database.py                 # SQLAlchemy Incident model
└── templates/
    └── index.html                  # Real-time observability & fault-injection UI
```
