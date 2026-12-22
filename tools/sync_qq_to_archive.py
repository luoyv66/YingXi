#!/usr/bin/env python3
r"""
QQ NT 本地数据库无感只读密钥扫描 + 纯 Python 离线解密 + 同步合并到四象限工作台纯文本归档。
- 不重启 QQ、不注入 DLL、不修改 QQ 文件；
- 密钥仅缓存在 %USERPROFILE%\.quadrant_workbench\qq\qq_keys.json（按 salt 校验复用；旧版 %LOCALAPPDATA%\QuadrantQQSync 的密钥首次运行时自动复制过来）；
- 解密后的明文数据库仅保存在 %USERPROFILE%\.quadrant_workbench\qq\decrypted\；
- 导出的纯文本 Markdown 与微信归档合并在 config.wxExportRoots 第一个目录（默认 <工作区>\Wechat text）\聊天记录YYYYMMDD\，供四象限桌面看板统一检索。
- 退出码：0 成功；3 本机没有可用的 QQ（未安装，或 QQ 未运行且没有可用的缓存密钥），属于跳过；其他为失败。
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

# 若当前 Python 未带 sqlcipher3，且本机 rion-wechat-cli 隔离虚拟环境存在，则自动切换执行（无需额外装依赖）
_RION_VENV_PY = Path.home() / ".local" / "share" / "rion-wechat-cli" / "venv" / "bin" / "python"
if os.environ.get("_QW_QQ_REEXEC") != "1" and _RION_VENV_PY.is_file() and os.access(_RION_VENV_PY, os.X_OK):
    if Path(sys.prefix) != _RION_VENV_PY.parent.parent:
        try:
            import sqlcipher3  # type: ignore  # noqa: F401
        except ImportError:
            _env = os.environ.copy()
            _env["_QW_QQ_REEXEC"] = "1"
            os.execve(str(_RION_VENV_PY), [str(_RION_VENV_PY), *sys.argv], _env)

try:
    from sqlcipher3 import dbapi2 as sqlcipher  # type: ignore
except ImportError:
    sqlcipher = None  # type: ignore

try:
    from Crypto.Cipher import AES
except ImportError:
    AES = None  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qw_common  # noqa: E402

EXIT_SKIP = 3  # 本机暂无可用 QQ：跳过，不算失败

SQLITE_HEADER = b"SQLite format 3\x00"
QQNT_HEADER_SIZE = 1024
PAGE_SIZE = 4096
RESERVE_SIZE = 48  # SQLCipher 4 + HMAC_SHA1: 16B IV + 20B HMAC + 12B pad


def sanitize_filename(name: str, fallback: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (name or "").strip())
    cleaned = cleaned.strip(". ")
    if not cleaned:
        cleaned = fallback
    return cleaned[:60]


def find_qq_nt_db_dir() -> Path:
    candidates: list[tuple[float, Path]] = []
    mac_roots = [
        Path.home() / "Library" / "Containers" / "com.tencent.qq" / "Data" / "Library" / "Application Support" / "QQ",
        Path.home() / "Library" / "Application Support" / "QQ",
    ]
    for root in mac_roots:
        try:
            if not root.is_dir():
                continue
            for pattern in ("nt_qq*/nt_db/nt_msg.db", "*/nt_qq*/nt_db/nt_msg.db"):
                for db in root.glob(pattern):
                    try:
                        if db.is_file():
                            candidates.append((db.stat().st_mtime, db.parent))
                    except OSError:
                        continue
        except OSError:
            continue

    for root in [Path.home() / "Documents" / "Tencent Files"]:
        try:
            if not root.is_dir():
                continue
            for child in root.iterdir():
                try:
                    if not child.is_dir():
                        continue
                    db = child / "nt_qq" / "nt_db" / "nt_msg.db"
                    if db.is_file():
                        candidates.append((db.stat().st_mtime, db.parent))
                except OSError:
                    continue
        except OSError:
            continue

    if not candidates:
        raise FileNotFoundError("未找到本机 QQ NT 的 nt_msg.db 目录")
    candidates.sort(reverse=True)
    return candidates[0][1]


def read_first_page(db_path: Path) -> bytes:
    with db_path.open("rb") as f:
        f.seek(QQNT_HEADER_SIZE)
        return f.read(PAGE_SIZE)


def verify_raw_key_on_page1(raw_key: bytes, page1: bytes) -> bool:
    if AES is None or len(raw_key) != 32 or len(page1) < PAGE_SIZE or raw_key == b"\x00" * 32:
        return False
    iv = page1[PAGE_SIZE - RESERVE_SIZE : PAGE_SIZE - RESERVE_SIZE + 16]
    pt = AES.new(raw_key, AES.MODE_CBC, iv).decrypt(page1[16:32])
    return pt[0:2] == b"\x10\x00" and pt[5:8] == b"\x40\x20\x20"


def scan_keys_from_qq_memory(targets: dict[str, tuple[bytes, bytes]]) -> dict[str, str]:
    """Windows-only memory scan; on macOS returns {} cleanly (SIP boundary compliant)."""
    if not targets or sys.platform != "win32" or AES is None:
        return {}
    import ctypes.wintypes as wt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    PROCESS_VM_READ = 0x0010
    PROCESS_QUERY_INFORMATION = 0x0400
    MEM_COMMIT = 0x1000
    PAGE_READABLE = 0x02 | 0x04 | 0x20 | 0x40
    PAGE_GUARD = 0x100

    class MEMORY_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BaseAddress", ctypes.c_void_p),
            ("AllocationBase", ctypes.c_void_p),
            ("AllocationProtect", wt.DWORD),
            ("PartitionId", wt.WORD),
            ("RegionSize", ctypes.c_size_t),
            ("State", wt.DWORD),
            ("Protect", wt.DWORD),
            ("Type", wt.DWORD),
        ]

    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.VirtualQueryEx.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        ctypes.POINTER(MEMORY_BASIC_INFORMATION),
        ctypes.c_size_t,
    ]
    kernel32.VirtualQueryEx.restype = ctypes.c_size_t
    kernel32.ReadProcessMemory.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel32.ReadProcessMemory.restype = wt.BOOL
    kernel32.CloseHandle.argtypes = [wt.HANDLE]

    def read_mem(h, addr: int, size: int) -> bytes | None:
        buf = (ctypes.c_char * size)()
        nread = ctypes.c_size_t(0)
        if (
            kernel32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(nread))
            and nread.value == size
        ):
            return bytes(buf)
        return None

    out = subprocess.check_output(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            'Get-Process QQ,QQEX -ErrorAction SilentlyContinue | ForEach-Object { "$($_.WorkingSet64) $($_.Id)" }',
        ],
        text=True,
    )
    pids = []
    for ln in out.splitlines():
        parts = ln.strip().split()
        if len(parts) == 2:
            pids.append((int(parts[0]), int(parts[1])))
    pids.sort(reverse=True)

    found: dict[str, str] = {}
    remaining = dict(targets)

    for _, pid in pids:
        if not remaining:
            break
        h = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not h:
            continue
        try:
            regions: list[tuple[int, bytes]] = []
            salt_addrs: dict[str, list[int]] = {k: [] for k in remaining}
            addr = 0
            mbi = MEMORY_BASIC_INFORMATION()
            while addr < 0x7FFFFFFFFFFF:
                sz = kernel32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi))
                if not sz:
                    break
                base_addr = mbi.BaseAddress or 0
                reg_size = mbi.RegionSize
                next_addr = base_addr + reg_size
                if (
                    mbi.State == MEM_COMMIT
                    and (mbi.Protect & PAGE_READABLE)
                    and not (mbi.Protect & PAGE_GUARD)
                    and reg_size <= 64 * 1024 * 1024
                ):
                    data = read_mem(h, base_addr, reg_size)
                    if data:
                        regions.append((base_addr, data))
                        for name, (salt, _) in remaining.items():
                            idx = 0
                            while True:
                                pos = data.find(salt, idx)
                                if pos == -1:
                                    break
                                salt_addrs[name].append(base_addr + pos)
                                idx = pos + 16
                if next_addr <= addr:
                    break
                addr = next_addr

            for name in list(remaining.keys()):
                if not salt_addrs[name]:
                    continue
                _, page1 = remaining[name]
                ptr_hits: list[int] = []
                for sa in salt_addrs[name]:
                    ptr_bytes = struct.pack("<Q", sa)
                    for base_addr, data in regions:
                        idx = 0
                        while True:
                            pos = data.find(ptr_bytes, idx)
                            if pos == -1:
                                break
                            ptr_hits.append(base_addr + pos)
                            idx = pos + 8

                key_hex = None
                for hit in ptr_hits:
                    ctx_mem = read_mem(h, hit - 128, 384)
                    if not ctx_mem:
                        continue
                    ptrs = {
                        struct.unpack("<Q", ctx_mem[off : off + 8])[0]
                        for off in range(0, len(ctx_mem), 8)
                    }
                    ptrs = {p for p in ptrs if 0x10000 < p < 0x7FFFFFFFFFFF}
                    for p1 in ptrs:
                        m1 = read_mem(h, p1, 128)
                        if not m1:
                            continue
                        if verify_raw_key_on_page1(m1[:32], page1):
                            key_hex = m1[:32].hex()
                            break
                        for off2 in range(0, len(m1), 8):
                            p2 = struct.unpack("<Q", m1[off2 : off2 + 8])[0]
                            if 0x10000 < p2 < 0x7FFFFFFFFFFF:
                                m2 = read_mem(h, p2, 32)
                                if m2 and verify_raw_key_on_page1(m2, page1):
                                    key_hex = m2.hex()
                                    break
                        if key_hex:
                            break
                    if key_hex:
                        break
                if key_hex:
                    found[name] = key_hex
                    del remaining[name]
        finally:
            kernel32.CloseHandle(h)

    return found


def decrypt_qq_db(src_db: Path, raw_key_hex: str, dst_db: Path) -> None:
    if AES is None:
        raise RuntimeError("未安装 pycryptodome，请运行: pip3 install pycryptodome")
    raw_key = bytes.fromhex(raw_key_hex)
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_src = dst_db.with_suffix(".src.tmp")
    tmp_out = dst_db.with_suffix(".out.tmp")
    try:
        shutil.copy2(src_db, tmp_src)
        file_size = tmp_src.stat().st_size
        if file_size < QQNT_HEADER_SIZE + PAGE_SIZE:
            raise ValueError(f"数据库文件过小: {src_db}")
        payload_size = file_size - QQNT_HEADER_SIZE
        num_pages = payload_size // PAGE_SIZE

        with tmp_src.open("rb") as fin, tmp_out.open("wb") as fout:
            fin.seek(QQNT_HEADER_SIZE)
            for pno in range(num_pages):
                page = fin.read(PAGE_SIZE)
                if len(page) < PAGE_SIZE:
                    break
                iv = page[PAGE_SIZE - RESERVE_SIZE : PAGE_SIZE - RESERVE_SIZE + 16]
                cipher = AES.new(raw_key, AES.MODE_CBC, iv)
                if pno == 0:
                    dec = cipher.decrypt(page[16 : PAGE_SIZE - RESERVE_SIZE])
                    fout.write(SQLITE_HEADER + dec + b"\x00" * RESERVE_SIZE)
                else:
                    dec = cipher.decrypt(page[: PAGE_SIZE - RESERVE_SIZE])
                    fout.write(dec + b"\x00" * RESERVE_SIZE)

        con = sqlite3.connect(f"file:{tmp_out}?mode=ro", uri=True)
        try:
            con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        finally:
            con.close()

        shutil.copy2(tmp_out, dst_db)
    finally:
        for p in (tmp_src, tmp_out):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


def ensure_decrypted_dbs(nt_db_dir: Path, cache_root: Path, force_decrypt: bool = True) -> dict[str, Path]:
    keys_file = cache_root / "qq_keys.json"
    dec_dir = cache_root / "decrypted"
    cache_root.mkdir(parents=True, exist_ok=True)
    dec_dir.mkdir(parents=True, exist_ok=True)

    cached: dict[str, dict[str, str]] = {}
    if keys_file.is_file():
        try:
            cached = json.loads(keys_file.read_text(encoding="utf-8"))
        except Exception:
            cached = {}

    db_names = ["nt_msg.db", "profile_info.db", "group_info.db"]
    need_scan: dict[str, tuple[bytes, bytes]] = {}
    verified_keys: dict[str, str] = {}

    for name in db_names:
        p = nt_db_dir / name
        if not p.is_file():
            continue
        page1 = read_first_page(p)
        salt = page1[:16]
        rec = cached.get(name, {})
        if rec.get("salt") == salt.hex() and rec.get("raw_key"):
            if verify_raw_key_on_page1(bytes.fromhex(rec["raw_key"]), page1):
                verified_keys[name] = rec["raw_key"]
                continue
        need_scan[name] = (salt, page1)

    if need_scan:
        scanned = scan_keys_from_qq_memory(need_scan)
        for name, key_hex in scanned.items():
            verified_keys[name] = key_hex
            cached[name] = {"salt": need_scan[name][0].hex(), "raw_key": key_hex}
        keys_file.write_text(json.dumps(cached, ensure_ascii=False, indent=2), encoding="utf-8")

    out_paths: dict[str, Path] = {}
    for name, key_hex in verified_keys.items():
        dst = dec_dir / name
        if force_decrypt or not dst.is_file():
            decrypt_qq_db(nt_db_dir / name, key_hex, dst)
        out_paths[name] = dst

    return out_paths


# --- Lightweight zero-dependency Protobuf wire decoder for QQNT Element ---
def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    return val, pos


def _iter_pb_fields(buf: bytes):
    pos = 0
    n = len(buf)
    while pos < n:
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            v, pos = _read_varint(buf, pos)
            yield field_num, wire_type, v
        elif wire_type == 1:
            yield field_num, wire_type, buf[pos : pos + 8]
            pos += 8
        elif wire_type == 2:
            ln, pos = _read_varint(buf, pos)
            yield field_num, wire_type, buf[pos : pos + ln]
            pos += ln
        elif wire_type == 5:
            yield field_num, wire_type, buf[pos : pos + 4]
            pos += 4
        else:
            break


QQ_FACE_MAP: dict[int, str] = {
    0: "😮[惊讶]", 1: "😣[撇嘴]", 2: "😍[色]", 3: "😳[发呆]", 4: "😎[得意]",
    5: "😭[流泪]", 6: "😊[害羞]", 7: "🤐[闭嘴]", 8: "😴[睡]", 9: "😭[大哭]",
    10: "😅[尴尬]", 11: "😡[发怒]", 12: "😜[调皮]", 13: "😁[呲牙]", 14: "🙂[微笑]",
    15: "☹️[难过]", 16: "😎[酷]", 18: "😤[抓狂]", 19: "🤮[吐]", 20: "🤭[偷笑]",
    21: "🥰[可爱]", 22: "🙄[白眼]", 23: "😏[傲慢]", 24: "😋[饥饿]", 25: "😪[困]",
    26: "😱[惊恐]", 27: "😓[流汗]", 28: "😄[憨笑]", 29: "😌[悠闲]", 30: "💪[奋斗]",
    31: "🤬[咒骂]", 32: "❓[疑问]", 33: "🤫[嘘]", 34: "😵[晕]", 36: "💀[衰]",
    37: "💀[骷髅]", 38: "🔨[敲打]", 39: "👋[再见]", 49: "🤗[拥抱]", 53: "🎂[蛋糕]",
    56: "🔪[刀]", 59: "💩[便便]", 60: "☕[咖啡]", 63: "🌹[玫瑰]", 64: "🥀[凋谢]",
    66: "❤️[爱心]", 67: "💔[心碎]", 74: "☀️[太阳]", 75: "🌙[月亮]", 76: "👍[赞]",
    77: "👎[踩]", 78: "🤝[握手]", 79: "✌️[胜利]", 85: "😘[飞吻]", 89: "🍉[西瓜]",
    96: "😰[冷汗]", 97: "😅[擦汗]", 98: "🤏[抠鼻]", 99: "👏[鼓掌]", 100: "😳[糗大了]",
    101: "😈[坏笑]", 102: "😒[左哼哼]", 103: "😒[右哼哼]", 104: "🥱[哈欠]", 105: "😒[鄙视]",
    106: "🥺[委屈]", 107: "😢[快哭了]", 108: "😏[阴险]", 109: "😚[亲亲]", 110: "😨[吓]",
    111: "🥺[可怜]", 118: "🙏[抱拳]", 119: "🤙[勾引]", 120: "✊[拳头]", 123: "🙅[NO]",
    124: "👌[OK]", 137: "🧨[鞭炮]", 144: "🎉[喝彩]", 147: "🍭[棒棒糖]", 169: "⛵[小船]",
    171: "🍵[茶]", 172: "👁️[眨眼睛]", 173: "😭[泪奔]", 174: "🤷[无奈]", 175: "🥹[卖萌]",
    176: "🤓[小纠结]", 177: "🩸[喷血]", 178: "😏[斜眼笑]", 179: "🐶[doge]", 180: "😮[惊喜]",
    181: "😤[骚扰]", 182: "😂[笑哭]", 183: "😎[我最美]", 185: "🐑[羊驼]", 187: "👻[幽灵]",
    212: "😳[托腮]", 262: "🧠[脑阔疼]", 263: "😶[沧桑]", 264: "🤦[捂脸]", 265: "👀[辣眼睛]",
    266: "😮[哦哟]", 267: "🤯[头秃]", 268: "❓[问号脸]", 269: "👀[暗中观察]", 270: "🤡[emm]",
    271: "🍉[吃瓜]", 272: "😄[呵呵哒]", 273: "🍋[我酸了]", 277: "🐶[汪汪]", 278: "💦[汗]",
    281: "🫥[无眼笑]", 282: "🫡[敬礼]", 283: "😈[狂笑]", 284: "😶[面无表情]", 285: "🐟[摸鱼]",
    287: "👀[哦]", 289: "👀[睁眼]", 293: "🐟[摸锦鲤]", 294: "🤩[期待]", 295: "🧧[拿到红包]",
    297: "🙏[拜谢]", 298: "🧧[元宝]", 299: "🐮[牛啊]", 305: "😘[右亲亲]", 306: "🐮[牛气冲天]",
    307: "🐱[喵喵]", 311: "📣[打call]", 314: "🧐[仔细分析]", 315: "💪[加油]",
    317: "🙏[崇拜]", 318: "🫶[比心]", 319: "🎉[庆祝]", 324: "🍬[吃糖]",
    325: "😱[惊吓]", 326: "😤[生气]", 332: "🪧[举牌]", 333: "🎆[烟花]",
    337: "🌸[花朵脸]", 338: "🥳[我想开了]", 342: "🍋[酸Q]", 346: "👍[你真棒棒]",
    350: "🤗[贴贴]", 351: "🔨[敲敲]", 352: "🤨[咦]", 353: "🙏[拜托]",
    355: "✌️[耶]", 356: "🔥[666]", 357: "💔[裂开]",
}


def _clean_tag_val(v: str) -> str:
    return str(v or "").replace("|", "｜").replace("]", "］").replace("\n", " ").replace("\r", " ").strip()


def _summarize_media_content(text: str) -> str:
    s = re.sub(r"\[\[FACE\|[^\]]*name=([^|\]]+)[^\]]*\]\]", r"[\1]", text)
    s = re.sub(r"\[\[FACE\|[^\]]*\]\]", "[表情]", s)
    s = re.sub(r"\[\[IMG\|[^\]]*sticker=1[^\]]*\]\]", "[表情]", s)
    s = re.sub(r"\[\[IMG\|[^\]]*\]\]", "[图片]", s)
    s = re.sub(r"\[\[FILE\|name=([^|\]]+)[^\]]*\]\]", r"[文件: \1]", s)
    s = re.sub(r"\[\[VIDEO\|[^\]]*\]\]", "[视频]", s)
    return s.strip()[:120]


def load_qq_official_faces(cache_dir: Path) -> tuple[dict[int, str], dict[int, str]]:
    """读取 macOS QQ 官方 face_config.json 与 sysface_res 图标，确保每个系统表情名称和图标 100% 准确。"""
    names: dict[int, str] = {}
    uris: dict[int, str] = {}
    res_root = (
        Path.home()
        / "Library"
        / "Containers"
        / "com.tencent.qq"
        / "Data"
        / "Library"
        / "Application Support"
        / "QQ"
        / "global"
        / "nt_data"
        / "Emoji"
        / "emoji-resource"
    )
    cfg_path = res_root / "face_config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            for item in cfg.get("sysface") or []:
                sid = str(item.get("QSid") or "").strip()
                des = str(item.get("QDes") or "").strip().lstrip("/")
                if sid.isdigit() and des:
                    names[int(sid)] = des
        except Exception:
            pass

    face_cache = cache_dir / "qq_faces"
    face_cache.mkdir(parents=True, exist_ok=True)
    static_dir = res_root / "sysface_res" / "static"
    apng_dir = res_root / "sysface_res" / "apng"
    for src_dir in (static_dir, apng_dir):
        if not src_dir.is_dir():
            continue
        for p in src_dir.iterdir():
            if not p.is_file() or p.suffix.lower() != ".png":
                continue
            m = re.match(r"^s(\d+)\.png$", p.name, re.I)
            if not m:
                continue
            fid = int(m.group(1))
            if fid in uris:
                continue
            dst = face_cache / f"s{fid}.png"
            try:
                if not dst.is_file():
                    shutil.copy2(p, dst)
                uris[fid] = dst.as_uri()
            except Exception:
                pass
    return names, uris


def build_qq_media_ctx(nt_db_dir: Path | None) -> dict[str, Any]:
    """扫描 QQ nt_data 下的本地明文图片/表情/视频缩略图/文件索引及官方系统表情包（纯只读）。"""
    pic_idx: dict[str, Path] = {}
    vid_idx: dict[str, Path] = {}
    file_idx: dict[str, Path] = {}
    cache_dir = qw_common.vault_root() / ".data" / "media_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    face_names, face_uris = load_qq_official_faces(cache_dir)
    ctx: dict[str, Any] = {
        "pic": pic_idx,
        "vid": vid_idx,
        "file": file_idx,
        "cache_dir": cache_dir,
        "face_names": face_names,
        "face_uris": face_uris,
    }
    if not nt_db_dir:
        try:
            nt_db_dir = find_qq_nt_db_dir()
        except Exception:
            return ctx
    nt_data = nt_db_dir.parent / "nt_data"
    if not nt_data.is_dir():
        return ctx

    def _index_img_tree(base: Path) -> None:
        if not base.is_dir():
            return
        for p in base.rglob("*"):
            if not p.is_file() or p.name.startswith("."):
                continue
            ext = p.suffix.lower()
            if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"):
                continue
            stem = p.stem.lower()
            is_ori = "ori" in (part.lower() for part in p.parts)
            base_stem = re.sub(r"_(?:720|0|198|240|360|480|1080)$", "", stem)
            for k in (p.name.lower(), stem, base_stem):
                if k and (k not in pic_idx or is_ori):
                    pic_idx[k] = p

    _index_img_tree(nt_data / "Pic")
    _index_img_tree(nt_data / "Emoji")

    vid_dir = nt_data / "Video"
    if vid_dir.is_dir():
        for p in vid_dir.rglob("*"):
            if not p.is_file() or p.name.startswith("."):
                continue
            vid_idx[p.name.lower()] = p
            vid_idx[p.stem.lower()] = p

    for fdir in (nt_data / "File", nt_db_dir.parent.parent / "QQRecv"):
        if not fdir.is_dir():
            continue
        for p in fdir.rglob("*"):
            if p.is_file() and not p.name.startswith("."):
                file_idx[p.name.lower()] = p
    return ctx


def _cache_local_image(src: Path, cache_dir: Path) -> str:
    """将轻量图片/表情/视频缩略图复制到工作区 .data/media_cache 供 WKWebView 直接加载。"""
    try:
        if not src.is_file():
            return ""
        sz = src.stat().st_size
        if sz <= 0 or sz > 8 * 1024 * 1024:
            return ""
        ext = src.suffix.lower() or ".jpg"
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"):
            ext = ".jpg"
        h = hashlib.md5(f"{src.name}:{sz}".encode("utf-8")).hexdigest()[:16]
        dst = cache_dir / f"qq_{h}{ext}"
        if not dst.is_file():
            shutil.copy2(src, dst)
        return dst.as_uri()
    except Exception:
        return ""


def decode_qq_message_body(blob: Any, media_ctx: dict[str, Any] | None = None) -> str:
    if not blob:
        return ""
    raw = bytes(blob)
    parts: list[str] = []
    pic_idx = (media_ctx or {}).get("pic", {})
    vid_idx = (media_ctx or {}).get("vid", {})
    file_idx = (media_ctx or {}).get("file", {})
    cache_dir = (media_ctx or {}).get("cache_dir")
    face_names = (media_ctx or {}).get("face_names", {})
    face_uris = (media_ctx or {}).get("face_uris", {})
    try:
        for fnum, wtype, fval in _iter_pb_fields(raw):
            if fnum != 40800 or wtype != 2:
                continue
            etype = 0
            text = ""
            fname = ""
            fpath_raw = ""
            fsize = 0
            md5_str = ""
            vtext = ""
            fdesc = ""
            face_id = -1
            dur_sec = 0
            thumb_name = ""
            mf_name = ""
            mf_hash = ""
            for ef, ew, ev in _iter_pb_fields(fval):
                if ef == 45002 and ew == 0:
                    etype = int(ev)
                elif ef == 45101 and ew == 2:
                    text = ev.decode("utf-8", errors="replace")
                elif ef == 45402 and ew == 2:
                    fname = ev.decode("utf-8", errors="replace").strip()
                elif ef == 45403 and ew == 2:
                    fpath_raw = ev.decode("utf-8", errors="replace").strip()
                elif ef == 45405 and ew == 0:
                    fsize = int(ev)
                elif ef == 45410 and ew == 0:
                    dur_sec = int(ev)
                elif ef == 45422 and ew == 2:
                    thumb_name = ev.decode("utf-8", errors="replace").strip()
                elif ef == 45424 and ew == 2:
                    md5_str = ev.decode("utf-8", errors="replace").strip()
                elif ef == 45923 and ew == 2:
                    vtext = ev.decode("utf-8", errors="replace")
                elif ef == 45004 and ew == 2:
                    fdesc = ev.decode("utf-8", errors="replace").strip()
                elif ef == 47601 and ew == 0:
                    face_id = int(ev)
                elif ef == 80824 and ew == 2:
                    mf_hash = ev.decode("utf-8", errors="replace").strip()
                elif ef == 80900 and ew == 2:
                    mf_name = ev.decode("utf-8", errors="replace").strip()

            if etype == 1 and text:
                parts.append(text)
            elif etype == 2:
                cand: Path | None = None
                stem = Path(fname).stem.lower() if fname else ""
                for key in (fname.lower(), stem, md5_str.lower()):
                    if key and key in pic_idx:
                        cand = pic_idx[key]
                        break
                uri = _cache_local_image(cand, cache_dir) if (cand and cache_dir) else ""
                if uri:
                    is_stk = "1" if (cand and "emoji" in str(cand).lower()) else "0"
                    parts.append(f"[[IMG|src={uri}|name={_clean_tag_val(fname or cand.name)}|size={fsize}|sticker={is_stk}]]")
                else:
                    parts.append("[图片]")
            elif etype == 3:
                real_path = ""
                if fpath_raw:
                    p_clean = re.sub(r"^::NTOSFull::", "", fpath_raw).strip()
                    if p_clean and Path(p_clean).is_file():
                        real_path = p_clean
                if not real_path and fname and fname.lower() in file_idx:
                    real_path = str(file_idx[fname.lower()])
                if fname:
                    parts.append(f"[[FILE|name={_clean_tag_val(fname)}|size={fsize}|path={_clean_tag_val(real_path)}]]")
                else:
                    parts.append("[文件]")
            elif etype == 4:
                parts.append(f"[语音: {vtext}]" if vtext else "[语音]")
            elif etype == 5:
                t_cand = vid_idx.get(thumb_name.lower()) if thumb_name else None
                if not t_cand and fname:
                    t_cand = vid_idx.get(Path(fname).stem.lower() + "_0") or vid_idx.get(Path(fname).stem.lower())
                v_cand = vid_idx.get(fname.lower()) if fname else None
                t_uri = _cache_local_image(t_cand, cache_dir) if (t_cand and cache_dir) else ""
                v_path = str(v_cand) if (v_cand and v_cand.suffix.lower() in (".mp4", ".mov", ".mkv")) else ""
                parts.append(
                    f"[[VIDEO|name={_clean_tag_val(fname or '视频.mp4')}|size={fsize}|dur={dur_sec}|thumb={t_uri}|path={_clean_tag_val(v_path)}]]"
                )
            elif etype == 6:
                official_name = face_names.get(face_id) or (fdesc.lstrip("/") if fdesc else "")
                official_uri = face_uris.get(face_id, "")
                if official_uri:
                    parts.append(f"[[FACE|id={face_id}|name={_clean_tag_val(official_name or '表情')}|src={official_uri}]]")
                elif official_name:
                    parts.append(f"[{official_name}]")
                else:
                    parts.append("[表情]")
            elif etype == 11:
                cand = pic_idx.get(mf_hash.lower()) if mf_hash else None
                uri = _cache_local_image(cand, cache_dir) if (cand and cache_dir) else ""
                if uri:
                    parts.append(f"[[IMG|src={uri}|name={_clean_tag_val(mf_name or '表情')}|sticker=1]]")
                else:
                    parts.append(f"🎭{mf_name}" if mf_name else "🎭[商城表情]")
            elif etype == 7:
                continue
            elif etype == 9:
                parts.append("[红包]")
            elif etype == 10:
                parts.append("[卡片消息]")
            elif etype == 21:
                parts.append("[通话]")
            elif text:
                parts.append(text)
    except Exception:
        pass
    return "".join(parts).strip()


def load_qq_profiles(profile_db: Path | None) -> tuple[dict[str, str], dict[int, str]]:
    uid_names: dict[str, str] = {}
    qq_names: dict[int, str] = {}
    if not profile_db or not profile_db.is_file():
        return uid_names, qq_names
    con = sqlite3.connect(f"file:{profile_db}?mode=ro", uri=True)
    try:
        for uid, qq_num, nick, remark in con.execute(
            'SELECT "1000", "1002", "20002", "20009" FROM profile_info_v6'
        ):
            disp = (remark or "").strip() or (nick or "").strip()
            if not disp:
                continue
            if uid:
                uid_names[str(uid)] = disp
            if qq_num:
                try:
                    qq_names[int(qq_num)] = disp
                except Exception:
                    pass
    finally:
        con.close()
    return uid_names, qq_names


def load_qq_groups(group_db: Path | None) -> dict[str, str]:
    gnames: dict[str, str] = {}
    if not group_db or not group_db.is_file():
        return gnames
    con = sqlite3.connect(f"file:{group_db}?mode=ro", uri=True)
    try:
        for gnum, name, remark in con.execute('SELECT "60001", "60007", "60026" FROM group_list'):
            disp = (remark or "").strip() or (name or "").strip()
            if gnum and disp:
                gnames[str(gnum)] = disp
    finally:
        con.close()
    return gnames


def harvest_all_qq_avatars(
    con: Any,
    profile_db: Path | None,
    group_names: dict[str, str] | None = None,
    uid_names: dict[str, str] | None = None,
    qq_names: dict[int, str] | None = None,
    my_uin: int = 0,
) -> tuple[dict[str, str], dict[str, int]]:
    """
    全表聚合提取所有 QQ 群聊与私聊成员（含最新群名片、历史群名片、自设昵称、好友备注及 u_xxx UID 会话）的真实头像 URL。
    耗时 <0.1s，不受 --quick 增量会话数或 300 条导出窗口限制。
    返回 (avatar_map, uid_to_uin)。
    """
    av_map: dict[str, str] = {}
    uid_to_uin: dict[str, int] = {}
    u_names = uid_names or {}
    q_names = qq_names or {}
    skip_keys = {"", "群成员", "系统消息", "未知"}

    def _put(k: str | None, url: str) -> None:
        ks = str(k or "").strip()
        if not ks or ks in skip_keys or not url:
            return
        av_map[ks] = url

    # 1. profile_info.db: 仅在内存建立完整 uid -> uin 及 uid -> (remark, nick) 字典（不向 _avatars.json 倾倒未发言陌生人，避免 JSON 膨胀拖慢 IPC）
    prof_nicks: dict[str, tuple[str, str]] = {}
    if profile_db and profile_db.is_file():
        try:
            pcon = sqlite3.connect(f"file:{profile_db}?mode=ro", uri=True)
            try:
                for uid, qq_num, nick, remark in pcon.execute(
                    'SELECT "1000", "1002", "20002", "20009" FROM profile_info_v6'
                ):
                    uin_val = 0
                    if qq_num:
                        try:
                            uin_val = int(qq_num)
                        except Exception:
                            uin_val = 0
                    if uin_val > 10000 and uid:
                        s_uid = str(uid).strip()
                        if s_uid:
                            uid_to_uin[s_uid] = uin_val
                            prof_nicks[s_uid] = ((remark or "").strip(), (nick or "").strip())
            finally:
                pcon.close()
        except Exception:
            pass

    if my_uin and int(my_uin) > 10000:
        me_url = f"https://q1.qlogo.cn/g?b=qq&nk={int(my_uin)}&s=100"
        my_qq_nick = str(q_names.get(int(my_uin)) or "").strip()
        qw_common.register_owner_identity(qq_nick=my_qq_nick, qq_uin=str(int(my_uin)))
        _put("[QQ] 我", me_url)
        _put("我", me_url)
        if my_qq_nick:
            _put(f"[QQ] {my_qq_nick}", me_url)
            _put(my_qq_nick, me_url)
    owner_names = qw_common.owner_names_set()

    # 2. 从 nt_msg.db 全表补充 uid -> uin 映射，并仅为真实存在会话/发言的群成员与私聊好友写入紧凑映射
    if con is not None:
        try:
            for s_uid, max_uin in con.execute(
                'SELECT "40020", MAX("40033") FROM group_msg_table WHERE "40020" != "" AND "40033" > 10000 GROUP BY "40020"'
            ).fetchall():
                su = str(s_uid or "").strip()
                if su and max_uin and int(max_uin) > 10000:
                    uid_to_uin[su] = int(max_uin)
        except Exception:
            pass

        try:
            for s_uid, max_uin in con.execute(
                'SELECT "40020", MAX("40033") FROM c2c_msg_table WHERE "40020" != "" AND "40033" > 10000 GROUP BY "40020"'
            ).fetchall():
                su = str(s_uid or "").strip()
                if su and max_uin and int(max_uin) > 10000:
                    uid_to_uin[su] = int(max_uin)
            for p_uid, max_puin in con.execute(
                'SELECT "40021", MAX("40030") FROM c2c_msg_table WHERE "40021" != "" GROUP BY "40021"'
            ).fetchall():
                pu = str(p_uid or "").strip()
                uin_p = int(max_puin) if (max_puin and int(max_puin) > 10000) else uid_to_uin.get(pu, 0)
                if pu and uin_p > 10000:
                    uid_to_uin[pu] = uin_p
                    u_url = f"https://q1.qlogo.cn/g?b=qq&nk={uin_p}&s=100"
                    if not pu.isdigit():
                        _put(f"qq_c2c_{pu}", u_url)
                    rem, nk = prof_nicks.get(pu, ("", ""))
                    for cand in (u_names.get(pu), q_names.get(uin_p), rem, nk):
                        if cand and cand not in owner_names:
                            _put(cand, u_url)
        except Exception:
            pass

        try:
            # 先写历史出现过的全部群名片与昵称，再由按最新时间聚合的主名片覆盖同名冲突
            hist_rows = con.execute(
                """
                SELECT DISTINCT "40020", "40033", "40090", "40093"
                FROM group_msg_table
                WHERE "40090" != '' OR "40093" != '' OR "40033" > 10000
                """
            ).fetchall()
            for s_uid, s_num, card, nick_self in hist_rows:
                su = str(s_uid or "").strip()
                uin_v = int(s_num) if (s_num and int(s_num) > 10000) else uid_to_uin.get(su, 0)
                if uin_v <= 10000:
                    continue
                if my_uin and uin_v == int(my_uin):
                    continue
                u_url = f"https://q1.qlogo.cn/g?b=qq&nk={uin_v}&s=100"
                rem, nk = prof_nicks.get(su, ("", ""))
                for cand in (
                    (card or "").strip(),
                    (nick_self or "").strip(),
                    u_names.get(su),
                    q_names.get(uin_v),
                    rem,
                    nk,
                ):
                    if cand and cand not in owner_names:
                        _put(cand, u_url)

            latest_rows = con.execute(
                """
                SELECT "40020", MAX("40033"), MAX("40090"), MAX("40093")
                FROM group_msg_table
                GROUP BY COALESCE(NULLIF("40020", ''), CAST("40033" AS TEXT))
                """
            ).fetchall()
            for s_uid, s_num, l_card, l_nick in latest_rows:
                su = str(s_uid or "").strip()
                uin_v = int(s_num) if (s_num and int(s_num) > 10000) else uid_to_uin.get(su, 0)
                if uin_v <= 10000 or (my_uin and uin_v == int(my_uin)):
                    continue
                u_url = f"https://q1.qlogo.cn/g?b=qq&nk={uin_v}&s=100"
                rem, nk = prof_nicks.get(su, ("", ""))
                for cand in (
                    (l_card or "").strip(),
                    u_names.get(su),
                    q_names.get(uin_v),
                    rem,
                    nk,
                    (l_nick or "").strip(),
                ):
                    if cand and cand not in owner_names:
                        _put(cand, u_url)
        except Exception:
            pass

        try:
            c2c_rows = con.execute(
                """
                SELECT DISTINCT "40020", "40033", "40093"
                FROM c2c_msg_table
                WHERE "40093" != '' OR "40033" > 10000
                """
            ).fetchall()
            for s_uid, s_num, nick_self in c2c_rows:
                su = str(s_uid or "").strip()
                uin_v = int(s_num) if (s_num and int(s_num) > 10000) else uid_to_uin.get(su, 0)
                if uin_v <= 10000 or (my_uin and uin_v == int(my_uin)):
                    continue
                u_url = f"https://q1.qlogo.cn/g?b=qq&nk={uin_v}&s=100"
                if su and not su.isdigit():
                    _put(f"qq_c2c_{su}", u_url)
                rem, nk = prof_nicks.get(su, ("", ""))
                for cand in (u_names.get(su), q_names.get(uin_v), rem, nk, (nick_self or "").strip()):
                    if cand and cand not in owner_names:
                        _put(cand, u_url)
        except Exception:
            pass

    return av_map, uid_to_uin


def _read_pb_varint(buf: bytes, pos: int) -> tuple[int, int]:
    res, shift = 0, 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, pos
        shift += 7
    return res, pos


def _parse_pb_fields(buf: bytes) -> list[tuple[int, int, Any]]:
    out: list[tuple[int, int, Any]] = []
    pos, n = 0, len(buf)
    while pos < n:
        tag, pos = _read_pb_varint(buf, pos)
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            v, pos = _read_pb_varint(buf, pos)
            out.append((fn, wt, v))
        elif wt == 2:
            ln, pos = _read_pb_varint(buf, pos)
            out.append((fn, wt, buf[pos : pos + ln]))
            pos += ln
        elif wt == 1:
            out.append((fn, wt, buf[pos : pos + 8]))
            pos += 8
        elif wt == 5:
            out.append((fn, wt, buf[pos : pos + 4]))
            pos += 4
        else:
            break
    return out


def load_qq_unread_map(con: sqlite3.Connection) -> dict[str, int]:
    """从 nt_msg.db 的 recent_contact_v3_table 与 msg_unread_info_table 提取真实未读数。"""
    latest_seq: dict[str, int] = {}
    try:
        for ctype, peer_uid, seq in con.execute(
            'SELECT "40010", "40021", "40003" FROM recent_contact_v3_table WHERE "40021" != ""'
        ).fetchall():
            k = f"{int(ctype or 0)}_{str(peer_uid or '').strip()}"
            latest_seq[k] = max(latest_seq.get(k, 0), int(seq or 0))
    except Exception:
        pass

    unread_map: dict[str, int] = {}
    try:
        for k, blob in con.execute('SELECT "48901", "48902" FROM msg_unread_info_table').fetchall():
            if not k or not isinstance(blob, (bytes, bytearray)):
                continue
            read_seq = 0
            unread_items = 0
            c2c_flag = 0
            for _, wt, val in _parse_pb_fields(bytes(blob)):
                if wt != 2:
                    continue
                for sf, sw, sv in _parse_pb_fields(val):
                    if sf == 41002 and sw == 0:
                        read_seq = int(sv)
                    elif sf == 41024:
                        unread_items += 1
                    elif sf == 41012 and sw == 0:
                        c2c_flag = int(sv)
            diff = max(0, latest_seq.get(str(k), 0) - read_seq) if read_seq > 0 and str(k) in latest_seq else 0
            cnt = max(unread_items, diff, c2c_flag if str(k).startswith("1_") else 0)
            if cnt > 0:
                unread_map[str(k)] = cnt
    except Exception:
        pass
    return unread_map


def open_qq_db(db_path: Path, dbkey: str = ""):
    """打开明文或已剥离 1024B 头的加密 QQ NT SQLite 快照（严格只读，禁止自动 checkpoint 改写快照主库）。"""
    if dbkey and sqlcipher is not None:
        con = sqlcipher.connect(str(db_path))
        con.execute(f"PRAGMA key = '{dbkey}';")
        con.execute("PRAGMA cipher_page_size = 4096;")
        con.execute("PRAGMA kdf_iter = 4000;")
        con.execute("PRAGMA cipher_hmac_algorithm = HMAC_SHA1;")
        con.execute("PRAGMA cipher_kdf_algorithm = PBKDF2_HMAC_SHA512;")
        try:
            con.execute("PRAGMA query_only = ON;")
            con.execute("PRAGMA wal_autocheckpoint = 0;")
        except Exception:
            pass
        return con
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def sync_qq_to_archive(
    dec_dbs: dict[str, Path],
    export_root: Path,
    days: int = 60,
    max_sessions: int = 60,
    max_msgs_per_chat: int = 500,
    msg_dbkey: str = "",
    quick: bool = False,
) -> dict[str, Any]:
    msg_db = dec_dbs.get("nt_msg.db")
    if not msg_db or not msg_db.is_file():
        raise FileNotFoundError("未找到解密后的 nt_msg.db")

    uid_names, qq_names = load_qq_profiles(dec_dbs.get("profile_info.db"))
    group_names = load_qq_groups(dec_dbs.get("group_info.db"))
    media_ctx = build_qq_media_ctx(None)

    today_tag = dt.datetime.now().strftime("%Y%m%d")
    out_dir = export_root / f"聊天记录{today_tag}"
    (out_dir / "QQ单聊").mkdir(parents=True, exist_ok=True)
    (out_dir / "QQ群聊").mkdir(parents=True, exist_ok=True)
    qw_common.seed_today_archive_from_previous(export_root, out_dir)

    idx_path = out_dir / "_index.json"
    # 跨日或今日尚无 QQ 索引时，自动退回完整同步
    if quick:
        has_today_qq = False
        if idx_path.is_file():
            try:
                has_today_qq = any(str(r.get("user") or "").startswith("qq_") for r in json.loads(idx_path.read_text(encoding="utf-8")))
            except Exception:
                has_today_qq = False
        if not has_today_qq:
            quick = False
            max_sessions = max(max_sessions, 80)
            max_msgs_per_chat = max(max_msgs_per_chat, 1000)

    cutoff_ts = int((dt.datetime.now() - dt.timedelta(days=days)).timestamp()) if days > 0 else 0

    con = open_qq_db(msg_db, msg_dbkey)
    qq_unread_map = load_qq_unread_map(con)
    # 识别本机 QQ 主账号 UIN / UID，确保群聊内任何群名片都能准确标记为本人消息
    my_uin = 0
    my_uid = ""
    try:
        kf = qw_common.private_dir("qq", "QuadrantQQSync", ("qq_keys.json",)) / "qq_dbkey.json"
        if kf.is_file():
            my_uin = int(json.loads(kf.read_text(encoding="utf-8")).get("uin") or 0)
        if my_uin:
            r_me = con.execute('SELECT "40020" FROM c2c_msg_table WHERE "40033" = ? AND "40020" != "" LIMIT 1', (my_uin,)).fetchone()
            if not r_me:
                r_me = con.execute('SELECT "40020" FROM group_msg_table WHERE "40033" = ? AND "40020" != "" LIMIT 1', (my_uin,)).fetchone()
            if r_me:
                my_uid = str(r_me[0] or "").strip()
    except Exception:
        pass
    qq_index_rows: list[dict[str, Any]] = []
    qq_avatar_map: dict[str, str] = {}
    exported_msgs = 0
    skipped_unchanged = 0

    prev_qq_by_user: dict[str, dict[str, Any]] = {}
    if idx_path.is_file():
        try:
            for r in json.loads(idx_path.read_text(encoding="utf-8")):
                u = str(r.get("user") or "")
                if u.startswith("qq_"):
                    prev_qq_by_user[u] = r
        except Exception:
            prev_qq_by_user = {}

    ex_keys: set[str] = set()
    ex_titles: set[str] = set()
    try:
        import task_manager
        ex_keys, ex_titles = task_manager.get_sync_excluded_sets()
    except Exception:
        pass

    try:
        # Precompute true all-time SQLite message counts (without cutoff_ts truncation!)
        c2c_all_counts: dict[str, int] = {}
        try:
            for puid_k, cnt_all in con.execute('SELECT "40021", COUNT(*) FROM c2c_msg_table GROUP BY "40021"').fetchall():
                if puid_k:
                    c2c_all_counts[str(puid_k)] = int(cnt_all or 0)
        except Exception:
            pass
        grp_all_counts: dict[str, int] = {}
        try:
            for gid_k, cnt_all in con.execute(
                'SELECT COALESCE(NULLIF("40021", \'\'), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) AS gid, COUNT(*) FROM group_msg_table GROUP BY gid'
            ).fetchall():
                if gid_k:
                    grp_all_counts[str(gid_k)] = int(cnt_all or 0)
        except Exception:
            pass

        # 1. C2C (private chats) — max_sessions <= 0 表示无上限，全覆盖时间窗内全部活跃私聊
        c2c_sql = """
            SELECT "40021", "40030", MAX("40050") AS last_t, COUNT(*) AS cnt
            FROM c2c_msg_table
            WHERE "40050" >= ?
            GROUP BY "40021"
            ORDER BY last_t DESC
        """
        c2c_params: tuple[Any, ...] = (cutoff_ts,)
        if max_sessions > 0:
            c2c_sql += " LIMIT ?"
            c2c_params = (cutoff_ts, max_sessions)
        c2c_peers = con.execute(c2c_sql, c2c_params).fetchall()

        used_files: set[str] = set()
        total_qq_est = max(1, len(c2c_peers))
        for c_idx, (peer_uid, peer_num, last_t, _) in enumerate(c2c_peers, 1):
            if c_idx == 1 or c_idx % 12 == 0 or c_idx == total_qq_est:
                pct_q = min(48, max(5, int(c_idx * 45 / total_qq_est)))
                print(f"SYNC_PROGRESS: {pct_q} 正在增量扫描 QQ 私聊 {c_idx}/{total_qq_est}（已跳过未变更 {skipped_unchanged}）", file=sys.stderr, flush=True)
            if not peer_uid:
                continue
            peer_name = uid_names.get(str(peer_uid)) or (qq_names.get(int(peer_num)) if peer_num else None) or str(peer_num or peer_uid)
            title = f"[QQ] {peer_name}"
            if (f"qq_c2c_{peer_num}" in ex_keys) or (f"qq_c2c_{peer_uid}" in ex_keys) or (peer_name in ex_titles) or (title in ex_titles):
                continue
            h = hashlib.md5(str(peer_uid).encode("utf-8")).hexdigest()[:6]
            c2c_user_key = f"qq_c2c_{peer_num or h}"
            real_c2c_total_pre = c2c_all_counts.get(str(peer_uid), 0)
            prev_c2c = prev_qq_by_user.get(c2c_user_key)
            prev_c2c_target = min(real_c2c_total_pre, max_msgs_per_chat)
            prev_c2c_cov = int(prev_c2c.get("fetch_cap") or 0) if prev_c2c else 0
            prev_c2c_exp = int(prev_c2c.get("exported_count") or 0) if prev_c2c else 0
            c2c_cap_ok = bool(
                quick
                or (prev_c2c_cov >= max_msgs_per_chat)
                or (prev_c2c_target > 0 and prev_c2c_exp >= max(1, int(prev_c2c_target * 0.65)))
            )
            if (
                prev_c2c
                and prev_c2c.get("file")
                and (out_dir / str(prev_c2c["file"])).is_file()
                and int(prev_c2c.get("last") or 0) >= int(last_t or 0)
                and int(prev_c2c.get("total_count") or prev_c2c.get("count") or 0) == real_c2c_total_pre
                and prev_c2c_exp > 0
                and c2c_cap_ok
            ):
                reused = dict(prev_c2c)
                reused["title"] = title
                reused["unread"] = qq_unread_map.get(f"1_{peer_uid}", reused.get("unread", 0))
                used_files.add(str(reused["file"]).lower())
                qq_index_rows.append(reused)
                skipped_unchanged += 1
                continue

            rows = con.execute(
                """
                SELECT "40020", "40033", "40050", "40093", "40800"
                FROM c2c_msg_table
                WHERE "40021" = ? AND "40050" >= ?
                ORDER BY "40050" DESC, "40001" DESC
                LIMIT ?
                """,
                (peer_uid, cutoff_ts, max_msgs_per_chat),
            ).fetchall()
            if not rows:
                continue
            rows.reverse()

            safe = sanitize_filename(peer_name, h)
            rel_file = f"QQ单聊/{safe}.md"
            if rel_file.lower() in used_files:
                rel_file = f"QQ单聊/{safe}_{h}.md"
            used_files.add(rel_file.lower())

            lines = [f"# {title}", "", "---", ""]
            first_ts = 0
            last_msg_ts = 0
            msg_count = 0
            last_summary = ""
            for s_uid, s_num, ts, nick_self, body in rows:
                content = decode_qq_message_body(body, media_ctx)
                if not content:
                    continue
                is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                sender = (
                    "我" if is_me else (
                        uid_names.get(str(s_uid))
                        or (qq_names.get(int(s_num)) if s_num else None)
                        or (nick_self or "").strip()
                        or str(s_num or s_uid or "未知")
                    )
                )
                if s_num and int(s_num) > 10000 and sender and not is_me:
                    qq_avatar_map[sender] = f"https://q1.qlogo.cn/g?b=qq&nk={int(s_num)}&s=100"
                ct = int(ts or 0)
                t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "1970-01-01 00:00:00"
                lines.append(f"**[{t_str}] {sender}**: {content}")
                if not first_ts:
                    first_ts = ct
                last_msg_ts = ct
                last_summary = _summarize_media_content(content)
                msg_count += 1

            if msg_count == 0:
                continue
            (out_dir / rel_file).write_text("\n".join(lines) + "\n", encoding="utf-8")
            if prev_c2c and prev_c2c.get("file") and str(prev_c2c["file"]) != rel_file:
                old_cp = out_dir / str(prev_c2c["file"])
                try:
                    if old_cp.is_file() and str(prev_c2c["file"]).lower() not in used_files:
                        old_cp.unlink()
                except Exception:
                    pass
            exported_msgs += msg_count
            if peer_num and int(peer_num) > 10000:
                av_u = f"https://q1.qlogo.cn/g?b=qq&nk={int(peer_num)}&s=100"
                qq_avatar_map[f"qq_c2c_{peer_num}"] = av_u
                qq_avatar_map[title] = av_u
                clean_c2c = title[5:].strip() if title.startswith("[QQ] ") else title
                if clean_c2c:
                    qq_avatar_map[clean_c2c] = av_u
            real_c2c_total = max(c2c_all_counts.get(str(peer_uid), 0), msg_count)
            qq_index_rows.append(
                {
                    "user": f"qq_c2c_{peer_num or h}",
                    "cat": "单聊",
                    "title": title,
                    "file": rel_file,
                    "count": real_c2c_total,
                    "total_count": real_c2c_total,
                    "exported_count": msg_count,
                    "fetch_cap": max_msgs_per_chat,
                    "unread": qq_unread_map.get(f"1_{peer_uid}", 0),
                    "first": first_ts,
                    "last": last_msg_ts or int(last_t or 0),
                    "summary": last_summary,
                }
            )

        # 2. Group chats — max_sessions <= 0 表示无上限，全覆盖时间窗内全部活跃群聊
        grp_sql = """
            SELECT COALESCE(NULLIF("40021", ''), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) AS gid,
                   MAX("40050") AS last_t, COUNT(*) AS cnt
            FROM group_msg_table
            WHERE "40050" >= ?
            GROUP BY gid
            ORDER BY last_t DESC
        """
        grp_params: tuple[Any, ...] = (cutoff_ts,)
        if max_sessions > 0:
            grp_sql += " LIMIT ?"
            grp_params = (cutoff_ts, max_sessions)
        grp_peers = con.execute(grp_sql, grp_params).fetchall()

        total_grp_est = max(1, len(grp_peers))
        for g_idx, (gid, last_t, _) in enumerate(grp_peers, 1):
            if g_idx == 1 or g_idx % 8 == 0 or g_idx == total_grp_est:
                pct_q = min(98, 50 + int(g_idx * 48 / total_grp_est))
                print(f"SYNC_PROGRESS: {pct_q} 正在增量扫描 QQ 群聊 {g_idx}/{total_grp_est}（已跳过未变更 {skipped_unchanged}）", file=sys.stderr, flush=True)
            if not gid:
                continue
            gname_pre = group_names.get(str(gid)) or f"QQ群_{gid}"
            if (f"qq_grp_{gid}" in ex_keys) or (gname_pre in ex_titles) or (f"[QQ] {gname_pre}" in ex_titles):
                continue
            grp_user_key = f"qq_grp_{gid}"
            real_grp_total_pre = grp_all_counts.get(str(gid), 0)
            prev_grp = prev_qq_by_user.get(grp_user_key)
            prev_grp_target = min(real_grp_total_pre, max_msgs_per_chat)
            prev_grp_cov = int(prev_grp.get("fetch_cap") or 0) if prev_grp else 0
            prev_grp_exp = int(prev_grp.get("exported_count") or 0) if prev_grp else 0
            grp_cap_ok = bool(
                quick
                or (prev_grp_cov >= max_msgs_per_chat)
                or (prev_grp_target > 0 and prev_grp_exp >= max(1, int(prev_grp_target * 0.65)))
            )
            if (
                prev_grp
                and prev_grp.get("file")
                and (out_dir / str(prev_grp["file"])).is_file()
                and int(prev_grp.get("last") or 0) >= int(last_t or 0)
                and int(prev_grp.get("total_count") or prev_grp.get("count") or 0) == real_grp_total_pre
                and prev_grp_exp > 0
                and grp_cap_ok
            ):
                reused = dict(prev_grp)
                reused["title"] = f"[QQ] {gname_pre}"
                reused["unread"] = qq_unread_map.get(f"2_{gid}", reused.get("unread", 0))
                used_files.add(str(reused["file"]).lower())
                qq_index_rows.append(reused)
                skipped_unchanged += 1
                continue
            rows = con.execute(
                """
                SELECT "40020", "40033", "40050", "40090", "40093", "40800"
                FROM group_msg_table
                WHERE COALESCE(NULLIF("40021", ''), CAST("40027" AS TEXT), CAST("40030" AS TEXT)) = ?
                  AND "40050" >= ?
                ORDER BY "40050" DESC, "40001" DESC
                LIMIT ?
                """,
                (gid, cutoff_ts, max_msgs_per_chat),
            ).fetchall()
            if not rows:
                continue
            rows.reverse()

            gname = group_names.get(str(gid)) or f"QQ群_{gid}"
            title = f"[QQ] {gname}"
            h = hashlib.md5(str(gid).encode("utf-8")).hexdigest()[:6]
            safe = sanitize_filename(gname, h)
            rel_file = f"QQ群聊/{safe}.md"
            if rel_file.lower() in used_files:
                rel_file = f"QQ群聊/{safe}_{h}.md"
            used_files.add(rel_file.lower())

            lines = [f"# {title}", "", "---", ""]
            first_ts = 0
            last_msg_ts = 0
            msg_count = 0
            last_summary = ""
            for s_uid, s_num, ts, card, nick_self, body in rows:
                content = decode_qq_message_body(body, media_ctx)
                if not content:
                    continue
                is_me = (my_uin and s_num and int(s_num) == my_uin) or (my_uid and str(s_uid or "") == my_uid)
                sender = (
                    "我" if is_me else (
                        (card or "").strip()
                        or uid_names.get(str(s_uid))
                        or (qq_names.get(int(s_num)) if s_num else None)
                        or (nick_self or "").strip()
                        or str(s_num or s_uid or "群成员")
                    )
                )
                if s_num and int(s_num) > 10000 and sender and not is_me:
                    qq_avatar_map[sender] = f"https://q1.qlogo.cn/g?b=qq&nk={int(s_num)}&s=100"
                ct = int(ts or 0)
                t_str = dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M:%S") if ct > 0 else "1970-01-01 00:00:00"
                lines.append(f"**[{t_str}] {sender}**: {content}")
                if not first_ts:
                    first_ts = ct
                last_msg_ts = ct
                last_summary = _summarize_media_content(content)
                msg_count += 1

            if msg_count == 0:
                continue
            (out_dir / rel_file).write_text("\n".join(lines) + "\n", encoding="utf-8")
            # 群改名后清理当天目录里的旧文件名孤儿文件
            if prev_grp and prev_grp.get("file") and str(prev_grp["file"]) != rel_file:
                old_gp = out_dir / str(prev_grp["file"])
                try:
                    if old_gp.is_file() and str(prev_grp["file"]).lower() not in used_files:
                        old_gp.unlink()
                except Exception:
                    pass
            exported_msgs += msg_count
            if gid and str(gid).isdigit():
                gav_u = f"https://p.qlogo.cn/gh/{gid}/{gid}/100/"
                qq_avatar_map[f"qq_grp_{gid}"] = gav_u
                qq_avatar_map[title] = gav_u
            real_grp_total = max(grp_all_counts.get(str(gid), 0), msg_count)
            qq_index_rows.append(
                {
                    "user": f"qq_grp_{gid}",
                    "cat": "群聊",
                    "title": title,
                    "file": rel_file,
                    "count": real_grp_total,
                    "total_count": real_grp_total,
                    "exported_count": msg_count,
                    "fetch_cap": max_msgs_per_chat,
                    "unread": qq_unread_map.get(f"2_{gid}", 0),
                    "first": first_ts,
                    "last": last_msg_ts or int(last_t or 0),
                    "summary": last_summary,
                }
            )

        # 全表聚合所有 QQ 群成员（最新+历史群名片）与私聊头像，确保 --quick 模式下也绝不遗漏任何群友头像
        try:
            full_qq_avs, _ = harvest_all_qq_avatars(
                con=con,
                profile_db=dec_dbs.get("profile_info.db"),
                group_names=group_names,
                uid_names=uid_names,
                qq_names=qq_names,
                my_uin=my_uin,
            )
            full_qq_avs.update(qq_avatar_map)
            qq_avatar_map = full_qq_avs
        except Exception:
            pass
    finally:
        con.close()

    # Merge into existing _index.json (preserve all non-QQ / WeChat entries, and in --quick preserve untouched QQ entries!)
    idx_path = out_dir / "_index.json"
    new_qq_users = {str(r.get("user") or "") for r in qq_index_rows}
    existing_rows: list[dict[str, Any]] = []
    if idx_path.is_file():
        try:
            for r in json.loads(idx_path.read_text(encoding="utf-8")):
                u = str(r.get("user") or "")
                if not u.startswith("qq_"):
                    existing_rows.append(r)
                elif quick and u not in new_qq_users:
                    # 同步更新未重新导出会话的未读红点
                    if u.startswith("qq_grp_"):
                        gid = u.replace("qq_grp_", "")
                        r["unread"] = qq_unread_map.get(f"2_{gid}", 0)
                    elif u.startswith("qq_c2c_"):
                        pnum = u.replace("qq_c2c_", "")
                        r["unread"] = qq_unread_map.get(f"1_{pnum}", r.get("unread", 0))
                    existing_rows.append(r)
        except Exception:
            existing_rows = []

    merged = existing_rows + qq_index_rows
    merged.sort(key=lambda r: int(r.get("last") or 0), reverse=True)
    tmp_idx = out_dir / f"._index.qq.{os.getpid()}.tmp"
    tmp_idx.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_idx, idx_path)

    # 原子合并 QQ 群与好友/群成员真实头像 URL 到统一头像映射表（保留所有微信本地头像，绝不产生空文件竞态）
    try:
        qw_common.merge_avatars_map(qq_avatar_map, prefer_new=False)
    except Exception:
        pass

    return {
        "ok": True,
        "output_dir": str(out_dir),
        "qq_chat_count": len(qq_index_rows),
        "qq_written_chats": len(qq_index_rows) - skipped_unchanged,
        "qq_skipped_unchanged": skipped_unchanged,
        "qq_message_count": exported_msgs,
        "total_merged_chats": len(merged),
        "days": days,
    }


def load_mac_dbkey(cache: Path) -> str:
    kf = cache / "qq_dbkey.json"
    if not kf.is_file():
        return ""
    try:
        d = json.loads(kf.read_text(encoding="utf-8"))
        return str(d.get("dbkey") or "").strip()
    except Exception:
        return ""


def decrypt_db_via_sqlcipher(src_db: Path, dbkey: str, dst_db: Path) -> bool:
    """用 sqlcipher3 从 1024 字节头后的快照导出明文 SQLite（纯本地只读，不修改原文件）。"""
    if sqlcipher is None or not dbkey or not src_db.is_file():
        return False
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        stripped = Path(td) / f"{src_db.stem}_stripped.db"
        with src_db.open("rb") as fin, stripped.open("wb") as fout:
            fin.seek(QQNT_HEADER_SIZE)
            shutil.copyfileobj(fin, fout, 1024 * 1024)
        tmp_out = dst_db.with_suffix(".plain.tmp")
        if tmp_out.exists():
            tmp_out.unlink()
        try:
            conn = sqlcipher.connect(str(stripped))
            conn.execute(f"PRAGMA key = '{dbkey}';")
            conn.execute("PRAGMA cipher_page_size = 4096;")
            conn.execute("PRAGMA kdf_iter = 4000;")
            conn.execute("PRAGMA cipher_hmac_algorithm = HMAC_SHA1;")
            conn.execute("PRAGMA cipher_kdf_algorithm = PBKDF2_HMAC_SHA512;")
            # Verify readable
            conn.execute("SELECT count(*) FROM sqlite_master;").fetchone()
            conn.execute(f"ATTACH DATABASE '{str(tmp_out)}' AS plaintext KEY '';")
            conn.execute("SELECT sqlcipher_export('plaintext');")
            conn.execute("DETACH DATABASE plaintext;")
            conn.close()
            if dst_db.exists():
                dst_db.unlink()
            tmp_out.replace(dst_db)
            return True
        except Exception:
            if tmp_out.exists():
                try:
                    tmp_out.unlink()
                except OSError:
                    pass
            return False


def prepare_qq_msg_snapshot(src_msg: Path, force_full: bool = False) -> Path:
    """
    Maintain ONE reusable stripped snapshot of QQ's nt_msg.db in a fixed temp folder
    ($TMPDIR/qw_qq_msg_snapshot/nt_msg.db), protected by flock.
    Low-wear WAL-split design:
      - Separate src_main (nt_msg.db ~900MB) signature from src_wal (nt_msg.db-wal ~1-5MB).
      - If src_main is unchanged AND our stripped snapshot main file is untouched:
          * If src_wal is also unchanged -> 0 bytes written, return immediately.
          * If only src_wal changed -> copy ONLY the tiny -wal file and unlink stale -shm
            (cuts SSD writes by ~400x: ~2MB instead of ~900MB!).
      - Re-copy the full 900MB main DB only when QQ itself checkpoints nt_msg.db or force_full=True.
    """
    import fcntl

    snap_dir = Path(tempfile.gettempdir()) / "qw_qq_msg_snapshot"
    snap_dir.mkdir(parents=True, exist_ok=True)
    lock_file = snap_dir / ".lock"
    meta_file = snap_dir / ".meta.json"
    stripped_msg = snap_dir / "nt_msg.db"
    dst_wal = snap_dir / "nt_msg.db-wal"
    dst_shm = snap_dir / "nt_msg.db-shm"
    nt_dir = src_msg.parent

    with lock_file.open("a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            st = src_msg.stat()
            src_main = {"mtime": round(st.st_mtime, 3), "size": st.st_size}
            wal = nt_dir / "nt_msg.db-wal"
            wal_st = wal.stat() if wal.is_file() else None
            src_wal = {
                "mtime": round(wal_st.st_mtime, 3) if wal_st else 0,
                "size": wal_st.st_size if wal_st else 0,
            }

            prev: dict[str, Any] = {}
            if not force_full and stripped_msg.is_file() and meta_file.is_file():
                try:
                    prev = json.loads(meta_file.read_text(encoding="utf-8"))
                except Exception:
                    prev = {}

            snap_intact = False
            if not force_full and stripped_msg.is_file() and prev.get("src_main") == src_main:
                try:
                    snap_st = stripped_msg.stat()
                    cur_snap_main = {"mtime": round(snap_st.st_mtime, 3), "size": snap_st.st_size}
                    if prev.get("snap_main") == cur_snap_main:
                        snap_intact = True
                except OSError:
                    snap_intact = False

            if snap_intact:
                if prev.get("src_wal") == src_wal:
                    return stripped_msg
                # Only WAL changed: copy ONLY tiny nt_msg.db-wal, drop stale -shm so SQLite rebuilds index cleanly
                if wal.is_file():
                    shutil.copy2(wal, dst_wal)
                elif dst_wal.exists():
                    try:
                        dst_wal.unlink()
                    except OSError:
                        pass
                if dst_shm.exists():
                    try:
                        dst_shm.unlink()
                    except OSError:
                        pass
                prev["src_wal"] = src_wal
                prev["last_mode"] = "wal_only"
                meta_file.write_text(json.dumps(prev), encoding="utf-8")
                return stripped_msg

            # Full refresh (first time, QQ checkpointed main DB, or force_full fallback)
            with src_msg.open("rb") as fin, stripped_msg.open("wb") as fout:
                fin.seek(QQNT_HEADER_SIZE)
                shutil.copyfileobj(fin, fout, 4 * 1024 * 1024)
            if wal.is_file():
                shutil.copy2(wal, dst_wal)
            elif dst_wal.exists():
                try:
                    dst_wal.unlink()
                except OSError:
                    pass
            if dst_shm.exists():
                try:
                    dst_shm.unlink()
                except OSError:
                    pass
            snap_st = stripped_msg.stat()
            meta = {
                "src_main": src_main,
                "snap_main": {"mtime": round(snap_st.st_mtime, 3), "size": snap_st.st_size},
                "src_wal": src_wal,
                "last_mode": "full",
            }
            meta_file.write_text(json.dumps(meta), encoding="utf-8")
            return stripped_msg
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def main() -> None:
    parser = argparse.ArgumentParser(description="无感解密 QQ NT 并同步合并到四象限工作台")
    parser.add_argument("--export-root", default=str(qw_common.default_export_root()))
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--max-sessions", type=int, default=0, help="最多同步多少个会话（0=无上限，全覆盖时间窗内全部活跃群聊与私聊）")
    parser.add_argument("--max-msgs", type=int, default=2000)
    parser.add_argument("--skip-decrypt", action="store_true", help="跳过重新解密，直接使用已有明文快照")
    parser.add_argument("--quick", action="store_true", help="全覆盖脏检查增量快刷（WAL 拆分 + 未变更 0 写盘）")
    args = parser.parse_args()

    cache = qw_common.private_dir("qq", "QuadrantQQSync", ("qq_keys.json",))
    pre_dec_msg = cache / "decrypted" / "nt_msg.db"
    if args.skip_decrypt and pre_dec_msg.is_file():
        dec_dbs = {
            name: cache / "decrypted" / name
            for name in ("nt_msg.db", "profile_info.db", "group_info.db")
            if (cache / "decrypted" / name).is_file()
        }
        res = sync_qq_to_archive(
            dec_dbs,
            Path(args.export_root),
            days=args.days,
            max_sessions=args.max_sessions,
            max_msgs_per_chat=args.max_msgs,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    try:
        nt_dir = find_qq_nt_db_dir()
    except FileNotFoundError as ex:
        print(json.dumps({"ok": False, "skipped": "qq-not-installed", "reason": str(ex)}, ensure_ascii=False))
        sys.exit(EXIT_SKIP)

    # macOS 优先通道：直连临时剥离 1024B 头快照 + WAL/SHM，免全库导出，2~3 秒实时读取最新消息！
    mac_dbkey = load_mac_dbkey(cache)
    if mac_dbkey and sqlcipher is not None:
        src_msg = nt_dir / "nt_msg.db"
        if not src_msg.is_file():
            print(json.dumps({"ok": False, "skipped": "qq-no-msg-db"}, ensure_ascii=False))
            sys.exit(EXIT_SKIP)
        # 轻量元数据表（profile_info / group_info）仅在不存在或超过 6 小时时刷新明文缓存
        dec_meta: dict[str, Path] = {}
        now_ts = time.time()
        for mname in ("profile_info.db", "group_info.db"):
            msrc = nt_dir / mname
            mdst = cache / "decrypted" / mname
            if mdst.is_file() and (now_ts - mdst.stat().st_mtime) < 21600:
                dec_meta[mname] = mdst
            elif msrc.is_file() and decrypt_db_via_sqlcipher(msrc, mac_dbkey, mdst):
                dec_meta[mname] = mdst
            elif mdst.is_file():
                dec_meta[mname] = mdst

        stripped_msg = prepare_qq_msg_snapshot(src_msg)
        dec_meta["nt_msg.db"] = stripped_msg
        eff_max_sessions = args.max_sessions
        eff_max_msgs = min(args.max_msgs, 500) if args.quick else args.max_msgs
        try:
            res = sync_qq_to_archive(
                dec_meta,
                Path(args.export_root),
                days=args.days,
                max_sessions=eff_max_sessions,
                max_msgs_per_chat=eff_max_msgs,
                msg_dbkey=mac_dbkey,
                quick=args.quick,
            )
        except Exception as exc_wal:
            # 若恰好撞上 QQ checkpoint 导致 WAL 与主库快照帧错位，自动回退一次全量主库快照
            print(f"SYNC_PROGRESS: 8 检测到 QQ 数据库落盘冲突（{type(exc_wal).__name__}），自动切换全量快照重试...", file=sys.stderr, flush=True)
            stripped_msg = prepare_qq_msg_snapshot(src_msg, force_full=True)
            dec_meta["nt_msg.db"] = stripped_msg
            res = sync_qq_to_archive(
                dec_meta,
                Path(args.export_root),
                days=args.days,
                max_sessions=eff_max_sessions,
                max_msgs_per_chat=eff_max_msgs,
                msg_dbkey=mac_dbkey,
                quick=args.quick,
            )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if AES is not None:
        dec_dbs = ensure_decrypted_dbs(nt_dir, cache, force_decrypt=True)
    else:
        print(json.dumps({"ok": False, "skipped": "qq-missing-crypto", "reason": "未找到可用的 QQ 密钥或 sqlcipher3/pycryptodome，本次跳过 QQ"}, ensure_ascii=False))
        sys.exit(EXIT_SKIP)
    if "nt_msg.db" not in dec_dbs:
        print(json.dumps({"ok": False, "skipped": "qq-no-cached-key", "reason": "未找到匹配的 QQ 缓存密钥（~/.quadrant_workbench/qq/qq_dbkey.json），本次跳过 QQ"}, ensure_ascii=False))
        sys.exit(EXIT_SKIP)
    res = sync_qq_to_archive(
        dec_dbs,
        Path(args.export_root),
        days=args.days,
        max_sessions=args.max_sessions,
        max_msgs_per_chat=args.max_msgs,
        quick=args.quick,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
