"""予想の出力の形だけを確かめる（中身の数字はログに出さない：公開リポジトリのログは誰でも見られるため）。"""
import sys, json, datetime as dt
from pathlib import Path
sys.path.insert(0, "model"); sys.path.insert(0, "scraper")
import predict as P  # noqa: E402
from store import Store  # noqa: E402

date = sys.argv[1]
D, O = Store(Path("data")), Store(Path("odds"))
model = D.read("model.json"); live = D.read(f"live/{date}.json")
rows = P.feature_rows(D, live, model, Path("/tmp"))
exl = O.read(f"live/{date}.json", {"races": {}})["races"]
ok = bad = 0
for rid, r in sorted(live["races"].items()):
    q = P.predict_race(rid, r, rows, exl.get(rid), model)
    if not q or "horses" not in q:
        continue
    hs = [h for h in q["horses"] if h.get("ai") is not None]
    need = all(("ai2" in h and "why" in h and isinstance(h["why"], list)) for h in hs)
    s2 = all(h["ai"] <= h["ai2"] + 1e-9 <= h["ai3"] + 2e-9 for h in hs)
    ok += need and s2 and "data" in q and "ver" in q; bad += not (need and s2)
print("races_ok", ok, "races_bad", bad, "keys", sorted(q.keys()), "horse_keys", sorted(hs[0].keys()) if hs else None,
      "why_len", [len(h["why"]) for h in hs[:5]], "has_reason", "reason" in q, "ver_set", bool(q.get("ver")))
