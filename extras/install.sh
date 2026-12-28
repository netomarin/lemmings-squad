#!/usr/bin/env bash
set -euo pipefail

# Lemmings Squad — Local Power-User Installer for Google Antigravity
# Note: Marketplace / `agy plugin install` installs directly from the repository root
# without running this script. Use this script only for manual local installation or
# installing optional extras (CLI wrapper + watcher sidecar).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SIDECAR_SRC="${REPO_ROOT}/extras/sidecar"
CLI_SRC="${REPO_ROOT}/extras/cli/lemmings"

GLOBAL_CONFIG_DIR="${HOME}/.gemini/config"
GLOBAL_PLUGINS_DIR="${GLOBAL_CONFIG_DIR}/plugins"
GLOBAL_SIDECARS_DIR="${GLOBAL_CONFIG_DIR}/sidecars"
TARGET_PLUGIN_DIR="${GLOBAL_PLUGINS_DIR}/lemmings-squad"
TARGET_SIDECAR_DIR="${GLOBAL_SIDECARS_DIR}/lemmings-watcher"
LOCAL_BIN_DIR="${HOME}/.local/bin"

MODE="copy"
TARGET_REPO=""
WITH_WATCHER="false"
WITH_CLI="true"

usage() {
  cat <<EOF
Usage: ./extras/install.sh [OPTIONS]

Options:
  --copy                Copy plugin bundle into ~/.gemini/config/plugins/lemmings-squad (default)
  --symlink             Link repository root into ~/.gemini/config/plugins/lemmings-squad
  --no-cli              Skip installing optional ~/.local/bin/lemmings CLI wrapper
  --with-watcher        Also install the optional lemmings-watcher sidecar
  --target-repo <path>  Also install agents, skills & rules into a target repository (.agents/)
  -h, --help            Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --copy) MODE="copy"; shift ;;
    --symlink) MODE="symlink"; shift ;;
    --no-cli) WITH_CLI="false"; shift ;;
    --with-watcher) WITH_WATCHER="true"; shift ;;
    --target-repo) TARGET_REPO="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

echo "==> Preparing Lemmings Squad plugin bundle..."
mkdir -p "${GLOBAL_PLUGINS_DIR}"

chmod +x "${REPO_ROOT}/skills/lemmings-orchestrate/scripts/"*.py
chmod +x "${REPO_ROOT}/skills/lemmings-init/scripts/"*.py
[[ -f "${CLI_SRC}" ]] && chmod +x "${CLI_SRC}"
[[ -f "${SIDECAR_SRC}/lemmings_watcher.py" ]] && chmod +x "${SIDECAR_SRC}/lemmings_watcher.py"

if [[ -L "${TARGET_PLUGIN_DIR}" || -d "${TARGET_PLUGIN_DIR}" ]]; then
  rm -rf "${TARGET_PLUGIN_DIR}"
fi

if [[ "${MODE}" == "copy" ]]; then
  mkdir -p "${TARGET_PLUGIN_DIR}"
  cp "${REPO_ROOT}/plugin.json" "${REPO_ROOT}/README.md" "${REPO_ROOT}/LICENSE" "${TARGET_PLUGIN_DIR}/"
  cp -R "${REPO_ROOT}/assets" "${TARGET_PLUGIN_DIR}/assets"
  cp -R "${REPO_ROOT}/agents" "${TARGET_PLUGIN_DIR}/agents"
  cp -R "${REPO_ROOT}/rules" "${TARGET_PLUGIN_DIR}/rules"
  cp -R "${REPO_ROOT}/skills" "${TARGET_PLUGIN_DIR}/skills"
  find "${TARGET_PLUGIN_DIR}" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
  echo "==> [OK] Installed plugin bundle (copied) to: ${TARGET_PLUGIN_DIR}"
else
  ln -s "${REPO_ROOT}" "${TARGET_PLUGIN_DIR}"
  echo "==> [OK] Linked plugin: ${TARGET_PLUGIN_DIR} -> ${REPO_ROOT}"
fi

if [[ "${WITH_CLI}" == "true" && -f "${CLI_SRC}" ]]; then
  if mkdir -p "${LOCAL_BIN_DIR}" 2>/dev/null && cp "${CLI_SRC}" "${LOCAL_BIN_DIR}/lemmings" 2>/dev/null; then
    chmod +x "${LOCAL_BIN_DIR}/lemmings"
    echo "==> [OK] Installed optional CLI wrapper to: ${LOCAL_BIN_DIR}/lemmings"
  fi
fi

if [[ "${WITH_WATCHER}" == "true" ]]; then
  mkdir -p "${GLOBAL_SIDECARS_DIR}"
  rm -rf "${TARGET_SIDECAR_DIR}"
  mkdir -p "${TARGET_SIDECAR_DIR}"
  cp -R "${SIDECAR_SRC}/"* "${TARGET_SIDECAR_DIR}/"
  chmod +x "${TARGET_SIDECAR_DIR}/lemmings_watcher.py"
  echo "==> [OK] Installed optional sidecar to: ${TARGET_SIDECAR_DIR}"
fi

if [[ -n "${TARGET_REPO}" ]]; then
  if [[ ! -d "${TARGET_REPO}" ]]; then
    echo "Error: Target repo directory '${TARGET_REPO}' does not exist." >&2
    exit 1
  fi
  REPO_AGENTS_DIR="${TARGET_REPO}/.agents"
  mkdir -p "${REPO_AGENTS_DIR}/agents" "${REPO_AGENTS_DIR}/skills" "${REPO_AGENTS_DIR}/rules"
  cp -R "${REPO_ROOT}/agents/"* "${REPO_AGENTS_DIR}/agents/"
  cp -R "${REPO_ROOT}/skills/"* "${REPO_AGENTS_DIR}/skills/"
  cp -R "${REPO_ROOT}/rules/"* "${REPO_AGENTS_DIR}/rules/"
  echo "==> [OK] Installed Lemmings Squad into target repository: ${REPO_AGENTS_DIR}"
fi

LEMMINGS_HOME="${HOME}/.lemmings"
mkdir -p "${LEMMINGS_HOME}"
if [[ ! -f "${LEMMINGS_HOME}/workspaces.json" ]]; then
  printf '{\n  "workspaces": []\n}\n' > "${LEMMINGS_HOME}/workspaces.json"
fi

echo ""
echo "Lemmings Squad installed successfully!"
echo "  - Plugin path: ${TARGET_PLUGIN_DIR}"
echo "  - Agents:      lemming-commander, lemming-scout, lemming-builder, lemming-inspector, lemming-bomber, lemming-floater, lemming-basher"
echo "  - Skills:      lemmings-intake, lemmings-orchestrate, lemmings-init, lemmings-dashboard"
