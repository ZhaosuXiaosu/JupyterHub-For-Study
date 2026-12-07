#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

if [[ $# -ne 2 ]]; then
  die "Usage: ./scripts/restore.sh <username> <user-backup.tar.gz>"
fi

username="$1"
archive="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
[[ "${username}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] \
  || die "Unsupported username"
[[ -f "${archive}" ]] || die "Archive not found: ${archive}"
tar -tzf "${archive}" >/dev/null 2>&1 || die "Archive is not a valid tar.gz file"

pid_is_running && die "Stop JupyterHub before restoring a workspace"

workspace="${WORKSPACES_DIR}/${username}"
if [[ -d "${workspace}" ]]; then
  safety_dir="${BACKUP_DIR}/pre-restore-$(date '+%Y%m%d-%H%M%S')"
  mkdir -p "${safety_dir}"
  tar -czf "${safety_dir}/${username}.tar.gz" -C "${WORKSPACES_DIR}" "${username}"
  info "Current workspace snapshot: ${safety_dir}/${username}.tar.gz"
fi

tar -xzf "${archive}" -C "${WORKSPACES_DIR}"
info "Restored ${username} into ${workspace}"

