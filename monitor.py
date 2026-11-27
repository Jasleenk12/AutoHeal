import threading, time, subprocess, json
from flask import current_app

# Simple monitor that reads check definitions from config/monitor.cfg
# Each line: name|command|threshold

def load_checks(config_path='config/monitor.cfg'):
    checks = []
    try:
        with open(config_path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                name, cmd, threshold = line.split('|')
                checks.append({'name': name.strip(), 'cmd': cmd.strip(), 'threshold': threshold.strip()})
    except FileNotFoundError:
        current_app.logger.error('Monitor config not found')
    return checks


def run_single_check(check):
    try:
        result = subprocess.run(check['cmd'], shell=True, capture_output=True, text=True, timeout=30)
        output = result.stdout.strip()
        # For simplicity, we treat any non‑zero exit as failure
        status = 'OK' if result.returncode == 0 else 'FAIL'
        return {'name': check['name'], 'status': status, 'output': output, 'returncode': result.returncode}
    except Exception as e:
        return {'name': check['name'], 'status': 'ERROR', 'output': str(e), 'returncode': -1}


def run_checks(app=None):
    # Run all checks and store incident if any fail
    if app is None:
        app = current_app._get_current_object()
    checks = load_checks()
    incidents = []
    for chk in checks:
        res = run_single_check(chk)
        if res['status'] != 'OK':
            # Record incident in DB
            from models.database import Incident, db
            incident = Incident(name=res['name'], status=res['status'], details=res['output'])
            db.session.add(incident)
            db.session.commit()
            incidents.append(incident)
    return incidents


def _monitor_loop(app, interval=60):
    with app.app_context():
        while True:
            run_checks(app)
            time.sleep(interval)


def start_monitor_thread(app, interval=60):
    t = threading.Thread(target=_monitor_loop, args=(app, interval), daemon=True)
    t.start()
    return t
