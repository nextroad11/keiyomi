"""研究用の取り出し（prerace.prerace_points）が、発走後に受信した時点を必ず外すことの動作テスト。偽のサイト・仮想の時計。中身は架空。
発走をまたいで取る場面（通信3秒、3場同時刻）で1日を動かし、印つきの時点が全部外れ、残った時点はすべて発走前に受け取ったものであることを確かめる。"""
import os, sys, pathlib, tempfile, datetime as dt
os.environ.setdefault("APP_PASS", "test-only-not-real"); os.environ.setdefault("KEIYOMI_DEV", "0")
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
src = (ROOT / "scripts" / "test_prerace_check.py").read_text()
exec(src[:src.index("ok = []")])
H, tmp, anc, ends = base_day(races={("06", 1): "10:00", ("05", 1): "10:00", ("07", 1): "10:00", ("06", 2): "10:30"}, latency=3.0, offs=20)
lv = H.Store(tmp / "data").read(f"live/{DATE}.json"); ex = H.Store(tmp / "odds").read(f"live/{DATE}.json")
pts = H.prerace.prerace_points(lv, ex, DATE)
n_ap = sum(1 for r in lv["races"].values() for v in r["tf"].values() if v and v.get("after_post")) + sum(1 for v in ex["races"].values() for x in v.values() if x.get("after_post"))
assert n_ap > 0, "発走をまたいで取る場面を通っていない"
assert sum(1 for d in pts["dropped"] if d[3] == "発走後に受信") == n_ap
for kind in ("tf", "ex"):
    for rid, ms in pts[kind].items():
        post = dt.datetime.strptime(DATE + lv["races"][rid]["post"], "%Y%m%d%H:%M").replace(tzinfo=JST)
        for m, v in ms.items():
            assert not v.get("after_post") and v["mins"] > 0 and dt.datetime.fromisoformat(v["at"]) < post, (rid, m, v["at"])
            if kind == "ex" and v.get("fetched", {}).get("done"): assert dt.datetime.fromisoformat(v["fetched"]["done"]) < post
# 印の無い古い形の時点（受け取った時刻だけで判定）と、改変で印を消した時点
r = next(iter(lv["races"].values())); post = dt.datetime.strptime(DATE + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST)
fake = {"races": {"x": {"post": r["post"], "tf": {"1": {"at": (post + dt.timedelta(seconds=2)).isoformat(), "mins": 0.9, "odds": {}},
                                                     "3": {"at": (post - dt.timedelta(minutes=3)).isoformat(), "mins": 3.0, "odds": {}},
                                                     "確定": {"at": post.isoformat(), "mins": 0, "odds": {}}}}}}
p2 = H.prerace.prerace_points(fake, None, DATE)
assert list(p2["tf"].get("x", {})) == ["3"] and len(p2["dropped"]) == 2, p2
print(f"合格 印つきの時点 {n_ap} をすべて外し、残った時点はすべて発走予定より前に受け取ったもの。印の無い時点も受け取った時刻で判定し、確定などの名前は外す")
print("結果：全項目合格")
