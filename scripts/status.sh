#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

load_env
validate_config

if pid_is_running; then
  info "JupyterHub: running (PID $(cat "${PID_FILE}"))"
else
  info "JupyterHub: stopped"
fi

if curl -fsS --max-time 5 "http://127.0.0.1:${JUPYTERHUB_PORT}/hub/health"; then
  info ""
else
  info "Health endpoint unavailable"
fi

info ""
info "Listeners"
lsof -nP -iTCP:"${JUPYTERHUB_PORT}" -sTCP:LISTEN 2>/dev/null || true

info ""
info "Workspaces"
if command -v du >/dev/null 2>&1; then
  du -sh "${WORKSPACES_DIR}"/* 2>/dev/null || true
fi

info ""
info "Recent log"
tail -n 20 "${LOG_FILE}" 2>/dev/null || true

