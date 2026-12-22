#!/usr/bin/env python3
"""
四象限工作台 · 自定义话题可编程扩展状态面板引擎与本机凭据保险箱（里程碑三核心模块）
- 支持打包后用户在客户端内仅通过与 AI 对话，动态生成、装修、改版并自动定时刷新右侧扩展状态面板；
- 敏感凭据（SSH 私钥/密码/主机、API Token）100% 隔离保存在本机 0600 权限 `~/.quadrant_workbench/widget_secrets.json`：
  * 前端与 AI 上下文仅可见脱敏后的凭据别名（如 `server_ssh`），绝不泄露明文密钥；
  * 采集脚本运行时由本引擎通过临时环境变量（`QW_SECRET_<ALIAS>_*`）及临时 `0600` 私钥文件安全注入，执行完毕即销毁临时私钥并自动脱敏标准输出；
  * 同时自动在 Obsidian `02_专题库/扩展面板/` 镜像一份不含任何敏感信息的面板架构与最近巡检摘要卡片。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import qw_common  # noqa: E402

_SECRETS_LOCK = threading.Lock()
_WIDGET_LOCK = threading.Lock()


def _safe_base_dir() -> Path:
    try:
        return qw_common.data_dir()
    except PermissionError:
        d = qw_common.vault_root() / ".data" / "runtime_state"
        d.mkdir(parents=True, exist_ok=True)
        return d


def _secrets_file() -> Path:
    return _safe_base_dir() / "widget_secrets.json"


def _widgets_root() -> Path:
    d = _safe_base_dir() / "widgets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_id(raw: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(raw or "").strip()).strip("._")
    return s[:64] or "default_topic"


def _env_alias(alias: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(alias or "").strip()).strip("_").upper()
    return s or "DEFAULT"


def _mask_host(host: str) -> str:
    h = str(host or "").strip()
    if not h:
        return ""
    parts = h.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{parts[1]}.*.{parts[3]}"
    if len(h) > 8:
        return h[:4] + "***" + h[-3:]
    return h


# ==================== 1. 0600 凭据保险箱 ====================

def _load_raw_secrets() -> dict[str, dict[str, Any]]:
    p = _secrets_file()
    if not p.is_file():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(obj, dict):
            return {str(k): v for k, v in obj.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def _write_raw_secrets(data: dict[str, dict[str, Any]]) -> None:
    p = _secrets_file()
    tmp = p.parent / f".widget_secrets.{os.getpid()}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2))
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def list_secrets_masked() -> list[dict[str, Any]]:
    """返回脱敏后的凭据元数据列表（严禁包含私钥、密码或 Token 原文）。"""
    raw = _load_raw_secrets()
    out: list[dict[str, Any]] = []
    for alias, item in sorted(raw.items(), key=lambda kv: kv[0]):
        kind = str(item.get("kind") or "ssh")
        out.append({
            "alias": alias,
            "envPrefix": f"QW_SECRET_{_env_alias(alias)}_",
            "label": str(item.get("label") or alias),
            "kind": kind,
            "hostMasked": _mask_host(str(item.get("host") or "")),
            "port": int(item.get("port") or 22) if kind == "ssh" else 0,
            "user": str(item.get("user") or ""),
            "keyPath": str(item.get("keyPath") or ""),
            "endpoint": str(item.get("endpoint") or ""),
            "hasPrivateKey": bool(str(item.get("privateKey") or "").strip()),
            "hasPassword": bool(str(item.get("password") or "").strip()),
            "hasValue": bool(str(item.get("value") or "").strip()),
            "updatedAt": str(item.get("updatedAt") or ""),
        })
    return out


def save_secret(payload: dict[str, Any]) -> dict[str, Any]:
    alias = re.sub(r"[^A-Za-z0-9_-]+", "_", str(payload.get("alias") or "").strip()).strip("_-")
    if not alias:
        return {"ok": False, "error": "凭据别名（如 server_ssh）不能为空"}
    kind = str(payload.get("kind") or "ssh").strip().lower()
    if kind not in ("ssh", "token"):
        kind = "ssh"
    with _SECRETS_LOCK:
        all_sec = _load_raw_secrets()
        prev = all_sec.get(alias) or {}
        entry: dict[str, Any] = {
            "alias": alias,
            "label": str(payload.get("label") or prev.get("label") or alias).strip(),
            "kind": kind,
            "host": str(payload.get("host") if payload.get("host") is not None else (prev.get("host") or "")).strip(),
            "port": int(payload.get("port") or prev.get("port") or 22),
            "user": str(payload.get("user") if payload.get("user") is not None else (prev.get("user") or "")).strip(),
            "keyPath": str(payload.get("keyPath") if payload.get("keyPath") is not None else (prev.get("keyPath") or "")).strip(),
            "endpoint": str(payload.get("endpoint") if payload.get("endpoint") is not None else (prev.get("endpoint") or "")).strip(),
            "privateKey": prev.get("privateKey") or "",
            "password": prev.get("password") or "",
            "value": prev.get("value") or "",
            "updatedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        # Only overwrite sensitive secret fields when non-empty string is explicitly submitted (or clearSecrets=True)
        if payload.get("clearSecretFields"):
            entry["privateKey"] = ""
            entry["password"] = ""
            entry["value"] = ""
        else:
            if str(payload.get("privateKey") or "").strip():
                entry["privateKey"] = str(payload["privateKey"]).strip() + "\n"
            if str(payload.get("password") or "").strip():
                entry["password"] = str(payload["password"]).strip()
            if str(payload.get("value") or "").strip():
                entry["value"] = str(payload["value"]).strip()
        all_sec[alias] = entry
        _write_raw_secrets(all_sec)
    return {"ok": True, "alias": alias, "secrets": list_secrets_masked()}


def delete_secret(alias: str) -> dict[str, Any]:
    key = str(alias or "").strip()
    with _SECRETS_LOCK:
        all_sec = _load_raw_secrets()
        all_sec.pop(key, None)
        _write_raw_secrets(all_sec)
    return {"ok": True, "secrets": list_secrets_masked()}


def _scrub_sensitive_text(text: str, raw_secrets: dict[str, dict[str, Any]]) -> str:
    out = str(text or "")
    for item in raw_secrets.values():
        for fld in ("password", "value", "privateKey"):
            sv = str(item.get(fld) or "").strip()
            if len(sv) >= 6 and sv in out:
                out = out.replace(sv, "***[已脱敏]***")
    out = re.sub(r"-----BEGIN [A-Z0-9 ]+PRIVATE KEY-----.*?-----END [A-Z0-9 ]+PRIVATE KEY-----", "***[SSH_PRIVATE_KEY_REDACTED]***", out, flags=re.S)
    return out


# ==================== 2. 内置开箱即用扩展面板模板 ====================

BUILTIN_TEMPLATES: dict[str, dict[str, Any]] = {
    "server_ssh_monitor": {
        "manifest": {
            "title": "服务器 SSH / 本机状态实时监控",
            "subtitle": "配置 server_ssh 凭据即刻巡检远程 Linux 服务器；未配置时实时展示本机 macOS 负载",
            "icon": "🖥️",
            "refreshIntervalSec": 60,
            "requiredSecrets": [
                {
                    "alias": "server_ssh",
                    "kind": "ssh",
                    "label": "远程服务器 SSH 凭据",
                    "description": "填入服务器 IP、端口、用户名及本地私钥路径（如 ~/.ssh/id_ed25519）或直接粘贴私钥",
                }
            ],
            "actions": [
                {"id": "top_procs", "label": "📊 查看高占用进程"},
                {"id": "docker_ps", "label": "🐳 检查 Docker 容器"},
            ],
        },
        "collector_py": '''#!/usr/bin/env python3
import datetime as dt, json, os, platform, shutil, subprocess

host = os.environ.get("QW_SECRET_SERVER_SSH_HOST", "").strip()
port = os.environ.get("QW_SECRET_SERVER_SSH_PORT", "22").strip() or "22"
user = os.environ.get("QW_SECRET_SERVER_SSH_USER", "root").strip() or "root"
key_file = os.environ.get("QW_SECRET_SERVER_SSH_KEY_FILE", "").strip() or os.path.expanduser(os.environ.get("QW_SECRET_SERVER_SSH_KEY_PATH", "").strip())
action = os.environ.get("QW_ACTION", "").strip()

if host:
    ssh_cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "StrictHostKeyChecking=accept-new", "-p", port]
    if key_file and os.path.isfile(key_file):
        ssh_cmd.extend(["-i", key_file])
    remote_sh = (
        "uptime && "
        "free -m 2>/dev/null | awk 'NR==2{printf \"MEM:%s:%s\\n\", $3, $2}' && "
        "df -h / | awk 'NR==2{printf \"DISK:%s:%s:%s\\n\", $3, $2, $5}'"
    )
    if action == "docker_ps":
        remote_sh += " && echo '---EXTRA---' && (docker ps --format '{{.Names}}\\t{{.Status}}\\t{{.Ports}}' 2>/dev/null || echo '未安装 Docker 或无权限')"
    else:
        remote_sh += " && echo '---EXTRA---' && ps -eo pid,comm,%cpu,%mem --sort=-%cpu | head -n 7"

    t0 = dt.datetime.now()
    proc = subprocess.run(ssh_cmd + [f"{user}@{host}", remote_sh], capture_output=True, text=True, timeout=12)
    ms = int((dt.datetime.now() - t0).total_seconds() * 1000)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "SSH 连接失败").strip()
        print(json.dumps({
            "status": "warn",
            "badge": "SSH 待连通",
            "sections": [
                {"type": "metrics", "items": [
                    {"label": "目标主机", "value": user + "@" + host[:6] + "***", "sub": "端口 " + port, "tone": "warn"},
                    {"label": "探测耗时", "value": f"{ms} ms", "sub": "BatchMode 免密认证", "tone": "err"}
                ]},
                {"type": "logs", "title": "SSH 返回诊断（请点右上角「🔑 凭据保险箱」核对主机/私钥）", "text": err[:600]}
            ]
        }, ensure_ascii=False))
    else:
        main_part, _, extra_part = proc.stdout.partition("---EXTRA---")
        lines = [x.strip() for x in main_part.splitlines() if x.strip()]
        up_line = lines[0] if lines else ""
        mem_used = mem_tot = 0
        disk_used = disk_tot = ""
        disk_pct = 0
        for ln in lines:
            if ln.startswith("MEM:"):
                ps = ln.split(":")
                mem_used, mem_tot = int(ps[1] or 0), max(1, int(ps[2] or 1))
            elif ln.startswith("DISK:"):
                ps = ln.split(":")
                disk_used, disk_tot = ps[1], ps[2]
                disk_pct = int(str(ps[3]).replace("%", "") or 0)
        mem_pct = round(mem_used * 100 / mem_tot, 1) if mem_tot else 0
        print(json.dumps({
            "status": "ok",
            "badge": f"远程在线 · {ms}ms",
            "sections": [
                {"type": "metrics", "items": [
                    {"label": "远程连接", "value": "SSH 正常", "sub": f"延迟 {ms} ms", "tone": "ok"},
                    {"label": "内存使用", "value": f"{mem_pct}%", "sub": f"{mem_used} / {mem_tot} MB", "tone": "warn" if mem_pct > 85 else "ok"},
                    {"label": "根分区磁盘", "value": f"{disk_pct}%", "sub": f"{disk_used} / {disk_tot}", "tone": "warn" if disk_pct > 85 else "ok"}
                ]},
                {"type": "gauges", "items": [
                    {"label": "服务器内存水位", "percent": mem_pct, "rightText": f"{mem_used}/{mem_tot} MB", "tone": "warn" if mem_pct > 85 else "ok"},
                    {"label": "系统盘占用率", "percent": disk_pct, "rightText": f"{disk_used}/{disk_tot}", "tone": "warn" if disk_pct > 85 else "ok"}
                ]},
                {"type": "logs", "title": "系统负载与进程/容器快照", "text": (up_line + "\\n\\n" + extra_part.strip()).strip()[:900]}
            ]
        }, ensure_ascii=False))
else:
    # Local macOS live telemetry + guide to configure remote SSH
    load1, load5, load15 = os.getloadavg()
    cpu_cnt = os.cpu_count() or 8
    load_pct = min(100, round(load1 / max(1, cpu_cnt) * 100, 1))
    du = shutil.disk_usage(os.path.expanduser("~"))
    disk_pct = round(du.used * 100 / max(1, du.total), 1)
    used_gb = round(du.used / (1024**3), 1)
    tot_gb = round(du.total / (1024**3), 1)
    top_out = subprocess.run(["ps", "-Ao", "pid,pcpu,pmem,comm", "-r"], capture_output=True, text=True, timeout=5).stdout.splitlines()[:7]
    rows = []
    for r in top_out[1:]:
        cols = r.split(None, 3)
        if len(cols) == 4:
            rows.append([cols[0], os.path.basename(cols[3])[:26], cols[1] + "%", cols[2] + "%"])
    print(json.dumps({
        "status": "ok",
        "badge": "本机预览模式（可绑远程 SSH）",
        "sections": [
            {"type": "markdown", "title": "💡 提示：支持一键绑定远程服务器 SSH", "content": "当前正在展示**本机 macOS 实时状态**。点击面板右上角 **「🔑 凭据保险箱」** 填写 `server_ssh`（IP / 用户名 / 私钥），即可自动切换为远程服务器定时 SSH 巡检（密钥以 0600 权限隔离保存，绝不进入对话记录）。"},
            {"type": "metrics", "items": [
                {"label": "CPU 平均负载", "value": f"{load1:.2f}", "sub": f"{cpu_cnt} 核 · 5m {load5:.2f}", "tone": "warn" if load_pct > 80 else "ok"},
                {"label": "本机磁盘占用", "value": f"{disk_pct}%", "sub": f"{used_gb} / {tot_gb} GB", "tone": "warn" if disk_pct > 88 else "ok"},
                {"label": "运行环境", "value": platform.machine(), "sub": f"macOS {platform.mac_ver()[0]}", "tone": "accent"}
            ]},
            {"type": "gauges", "items": [
                {"label": "CPU 负载比", "percent": load_pct, "rightText": f"Load {load1:.2f} / {cpu_cnt} 核", "tone": "warn" if load_pct > 80 else "ok"},
                {"label": "磁盘空间水位", "percent": disk_pct, "rightText": f"{used_gb} / {tot_gb} GB", "tone": "warn" if disk_pct > 88 else "ok"}
            ]},
            {"type": "table", "title": "🔥 当前高 CPU 活跃进程 Top 6", "columns": ["PID", "进程", "CPU", "内存"], "rows": rows}
        ]
    }, ensure_ascii=False))
''',
    },
    "ai_gateway_health": {
        "manifest": {
            "title": "AI 网关与本地服务连通性探针",
            "subtitle": "实时监测流式守护服务、队列并发与本地代理网关毫秒级响应",
            "icon": "🌐",
            "refreshIntervalSec": 45,
            "requiredSecrets": [],
            "actions": [
                {"id": "probe_now", "label": "⚡ 立即全量测速"},
            ],
        },
        "collector_py": '''#!/usr/bin/env python3
import json, socket, time, urllib.request

targets = [
    ("工作台流式与任务引擎", "127.0.0.1", 18791, "http://127.0.0.1:18791/health"),
    ("CC Switch 本地路由端口", "127.0.0.1", 15721, ""),
    ("Codex++ 本地统一网关", "127.0.0.1", 8317, ""),
    ("Clash / 本地系统代理", "127.0.0.1", 7890, ""),
]

rows = []
online_cnt = 0
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for name, host, port, url in targets:
    t0 = time.time()
    ok = False
    detail = ""
    try:
        if url:
            with opener.open(url, timeout=2.5) as r:
                ok = (r.status == 200)
                detail = "HTTP 200 正常"
        else:
            with socket.create_connection((host, port), timeout=1.2):
                ok = True
                detail = "TCP 端口监听中"
    except Exception as ex:
        detail = "未启动 / 离线"
    ms = round((time.time() - t0) * 1000, 1)
    if ok:
        online_cnt += 1
    rows.append([name, f"{host}:{port}", "🟢 在线" if ok else "⚪ 未启用", f"{ms} ms" if ok else "-", detail])

print(json.dumps({
    "status": "ok",
    "badge": f"在线 {online_cnt}/{len(targets)}",
    "sections": [
        {"type": "metrics", "items": [
            {"label": "在线本机节点", "value": f"{online_cnt} / {len(targets)}", "sub": "纯本地回环零外泄探测", "tone": "ok"},
            {"label": "任务队列服务", "value": "18791 正常" if rows[0][2].startswith("🟢") else "异常", "sub": rows[0][3], "tone": "ok" if rows[0][2].startswith("🟢") else "err"}
        ]},
        {"type": "table", "title": "📡 本机 AI 通道与网关端口矩阵", "columns": ["服务名称", "地址", "状态", "延迟", "说明"], "rows": rows}
    ]
}, ensure_ascii=False))
''',
    },
    "project_sprint_board": {
        "manifest": {
            "title": "四象限冲刺与双端信息驾驶舱",
            "subtitle": "自动汇总今日紧急待办完成率、知识库沉淀规模与双端高频活跃群聊",
            "icon": "📈",
            "refreshIntervalSec": 120,
            "requiredSecrets": [],
            "actions": [
                {"id": "refresh_stats", "label": "🔄 重新统计"},
            ],
        },
        "collector_py": '''#!/usr/bin/env python3
import json, os, pathlib

vault = pathlib.Path(os.environ.get("QW_VAULT_ROOT", ""))
todos_p = vault / ".data" / "todos.json"
active_cnt = urgent_cnt = done_cnt = 0
urgent_rows = []
if todos_p.is_file():
    try:
        d = json.loads(todos_p.read_text(encoding="utf-8"))
        for it in (d.get("items") or []):
            if it.get("completed"):
                done_cnt += 1
            else:
                active_cnt += 1
                if it.get("list") == "重要紧急":
                    urgent_cnt += 1
                    urgent_rows.append([str(it.get("name") or "")[:34], str(it.get("due") or "今日聚焦")[:10]])
    except Exception:
        pass

persons_cnt = len(list((vault / "04_人脉与关系").glob("*.md"))) if (vault / "04_人脉与关系").is_dir() else 0
groups_cnt = len(list((vault / "02_专题库" / "群聊档案").glob("*.md"))) if (vault / "02_专题库" / "群聊档案").is_dir() else 0
brf_cnt = len(list((vault / "00_总控台" / "复盘" / "每日简报").glob("*.md"))) if (vault / "00_总控台" / "复盘" / "每日简报").is_dir() else 0
tot_tasks = active_cnt + done_cnt
done_pct = round(done_cnt * 100 / tot_tasks, 1) if tot_tasks else 0

print(json.dumps({
    "status": "ok",
    "badge": f"紧急待办 {urgent_cnt} 项",
    "sections": [
        {"type": "metrics", "items": [
            {"label": "重要紧急待办", "value": str(urgent_cnt), "sub": f"全部活跃待办 {active_cnt} 项", "tone": "warn" if urgent_cnt > 3 else "ok"},
            {"label": "已沉淀人物/群卡", "value": f"{persons_cnt + groups_cnt}", "sub": f"人脉 {persons_cnt} · 群生态 {groups_cnt}", "tone": "accent"},
            {"label": "历史双端简报", "value": f"{brf_cnt} 份", "sub": "含自动沉淀永久资源库", "tone": "ok"}
        ]},
        {"type": "gauges", "items": [
            {"label": "待办累计闭环率", "percent": done_pct, "rightText": f"已完成 {done_cnt} / 共 {tot_tasks}", "tone": "ok"}
        ]},
        {"type": "table", "title": "🔴 当前重要且紧急聚焦清单", "columns": ["待办事项", "截止/状态"], "rows": urgent_rows[:8] or [["🎉 当前无紧急积压任务", "全部受控"]]}
    ]
}, ensure_ascii=False))
''',
    },
}


# ==================== 3. 面板安装、运行、镜像与读取 ====================

def _widget_dir(topic_id: str) -> Path:
    return _widgets_root() / _safe_id(topic_id)


def _sync_widget_obsidian_note(manifest: dict[str, Any], state_data: dict[str, Any]) -> None:
    """在 Obsidian 知识库 `02_专题库/扩展面板/` 同步一份绝不含任何密钥原文的说明与最新状态快照。"""
    try:
        out_dir = qw_common.vault_root() / "02_专题库" / "扩展面板"
        out_dir.mkdir(parents=True, exist_ok=True)
        title = str(manifest.get("title") or "自定义扩展面板").strip()
        safe_name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", title).strip("._ ")[:48] or "扩展面板"
        md_path = out_dir / f"{safe_name}.md"
        req_secs = [str(s.get("alias") or "") for s in (manifest.get("requiredSecrets") or []) if isinstance(s, dict) and s.get("alias")]
        sec_note = "、".join(f"`{a}`（本机 0600 凭据保险箱隔离）" for a in req_secs) if req_secs else "无需外部敏感凭据"
        now_s = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        summary_lines = [
            "---",
            "type: 扩展状态面板",
            f"topic_id: {manifest.get('topicId') or ''}",
            f"refresh_interval_sec: {manifest.get('refreshIntervalSec') or 60}",
            f"updated: {now_s}",
            "tags: [扩展面板, AI装修]",
            "---",
            "",
            f"# {manifest.get('icon') or '🧩'} {title}",
            "",
            f"> {manifest.get('subtitle') or '由 AI 助理动态装修的可编程扩展状态面板'}",
            f"> - **自动刷新周期**：每 `{manifest.get('refreshIntervalSec') or 60}` 秒 ｜ **凭据引用**：{sec_note} ｜ **最近刷新**：{now_s}（`{state_data.get('badge') or state_data.get('status') or 'ok'}`）",
            "",
        ]
        for sec in (state_data.get("sections") or []):
            if not isinstance(sec, dict):
                continue
            stype = sec.get("type")
            if stype == "metrics":
                summary_lines.append("## 核心指标快照")
                for it in (sec.get("items") or []):
                    if isinstance(it, dict):
                        summary_lines.append(f"- **{it.get('label')}**：`{it.get('value')}`（{it.get('sub') or ''}）")
                summary_lines.append("")
            elif stype == "table" and sec.get("rows"):
                summary_lines.append(f"## {sec.get('title') or '状态明细'}")
                cols = [str(c) for c in (sec.get("columns") or [])]
                if cols:
                    summary_lines.append("| " + " | ".join(cols) + " |")
                    summary_lines.append("| " + " | ".join(["---"] * len(cols)) + " |")
                    for r in (sec.get("rows") or [])[:12]:
                        if isinstance(r, list):
                            summary_lines.append("| " + " | ".join(str(x).replace("|", "\\|") for x in r[:len(cols)]) + " |")
                summary_lines.append("")
        md_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    except Exception:
        pass


def get_widget(topic_id: str) -> dict[str, Any]:
    wdir = _widget_dir(topic_id)
    mf_path = wdir / "manifest.json"
    if not mf_path.is_file():
        return {
            "ok": True,
            "exists": False,
            "topicId": topic_id,
            "templates": [
                {"id": k, "title": v["manifest"]["title"], "subtitle": v["manifest"]["subtitle"], "icon": v["manifest"]["icon"]}
                for k, v in BUILTIN_TEMPLATES.items()
            ],
            "secrets": list_secrets_masked(),
        }
    try:
        manifest = json.loads(mf_path.read_text(encoding="utf-8"))
    except Exception:
        manifest = {"topicId": topic_id, "title": "扩展状态面板", "refreshIntervalSec": 60}
    state_path = wdir / "last_state.json"
    last_state: dict[str, Any] = {}
    if state_path.is_file():
        try:
            last_state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            last_state = {}

    masked_secs = list_secrets_masked()
    configured_aliases = {s["alias"] for s in masked_secs if s.get("hostMasked") or s.get("hasValue") or s.get("hasPrivateKey") or s.get("keyPath")}
    missing_secrets = []
    for rs in (manifest.get("requiredSecrets") or []):
        if isinstance(rs, dict) and rs.get("alias") and rs["alias"] not in configured_aliases:
            missing_secrets.append(rs)

    return {
        "ok": True,
        "exists": True,
        "topicId": topic_id,
        "manifest": manifest,
        "state": last_state,
        "missingSecrets": missing_secrets,
        "secrets": masked_secs,
        "templates": [
            {"id": k, "title": v["manifest"]["title"], "subtitle": v["manifest"]["subtitle"], "icon": v["manifest"]["icon"]}
            for k, v in BUILTIN_TEMPLATES.items()
        ],
    }


def install_widget_from_spec(topic_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    if not topic_id or not isinstance(spec, dict):
        return {"ok": False, "error": "无效的面板配置"}
    raw_mf = spec.get("manifest") if isinstance(spec.get("manifest"), dict) else spec
    code = str(spec.get("collector_py") or spec.get("collectorPy") or "").strip()
    wdir = _widget_dir(topic_id)
    wdir.mkdir(parents=True, exist_ok=True)
    mf_path = wdir / "manifest.json"
    col_path = wdir / "collector.py"

    prev_mf: dict[str, Any] = {}
    if mf_path.is_file():
        try:
            prev_mf = json.loads(mf_path.read_text(encoding="utf-8"))
        except Exception:
            prev_mf = {}

    interval = int(raw_mf.get("refreshIntervalSec") if raw_mf.get("refreshIntervalSec") is not None else (prev_mf.get("refreshIntervalSec") or 60))
    if interval != 0:
        interval = max(10, min(3600, interval))

    manifest: dict[str, Any] = {
        "topicId": topic_id,
        "title": str(raw_mf.get("title") or prev_mf.get("title") or "自定义状态面板").strip()[:60],
        "subtitle": str(raw_mf.get("subtitle") or prev_mf.get("subtitle") or "").strip()[:120],
        "icon": str(raw_mf.get("icon") or prev_mf.get("icon") or "🧩").strip()[:4],
        "refreshIntervalSec": interval,
        "requiredSecrets": raw_mf.get("requiredSecrets") if isinstance(raw_mf.get("requiredSecrets"), list) else (prev_mf.get("requiredSecrets") or []),
        "actions": raw_mf.get("actions") if isinstance(raw_mf.get("actions"), list) else (prev_mf.get("actions") or []),
        "updatedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    with _WIDGET_LOCK:
        mf_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        if code:
            col_path.write_text(code + "\n", encoding="utf-8")
        elif not col_path.is_file():
            # Static sections fallback if AI only provided static blocks without python script
            static_secs = spec.get("sections") if isinstance(spec.get("sections"), list) else []
            fallback_py = (
                "import json\n"
                f"print(json.dumps({json.dumps({'status': 'ok', 'badge': '静态看板', 'sections': static_secs}, ensure_ascii=False)}))\n"
            )
            col_path.write_text(fallback_py, encoding="utf-8")

    return refresh_widget(topic_id)


def install_template(topic_id: str, template_id: str) -> dict[str, Any]:
    tmpl = BUILTIN_TEMPLATES.get(str(template_id or "").strip())
    if not tmpl:
        return {"ok": False, "error": f"未知模板: {template_id}"}
    return install_widget_from_spec(topic_id, tmpl)


def delete_widget(topic_id: str) -> dict[str, Any]:
    import shutil
    wdir = _widget_dir(topic_id)
    if wdir.is_dir():
        shutil.rmtree(wdir, ignore_errors=True)
    return get_widget(topic_id)


def refresh_widget(topic_id: str, action_id: str = "") -> dict[str, Any]:
    wdir = _widget_dir(topic_id)
    mf_path = wdir / "manifest.json"
    col_path = wdir / "collector.py"
    if not mf_path.is_file() or not col_path.is_file():
        return get_widget(topic_id)

    try:
        manifest = json.loads(mf_path.read_text(encoding="utf-8"))
    except Exception:
        manifest = {"topicId": topic_id, "title": "扩展状态面板", "refreshIntervalSec": 60}

    raw_secrets = _load_raw_secrets()
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["QW_TOPIC_ID"] = str(topic_id)
    env["QW_ACTION"] = str(action_id or "")
    env["QW_VAULT_ROOT"] = str(qw_common.vault_root())

    t0 = time.time()
    with tempfile.TemporaryDirectory() as td_key_dir:
        td_path = Path(td_key_dir)
        try:
            os.chmod(td_path, 0o700)
        except OSError:
            pass

        for alias, s_item in raw_secrets.items():
            ep = f"QW_SECRET_{_env_alias(alias)}_"
            env[ep + "HOST"] = str(s_item.get("host") or "")
            env[ep + "PORT"] = str(s_item.get("port") or 22)
            env[ep + "USER"] = str(s_item.get("user") or "")
            env[ep + "KEY_PATH"] = os.path.expanduser(str(s_item.get("keyPath") or ""))
            env[ep + "ENDPOINT"] = str(s_item.get("endpoint") or "")
            env[ep + "PASSWORD"] = str(s_item.get("password") or "")
            env[ep + "VALUE"] = str(s_item.get("value") or "")
            pk_raw = str(s_item.get("privateKey") or "").strip()
            if pk_raw:
                kf = td_path / f"id_{_safe_id(alias)}"
                fd = os.open(str(kf), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(pk_raw + "\n")
                env[ep + "KEY_FILE"] = str(kf)
            elif env[ep + "KEY_PATH"]:
                env[ep + "KEY_FILE"] = env[ep + "KEY_PATH"]

        try:
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(col_path)],
                capture_output=True,
                text=True,
                env=env,
                timeout=16,
                cwd=str(wdir),
            )
            dur_ms = int((time.time() - t0) * 1000)
            stdout_clean = _scrub_sensitive_text(proc.stdout.strip(), raw_secrets)
            stderr_clean = _scrub_sensitive_text(proc.stderr.strip(), raw_secrets)

            if proc.returncode != 0:
                state_obj: dict[str, Any] = {
                    "status": "err",
                    "badge": "脚本报错",
                    "refreshedAt": dt.datetime.now().strftime("%H:%M:%S"),
                    "durationMs": dur_ms,
                    "sections": [
                        {
                            "type": "logs",
                            "title": "采集脚本执行异常（可直接让左侧 AI 自动修复脚本）",
                            "text": (stderr_clean or stdout_clean or f"Exit code {proc.returncode}")[:900],
                        }
                    ],
                }
            else:
                parsed = None
                try:
                    parsed = json.loads(stdout_clean)
                except Exception:
                    m_j = re.search(r"\{.*\}", stdout_clean, flags=re.S)
                    if m_j:
                        try:
                            parsed = json.loads(m_j.group(0))
                        except Exception:
                            parsed = None
                if isinstance(parsed, dict):
                    state_obj = {
                        "status": str(parsed.get("status") or "ok"),
                        "badge": str(parsed.get("badge") or "运行正常"),
                        "refreshedAt": dt.datetime.now().strftime("%H:%M:%S"),
                        "durationMs": dur_ms,
                        "sections": parsed.get("sections") if isinstance(parsed.get("sections"), list) else [],
                    }
                else:
                    state_obj = {
                        "status": "ok",
                        "badge": "文本输出",
                        "refreshedAt": dt.datetime.now().strftime("%H:%M:%S"),
                        "durationMs": dur_ms,
                        "sections": [{"type": "logs", "title": "脚本实时输出", "text": stdout_clean[:1200]}],
                    }
        except subprocess.TimeoutExpired:
            state_obj = {
                "status": "warn",
                "badge": "采集超时",
                "refreshedAt": dt.datetime.now().strftime("%H:%M:%S"),
                "durationMs": 16000,
                "sections": [{"type": "logs", "title": "执行超过 16 秒保护上限", "text": "请检查网络/SSH连通性或减小单次探测超时时间。"}],
            }
        except Exception as exc:
            state_obj = {
                "status": "err",
                "badge": "运行异常",
                "refreshedAt": dt.datetime.now().strftime("%H:%M:%S"),
                "durationMs": 0,
                "sections": [{"type": "logs", "title": "引擎调用失败", "text": _scrub_sensitive_text(str(exc), raw_secrets)[:600]}],
            }

    try:
        state_path = wdir / "last_state.json"
        tmp_s = wdir / f".last_state.{os.getpid()}.tmp"
        tmp_s.write_text(json.dumps(state_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_s, state_path)
    except Exception:
        pass

    _sync_widget_obsidian_note(manifest, state_obj)
    return get_widget(topic_id)


def build_widget_prompt_injection(topic_id: str) -> str:
    """为自定义话题注入「右侧扩展状态面板装修师」能力说明与当前面板上下文（零敏感信息）。"""
    info = get_widget(topic_id)
    sec_list = info.get("secrets") or []
    sec_summary = (
        "、".join(f"{s['alias']}({s['kind']}, 前缀 {s['envPrefix']}*)" for s in sec_list)
        if sec_list
        else "（当前保险箱尚无已存凭据，可在 manifest.requiredSecrets 中声明别名引导用户在面板一键填写）"
    )
    cur_panel = "（当前话题尚未装修右侧扩展面板）"
    if info.get("exists"):
        mf = info.get("manifest") or {}
        cur_panel = f"已安装面板：「{mf.get('icon','🧩')} {mf.get('title')}」（每 {mf.get('refreshIntervalSec', 60)} 秒刷新，副标题：{mf.get('subtitle','')}）"

    return f"""
