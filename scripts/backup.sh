#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

target="${1:-all}"
stamp="$(date '+%Y%m%d-%H%M%S')"
target_dir="${BACKUP_DIR}/${stamp}"
mkdir -p "${target_dir}"
chmod 700 "${target_dir}"

if [[ "${target}" == "all" ]]; then
  tar -czf "${target_dir}/workspaces.tar.gz" -C "${WORKSPACES_DIR}" .
  tar -czf "${target_dir}/hub-data.tar.gz" -C "${DATA_DIR}" .
else
  [[ "${target}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] \
    || die "Unsupported username: ${target}"
  [[ -d "${WORKSPACES_DIR}/${target}" ]] \
    || die "Workspace not found: ${WORKSPACES_DIR}/${target}"
  tar -czf "${target_dir}/${target}.tar.gz" -C "${WORKSPACES_DIR}" "${target}"
fi

(
  cd "${target_dir}"
  shasum -a 256 * > SHA256SUMS
)
chmod 600 "${target_dir}"/* 2>/dev/null || true
info "Backup complete: ${target_dir}"

