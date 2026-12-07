#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

load_env
validate_config
activate_conda
ensure_secret_files
resolve_runtime

if pid_is_running; then
  info "JupyterHub is already running with PID $(cat "${PID_FILE}")"
  exit 0
fi

port_is_listening "${JUPYTERHUB_PORT}" \
  && die "Port ${JUPYTERHUB_PORT} is already in use"

mkdir -p "${RUN_DIR}" "${LOG_DIR}"
info "Starting JupyterHub in ${JUPYTERHUB_MODE} mode on 127.0.0.1:${JUPYTERHUB_PORT}"
nohup "${JUPYTERHUB_BIN}" -f "${CONFIG_FILE}" >> "${LOG_FILE}" 2>&1 &
hub_pid=$!
printf '%s\n' "${hub_pid}" > "${PID_FILE}"

if ! wait_for_hub 120; then
  tail -n 100 "${LOG_FILE}" >&2 || true
  kill "${hub_pid}" 2>/dev/null || true
  rm -f "${PID_FILE}"
  die "JupyterHub did not become healthy within 240 seconds"
fi

info "JupyterHub is ready: ${JUPYTERHUB_PUBLIC_URL}"
info "Administrator: ${JUPYTERHUB_PUBLIC_URL}/hub/admin"
info "Log: ${LOG_FILE}"