【🧩 自定义扩展状态面板装修能力（仅在用户要求设计/装修/修改右侧监控看板、自动化工具面板或状态组件时启用）】
- 当前话题扩展面板状态：{cur_panel}
- 本机 0600 凭据保险箱已有别名（脱敏）：{sec_summary}
- **核心安全铁律**：严禁要求用户在聊天框发送明文 SSH 私钥、密码或 API Key！若面板需要 SSH 或 Token，请在 `manifest.requiredSecrets` 中声明别名（如 `alias: "prod_ssh", kind: "ssh"`），并在 `collector_py` 中读取环境变量：
  `QW_SECRET_<大写别名>_HOST`、`PORT`、`USER`、`KEY_FILE`（自动指向私钥路径或临时 0600 密钥文件）、`PASSWORD`、`VALUE`、`ENDPOINT`，同时提示用户点面板右上角「🔑 凭据保险箱」安全填入。
- 当用户希望创建、装修或修改右侧扩展面板时，请在正常中文说明之后，在回复末尾附上如下两个精确标记块（代码直接写原生 Python 3，无需 JSON 转义，系统会自动安装并立即运行渲染到右侧面板）：
<<<WIDGET_SPEC
{{
  "title": "面板名称",
  "subtitle": "一句话功能说明",
  "icon": "🖥️",
  "refreshIntervalSec": 60,
  "requiredSecrets": [
    {{"alias": "prod_ssh", "kind": "ssh", "label": "生产服 SSH", "description": "填写服务器 IP、用户名与私钥"}}
  ],
  "actions": [
    {{"id": "check_detail", "label": "⚡ 深度检查"}}
  ]
}}
WIDGET_SPEC>>>
<<<WIDGET_CODE
#!/usr/bin/env python3
import json, os
# 读取环境变量并执行本地/SSH/HTTP探测，最后向 stdout 打印一行 JSON：
print(json.dumps({{"status": "ok", "badge": "运行正常", "sections": []}}, ensure_ascii=False))
WIDGET_CODE>>>
- `collector_py` 标准输出 JSON 支持的 `sections` 组件类型：
  1. `{{"type": "metrics", "items": [{{"label": "CPU", "value": "12%", "sub": "4核", "tone": "ok|warn|err|accent"}}]}}`
  2. `{{"type": "gauges", "items": [{{"label": "内存", "percent": 65, "rightText": "10/16 GB", "tone": "ok|warn|err"}}]}}`
  3. `{{"type": "table", "title": "表格标题", "columns": ["列1", "列2"], "rows": [["值1", "值2"]]}}`
  4. `{{"type": "kv", "title": "属性标题", "items": [{{"k": "键", "v": "值"}}]}}`
  5. `{{"type": "logs", "title": "终端/日志输出", "text": "多行输出文本"}}`
  6. `{{"type": "markdown", "title": "说明", "content": "支持加粗与代码的说明"}}`
（注意：若用户只是普通聊天、讨论灵感或问问题，未要求创建/修改右侧面板，绝对不要输出 `<<<WIDGET_SPEC` 块！）
"""
