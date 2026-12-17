#!/usr/bin/env bash
# Service controller for AutoHeal local target web server
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$DIR/.." && pwd)"
PID_FILE="$DIR/target.pid"
LOG_FILE="$DIR/target.log"
PORT="${TARGET_PORT:-8081}"
HOST="${TARGET_HOST:-127.0.0.1}"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python3"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python3)"
fi

is_running() {
  if [ -f "$PID_FILE" ]; then
    local pid
    pid=$(cat "$PID_FILE" 2>/dev/null || echo "")
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
  fi
  return 1
}

start_svc() {
  if is_running; then
    echo "target_web already running (pid $(cat "$PID_FILE"))"
    exit 0
  fi
  if [ ! -f "$DIR/index.html" ] && [ -f "$DIR/desired_index.html" ]; then
    cp "$DIR/desired_index.html" "$DIR/index.html"
  fi
  nohup "$PYTHON_BIN" "$DIR/server.py" --host "$HOST" --port "$PORT" >"$LOG_FILE" 2>&1 </dev/null &
  echo $! > "$PID_FILE"
  sleep 0.5
  if is_running; then
    echo "target_web started on http://${HOST}:${PORT} (pid $(cat "$PID_FILE"))"
  else
    echo "Failed to start target_web" >&2
    exit 1
  fi
}

stop_svc() {
  if is_running; then
    local pid
    pid=$(cat "$PID_FILE")
    kill "$pid" 2>/dev/null || true
    sleep 0.4
    kill -9 "$pid" 2>/dev/null || true
    rm -f "$PID_FILE"
    echo "target_web stopped (pid $pid)"
  else
    rm -f "$PID_FILE"
    echo "target_web not running"
  fi
}

status_svc() {
  if is_running; then
    echo "running (pid $(cat "$PID_FILE"))"
    exit 0
  else
    echo "stopped"
    exit 3
  fi
}

case "${1:-status}" in
  start)   start_svc ;;
  stop)    stop_svc ;;
  restart) stop_svc; start_svc ;;
  status)  status_svc ;;
  *)       echo "Usage: $0 {start|stop|restart|status}" >&2; exit 1 ;;
esac
