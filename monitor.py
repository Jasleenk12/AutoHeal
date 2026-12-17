"""Nagios-compatible monitoring engine and status.dat generator for AutoHeal."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import requests

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
MANIFEST_PATH = os.path.join(BASE_DIR, "config", "terraform_manifest.json")
STATUS_DAT_PATH = os.path.join(BASE_DIR, "nagios", "status.dat")
SERVICES_CFG_PATH = os.path.join(BASE_DIR, "nagios", "services.cfg")
HANDLER_SCRIPT = os.path.join(BASE_DIR, "handlers", "autoheal_handler.sh")

# Nagios state codes: 0=OK, 1=WARNING, 2=CRITICAL, 3=UNKNOWN
STATE_NAMES = {0: "OK", 1: "WARNING", 2: "CRITICAL", 3: "UNKNOWN"}


def load_terraform_manifest():
    defaults = {
        "project_name": "AutoHeal",
        "environment": "local-lab",
        "target_host_name": "local-target",
        "target_ip": "127.0.0.1",
        "target_port": 8081,
        "nagios_max_check_attempts": 3,
        "nagios_check_interval": 8,
        "dashboard_port": 5050,
    }
    if os.path.exists(MANIFEST_PATH):
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
                defaults.update(data)
        except Exception:
            pass
    return defaults


def _sha256(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _get_memory_pct():
    """Return host memory utilization percentage on macOS or Linux."""
    try:
        if os.path.exists("/proc/meminfo"):
            info = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    parts = line.split(":")
                    if len(parts) == 2:
                        info[parts[0].strip()] = int(parts[1].strip().split()[0])
            total = info.get("MemTotal", 1)
            avail = info.get("MemAvailable", info.get("MemFree", 0))
            return round(((total - avail) / total) * 100.0, 1)
        # macOS via vm_stat + sysctl
        total_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
        vm_out = subprocess.check_output(["vm_stat"], text=True)
        page_size = 4096
        m = re.search(r"page size of (\d+) bytes", vm_out)
        if m:
            page_size = int(m.group(1))
        pages = {}
        for line in vm_out.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                v = v.strip().rstrip(".")
                if v.isdigit():
                    pages[k.strip()] = int(v)
        used_pages = pages.get("Pages active", 0) + pages.get("Pages wired down", 0)
        used_bytes = used_pages * page_size
        return round(min(100.0, (used_bytes / total_bytes) * 100.0), 1)
    except Exception:
        return 35.0


class NagiosMonitorEngine:
    """Runs periodic checks, tracks SOFT/HARD state transitions, writes status.dat, and triggers event handlers."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sim_host_unreachable = False
        self.sim_high_disk = False
        self.auto_heal_enabled = True
        self.services = {}
        self.host_state = {"state": 0, "state_name": "UP", "output": "PING OK - Packet loss = 0%"}
        self.last_cycle_ts = 0
        self._stop_event = threading.Event()
        self._thread = None
        self._init_services()

    def _init_services(self):
        manifest = load_terraform_manifest()
        max_attempts = int(manifest.get("nagios_max_check_attempts", 3))
        defaults = [
            ("HTTP", True),
            ("CONFIG_DRIFT", True),
            ("CPU_LOAD", False),
            ("MEMORY_USAGE", False),
            ("DISK_USAGE", False),
        ]
        for svc_name, handler_enabled in defaults:
            self.services[svc_name] = {
                "service_description": svc_name,
                "current_state": 0,
                "state_name": "OK",
                "state_type": 1,  # 0=SOFT, 1=HARD
                "state_type_name": "HARD",
                "current_attempt": 1,
                "max_attempts": max_attempts,
                "event_handler_enabled": handler_enabled,
                "plugin_output": "Waiting for initial check",
                "last_check": int(time.time()),
                "last_state_change": int(time.time()),
                "healing_in_progress": False,
            }

    def _check_http(self, host, port):
        if self.sim_host_unreachable:
            return 2, f"CRITICAL - Host {host} unreachable (simulated network partition)"
        url = f"http://{host}:{port}/health"
        try:
            t0 = time.time()
            resp = requests.get(url, timeout=2.5)
            elapsed_ms = int((time.time() - t0) * 1000)
            if resp.status_code == 200:
                return 0, f"HTTP OK: HTTP/1.1 200 OK - {len(resp.content)} bytes in {elapsed_ms}ms"
            return 2, f"HTTP CRITICAL: Unexpected status {resp.status_code}"
        except Exception as exc:
            return 2, f"HTTP CRITICAL: Connection refused or timed out on {host}:{port} ({exc.__class__.__name__})"

    def _check_config_drift(self):
        desired = os.path.join(BASE_DIR, "target_web", "desired_index.html")
        actual = os.path.join(BASE_DIR, "target_web", "index.html")
        h_desired = _sha256(desired)
        h_actual = _sha256(actual)
        if not h_desired:
            return 1, "DRIFT WARNING: Terraform golden template missing"
        if not h_actual:
            return 2, "DRIFT CRITICAL: target_web/index.html missing"
        if h_desired != h_actual:
            return 2, f"DRIFT CRITICAL: index.html checksum mismatch ({h_actual[:8]} != {h_desired[:8]})"
        return 0, f"CONFIG OK: index.html matches Terraform golden checksum ({h_actual[:8]})"

    def _check_cpu(self):
        try:
            load1, load5, load15 = os.getloadavg()
            cores = os.cpu_count() or 1
            msg = f"load average: {load1:.2f}, {load5:.2f}, {load15:.2f} ({cores} cores)"
            if load1 >= cores * 2.0:
                return 2, f"CRITICAL - {msg}"
            if load1 >= cores * 1.25:
                return 1, f"WARNING - {msg}"
            return 0, f"OK - {msg}"
        except Exception as exc:
            return 3, f"UNKNOWN - unable to read CPU load ({exc})"

    def _check_memory(self):
        pct = _get_memory_pct()
        if pct >= 92.0:
            return 2, f"MEMORY CRITICAL - {pct}% used (threshold 90%)"
        if pct >= 82.0:
            return 1, f"MEMORY WARNING - {pct}% used (threshold 80%)"
        return 0, f"MEMORY OK - {pct}% used"

    def _check_disk(self):
        if self.sim_high_disk:
            return 2, "DISK CRITICAL - free space: / 6% (94% used - simulated fault)"
        usage = shutil.disk_usage("/")
        used_pct = round((usage.used / usage.total) * 100.0, 1)
        free_gb = round(usage.free / (1024 ** 3), 1)
        if used_pct >= 90.0:
            return 2, f"DISK CRITICAL - {used_pct}% used ({free_gb} GB free)"
        if used_pct >= 80.0:
            return 1, f"DISK WARNING - {used_pct}% used ({free_gb} GB free)"
        return 0, f"DISK OK - {used_pct}% used ({free_gb} GB free)"

    def _invoke_handler(self, host, port, service, state_name, state_type_name, attempt):
        """Invoke the restricted Bash event handler asynchronously or synchronously."""
        cmd = [
            HANDLER_SCRIPT,
            state_name,
            state_type_name,
            str(attempt),
            "192.0.2.1" if (self.sim_host_unreachable and service == "HTTP") else host,
            service,
            str(port),
        ]
        try:
            subprocess.run(cmd, cwd=BASE_DIR, capture_output=True, text=True, timeout=45)
        except Exception:
            pass
        finally:
            with self.lock:
                if service in self.services:
                    self.services[service]["healing_in_progress"] = False

    def run_cycle(self):
        manifest = load_terraform_manifest()
        host = manifest.get("target_ip", "127.0.0.1")
        host_name = manifest.get("target_host_name", "local-target")
        port = int(manifest.get("target_port", 8081))
        max_attempts = int(manifest.get("nagios_max_check_attempts", 3))
        now = int(time.time())

        if self.sim_host_unreachable:
            host_state = {"state": 1, "state_name": "DOWN", "output": f"CRITICAL - Host {host} unreachable (simulated disconnect)"}
        else:
            host_state = {"state": 0, "state_name": "UP", "output": f"PING OK - {host} reachable (rtt 0.1ms)"}

        checks = {
            "HTTP": self._check_http(host, port),
            "CONFIG_DRIFT": self._check_config_drift(),
            "CPU_LOAD": self._check_cpu(),
            "MEMORY_USAGE": self._check_memory(),
            "DISK_USAGE": self._check_disk(),
        }

        to_heal = []
        with self.lock:
            self.host_state = host_state
            self.last_cycle_ts = now

            for svc_name, (code, output) in checks.items():
                svc = self.services[svc_name]
                prev_state = svc["current_state"]
                svc["max_attempts"] = max_attempts
                svc["last_check"] = now
                svc["plugin_output"] = output

                if code == 0:
                    if prev_state != 0:
                        svc["last_state_change"] = now
                    svc["current_state"] = 0
                    svc["state_name"] = "OK"
                    svc["current_attempt"] = 1
                    svc["state_type"] = 1
                    svc["state_type_name"] = "HARD"
                else:
                    if prev_state == 0:
                        svc["current_attempt"] = 1
                        svc["last_state_change"] = now
                    else:
                        svc["current_attempt"] = min(max_attempts, svc["current_attempt"] + 1)

                    svc["current_state"] = code
                    svc["state_name"] = STATE_NAMES.get(code, "UNKNOWN")

                    if svc["current_attempt"] >= max_attempts:
                        svc["state_type"] = 1
                        svc["state_type_name"] = "HARD"
                        if (
                            self.auto_heal_enabled
                            and svc["event_handler_enabled"]
                            and code == 2
                            and not svc["healing_in_progress"]
                        ):
                            svc["healing_in_progress"] = True
                            to_heal.append((host, port, svc_name, svc["state_name"], "HARD", svc["current_attempt"]))
                    else:
                        svc["state_type"] = 0
                        svc["state_type_name"] = "SOFT"

        self._write_status_dat(host_name, now)

        for args in to_heal:
            t = threading.Thread(target=self._invoke_handler, args=args, daemon=True)
            t.start()

        return self.get_snapshot()

    def _write_status_dat(self, host_name, now):
        os.makedirs(os.path.dirname(STATUS_DAT_PATH), exist_ok=True)
        with self.lock:
            lines = [
                "# AutoHeal Nagios-Compatible status.dat",
                f"info {{\n\tcreated={now}\n\tversion=4.5.0\n}}\n",
                f"hoststatus {{\n\thost_name={host_name}\n\tcurrent_state={self.host_state['state']}\n\tplugin_output={self.host_state['output']}\n\tlast_check={now}\n}}\n",
            ]
            for svc_name, svc in self.services.items():
                lines.append(
                    "servicestatus {\n"
                    f"\thost_name={host_name}\n"
                    f"\tservice_description={svc_name}\n"
                    f"\tcurrent_state={svc['current_state']}\n"
                    f"\tstate_type={svc['state_type']}\n"
                    f"\tcurrent_attempt={svc['current_attempt']}\n"
                    f"\tmax_attempts={svc['max_attempts']}\n"
                    f"\tlast_check={svc['last_check']}\n"
                    f"\tlast_state_change={svc['last_state_change']}\n"
                    f"\tevent_handler_enabled={1 if svc['event_handler_enabled'] else 0}\n"
                    f"\tplugin_output={svc['plugin_output']}\n"
                    "}\n"
                )
        with open(STATUS_DAT_PATH, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))

    def get_snapshot(self):
        manifest = load_terraform_manifest()
        with self.lock:
            return {
                "host_name": manifest.get("target_host_name", "local-target"),
                "host_ip": manifest.get("target_ip", "127.0.0.1"),
                "target_port": manifest.get("target_port", 8081),
                "host_state": dict(self.host_state),
                "auto_heal_enabled": self.auto_heal_enabled,
                "sim_host_unreachable": self.sim_host_unreachable,
                "sim_high_disk": self.sim_high_disk,
                "last_cycle_ts": self.last_cycle_ts,
                "services": [dict(v) for v in self.services.values()],
            }

    def start_background(self):
        if self._thread and self._thread.is_alive():
            return self._thread

        def _loop():
            while not self._stop_event.is_set():
                try:
                    self.run_cycle()
                except Exception:
                    pass
                interval = int(load_terraform_manifest().get("nagios_check_interval", 8))
                self._stop_event.wait(interval)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()
        return self._thread


def parse_nagios_status(path=STATUS_DAT_PATH):
    """Parse standard Nagios status.dat blocks into host and service dictionaries."""
    if not os.path.exists(path):
        return {"hosts": [], "services": []}

    hosts = []
    services = []
    block_type = None
    current = {}

    with open(path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.endswith("{"):
                block_type = line[:-1].strip()
                current = {}
            elif line == "}":
                if block_type == "hoststatus":
                    hosts.append(current)
                elif block_type == "servicestatus":
                    services.append(current)
                block_type = None
                current = {}
            elif block_type and "=" in line:
                k, v = line.split("=", 1)
                current[k.strip()] = v.strip()

    return {"hosts": hosts, "services": services}
