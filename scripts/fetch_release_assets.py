"""把某个 tag 的 Release 资产拉到本地目录，并落一份 `release.json`（GitHub 的 assets 数组）。

`merge_a14x_artifacts.py` 读的就是这份 `release.json`：不走 `gh release view`（这台机上
gh 会卡在凭据交互），改读 REST API 的结果。

用法：
    python scripts/fetch_release_assets.py v1.4.1-Alpha3 alpha14-3-assets

令牌：`C:\\ProgramData\\.gh_tok`（或环境变量 GH_TOKEN）。代理走 HTTPS_PROXY。
"""

import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "yunyu697/portio"
TOKEN_FILE = r"C:\ProgramData\.gh_tok"


def token() -> str:
    env = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if env:
        return env
    with open(TOKEN_FILE, encoding="utf-8") as f:
        return f.read().strip()


def api(url: str, accept: str = "application/vnd.github+json") -> bytes:
    req = urllib.request.Request(url, headers={
        "Authorization": f"token {token()}",
        "Accept": accept,
        "User-Agent": "portio-fetch-assets",
    })
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("用法：python scripts/fetch_release_assets.py <tag> <目标目录>")
    tag, out_dir = sys.argv[1], sys.argv[2]
    out = os.path.join(ROOT, out_dir)
    os.makedirs(out, exist_ok=True)

    rel = json.loads(api(f"https://api.github.com/repos/{REPO}/releases/tags/{tag}"))
    assets = rel.get("assets") or []
    if not assets:
        raise SystemExit(f"{tag} 这个 Release 上一份资产都没有")
    print(f"{tag}：{len(assets)} 份资产")
    for a in assets:
        name, size = a["name"], int(a.get("size") or 0)
        path = os.path.join(out, name)
        blob = api(a["url"], accept="application/octet-stream")
        if len(blob) != size:
            raise SystemExit(f"{name} 下载了 {len(blob)} B，Release 上是 {size} B")
        with open(path, "wb") as f:
            f.write(blob)
        print(f"  {name}  {size} B  {(a.get('digest') or '').replace('sha256:', '')[:12]}…")

    with open(os.path.join(out, "release.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"tag": tag, "tag_name": tag, "assets": assets}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"落到 {out_dir}/（release.json 已写）")


if __name__ == "__main__":
    main()
