#!/usr/bin/env bash
# AutoHeal Restricted Nagios Event Handler
# Usage: autoheal_handler.sh <state> <state_type> <attempt> <host> <service> [port]

set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

STATE="${1:-UNKNOWN}"
TYPE="${2:-SOFT}"
ATTEMPT="${3:-1}"
HOST="${4:-127.0.0.1}"
SVC="${5:-HTTP}"
PORT="${6:-8081}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON_BIN="$BASE_DIR/.venv/bin/python3"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python3)"
fi

# 1. Act ONLY on HARD CRITICAL states
if [ "$STATE" != "CRITICAL" ] || [ "$TYPE" != "HARD" ]; then
  exit 0
fi

# 2. Enforce strict service-to-playbook whitelist
case "$SVC" in
  HTTP)
    if [ "$HOST" = "127.0.0.1" ] || [ "$HOST" = "localhost" ]; then
      PLAYBOOK="recover_local_web.yml"
      LIMIT_HOST="local_targets"
    else
      PLAYBOOK="recover_web.yml"
      LIMIT_HOST="webservers"
      PORT=80
    fi
    ;;
  CONFIG_DRIFT)
    PLAYBOOK="enforce_config.yml"
    LIMIT_HOST="local_targets"
    ;;
  TEST_FAIL)
    PLAYBOOK="test_fail.yml"
    LIMIT_HOST="local_targets"
    ;;
  *)
    # Non-whitelisted services (e.g. CPU_LOAD, DISK_USAGE, SSH) only alert
    exit 0
    ;;
esac

# 3. Check host reachability before attempting any service restart
if ! ping -c 1 -W 2 "$HOST" >/dev/null 2>&1; then
  "$PYTHON_BIN" "$BASE_DIR/handlers/log_incident.py" \
    --host "$HOST" \
    --service "$SVC" \
    --state "$STATE ($TYPE $ATTEMPT)" \
    --action "skipped" \
    --result "host unreachable" \
    --verification "n/a" \
    --details "Ping check failed for $HOST; unsafe recovery aborted."
  exit 0
fi

# 4. Execute approved Ansible recovery playbook
START_MS=$("$PYTHON_BIN" -c "import time; print(int(time.time()*1000))")
ANSIBLE_OUT=$(ansible-playbook -i "$BASE_DIR/ansible/inventory.ini" "$BASE_DIR/ansible/playbooks/$PLAYBOOK" --limit "$LIMIT_HOST" 2>&1)
RC=$?
END_MS=$("$PYTHON_BIN" -c "import time; print(int(time.time()*1000))")
DURATION_MS=$((END_MS - START_MS))

# 5. Fresh verification check (HTTP 200 or Nagios check_http if installed)
sleep 1
if [ -x /usr/local/nagios/libexec/check_http ]; then
  /usr/local/nagios/libexec/check_http -H "$HOST" -p "$PORT" >/dev/null 2>&1 && VERIFY="OK" || VERIFY="FAILED"
else
  HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 "http://${HOST}:${PORT}/" || echo "000")
  if [ "$HTTP_CODE" = "200" ] && [ "$RC" -eq 0 ]; then
    VERIFY="OK"
  else
    VERIFY="FAILED"
  fi
fi

if [ "$RC" -eq 0 ] && [ "$VERIFY" = "OK" ]; then
  RESULT="success"
else
  RESULT="failed"
fi

# 6. Record auditable incident in SQLite
"$PYTHON_BIN" "$BASE_DIR/handlers/log_incident.py" \
  --host "$HOST" \
  --service "$SVC" \
  --state "$STATE ($TYPE $ATTEMPT)" \
  --action "ansible: $PLAYBOOK" \
  --result "$RESULT" \
  --verification "$VERIFY" \
  --duration-ms "$DURATION_MS" \
  --details "$ANSIBLE_OUT"

exit "$RC"
