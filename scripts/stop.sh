#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

pids=()
if pid_is_running; then
  pids+=("$(cat "${PID_FILE}")")
fi

for port in 8888 8890 8081 8001; do
  while IFS= read -r candidate; do
    [[ -n "${candidate}" ]] || continue
    command_line="$(ps -p "${candidate}" -o command= 2>/dev/null || true)"
    cwd="$(lsof -a -p "${candidate}" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
    if [[ "${cwd}" == "${PROJECT_ROOT}" ]] \
      || [[ "${command_line}" == *"${PROJECT_ROOT}"* ]] \
      || [[ "${command_line}" == *"jupyterhub-singleuser"* ]]; then
      pids+=("${candidate}")
    fi
  done < <(lsof -nP -iTCP:"${port}" -sTCP:LISTEN -t 2>/dev/null || true)
done

if command -v pgrep >/dev/null 2>&1; then
  while IFS= read -r candidate; do
    [[ -n "${candidate}" ]] || continue
    command_line="$(ps -p "${candidate}" -o command= 2>/dev/null || true)"
    if [[ "${command_line}" == *"${PROJECT_ROOT}"* ]]; then
      pids+=("${candidate}")
    fi
  done < <(pgrep -f 'jupyterhub-singleuser' 2>/dev/null || true)
fi

unique_pids=()
while IFS= read -r candidate; do
  [[ -n "${candidate}" ]] && unique_pids+=("${candidate}")
done < <(printf '%s\n' "${pids[@]}" | awk 'NF' | sort -u)
if ((${#unique_pids[@]} == 0)); then
  rm -f "${PID_FILE}" "${PROJECT_ROOT}/jupyterhub-proxy.pid"
  info "No project processes are running"
  exit 0
fi

info "Stopping project processes: ${unique_pids[*]}"
kill -TERM "${unique_pids[@]}"
for _ in {1..30}; do
  alive=false
  for pid in "${unique_pids[@]}"; do
    if kill -0 "${pid}" 2>/dev/null; then
      alive=true
      break
    fi
  done
  [[ "${alive}" == false ]] && break
  sleep 1
done

for pid in "${unique_pids[@]}"; do
  if kill -0 "${pid}" 2>/dev/null; then
    info "Force stopping PID ${pid}"
    kill -KILL "${pid}" 2>/dev/null || true
  fi
done

rm -f "${PID_FILE}" "${PROJECT_ROOT}/jupyterhub-proxy.pid"
info "Project processes stopped"

