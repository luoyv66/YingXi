#!/usr/bin/env python3
"""
Read-only WeChat built-in emoji extractor.
Parses /Applications/WeChat.app/Contents/Resources/emoji.rcc (Qt RCC v3) once,
extracts official PNG assets to vaults/四象限工作台/.data/wx_emoji/,
and writes _wx_emoji_map.json mapping "[微笑]", "[捂脸]", "/::)", etc. -> file:// URI.
"""

from __future__ import annotations

import json
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import qw_common

WECHAT_EMOJI_RCC = Path("/Applications/WeChat.app/Contents/Resources/emoji.rcc")

# Classic WeChat expression_1.png .. expression_105.png -> (cn_tag, legacy_code)
CLASSIC_EXPRESSIONS: dict[int, tuple[str, str]] = {
    1: ("[微笑]", "/::)"),
    2: ("[撇嘴]", "/::~"),
    3: ("[色]", "/::B"),
    4: ("[发呆]", "/::|"),
    5: ("[得意]", "/:8-)"),
    6: ("[流泪]", "/::<"),
    7: ("[害羞]", "/::$"),
    8: ("[闭嘴]", "/::X"),
    9: ("[睡]", "/::Z"),
    10: ("[大哭]", "/::'("),
    11: ("[尴尬]", "/::-|"),
    12: ("[发怒]", "/::@"),
    13: ("[调皮]", "/::P"),
    14: ("[呲牙]", "/::D"),
    15: ("[惊讶]", "/::O"),
    16: ("[难过]", "/::("),
    17: ("[酷]", "/::+"),
    18: ("[冷汗]", "/:--b"),
    19: ("[抓狂]", "/::Q"),
    20: ("[吐]", "/::T"),
    21: ("[偷笑]", "/:,@P"),
    22: ("[愉快]", "/:,@-D"),
    23: ("[白眼]", "/::d"),
    24: ("[傲慢]", "/:,@o"),
    25: ("[饥饿]", "/::g"),
    26: ("[困]", "/:|-)"),
    27: ("[惊恐]", "/::!"),
    28: ("[流汗]", "/::L"),
    29: ("[憨笑]", "/::>"),
    30: ("[悠闲]", "/::,@"),
    31: ("[奋斗]", "/:,@f"),
    32: ("[咒骂]", "/::-S"),
    33: ("[疑问]", "/:?"),
    34: ("[嘘]", "/:,@x"),
    35: ("[晕]", "/:,@@"),
    36: ("[疯了]", "/::8"),
    37: ("[衰]", "/:,@!"),
    38: ("[骷髅]", "/:!!!"),
    39: ("[敲打]", "/:xx"),
    40: ("[再见]", "/:bye"),
    41: ("[擦汗]", "/:wipe"),
    42: ("[抠鼻]", "/:dig"),
    43: ("[鼓掌]", "/:handclap"),
    44: ("[糗大了]", "/:&-("),
    45: ("[坏笑]", "/:B-)"),
    46: ("[左哼哼]", "/:<@"),
    47: ("[右哼哼]", "/:@>"),
    48: ("[哈欠]", "/::-O"),
    49: ("[鄙视]", "/:>-|"),
    50: ("[委屈]", "/:P-("),
    51: ("[快哭了]", "/::'|"),
    52: ("[阴险]", "/:X-)"),
    53: ("[亲亲]", "/::*"),
    54: ("[吓]", "/:@x"),
    55: ("[可怜]", "/:8*"),
    56: ("[菜刀]", "/:pd"),
    57: ("[西瓜]", "/:<W>"),
    58: ("[啤酒]", "/:beer"),
    59: ("[篮球]", "/:basketb"),
    60: ("[乒乓]", "/:oo"),
    61: ("[咖啡]", "/:coffee"),
    62: ("[饭]", "/:eat"),
    63: ("[猪头]", "/:pig"),
    64: ("[玫瑰]", "/:rose"),
    65: ("[凋谢]", "/:fade"),
    66: ("[嘴唇]", "/:showlove"),
    67: ("[爱心]", "/:heart"),
    68: ("[心碎]", "/:break"),
    69: ("[蛋糕]", "/:cake"),
    70: ("[闪电]", "/:li"),
    71: ("[炸弹]", "/:bome"),
    72: ("[刀]", "/:kn"),
    73: ("[足球]", "/:footb"),
    74: ("[瓢虫]", "/:ladybug"),
    75: ("[便便]", "/:shit"),
    76: ("[月亮]", "/:moon"),
    77: ("[太阳]", "/:sun"),
    78: ("[礼物]", "/:gift"),
    79: ("[拥抱]", "/:hug"),
    80: ("[强]", "/:strong"),
    81: ("[弱]", "/:weak"),
    82: ("[握手]", "/:share"),
    83: ("[胜利]", "/:v"),
    84: ("[抱拳]", "/:@)"),
    85: ("[勾引]", "/:jj"),
    86: ("[拳头]", "/:@@"),
    87: ("[差劲]", "/:bad"),
    88: ("[爱你]", "/:lvu"),
    89: ("[NO]", "/:no"),
    90: ("[OK]", "/:ok"),
    91: ("[爱情]", "/:love"),
    92: ("[飞吻]", "/:<L>"),
    93: ("[跳跳]", "/:jump"),
    94: ("[发抖]", "/:shake"),
    95: ("[怄火]", "/:<O>"),
    96: ("[转圈]", "/:circle"),
    97: ("[磕头]", "/:kotow"),
    98: ("[回头]", "/:turn"),
    99: ("[跳绳]", "/:skip"),
    100: ("[投降]", "/:oY"),
    101: ("[激动]", "/:#-0"),
    102: ("[乱舞]", "/:hiphot"),
    103: ("[献吻]", "/:kiss"),
    104: ("[左太极]", "/:<&"),
    105: ("[右太极]", "/:&>"),
}


