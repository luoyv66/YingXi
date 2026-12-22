#!/bin/sh
# 解析四象限工作台统一使用的 Python 3 可执行路径，结果存入 QW_PY。
# 优先级：quadrant-app/config.json 的 pythonExe > Homebrew python3 > 系统 python3

_qw_tools_dir="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
_qw_cfg="${_qw_tools_dir}/../quadrant-app/config.json"
QW_PY=""

for _boot_py in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if [ -x "$_boot_py" ]; then
    QW_PY="$_boot_py"
    break
  fi
done
[ -n "$QW_PY" ] || QW_PY="$(command -v python3 2>/dev/null || command -v python 2>/dev/null || echo python3)"

if [ -f "$_qw_cfg" ] && [ -x "$QW_PY" ]; then
  _cfg_py="$("$QW_PY" -c 'import json,os,sys
try:
    d=json.load(open(sys.argv[1], encoding="utf-8-sig"))
    p=str(d.get("pythonExe") or "").strip()
    if p and os.path.isfile(p) and os.access(p, os.X_OK):
        print(p)
except Exception:
    pass' "$_qw_cfg" 2>/dev/null)"
  if [ -n "$_cfg_py" ] && [ -x "$_cfg_py" ]; then
    QW_PY="$_cfg_py"
  fi
fi

export QW_PY
