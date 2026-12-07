#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${PROJECT_ROOT}/.env"
CONFIG_FILE="${PROJECT_ROOT}/hub_config/jupyterhub_config.py"
DATA_DIR="${PROJECT_ROOT}/data"
SECRETS_DIR="${PROJECT_ROOT}/secrets"
WORKSPACES_DIR="${PROJECT_ROOT}/workspaces"
RUNTIME_DIR="${PROJECT_ROOT}/runtime"
RUN_DIR="${PROJECT_ROOT}/run"
LOG_DIR="${PROJECT_ROOT}/logs"
BACKUP_DIR="${PROJECT_ROOT}/backups"
PID_FILE="${RUN_DIR}/jupyterhub.pid"
LOG_FILE="${LOG_DIR}/jupyterhub.log"

die() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

info() {
  printf '%s\n' "$*"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

load_env() {
  [[ -f "${ENV_FILE}" ]] || die "Missing .env. Run ./scripts/init.sh first."
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
}

set_env_value() {
  local key="$1"
  local value="$2"
  local tmp
  tmp="$(mktemp "${ENV_FILE}.XXXXXX")"
  awk -v key="${key}" -v value="${value}" '
    BEGIN { found = 0 }
    index($0, key "=") == 1 {
      print key "=" value
      found = 1
      next
    }
    { print }
    END {
      if (!found) {
        print key "=" value
      }
    }
  ' "${ENV_FILE}" > "${tmp}"
  mv "${tmp}" "${ENV_FILE}"
  chmod 600 "${ENV_FILE}"
}

is_true() {
  case "${1:-}" in
    1|true|TRUE|yes|YES|on|ON) return 0 ;;
    *) return 1 ;;
  esac
}

ensure_runtime_dirs() {
  mkdir -p \
    "${DATA_DIR}" \
    "${SECRETS_DIR}" \
    "${WORKSPACES_DIR}" \
    "${RUNTIME_DIR}" \
    "${RUN_DIR}" \
    "${LOG_DIR}" \
    "${BACKUP_DIR}"
  chmod 700 "${SECRETS_DIR}" "${BACKUP_DIR}" "${RUNTIME_DIR}" "${RUN_DIR}"
}

ensure_secret_files() {
  ensure_runtime_dirs
  if [[ ! -s "${SECRETS_DIR}/cookie-secret" ]]; then
    umask 077
    openssl rand -hex 32 > "${SECRETS_DIR}/cookie-secret"
  fi
  chmod 600 "${SECRETS_DIR}/cookie-secret"
}

validate_config() {
  local required=(
    JUPYTERHUB_MODE
    JUPYTERHUB_BIND_ADDRESS
    JUPYTERHUB_PORT
    JUPYTERHUB_PUBLIC_URL
    JUPYTERHUB_SECURE_COOKIE
    JUPYTERHUB_PRODUCTION_URL
    CONDA_BASE
    CONDA_ENV_NAME
    MAX_ACTIVE_USERS
    CONFIGPROXY_AUTH_TOKEN
  )
  local key
  for key in "${required[@]}"; do
    [[ -n "${!key:-}" ]] || die "Missing configuration: ${key}"
  done

  [[ "${JUPYTERHUB_BIND_ADDRESS}" == "127.0.0.1" ]] \
    || die "JupyterHub must bind to 127.0.0.1"
  [[ "${CONFIGPROXY_AUTH_TOKEN}" != "__GENERATE__" ]] \
    || die "CONFIGPROXY_AUTH_TOKEN was not generated"

  [[ "${JUPYTERHUB_MODE}" == "production" ]] \
    || die "Project mode is fixed to production"
  [[ "${JUPYTERHUB_PORT}" == "8888" ]] \
    || die "Project must use port 8888"
  [[ "${JUPYTERHUB_PUBLIC_URL}" == "${JUPYTERHUB_PRODUCTION_URL}" ]] \
    || die "Public URL does not match JUPYTERHUB_PRODUCTION_URL"
  [[ "${JUPYTERHUB_PUBLIC_URL}" == https://* ]] \
    || die "Public URL must use HTTPS"
  is_true "${JUPYTERHUB_SECURE_COOKIE}" \
    || die "Production mode must enable secure cookies"

  [[ "${MAX_ACTIVE_USERS}" =~ ^[0-9]+$ ]] || die "Invalid MAX_ACTIVE_USERS"
}

activate_conda() {
  local conda_sh="${CONDA_BASE}/etc/profile.d/conda.sh"
  [[ -f "${conda_sh}" ]] || die "Conda activation script not found: ${conda_sh}"
  # shellcheck disable=SC1090
  source "${conda_sh}"
  conda activate "${CONDA_ENV_NAME}"
  [[ -x "${CONDA_PREFIX}/bin/python" ]] \
    || die "Conda environment ${CONDA_ENV_NAME} is unavailable"
  export JUPYTERHUB_CONDA_PREFIX="${CONDA_PREFIX}"
}

resolve_runtime() {
  PYTHON_BIN="${CONDA_PREFIX}/bin/python"
  JUPYTERHUB_BIN="${CONDA_PREFIX}/bin/jupyterhub"
  SINGLEUSER_BIN="${CONDA_PREFIX}/bin/jupyterhub-singleuser"
  [[ -x "${JUPYTERHUB_BIN}" && -x "${SINGLEUSER_BIN}" ]] \
    || die "JupyterHub is not installed in ${CONDA_PREFIX}. Run ./scripts/init.sh."
  "${PYTHON_BIN}" -c 'import jupyterhub' >/dev/null 2>&1 \
    || die "JupyterHub dependencies are incomplete. Run ./scripts/init.sh."

  local local_proxy="${RUNTIME_DIR}/node/node_modules/.bin/configurable-http-proxy"
  if command -v configurable-http-proxy >/dev/null 2>&1; then
    CONFIGURABLE_HTTP_PROXY_BIN="$(command -v configurable-http-proxy)"
  elif [[ -x "${local_proxy}" ]]; then
    CONFIGURABLE_HTTP_PROXY_BIN="${local_proxy}"
  else
    die "configurable-http-proxy is unavailable. Run ./scripts/init.sh."
  fi

  export PYTHONPATH="${PROJECT_ROOT}/hub_config${PYTHONPATH:+:${PYTHONPATH}}"
  export JUPYTERHUB_PROJECT_ROOT="${PROJECT_ROOT}"
  export JUPYTERHUB_DATA_DIR="${DATA_DIR}"
  export JUPYTERHUB_SECRETS_DIR="${SECRETS_DIR}"
  export JUPYTERHUB_WORKSPACES_DIR="${WORKSPACES_DIR}"
  export CONFIGURABLE_HTTP_PROXY_BIN
}

pid_is_running() {
  [[ -s "${PID_FILE}" ]] || return 1
  local pid
  pid="$(cat "${PID_FILE}")"
  [[ "${pid}" =~ ^[0-9]+$ ]] || return 1
  kill -0 "${pid}" 2>/dev/null
}

port_is_listening() {
  local port="$1"
  command -v lsof >/dev/null 2>&1 || return 1
  lsof -nP -iTCP:"${port}" -sTCP:LISTEN >/dev/null 2>&1
}

wait_for_hub() {
  local attempts="${1:-120}"
  local url="http://127.0.0.1:${JUPYTERHUB_PORT}/hub/health"
  local i
  for ((i = 1; i <= attempts; i++)); do
    if curl -fsS --max-time 3 "${url}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  return 1
}

