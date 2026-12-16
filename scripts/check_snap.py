"""予測時点の記録の確認（手動）。ログは公開なので、件数と判定だけを出す（中身は出さない）。
使い方：APP_PASS=… python scripts/check_snap.py YYYYMMDD"""
import sys, pathlib, collections
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "scraper"))
import snapshot  # noqa: E402
from store import Store  # noqa: E402

date = sys.argv[1]; D = Store(ROOT / "data")
chain = D.read(f"snap/{date}/chain.json", None); pred = D.read(f"pred/{date}.json", {"races": {}})["races"]
frozen = [rid for rid, p in pred.items() if "paper" in p]
n = len(chain["entries"]) if chain else 0
print(f"{date}: 買い目を固定したレース {len(frozen)}、予測時点の記録 {n}")
bad = snapshot.verify(D, date); print("改変・削除の検査:", "問題なし" if not bad else f"食い違い {len(bad)}件")
for m in bad[:20]: print("  ", m.split(":")[0], m.split(":", 1)[1])
miss = collections.Counter(); late = 0; nofeat = 0; commits = collections.Counter()
for e in (chain or {"entries": []})["entries"]:
    s = D.read(f"snap/{date}/{e['rid']}.json", None)
    if not s: continue
    miss.update(s["missing"]); late += bool(s["late"]); nofeat += not s["features"]; commits[(s["code"]["commit"] or "なし")[:8]] += 1
print("欠けていた情報（レース数）:", dict(miss)); print("発走後に固定（late）:", late, " 特徴量なし:", nofeat, " コミット:", dict(commits))
print("記録の無い固定レース:", len(set(frozen) - {e["rid"] for e in (chain or {"entries": []})["entries"]}))
sys.exit(1 if bad else 0)
