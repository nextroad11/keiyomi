"""データの既知の食い違いを固定する再現テスト（独立監査 第5回の指摘5）。
着順（pos）から作った3連単の当たりの組と、公式の払戻の組が違うレースを全部数え、既知の一覧と同じかを確かめる。
新しく食い違うレースが出たら（データの変化・取得の誤り）不合格にする。既知のものは消えても不合格にする（直ったなら一覧を直す）。
既知：20201107-05-04 … 3番の着順が空（失格）だが、払戻は 3-5-6 のまま（確定後の失格と考えられるが、JRA の発表では未確認）。
  学習と対数損失は着順の 5-6-10 を正解として扱い、採点（払戻）は公式の 3-5-6。"""
import pickle, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "model")); import pl
KNOWN = {"20201107-05-04"}
races = pickle.load(open("/tmp/ten/races.pkl", "rb")); bad = set(); n = 0
for r in races:
    pay = (r.get("pay") or {}).get("3連単") or []
    if not pay or not r.get("runners"): continue
    pos = [x.get("pos") if x.get("pos") is not None else float("nan") for x in r["runners"]]; nos = [x.get("no") for x in r["runners"]]
    ours = {"-".join(str(nos[i]) for i in q) for q in pl.orderings(pos) if len(q) == 3}
    off = {p["combo"] for p in pay}; n += 1
    if ours != off: bad.add(r["id"])
assert bad == KNOWN, (sorted(bad - KNOWN)[:10], sorted(KNOWN - bad))
print(f"合格：3連単の払戻がある {n}レースで、着順から作った当たりの組と公式の払戻の組が違うのは既知の {len(bad)}レースだけ（{sorted(bad)}）")
