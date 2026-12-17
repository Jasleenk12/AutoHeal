"""AutoHeal Flask Dashboard & API Server."""

import json
import os
import shutil
import subprocess
import time
from flask import Flask, jsonify, render_template, request
from handlers.log_incident import record_incident
from models.database import DB_PATH, Incident, db
from monitor import (
    BASE_DIR,
    HANDLER_SCRIPT,
    STATUS_DAT_PATH,
    NagiosMonitorEngine,
    load_terraform_manifest,
    parse_nagios_status,
)

app = Flask(__name__)
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{DB_PATH}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
with app.app_context():
    db.create_all()

engine = NagiosMonitorEngine()
engine.start_background()

ALLOWED_PLAYBOOKS = {
    "recover_local_web.yml": "local_targets",
    "enforce_config.yml": "local_targets",
    "bootstrap_web.yml": "local_targets",
    "test_fail.yml": "local_targets",
}


def read_terraform_state():
    tf_state_path = os.path.join(BASE_DIR, "terraform", "terraform.tfstate")
    manifest = load_terraform_manifest()
    if not os.path.exists(tf_state_path):
        return {"provisioned": False, "manifest": manifest, "resources": []}
    try:
        with open(tf_state_path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
        resources = []
        for res in state.get("resources", []):
            resources.append(
                {
                    "type": res.get("type"),
                    "name": res.get("name"),
                    "provider": res.get("provider", "").split("/")[-1].strip('"]'),
                    "instances": len(res.get("instances", [])),
                }
            )
        return {
            "provisioned": True,
            "terraform_version": state.get("terraform_version", "unknown"),
            "serial": state.get("serial", 0),
            "manifest": manifest,
            "resources": resources,
        }
    except Exception as exc:
        return {"provisioned": False, "error": str(exc), "manifest": manifest, "resources": []}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/overview")
def api_overview():
    incidents = [i.to_dict() for i in Incident.query.order_by(Incident.id.desc()).limit(25).all()]
    total = Incident.query.count()
    success_count = Incident.query.filter_by(result="success").count()
    failed_count = Incident.query.filter_by(result="failed").count()
    skipped_count = Incident.query.filter_by(action="skipped").count()
    durations = [i.duration_ms for i in Incident.query.filter(Incident.duration_ms > 0).all()]
    avg_mttr = int(sum(durations) / len(durations)) if durations else 0

    return jsonify(
        {
            "monitor": engine.get_snapshot(),
            "nagios_status_dat": parse_nagios_status(STATUS_DAT_PATH),
            "terraform": read_terraform_state(),
            "incidents": incidents,
            "metrics": {
                "total_incidents": total,
                "successful_recoveries": success_count,
                "failed_recoveries": failed_count,
                "skipped_unsafe": skipped_count,
                "avg_mttr_ms": avg_mttr,
                "success_rate": round((success_count / max(1, success_count + failed_count)) * 100, 1)
                if (success_count + failed_count) > 0
                else 100.0,
            },
        }
    )


@app.route("/api/check-now", methods=["POST"])
def api_check_now():
    snapshot = engine.run_cycle()
    return jsonify({"status": "ok", "monitor": snapshot})


@app.route("/api/toggle-autoheal", methods=["POST"])
def api_toggle_autoheal():
    engine.auto_heal_enabled = not engine.auto_heal_enabled
    return jsonify({"auto_heal_enabled": engine.auto_heal_enabled})


@app.route("/api/ansible/run", methods=["POST"])
def api_ansible_run():
    data = request.get_json(silent=True) or {}
    playbook = data.get("playbook", "recover_local_web.yml")
    if playbook not in ALLOWED_PLAYBOOKS:
        return jsonify({"error": f"Playbook '{playbook}' is not whitelisted"}), 400

    limit_host = ALLOWED_PLAYBOOKS[playbook]
    manifest = load_terraform_manifest()
    t0 = time.time()
    ansible_bin = shutil.which("ansible-playbook") or "/opt/homebrew/bin/ansible-playbook"
    proc = subprocess.run(
        [
            ansible_bin,
            "-i",
            os.path.join(BASE_DIR, "ansible", "inventory.ini"),
            os.path.join(BASE_DIR, "ansible", "playbooks", playbook),
            "--limit",
            limit_host,
        ],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=45,
    )
    duration_ms = int((time.time() - t0) * 1000)
    ok = proc.returncode == 0
    record_incident(
        host=manifest.get("target_ip", "127.0.0.1"),
        service="MANUAL_ANSIBLE",
        state="MANUAL",
        action=f"ansible: {playbook}",
        result="success" if ok else "failed",
        verification="OK" if ok else "FAILED",
        duration_ms=duration_ms,
        details=proc.stdout + ("\n" + proc.stderr if proc.stderr else ""),
        db_path=DB_PATH,
    )
    engine.run_cycle()
    return jsonify(
        {
            "playbook": playbook,
            "returncode": proc.returncode,
            "duration_ms": duration_ms,
            "output": proc.stdout + proc.stderr,
        }
    )


@app.route("/api/fault/<fault_type>", methods=["POST"])
def api_fault(fault_type):
    manifest = load_terraform_manifest()
    host = manifest.get("target_ip", "127.0.0.1")
    port = str(manifest.get("target_port", 8081))
    ctl = os.path.join(BASE_DIR, "target_web", "ctl.sh")

    if fault_type == "stop_web":
        proc = subprocess.run([ctl, "stop"], capture_output=True, text=True)
        # Step through Nagios checks (or let background loop catch up)
        engine.run_cycle()
        return jsonify({"message": "Stopped target web service; Nagios check cycle executed.", "output": proc.stdout})

    if fault_type == "fast_heal_loop":
        subprocess.run([ctl, "stop"], capture_output=True, text=True)
        for _ in range(int(manifest.get("nagios_max_check_attempts", 3))):
            engine.run_cycle()
            time.sleep(0.3)
        time.sleep(2.5)
        engine.run_cycle()
        return jsonify({"message": "Injected outage, progressed 3/3 HARD CRITICAL, and triggered Ansible auto-heal."})

    if fault_type == "config_drift":
        index_path = os.path.join(BASE_DIR, "target_web", "index.html")
        with open(index_path, "w", encoding="utf-8") as fh:
            fh.write("<html><body><h1>UNAUTHORIZED CONFIG DRIFT DETECTED</h1></body></html>\n")
        engine.run_cycle()
        return jsonify({"message": "Injected unauthorized modification into target_web/index.html."})

    if fault_type == "host_unreachable":
        engine.sim_host_unreachable = not engine.sim_host_unreachable
        if engine.sim_host_unreachable:
            # Run 3 cycles to reach HARD state and verify handler skips unsafe restart
            for _ in range(int(manifest.get("nagios_max_check_attempts", 3))):
                engine.run_cycle()
        else:
            engine.run_cycle()
        return jsonify(
            {
                "sim_host_unreachable": engine.sim_host_unreachable,
                "message": "Simulated host unreachable (handler skips restart)"
                if engine.sim_host_unreachable
                else "Restored host connectivity",
            }
        )

    if fault_type == "high_disk":
        engine.sim_high_disk = not engine.sim_high_disk
        engine.run_cycle()
        return jsonify(
            {
                "sim_high_disk": engine.sim_high_disk,
                "message": "Simulated 94% disk usage CRITICAL alert"
                if engine.sim_high_disk
                else "Cleared disk usage simulation",
            }
        )

    if fault_type == "test_fail":
        proc = subprocess.run(
            [HANDLER_SCRIPT, "CRITICAL", "HARD", "3", host, "TEST_FAIL", port],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=45,
        )
        return jsonify(
            {
                "returncode": proc.returncode,
                "message": "Executed test_fail.yml via event handler; failure recorded truthfully in SQLite.",
                "output": proc.stdout + proc.stderr,
            }
        )

    return jsonify({"error": f"Unknown fault type: {fault_type}"}), 400


@app.route("/api/terraform/plan", methods=["POST"])
def api_terraform_plan():
    tf_dir = os.path.join(BASE_DIR, "terraform")
    tf_bin = shutil.which("terraform") or "/opt/homebrew/bin/terraform"
    proc = subprocess.run(
        [tf_bin, "plan", "-no-color"],
        cwd=tf_dir,
        capture_output=True,
        text=True,
        timeout=45,
    )
    return jsonify({"returncode": proc.returncode, "output": proc.stdout + proc.stderr})


@app.route("/api/status-dat")
def api_status_dat():
    if not os.path.exists(STATUS_DAT_PATH):
        return jsonify({"content": "status.dat not generated yet"})
    with open(STATUS_DAT_PATH, "r", encoding="utf-8") as fh:
        return jsonify({"content": fh.read()})


if __name__ == "__main__":
    manifest = load_terraform_manifest()
    port = int(os.environ.get("AUTOHEAL_PORT", manifest.get("dashboard_port", 5050)))
    app.run(host="0.0.0.0", port=port, debug=False)
