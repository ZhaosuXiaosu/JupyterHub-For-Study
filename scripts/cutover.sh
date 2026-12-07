#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

load_env
validate_config

"${SCRIPT_DIR}/stop.sh"
"${SCRIPT_DIR}/backup.sh" all
"${SCRIPT_DIR}/start.sh"
info "Project restarted on port 8888: ${JUPYTERHUB_PUBLIC_URL}"

