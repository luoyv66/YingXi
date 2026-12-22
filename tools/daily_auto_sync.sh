#!/bin/zsh
# 每日同步：微信 → QQ →（可选）AI 简报
# 定时任务不带参数，完整跑三步；看板「同步最新聊天」按钮带 --skip-briefing，只同步聊天、不调 AI。
# 最后一行输出 RESULT wx=.. qq=.. brief=..（ASCII，供看板解析），退出码 = 失败的步骤数。

set -u

SKIP_BRIEFING=0
for arg in "$@"; do
  case "$arg" in
    --skip-briefing|-SkipBriefing) SKIP_BRIEFING=1 ;;
  esac
done

export PATH="/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"
export PYTHONUTF8=1

TOOLS_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "${TOOLS_DIR}/.." && pwd)"

. "${TOOLS_DIR}/find_python.sh"
PY="${QW_PY}"

LOG_DIR="${ROOT_DIR}/backups"
mkdir -p "${LOG_DIR}"
LOG_FILE="${LOG_DIR}/daily_sync.log"
TS="$(date '+%Y-%m-%d %H:%M:%S')"
if [[ "${SKIP_BRIEFING}" -eq 1 ]]; then
  MODE="仅同步聊天"
else
  MODE="同步聊天 + 生成简报"
fi

{
  printf '\n===== [%s] 开始同步（%s） =====\n' "${TS}" "${MODE}"
  printf '[环境] Python = %s\n' "${PY}"
} >> "${LOG_FILE}"

WX="skip-norun"
QQ="fail"
BRIEF="skip-off"

# 1. 微信 4.x：优先使用 macOS 原生 rion-wechat-cli 只读同步桥（传 --no-qq，由下方第 2 步统一执行 QQ 同步，避免重复跑两遍）
"${PY}" -X utf8 "${TOOLS_DIR}/sync_rion_wechat_to_archive.py" --no-qq >> "${LOG_FILE}" 2>&1
RION_RC=$?
if [[ "${RION_RC}" -eq 0 ]]; then
  WX="ok"
elif [[ "${RION_RC}" -eq 3 ]]; then
  WX="skip-noauth"
  printf '[跳过] rion-wechat-cli 尚未完成一次性密钥授权（也可直接将文本放入 01_关系库/微信导入）\n' >> "${LOG_FILE}"
else
  WX="fail"
  printf '[失败] rion-wechat-cli 同步异常（退出码 %s）\n' "${RION_RC}" >> "${LOG_FILE}"
fi

# 2. QQ NT：尝试使用本机缓存密钥离线同步（退出码 3 视为正常跳过）
"${PY}" -X utf8 "${TOOLS_DIR}/sync_qq_to_archive.py" >> "${LOG_FILE}" 2>&1
QQ_RC=$?
if [[ "${QQ_RC}" -eq 0 ]]; then
  QQ="ok"
elif [[ "${QQ_RC}" -eq 3 ]]; then
  QQ="skip-noqq"
else
  QQ="fail"
fi

# 3. AI 简报（仅定时任务 / 不带 --skip-briefing 时）
if [[ "${SKIP_BRIEFING}" -eq 0 ]]; then
  BRIEF_OUT="$("${PY}" -X utf8 "${TOOLS_DIR}/daily_briefing.py" 2>&1)"
  BRIEF_RC=$?
  printf '%s\n' "${BRIEF_OUT}" >> "${LOG_FILE}"
  if [[ "${BRIEF_RC}" -eq 0 ]] && printf '%s' "${BRIEF_OUT}" | grep -Eq '"ok":[[:space:]]*true'; then
    BRIEF="ok"
  else
    BRIEF="fail"
  fi
fi

FAILS=0
for st in "${WX}" "${QQ}" "${BRIEF}"; do
  [[ "${st}" == "fail" ]] && FAILS=$((FAILS + 1))
done

{
  printf '[结果] 微信=%s QQ=%s 简报=%s 失败步骤=%s\n' "${WX}" "${QQ}" "${BRIEF}" "${FAILS}"
  printf '===== [%s] 同步结束 =====\n' "$(date '+%Y-%m-%d %H:%M:%S')"
} >> "${LOG_FILE}"

printf 'RESULT wx=%s qq=%s brief=%s\n' "${WX}" "${QQ}" "${BRIEF}"
exit "${FAILS}"
