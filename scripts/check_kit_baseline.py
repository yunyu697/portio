"""kit 基线门禁（DPP-1.0 §7.2 / §8）。

只做一件事：把 design/design-contract.json 里每个维度的 kit 值与产品实测值比一遍。
- 产品值一律来自 measure 钩子（不读 tokens、不手写）；
- 差值超容差且合同里挂了偏离编号的，去 design/DEVIATIONS.md 找该编号的「裁决」：
  · 「批准」→ 通过
  · 「待批」/空 → 计待批
  · 「驳回」→ 计失败
- 退出码：0 全部通过；1 有未登记或已驳回的偏差；2 有登记但待批的偏差（等人签字，不是程序错）。

用法：python scripts/check_kit_baseline.py [--skin hig] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_panels import UI, find_chrome, measure  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "design" / "design-contract.json"
DEVIATIONS = ROOT / "design" / "DEVIATIONS.md"


def read_deviation_verdicts() -> dict[str, str]:
    """从偏离表里抓「编号 → 裁决列」。表格行以 | D-xx | 开头。"""
    text = DEVIATIONS.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not line.startswith("| D-"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2:
            out[cells[0]] = cells[-1]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skin", default=None, help="只跑某套皮肤（默认按合同）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--contract", default=None, help="换一份合同（反向自测用）")
    args = ap.parse_args()

    contract_path = Path(args.contract) if args.contract else CONTRACT
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    cfg_path = ROOT / "design" / "parity.config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    skin = args.skin or contract["skin"]
    theme = "dark"
    state = (contract.get("app") or {}).get("state") or "pinned"
    tol_default = (cfg.get("gate") or {}).get("geometryTolerancePx", 2)

    exe = find_chrome()
    if not exe:
        print("找不到 Edge/Chrome")
        return 2

    url = f"{UI.as_uri()}#panels-demo?skin={skin}&theme={theme}&state={state}&measure=1"
    with tempfile.TemporaryDirectory(prefix="portio-kitbase-") as prof:
        m = measure(exe, url, prof)

    verdicts = read_deviation_verdicts()
    rows, fails, pending = [], [], []
    for c in contract["checks"]:
        kit = c["kit"]["value"]
        dev = c.get("deviation")
        raw = m.get(c["measureKey"]) if c.get("measureKey") else None
        dim = int(c.get("dim") or 3)
        got = (raw[dim] if isinstance(raw, (list, tuple)) and len(raw) > dim else raw)
        if kit is None or got is None:
            verdict = "无读数"
            delta = None
            status = "SKIP"
        else:
            delta = round(float(got) - float(kit), 1)
            tol = float(c.get("tolerance", tol_default))
            if abs(delta) <= tol:
                status = "OK"
                verdict = "—"
            elif not dev:
                status = "FAIL"
                verdict = "未登记偏离"
                fails.append(f"{c['id']} 实测 {got} vs kit {kit}（差 {delta}）且未登记偏离")
            else:
                v = verdicts.get(dev, "缺记录")
                verdict = v
                if v.startswith("批准"):
                    status = "OK(偏离)"
                elif v.startswith("驳回"):
                    status = "FAIL"
                    fails.append(f"{c['id']} 偏离 {dev} 被驳回")
                else:
                    status = "PENDING"
                    pending.append(f"{c['id']} {dev}（{v or '空'}）")
        rows.append({
            "id": c["id"], "label": c["label"], "kit": kit, "measured": got,
            "delta": delta, "component": c["kit"]["component"], "deviation": dev,
            "verdict": verdict, "status": status,
        })

    if args.json:
        print(json.dumps({"skin": skin, "url": url, "rows": rows,
                          "fails": fails, "pending": pending}, ensure_ascii=False, indent=2))
    else:
        print(f"skin={skin} theme={theme} state={state} viewport=1440x900")
        print(f"{'维度':<14}{'kit':>6}{'实测':>7}{'差':>7}  处置")
        for r in rows:
            print(f"{r['label']:<14}{str(r['kit']):>6}{str(r['measured']):>7}"
                  f"{str(r['delta']):>7}  {r['status']:<10}{r['deviation'] or ''} {r['verdict']}")
        ok = sum(1 for r in rows if r["status"].startswith("OK"))
        print(f"\n通过 {ok} / 跳过 {sum(1 for r in rows if r['status']=='SKIP')} / "
              f"待批 {len(pending)} / 失败 {len(fails)}（共 {len(rows)} 项）")

    if fails:
        for f in fails:
            print("FAIL " + f)
        return 1
    if pending:
        print("PENDING 待裁决：" + "；".join(pending))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
