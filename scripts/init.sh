#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

ensure_runtime_dirs

if [[ -f "${ENV_FILE}" ]] && ! grep -q '^CONDA_ENV_NAME=' "${ENV_FILE}"; then
  mv "${ENV_FILE}" "${PROJECT_ROOT}/.env.container.bak"
  info "Previous container configuration moved to .env.container.bak"
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  umask 077
  cp "${PROJECT_ROOT}/.env.example" "${ENV_FILE}"
  set_env_value CONFIGPROXY_AUTH_TOKEN "$(openssl rand -hex 32)"
fi
chmod 600 "${ENV_FILE}"

ensure_secret_files
load_env
validate_config
activate_conda

info "Using Conda environment: ${CONDA_PREFIX}"
if ! "${CONDA_PREFIX}/bin/python" -c 'import jupyterhub' >/dev/null 2>&1; then
  "${CONDA_PREFIX}/bin/python" -m pip install \
    --no-user \
    --disable-pip-version-check \
    -r "${PROJECT_ROOT}/hub_config/requirements.txt"
fi

local_proxy="${RUNTIME_DIR}/node/node_modules/.bin/configurable-http-proxy"
if ! command -v configurable-http-proxy >/dev/null 2>&1 \
  && [[ ! -x "${local_proxy}" ]]; then
  require_command npm
  info "Installing configurable-http-proxy into the project runtime"
  npm install \
    --prefix "${RUNTIME_DIR}/node" \
    --no-audit \
    --no-fund \
    configurable-http-proxy@5
fi

resolve_runtime

info "Preparing the local account database"
PYTHONPATH="${PROJECT_ROOT}/hub_config${PYTHONPATH:+:${PYTHONPATH}}" \
"${PYTHON_BIN}" -c \
  "from password_store import PasswordStore; PasswordStore('${DATA_DIR}/auth.sqlite')"

info "Initialization complete"
info "First administrator: ${JUPYTERHUB_PUBLIC_URL}/hub/admin-register"
info "Registration: ${JUPYTERHUB_PUBLIC_URL}/hub/register"
info "Approvals: ${JUPYTERHUB_PUBLIC_URL}/hub/approvals"
info "Start the test service with: ./scripts/start.sh"

