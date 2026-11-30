"""tokens.json -> tokens.gen.css：设计令牌的唯一出口。

设计稿、原型、验收脚本都只认这一份 tokens.json；CSS 由它生成，禁止手改生成物。
用法：python build_tokens.py
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "tokens.json"
OUT = HERE / "tokens.gen.css"

THEME_MAP = {
    "bg": "--bg",
    "rail": "--rail",
    "surface": "--surface",
    "surface2": "--surface-2",
    "surface3": "--surface-3",
    "line": "--line",
    "lineSoft": "--line-soft",
    "lineStrong": "--line-strong",
    "text": "--text",
    "text2": "--text-2",
    "text3": "--text-3",
    "termBg": "--term-bg",
    "overlay": "--overlay",
    "hairRing": "--hair-ring",
}


def common_block(c: dict) -> str:
    return "\n".join([
        ":root{",
        f"  --p-hotzone:{c['hotzone']}px; --p-handle:{c['handle']}px;",
        f"  --p-hover-delay:{c['hoverDelayMs']}ms; --p-hide-delay:{c['hideDelayMs']}ms;",
        f"  --p-files-w:{c['filesWidth']}px; --p-files-min:{c['filesMin']}px; --p-files-max:{c['filesMax']}px;",
        f"  --p-sessions-w:{c['sessionsWidth']}px;",
        f"  --p-narrow-bp:{c['narrowBreakpoint']}px; --p-files-pin-bp:{c['filesPinBreakpoint']}px;",
        f"  --p-ring-w:{c['focusRingWidth']}px;",
        "}",
    ])


def skin_block(name: str, skin: dict) -> str:
    g = skin["geometry"]
    m = skin["motion"]
    s = skin["stateLayer"]
    t = skin["type"]
    lines = [
        f"html[data-skin=\"{name}\"]{{",
        f"  --p-rail:{g['rail']}px; --p-rail-tile:{g['railTile']}px; --p-panel-r:{g['panelRadius']}px;",
        f"  --p-card-r:{g['cardRadius']}px; --p-head-h:{g['headerRow']}px; --p-pin:{g['pinSize']}px;",
        f"  --p-gutter:{g['gutter']}px; --p-icon:{g['iconSize']}px; --p-pad:{g['panelPadding']}px;",
        f"  --p-open:{m['openMs']}ms; --p-close:{m['closeMs']}ms; --p-ease:{m['easing']};",
        f"  --p-hover-a:{s['hover']}; --p-press-a:{s['pressed']}; --p-sel-a:{s['selected']};",
        f"  --ui:{t['ui']};",
        f"  --p-title-fs:{t['panelTitle']}px; --p-body-fs:{t['panelBody']}px; --p-rail-fs:{t['railLabel']}px;",
        "}",
    ]
    for theme, colors in skin["themes"].items():
        elev = skin["elevation"][theme]
        decl = [f"  {var}:{colors[key]};" for key, var in THEME_MAP.items()]
        decl.append(f"  --p-shadow:{elev['panel']}; --p-shadow-pin:{elev['pin']};")
        lines.append(f"html[data-skin=\"{name}\"][data-theme=\"{theme}\"]{{")
        lines.extend(decl)
        lines.append("}")
    return "\n".join(lines)


def main() -> int:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    parts = [
        "/* 生成物，别手改：源是 tokens.json（python build_tokens.py 重新生成） */",
        common_block(data["common"]),
        "",
    ]
    for name, skin in data["skins"].items():
        parts.append(f"/* ---------- {name} · {skin['label']} ---------- */")
        parts.append(skin_block(name, skin))
        parts.append("")
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print(f"写出 {OUT.name}：{len(data['skins'])} 套皮肤 × {len(next(iter(data['skins'].values()))['themes'])} 个主题")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
