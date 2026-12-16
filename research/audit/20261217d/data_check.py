import pickle, base64, struct, itertools, collections, numpy as np, pandas as pd
R = pickle.load(open("/tmp/audit4/raw_races.pkl", "rb")); E = pickle.load(open("/tmp/audit4/raw_exo.pkl", "rb"))
def dec(s): return np.frombuffer(base64.b64decode(s), dtype="<u4") / 10
c = collections.Counter(); rows = []; why = collections.Counter()
for rid, r in R.items():
    if r.get("surface") == "障害" or not r.get("pay") or r["date"] > "20261113": continue
    v = E.get(rid)
    if v is None:
        if "20190601" <= r["date"] <= "20190831": why["3連系オッズの記録なし"] += 1
        continue
    nos = v["nos"]; n = len(nos); tri = dec(v["tri"]); trio = dec(v["trio"])
    sc = {x["no"] for x in r["runners"] if x.get("pos") is None and x.get("pos_text") in ("取消", "除外")}
    allno = {x["no"] for x in r["runners"]}; of = r.get("odds_final") or {}
    have = {x["no"] for x in r["runners"] if (of.get(str(x["no"])) or {}).get("win")}
    if "20190601" <= r["date"] <= "20190831":
        if len(tri) != n * (n - 1) * (n - 2): why["3連単の数が頭数と合わない"] += 1
        elif have - set(nos): why["出走馬がオッズ表の馬番に無い"] += 1
        elif (trio > 0).sum() == 0: why["3連複オッズが全部0"] += 1
        else: why["問題なし"] += 1
    if len(tri) != n * (n - 1) * (n - 2) or len(trio) != n * (n - 1) * (n - 2) // 6: c["数が合わない"] += 1; continue
    if list(nos) != sorted(nos): c["nos が昇順でない"] += 1
    if set(nos) != allno: c["nos≠出走表の馬番"] += 1
    C = np.array(list(itertools.combinations(range(n), 3))); bad = np.array([x in sc for x in nos]); pres = np.array([x in have for x in nos])
    c["取消除外を含む組でオッズ>0（3連複）"] += int((bad[C].any(1) & (trio > 0)).sum()); 
    z = int((pres[C].all(1) & (trio <= 0)).sum()); c["出走馬だけの組でオッズ0（3連複）"] += z; c["↑があるレース"] += z > 0
    if sc: c["取消・除外のいるレース"] += 1
    key = {tuple(sorted(int(t) for t in p["combo"].split("-"))): p["yen"] for p in r["pay"]["3連複"]}; idx = {x: i for i, x in enumerate(nos)}
    q = trio[trio > 0]
    for k, yen in key.items():
        o = trio[np.where((C == sorted(idx[t] for t in k)).all(1))[0][0]]
        rows.append(dict(y=r["date"][:4] + ("H1" if r["date"][4:6] <= "06" else "H2"), ratio=yen / (o * 100) if o > 0 else np.nan, over=(1 / q).sum() if len(q) else np.nan, dead=len(key) > 1, n=n, o=o, maxo=q.max() if len(q) else np.nan, n10=(trio >= 10).mean()))
print(dict(c)); print("2019-06〜08 の平地・払戻ありレースの状態", dict(why))
D = pd.DataFrame(rows); D1 = D[~D.dead]
print(D1.groupby("y").agg(レース=("ratio", "size"), 払戻対確定オッズの比_中央=("ratio", "median"), 比が1から1パーセント超ずれ=("ratio", lambda s: (abs(s - 1) > 0.01).mean()), 逆数の合計_中央=("over", "median"), 逆数の合計_平均=("over", "mean"), 当たりオッズ_中央=("o", "median"), 頭数=("n", "mean")).round(4).to_string())
no173 = [r for r in R.values() if not r.get("odds_final")]; print("確定単勝なしのレースの年", collections.Counter(r["date"][:4] for r in no173), "うち障害", sum(r.get("surface") == "障害" for r in no173), "払戻なし", sum(not r.get("pay") for r in no173))
print("確定単勝なし：月別", sorted(collections.Counter(r["date"][:6] for r in no173).items()))