def _parse_qt_rcc(rcc_path: Path) -> dict[str, bytes]:
    data = rcc_path.read_bytes()
    if len(data) < 20 or data[:4] != b"qres":
        return {}
    _magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", data[:20])
    node_size = 22 if ver >= 2 else 14

    def read_name(off: int) -> str:
        length, _h = struct.unpack(">HI", data[names_off + off : names_off + off + 6])
        return data[names_off + off + 6 : names_off + off + 6 + length * 2].decode("utf-16-be", errors="replace")

    out: dict[str, bytes] = {}

    def walk(node_idx: int, prefix: str = "") -> None:
        pos = tree_off + node_idx * node_size
        name_off, flags = struct.unpack(">IH", data[pos : pos + 6])
        name = read_name(name_off) if node_idx > 0 else ""
        path = f"{prefix}/{name}" if prefix else name
        if flags & 0x02:
            child_cnt, child_off = struct.unpack(">II", data[pos + 6 : pos + 14])
            for i in range(child_cnt):
                walk(child_off + i, path)
        else:
            _country, _lang, d_off = struct.unpack(">HHI", data[pos + 6 : pos + 14])
            sz = struct.unpack(">I", data[data_off + d_off : data_off + d_off + 4])[0]
            raw = data[data_off + d_off + 4 : data_off + d_off + 4 + sz]
            if flags & 0x01:
                raw = zlib.decompress(raw[4:])
            out[path] = raw

    walk(0)
    return out


def ensure_wx_emoji_map(force: bool = False) -> dict[str, str]:
    """Return mapping of WeChat emoji tokens (e.g. '[微笑]', '[捂脸]') -> file:// URI."""
    emoji_dir = qw_common.vault_root() / ".data" / "wx_emoji"
    map_path = emoji_dir / "_wx_emoji_map.json"
    if not force and map_path.is_file():
        try:
            cached = json.loads(map_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and len(cached) >= 100:
                return cached
        except Exception:
            pass

    if not WECHAT_EMOJI_RCC.is_file():
        return {}

    emoji_dir.mkdir(parents=True, exist_ok=True)
    files = _parse_qt_rcc(WECHAT_EMOJI_RCC)
    if not files:
        return {}

    fname_to_uri: dict[str, str] = {}
    for rel, raw in files.items():
        if not rel.endswith(".png"):
            continue
        fname = Path(rel).name
        dst = emoji_dir / fname
        if not dst.is_file() or dst.stat().st_size != len(raw):
            dst.write_bytes(raw)
        fname_to_uri[fname] = dst.as_uri()

    emoji_map: dict[str, str] = {}

    # 1. Classic 1..105 expressions
    for idx, (cn_tag, legacy_code) in CLASSIC_EXPRESSIONS.items():
        uri = fname_to_uri.get(f"expression_{idx}.png")
        if uri:
            emoji_map[cn_tag] = uri
            if legacy_code:
                emoji_map[legacy_code] = uri

    # 2. Modern newemoji-config.xml (overrides/adds modern icons like [捂脸], [旺柴], [苦涩], [破涕为笑])
    new_xml = files.get("emoji/newemoji-config.xml")
    if new_xml:
        try:
            root = ET.fromstring(new_xml)
            for node in root.findall("emoji"):
                fn = (node.findtext("fileName") or "").strip()
                uri = fname_to_uri.get(fn)
                if not uri:
                    continue
                for tag_name in ("cn-value", "qq-value", "tw-value", "en-value", "key"):
                    val = (node.findtext(tag_name) or "").strip()
                    if val and val.startswith("[") and val.endswith("]"):
                        emoji_map[val] = uri
        except Exception:
            pass

    # Common aliases used in WeChat 3.x/4.x
    aliases = {
        "[笑脸]": "[愉快]",
        "[破涕为笑]": "[Lol]",
        "[旺柴]": "[Doge]",
        "[苦涩]": "[Hurt]",
        "[裂开]": "[Broken]",
        "[叹气]": "[Sigh]",
        "[让我看看]": "[LetMeSee]",
        "[翻白眼]": "[Boring]",
        "[无语]": "[Duh]",
        "[失望]": "[LetDown]",
        "[恐惧]": "[Terror]",
        "[脸红]": "[Flushed]",
        "[生病]": "[Sick]",
        "[笑哭]": "[Lol]",
        "[社会社会]": "[Respect]",
        "[好的]": "[NoProb]",
        "[打脸]": "[MyBad]",
        "[加油]": "[GoForIt]",
        "[汗]": "[Sweats]",
        "[天啊]": "[OMG]",
        "[吃瓜]": "[Onlooker]",
        "[哇]": "[Wow]",
        "[合十]": "[Worship]",
        "[庆祝]": "[Party]",
        "[發]": "[Rich]",
        "[福]": "[Blessing]",
        "[烟花]": "[Fireworks]",
        "[爆竹]": "[Firecracker]",
    }
    for alias, target in aliases.items():
        if alias not in emoji_map and target in emoji_map:
            emoji_map[alias] = emoji_map[target]

    tmp = map_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(emoji_map, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(map_path)
    return emoji_map


if __name__ == "__main__":
    m = ensure_wx_emoji_map(force=True)
    print(f"Extracted {len(m)} WeChat emoji token mappings")
    for k in ("[微笑]", "[流泪]", "[苦涩]", "[捂脸]", "[旺柴]", "[爱心]", "[炸弹]", "[破涕为笑]"):
        print(f"  {k} -> {m.get(k, 'MISSING')}")
