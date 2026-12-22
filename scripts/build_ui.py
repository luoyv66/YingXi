#!/usr/bin/env python3
"""
Zero-dependency frontend assembler for 四象限桌面看板.
Reads modular sources under quadrant-app/src/ui/:
  - shell.html (contains <!-- @CSS --> and <!-- @JS --> placeholders)
  - styles/*.css (sorted lexicographically)
  - js/*.js (sorted lexicographically)
Validates assembled JavaScript via macOS JavaScriptCore (jsc),
writes quadrant-app/src/ui.html, and hot-syncs to
quadrant-app/四象限桌面看板.app/Contents/Resources/ui.html.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI_SRC_DIR = ROOT / "quadrant-app" / "src" / "ui"
OUT_HTML = ROOT / "quadrant-app" / "src" / "ui.html"
APP_RES_HTML = ROOT / "quadrant-app" / "应汐.app" / "Contents" / "Resources" / "ui.html"
JSC_BIN = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc")


def assemble() -> tuple[str, str, list[tuple[str, int]]]:
    shell_path = UI_SRC_DIR / "shell.html"
    if not shell_path.is_file():
        raise FileNotFoundError(f"Missing {shell_path}")
    shell = shell_path.read_text(encoding="utf-8")

    css_files = sorted((UI_SRC_DIR / "styles").glob("*.css"))
    js_files = sorted((UI_SRC_DIR / "js").glob("*.js"))
    if not css_files or not js_files:
        raise RuntimeError("Missing CSS or JS source modules under quadrant-app/src/ui/")

    manifest: list[tuple[str, int]] = []
    css_parts: list[str] = []
    for p in css_files:
        txt = p.read_text(encoding="utf-8")
        css_parts.append(txt)
        manifest.append((f"styles/{p.name}", txt.count("\n")))

    js_parts: list[str] = []
    for p in js_files:
        txt = p.read_text(encoding="utf-8")
        js_parts.append(txt)
        manifest.append((f"js/{p.name}", txt.count("\n")))

    full_css = "".join(css_parts)
    full_js = "".join(js_parts)

    if "<!-- @CSS -->" not in shell or "<!-- @JS -->" not in shell:
        raise RuntimeError("shell.html must contain <!-- @CSS --> and <!-- @JS --> placeholders")

    html = shell.replace("<!-- @CSS -->", full_css, 1).replace("<!-- @JS -->", full_js, 1)
    return html, full_js, manifest


def validate_js(full_js: str) -> None:
    if "</script" in full_js.lower():
        raise SyntaxError("Embedded '</script' tag found inside JS module! Use '</' + 'script>' instead.")
    if not JSC_BIN.is_file():
        print("[build_ui] Warning: jsc not found, skipping JS syntax check", file=sys.stderr)
        return
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(full_js)
        tmp_path = Path(tf.name)
    try:
        proc = subprocess.run(
            [str(JSC_BIN), "-e", f"new Function(readFile({str(tmp_path)!r})); print('SYNTAX_OK');"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or "SYNTAX_OK" not in proc.stdout:
            raise SyntaxError(f"JS syntax check failed:\n{proc.stdout}\n{proc.stderr}")
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> None:
    check_only = "--check" in sys.argv
    html, full_js, manifest = assemble()
    validate_js(full_js)

    sha = hashlib.sha256(html.encode("utf-8")).hexdigest()
    total_lines = html.count("\n") + (0 if html.endswith("\n") else 1)

    if check_only:
        print(f"[build_ui] CHECK OK: {len(manifest)} modules, {total_lines} lines, sha256={sha[:16]}")
        return

    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = OUT_HTML.with_suffix(".html.tmp")
    with tmp_out.open("w", encoding="utf-8", newline="") as fh:
        fh.write(html)
    tmp_out.replace(OUT_HTML)

    if APP_RES_HTML.parent.is_dir():
        shutil.copy2(OUT_HTML, APP_RES_HTML)

    print(f"[build_ui] BUILT & SYNCED OK: {len(manifest)} modules, {total_lines} lines, {len(html.encode('utf-8')):,} bytes, sha256={sha[:16]}")
    for name, lc in manifest:
        print(f"  - {name:34s} {lc:5d} lines")


if __name__ == "__main__":
    main()
