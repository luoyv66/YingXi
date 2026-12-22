#!/bin/zsh
# 四象限工作台 · macOS 一键初始化安装器（对齐 Windows setup.ps1 全流程）
set -euo pipefail

NON_INTERACTIVE=0
REGISTER_OBSIDIAN=0
DESKTOP_SHORTCUT=0
AUTO_START=0
DAILY_TASK=0
WX_EXPORT_DIR=""
DEFAULT_AI=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --non-interactive|-NonInteractive) NON_INTERACTIVE=1; shift ;;
    --register-obsidian|-RegisterObsidian) REGISTER_OBSIDIAN=1; shift ;;
    --desktop-shortcut|-DesktopShortcut) DESKTOP_SHORTCUT=1; shift ;;
    --auto-start|-AutoStart) AUTO_START=1; shift ;;
    --daily-task|-DailyTask) DAILY_TASK=1; shift ;;
    --wx-export-dir) WX_EXPORT_DIR="${2:-}"; shift 2 ;;
    --default-ai) DEFAULT_AI="${2:-}"; shift 2 ;;
    *) shift ;;
  esac
done

export PATH="/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/bin:${HOME}/.npm-global/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"
export PYTHONUTF8=1

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VAULT_NAME="四象限工作台"
VAULT_DIR="${ROOT_DIR}/vaults/${VAULT_NAME}"
TOOLS_DIR="${ROOT_DIR}/tools"
QUADRANT_DIR="${ROOT_DIR}/quadrant-app"
BACKUP_DIR="${ROOT_DIR}/backups"
SKELETON_DIR="${ROOT_DIR}/templates/vault_skeleton"
TODAY="$(date '+%Y-%m-%d')"

find_real_python() {
  for cand in "${HOME}/.local/bin/python3.12" /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 2>/dev/null || true)" /usr/bin/python3; do
    [[ -n "${cand}" && -x "${cand}" ]] || continue
    if "${cand}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
      "${cand}" -c 'import os,sys; print(os.path.realpath(sys.executable))'
      return 0
    fi
  done
  return 1
}

find_app_bundle() {
  for name in "$@"; do
    for base in "/Applications" "${HOME}/Applications"; do
      if [[ -d "${base}/${name}" ]]; then
        printf '%s\n' "${base}/${name}"
        return 0
      fi
    done
  done
  return 1
}

echo "====================================================="
echo "   四象限工作台 · macOS 一键初始化安装器"
echo "====================================================="
echo "工作区目录: ${ROOT_DIR}"

PYTHON_EXE="$(find_real_python || true)"
OBSIDIAN_APP="$(find_app_bundle "Obsidian.app" || true)"
NODE_BIN="$(command -v node 2>/dev/null || true)"
GEMINI_BIN="$(command -v gemini 2>/dev/null || true)"
AGY_APP="$(find_app_bundle "Antigravity.app" "Antigravity IDE.app" || true)"
DS_APP="$(find_app_bundle "DeepSeek Harness.app" "DeepSeek.app" || true)"
CLAUDE_CLI="$(command -v claude 2>/dev/null || true)"
if [[ -z "${CLAUDE_CLI}" && -x "${HOME}/.local/bin/claude" ]]; then
  CLAUDE_CLI="${HOME}/.local/bin/claude"
fi

echo ""
echo "[1/5] 本机环境检测："
echo "  Python      : ${PYTHON_EXE:-未检测到（请先安装 Python 3.9+）}"
echo "  Obsidian    : ${OBSIDIAN_APP:-未自动探测到（可正常生成主库，稍后在 Obsidian 打开即可）}"
echo "  Node.js     : ${NODE_BIN:-未安装（仅 Gemini CLI 需要）}"
echo "  Gemini CLI  : ${GEMINI_BIN:-未安装（可选）}"
echo "  Antigravity : ${AGY_APP:-未检测到}"
echo "  Claude CLI  : ${CLAUDE_CLI:-未检测到}"
echo "  DeepSeek(ds): ${DS_APP:-未检测到}"

if [[ -z "${PYTHON_EXE}" ]]; then
  echo ""
  echo "[错误] 未检测到可用的 Python 3.9+。请先通过 Homebrew (brew install python) 或 https://www.python.org 安装，然后重新运行「一键初始化.command」。" >&2
  exit 1
fi

