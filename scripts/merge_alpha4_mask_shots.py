"""把 1.2.7-Alpha4 掩码组拍的两张证据图并进 docs/shots/manifest.json。

与 merge_alpha3_shots.py 同一套做法：按文件名 upsert 这两张，再把盘上仍存在的老条目
按实际字节刷新一遍——e2e 重拍了 compare / perm / queue 等图，清单不刷新就是假绿（A31 逐张对字节）。
"""
import io, json, os, struct, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MAN = os.path.join(OUT, "manifest.json")

A4 = [
    ("portio-light-mask.png", "mask", "light",
     "掩码：本机 / 远端各一条，照 WinSCP 的 file mask；抽屉脚「已按掩码隐藏 4 项」"),
    ("portio-dark-mask.png", "mask", "dark",
     "掩码（深色）：两侧掩码与隐藏计数同框"),
]


def png_size(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"不是 PNG：{path}")
    w, h = struct.unpack(">II", data[16:24])
    return w, h, len(data)


def main():
    with open(MAN, encoding="utf-8") as f:
        man = json.load(f)
    shots = man.setdefault("shots", [])
    for file, scene, theme, label in A4:
        path = os.path.join(OUT, file)
        if not os.path.isfile(path):
            raise SystemExit(f"缺文件：{file}（先跑 python scripts\\alpha3_e2e.py）")
        w, h, n = png_size(path)
        row = {"file": file, "scene": scene, "theme": theme, "label": label,
               "width": w, "height": h, "bytes": n}
        for i, old in enumerate(shots):
            if old.get("file") == file:
                shots[i] = row
                break
        else:
            shots.append(row)
        print(f"  + {file}  {w}×{h}  {n} B")

    fresh = 0
    for item in shots:
        if not isinstance(item, dict):
            continue
        path = os.path.join(OUT, str(item.get("file") or ""))
        if not item.get("file") or not os.path.isfile(path):
            continue
        w, h, n = png_size(path)
        if (item.get("width"), item.get("height"), item.get("bytes")) != (w, h, n):
            item["width"], item["height"], item["bytes"] = w, h, n
            fresh += 1
            print(f"  ~ {item['file']}  {n} B")
    print(f"刷新了 {fresh} 条字节数")

    ver = "1.2.7-Alpha4"
    with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as f:
        ver = json.load(f).get("version") or ver
    man["version"] = ver
    man["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    tmp = MAN + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MAN)
    print(f"manifest 现有 {len(shots)} 条，版本 {ver}")


if __name__ == "__main__":
    main()
