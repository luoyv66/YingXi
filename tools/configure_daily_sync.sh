#!/bin/zsh
# 注册或移除 macOS 每日 09:00 / 21:00 静默同步与 AI 简报 LaunchAgent
set -euo pipefail

REMOVE=0
for arg in "$@"; do
  case "$arg" in
    --remove|-Remove) REMOVE=1 ;;
  esac
done

TOOLS_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "${TOOLS_DIR}/.." && pwd)"
SYNC_SH="${TOOLS_DIR}/daily_auto_sync.sh"
LABEL="com.quadrant.workbench.dailysync"
LAUNCH_DIR="${HOME}/Library/LaunchAgents"
PLIST_PATH="${LAUNCH_DIR}/${LABEL}.plist"
LOG_DIR="${ROOT_DIR}/backups"

if [[ "${REMOVE}" -eq 1 ]]; then
  if [[ -f "${PLIST_PATH}" ]]; then
    launchctl bootout "gui/$(id -u)" "${PLIST_PATH}" >/dev/null 2>&1 || launchctl unload "${PLIST_PATH}" >/dev/null 2>&1 || true
    rm -f "${PLIST_PATH}"
    echo "已移除每日定时同步任务: ${PLIST_PATH}"
  else
    echo "未找到每日定时同步任务配置。"
  fi
  exit 0
fi

mkdir -p "${LAUNCH_DIR}" "${LOG_DIR}"
cat > "${PLIST_PATH}" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/zsh</string>
        <string>${SYNC_SH}</string>
    </array>
    <key>WorkingDirectory</key>
    <string>${ROOT_DIR}</string>
    <key>StartCalendarInterval</key>
    <array>
        <dict>
            <key>Hour</key>
            <integer>9</integer>
            <key>Minute</key>
            <integer>0</integer>
        </dict>
        <dict>
            <key>Hour</key>
            <integer>21</integer>
            <key>Minute</key>
            <integer>0</integer>
        </dict>
    </array>
    <key>StandardOutPath</key>
    <string>${LOG_DIR}/launchd_dailysync.out.log</string>
    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/launchd_dailysync.err.log</string>
</dict>
</plist>
PLIST

launchctl bootout "gui/$(id -u)" "${PLIST_PATH}" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$(id -u)" "${PLIST_PATH}" >/dev/null 2>&1 || launchctl load "${PLIST_PATH}" >/dev/null 2>&1 || true
echo "已注册每日 09:00 / 21:00 静默定时任务: ${PLIST_PATH}"
