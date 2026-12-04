"""从 HIG 的 .sketch 官方 kit 取结构值：页面/图层树、颜色样式、文字样式、关键组件矩形。
输出 JSON 到 stdout；不写死任何绝对路径，kit 路径由参数传入。
用法：python extract_hig.py <kit.sketch> [--page 关键词]
"""
import json
import sys
import zipfile


def load(path):
    z = zipfile.ZipFile(path)
    doc = json.loads(z.read("document.json"))
    pages = {}
    for ref in doc.get("pages", []):
        p = json.loads(z.read(ref["_ref"].replace("pages/", "pages/") + ".json"))
        pages[p.get("name", ref["_ref"])] = p
    return doc, pages


def color_of(c):
    if not c:
        return None
    if isinstance(c, str):
        return c
    r = round(c.get("red", 0) * 255)
    g = round(c.get("green", 0) * 255)
    b = round(c.get("blue", 0) * 255)
    a = c.get("alpha", 1)
    return "#%02x%02x%02x" % (r, g, b) + ("" if a >= 0.999 else "/%.2f" % a)


def fills_of(layer):
    out = []
    for f in layer.get("fills", []) or []:
        if f.get("isEnabled") is False:
            continue
        col = color_of(f.get("color"))
        out.append({"type": f.get("fillType"), "color": col})
    return out


def frame_of(layer):
    f = layer.get("frame") or {}
    return [round(f.get("x", 0)), round(f.get("y", 0)), round(f.get("width", 0)), round(f.get("height", 0))]


def walk(layer, depth, out, maxdepth=3):
    if depth > maxdepth:
        return
    out.append({
        "d": depth,
        "cls": layer.get("_class"),
        "name": layer.get("name", "")[:80],
        "box": frame_of(layer),
        "text": (layer.get("attributedString", {}) or {}).get("string", "")[:40] or None,
        "fills": fills_of(layer),
    })
    for ch in layer.get("layers", []) or []:
        walk(ch, depth + 1, out, maxdepth)


def main():
    path = sys.argv[1]
    key = sys.argv[3] if len(sys.argv) > 3 else None
    doc, pages = load(path)
    res = {"pages": [], "colors": [], "textStyles": []}
    for name, page in pages.items():
        res["pages"].append({"name": name, "layers": len(page.get("layers", []))})
    for st in (doc.get("layerStyles", {}) or {}).get("objects", []) or []:
        res["colors"].append({"name": st.get("name")})
    for ts in (doc.get("layerTextStyles", {}) or {}).get("objects", []) or []:
        res["textStyles"].append({"name": ts.get("name")})
    if key:
        for name, page in pages.items():
            if key not in name:
                continue
            for top in page.get("layers", []):
                if key.split("|")[-1] not in top.get("name", ""):
                    continue
                tree = []
                walk(top, 0, tree, 4)
                res.setdefault("trees", []).append({"page": name, "root": top.get("name"), "tree": tree})
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