# 确保脚本具有可执行权限
chmod +x "${ROOT_DIR}"/*.command "${QUADRANT_DIR}"/*.command "${QUADRANT_DIR}"/*.sh "${TOOLS_DIR}/rem" "${TOOLS_DIR}/wx-archive" "${TOOLS_DIR}"/*.sh 2>/dev/null || true

if [[ -z "${DEFAULT_AI}" ]]; then
  if [[ -n "${AGY_APP}" ]]; then DEFAULT_AI="antigravity"
  elif [[ -n "${CLAUDE_CLI}" ]]; then DEFAULT_AI="claude"
  elif [[ -n "${DS_APP}" ]]; then DEFAULT_AI="ds"
  else DEFAULT_AI="antigravity"
  fi
fi

if [[ -z "${WX_EXPORT_DIR}" ]]; then
  WX_EXPORT_DIR="${ROOT_DIR}/Wechat text"
fi

if [[ "${NON_INTERACTIVE}" -eq 0 ]]; then
  echo ""
  echo "[配置确认] 直接按回车采用括号内默认值："
  printf "默认 AI [antigravity / claude / ds] (默认: %s): " "${DEFAULT_AI}"
  read -r ai_in || ai_in=""
  ai_in="${ai_in## }"; ai_in="${ai_in%% }"
  if [[ "${ai_in}" == "antigravity" || "${ai_in}" == "claude" || "${ai_in}" == "ds" ]]; then
    DEFAULT_AI="${ai_in}"
  fi
  printf "微信纯文本 Markdown 导出目录（无则回车使用默认）(默认: %s): " "${WX_EXPORT_DIR}"
  read -r wx_in || wx_in=""
  if [[ -n "${wx_in// /}" ]]; then
    WX_EXPORT_DIR="${wx_in}"
  fi
fi

# 2. 部署 Obsidian 单库骨架（绝不覆盖已有主库）
echo ""
echo "[2/5] 初始化 Obsidian 单库主库..."
mkdir -p "${BACKUP_DIR}"
if [[ -d "${VAULT_DIR}" ]]; then
  echo "  已存在主库目录 ${VAULT_DIR}，跳过骨架复制（绝不覆盖你的已有笔记）。"
else
  mkdir -p "$(dirname "${VAULT_DIR}")"
  cp -R "${SKELETON_DIR}" "${VAULT_DIR}"
  "${PYTHON_EXE}" -X utf8 - "${VAULT_DIR}" "${ROOT_DIR}" "${TOOLS_DIR}" "${QUADRANT_DIR}" "${BACKUP_DIR}" "${WX_EXPORT_DIR}" "${TODAY}" <<'PY'
import sys
from pathlib import Path

vault_dir, root_dir, tools_dir, quad_dir, backup_dir, wx_dir, today = sys.argv[1:8]
mapping = {
    "{{VAULT_ROOT}}": vault_dir,
    "{{ROOT_DIR}}": root_dir,
    "{{TOOLS_DIR}}": tools_dir,
    "{{QUADRANT_DIR}}": quad_dir,
    "{{BACKUP_DIR}}": backup_dir,
    "{{WX_EXPORT_DIR}}": wx_dir,
    "{{DATE}}": today,
}
for md in Path(vault_dir).rglob("*.md"):
    orig = md.read_text(encoding="utf-8", errors="replace")
    txt = orig
    for k, v in mapping.items():
        txt = txt.replace(k, v)
    if txt != orig:
        with md.open("w", encoding="utf-8", newline="\n") as _f:
            _f.write(txt)
PY
  echo "  已生成主库并完成路径替换: ${VAULT_DIR}"
fi

# 3. 生成 quadrant-app/config.json 并初始化 todos.json
echo ""
echo "[3/5] 生成桌面看板配置并初始化待办数据..."
"${PYTHON_EXE}" -X utf8 - \
  "${QUADRANT_DIR}/config.json" \
  "${DEFAULT_AI}" \
  "${VAULT_NAME}" \
  "${VAULT_DIR}" \
  "${TOOLS_DIR}" \
  "${WX_EXPORT_DIR}" \
  "${PYTHON_EXE}" \
  "${AGY_APP}" \
  "${DS_APP}" \
  "${CLAUDE_CLI}" \
  "${ROOT_DIR}" <<'PY'
import json
import os
import sys
from pathlib import Path

(
    cfg_path,
    default_ai,
    vault_name,
    vault_dir,
    tools_dir,
    wx_dir,
    py_exe,
    agy_app,
    ds_app,
    claude_cli,
    root_dir,
) = sys.argv[1:12]

bg_engine = "claude_cli" if claude_cli else "deepseek"
cfg = {
    "defaultAi": default_ai,
    "vaultName": vault_name,
    "vaultRoot": vault_dir,
    "aiWorkdir": vault_dir,
    "hubAgents": f"{vault_dir}/00_总控台/AGENTS.md",
    "relationAgents": f"{vault_dir}/01_关系库/AGENTS.md",
    "remPy": f"{tools_dir}/rem.py",
    "remCmd": f"{tools_dir}/rem",
    "wxArchivePy": f"{tools_dir}/wx_archive.py",
    "wxExportRoots": [wx_dir],
    "wechatArchive": True,
    "geminiWebUrl": "https://gemini.google.com/app",
    "geminiCliCommand": "gemini",
    "pythonExe": py_exe,
    "antigravityExe": agy_app,
    "dsExe": ds_app,
    "claudeCli": claude_cli,
    "aiGateway": {
        "backgroundEngine": bg_engine,
        "fallbackOrder": ["claude_cli", "deepseek"],
        "deepseekBaseUrl": "https://api.deepseek.com/v1",
        "deepseekModel": "deepseek-chat",
        "timeoutSec": 180,
    },
}
with Path(cfg_path).open("w", encoding="utf-8", newline="\n") as _f:
    _f.write(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")

# 记录工作台根目录提示，便于用户将 .app 拖到别处时也能定位配置
data_dir = Path(os.environ.get("QUADRANT_DATA_DIR", "").strip() or (Path.home() / ".quadrant_workbench"))
data_dir.mkdir(parents=True, exist_ok=True)
(data_dir / "workbench_root.txt").write_text(root_dir + "\n", encoding="utf-8")
PY

export QUADRANT_VAULT_ROOT="${VAULT_DIR}"
SETUP_OUT="$("${PYTHON_EXE}" -X utf8 "${TOOLS_DIR}/rem.py" setup)"
echo "  rem setup => ${SETUP_OUT}"

# 仅在待办库完全为空时预置每周日晚 21:00 周复盘循环提醒
"${PYTHON_EXE}" -X utf8 - "${TOOLS_DIR}/rem.py" <<'PY'
import datetime as dt
import json
import subprocess
import sys

rem_py = sys.argv[1]
raw = subprocess.check_output([sys.executable, "-X", "utf8", rem_py, "fetch"], text=True, encoding="utf-8")
obj = json.loads(raw)
total = sum(len(v) for v in (obj.get("lists") or {}).values() if isinstance(v, list))
if total == 0:
    today = dt.date.today()
    days_to_sun = (6 - today.weekday()) % 7
    if days_to_sun == 0:
        days_to_sun = 7
    next_sun = (today + dt.timedelta(days=days_to_sun)).isoformat()
    wk_id = subprocess.check_output(
        [
            sys.executable,
            "-X",
            "utf8",
            rem_py,
            "add",
            "--plain",
            "重要不紧急",
            "做周复盘（对 AI 说「做周复盘」，并清理灵感池）",
            next_sun,
        ],
        text=True,
        encoding="utf-8",
    ).strip()
    if wk_id:
        subprocess.check_call(
            [sys.executable, "-X", "utf8", rem_py, "weekly", wk_id, next_sun, "21:00"],
            stdout=subprocess.DEVNULL,
        )
        print(f"  已预置每周日晚周复盘循环提醒 ({next_sun} 21:00)")
PY

"${PYTHON_EXE}" -X utf8 "${TOOLS_DIR}/wx_archive.py" doctor >/dev/null
echo "  wx-archive doctor => OK"

# 4. 编译原生 .app、注册 Obsidian 仓库、桌面入口、开机自启与定时同步
echo ""
echo "[4/5] 检查原生桌面看板 .app 与 Obsidian 仓库注册..."
WIDGET_APP="${QUADRANT_DIR}/四象限桌面看板.app"
if [[ ! -x "${WIDGET_APP}/Contents/MacOS/QuadrantWidget" ]]; then
  "${QUADRANT_DIR}/编译桌面看板.command"
fi
if [[ -x "${WIDGET_APP}/Contents/MacOS/QuadrantWidget" ]]; then
  echo "  原生桌面看板已就绪: ${WIDGET_APP}"
fi

DO_OBS="${REGISTER_OBSIDIAN}"
if [[ "${NON_INTERACTIVE}" -eq 0 ]]; then
  printf "是否自动将「%s」注册到本机 Obsidian 仓库列表？(Y/n，默认 Y；请先退出 Obsidian): " "${VAULT_NAME}"
  read -r ans_obs || ans_obs=""
  if [[ -z "${ans_obs}" || "${ans_obs:l}" == "y" ]]; then
    DO_OBS=1
  fi
fi

if [[ "${DO_OBS}" -eq 1 ]]; then
  OBS_JSON="${HOME}/Library/Application Support/obsidian/obsidian.json"
  if pgrep -x "Obsidian" >/dev/null 2>&1; then
    echo "  [提示] 检测到 Obsidian 正在运行，跳过自动改写 obsidian.json（避免被内存覆盖）。可直接在 Obsidian 选择「打开文件夹作为仓库」→ ${VAULT_DIR}"
  else
    "${PYTHON_EXE}" -X utf8 - "${OBS_JSON}" "${VAULT_DIR}" "${BACKUP_DIR}/obsidian.json.${TODAY}.bak" <<'PY'
import json
import secrets
import shutil
import sys
import time
from pathlib import Path

obs_json = Path(sys.argv[1])
vault_dir = sys.argv[2]
bak_path = Path(sys.argv[3])

obs_json.parent.mkdir(parents=True, exist_ok=True)
if obs_json.is_file():
    shutil.copy2(obs_json, bak_path)
    try:
        data = json.loads(obs_json.read_text(encoding="utf-8"))
    except Exception:
        data = {"vaults": {}}
else:
    data = {"vaults": {}}

vaults = data.setdefault("vaults", {})
exists_id = None
for vid, info in vaults.items():
    if isinstance(info, dict):
        if str(info.get("path", "")) == vault_dir:
            exists_id = vid
        info.pop("open", None)

if not exists_id:
    exists_id = secrets.token_hex(8)

vaults[exists_id] = {
    "path": vault_dir,
    "ts": int(time.time() * 1000),
    "open": True,
}
obs_json.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
PY
    echo "  已注册到 Obsidian 仓库列表: ${VAULT_DIR}"
  fi
fi

DO_SHORTCUT="${DESKTOP_SHORTCUT}"
DO_AUTO="${AUTO_START}"
DO_DAILY="${DAILY_TASK}"

if [[ "${NON_INTERACTIVE}" -eq 0 ]]; then
  printf "是否在桌面创建「四象限桌面看板.app」快捷入口？(Y/n，默认 Y): "
  read -r ans_sc || ans_sc=""
  if [[ -z "${ans_sc}" || "${ans_sc:l}" == "y" ]]; then DO_SHORTCUT=1; fi

  printf "是否设置桌面看板开机自启（LaunchAgent）？(y/N，默认 N): "
  read -r ans_au || ans_au=""
  if [[ "${ans_au:l}" == "y" ]]; then DO_AUTO=1; fi

  printf "是否注册每日 09:00 / 21:00 静默自动同步并生成 AI 简报（LaunchAgent）？(y/N，默认 N): "
  read -r ans_dt || ans_dt=""
  if [[ "${ans_dt:l}" == "y" ]]; then DO_DAILY=1; fi
fi

if [[ "${DO_SHORTCUT}" -eq 1 ]]; then
  ln -sfn "${WIDGET_APP}" "${HOME}/Desktop/四象限桌面看板.app"
  echo "  已创建桌面快捷入口: ${HOME}/Desktop/四象限桌面看板.app"
fi

if [[ "${DO_AUTO}" -eq 1 ]]; then
  "${QUADRANT_DIR}/配置开机自启.sh"
fi

if [[ "${DO_DAILY}" -eq 1 ]]; then
  "${TOOLS_DIR}/configure_daily_sync.sh" || echo "  [提示] 定时任务注册失败，可稍后手动运行 tools/configure_daily_sync.sh"
fi

# 5. 写入安装记录
echo ""
echo "[5/5] 写入安装记录..."
cat >> "${ROOT_DIR}/安装记录.md" <<EOF

## ${TODAY} · macOS 本机初始化完成

- 主库路径：\`${VAULT_DIR}\`
- Python：\`${PYTHON_EXE}\`
- 默认 AI：\`${DEFAULT_AI}\`
- 微信纯文本归档目录：\`${WX_EXPORT_DIR}\`
EOF

echo ""
echo "====================================================="
echo "  初始化完成！接下来你可以："
echo "  1. 双击 quadrant-app/四象限桌面看板.app 打开原生桌面看板"
echo "  2. 打开 Obsidian 即可直接进入「${VAULT_NAME}」"
echo "  3. 日常口令见主库 00_总控台/00_口令卡.md"
echo "====================================================="
