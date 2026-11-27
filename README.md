# AutoHeal: Automated Server Monitoring and Self‑Healing System

## Overview

AutoHeal is a lightweight, extensible system that continuously monitors server health using **Nagios** checks and automatically remediates detected issues via **Ansible** (or **Puppet**) playbooks. It provides a simple **Flask** web UI for real‑time status, historical logs stored in **SQLite**, and can be run locally or containerised with **Docker**.

## Features
- Periodic health checks (CPU, memory, disk, service availability) via Nagios plugins.
- Automatic remediation using Ansible playbooks (e.g., restart services, apply patches).
- Web dashboard built with Flask to view current status and trigger manual heal actions.
- Persisted metrics and incidents in a lightweight SQLite database.
- Ready‑to‑run Docker image and docker‑compose setup for quick deployment.

## Quick Start (Docker)
```bash
cd autoheal_project
docker compose up -d   # builds and starts the containers
```
Open your browser at `http://localhost:5000` to access the dashboard.

## Local Development
```bash
# Create a virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run the Flask app
python app.py
```

## Project Structure
```
autoheal_project/
├─ app.py                # Flask web UI
├─ monitor.py            # Periodic Nagios check runner
├─ requirements.txt      # Python dependencies
├─ Dockerfile            # Build the app container
├─ docker-compose.yml    # Service orchestration
├─ ansible/
│   └─ heal.yml          # Example remediation playbook
├─ config/
│   └─ monitor.cfg       # Check definitions
├─ models/
│   └─ database.py       # SQLite ORM models
├─ static/               # Front‑end assets (optional)
├─ templates/            # Jinja2 HTML templates
└─ .gitignore
```

For detailed configuration and extension guidelines, see the `docs/` folder (to be added).
