"""学習から予測・採点までの一貫テスト（第5回指示書 第6項、研究側の独立監査 #12・#23）。
架空のレース（真の勝ちやすさを決めた合成データ。実データではない）で、本物の部品をつないで通す：
  pl.pack → pl.fit（学習）→ pl.win_prob と exotic.pl_tri・trio_from_tri（予測）→ exotic.market_prob・blend（市場と混ぜる）
  → 期待値で買い目 → scoring.settle（採点）。
確かめること：
  1 正しい流れ：学んだ係数が真の係数に近い。3連単・3連複の確率の和が1。3連複＝6通りの3連単の和。
  2 採点：settle の戻りの合計が、買い目と払戻から独立に数えた値と一致する。取消の馬を含む買い目は返還。
  3 壊れた流れを見分けられる：特徴量の行をずらした予測（学習と予測の馬の対応の崩れ）、正解を入れ替えた学習（結果の取り違え）、
    市場と混ぜる重みの符号の誤り、は、どれも正しい流れより対数損失が悪くなり、このテストで不合格になる。
使い方：python3 research/tests/test_e2e.py（数十秒。実データは読まない）"""
import sys, pathlib
import numpy as np, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "model"), str(ROOT / "research")]
import pl, exotic as X, scoring  # noqa: E402

rng = np.random.default_rng(20261219)
K = 3; W_TRUE = np.array([1.2, -0.8, 0.5])


def make_races(n_races, start):
    rows, races = [], {}
    for r in range(n_races):
        n = int(rng.integers(8, 15)); x = rng.normal(size=(n, K)); s = np.exp(x @ W_TRUE); p = s / s.sum()
        order = []; left = list(range(n)); w = s.copy()
        for _ in range(n):   # Plackett-Luce で全着順を引く
            q = w[left] / w[left].sum(); i = left[int(rng.choice(len(left), p=q))]; order.append(i); left.remove(i)
        pos = np.empty(n, int); pos[order] = np.arange(1, n + 1)
        rid = f"R{start + r:05d}"; nos = np.arange(1, n + 1)
        scr = {int(nos[order[-1]])} if r % 25 == 0 else set()   # 25レースに1つ、最下位の馬を取消にする（返還の確かめ）
        for i in range(n):
            rows.append({"rid": rid, "no": int(nos[i]), "pos": float(pos[i]) if int(nos[i]) not in scr else np.nan, **{f"x{k}": x[i, k] for k in range(K)}})
        a, b, c = (int(nos[j]) for j in order[:3])
        # 市場：真の3連単の確率に雑音を乗せ、控除25%のオッズにする
        pt = X.pl_tri(p); noise = np.exp(rng.normal(0, 0.35, len(pt))); qm = pt * noise; qm /= qm.sum(); odds = 0.75 / qm
        P3, _, _ = X.perms(n)
        trio_true = X.trio_from_tri(pt, n); trio_m = trio_true * np.exp(rng.normal(0, 0.35, len(trio_true))); trio_m /= trio_m.sum()
        races[rid] = {"n": n, "nos": nos, "odds_tri": odds, "odds_trio": 0.75 / trio_m,
                      "race": {"runners": [{"no": int(nos[i]), "pos": None if int(nos[i]) in scr else int(pos[i]), "pos_text": "取消" if int(nos[i]) in scr else ""} for i in range(n)],
                               "pay": {"3連複": [{"combo": "-".join(map(str, sorted((a, b, c)))), "yen": int(round(100 * 0.75 / trio_true[np.where((np.sort(X.perms(n)[1], 1) == np.sort([a - 1, b - 1, c - 1])).all(1))[0][0]]))}],
                                       "3連単": [{"combo": f"{a}-{b}-{c}", "yen": 1000}]}}}
    return pd.DataFrame(rows), races


def predict(w, df, races, shift=False):
    out = {}
    for rid, g in df.groupby("rid", sort=False):
        x = g[[f"x{k}" for k in range(K)]].to_numpy(float)
        if shift: x = np.roll(x, 1, axis=0)   # 壊れた流れ：特徴量の行が1頭ずれる
        s = np.exp(x @ w); s = s / s.sum(); pt = X.pl_tri(s); trio = X.trio_from_tri(pt, len(s))
        out[rid] = (pt, trio)
    return out


def trio_ll(pred, df):
    ll = []
    for rid, g in df.groupby("rid", sort=False):
        top = g.dropna(subset=["pos"]).sort_values("pos").no.to_numpy()[:3] - 1
        _, C, _ = X.perms(len(g)); j = np.where((C == np.sort(top)).all(1))[0][0]
        ll.append(-np.log(max(pred[rid][1][j], 1e-12)))
    return float(np.mean(ll))


tr, Rtr = make_races(600, 0); te, Rte = make_races(300, 10000)
cols = [f"x{k}" for k in range(K)]
ok = []

# 1 正しい流れ
P = pl.pack(tr.assign(pos=tr.pos.fillna(99)), cols); w = pl.fit(P, l2=0.1, name="e2e")
assert np.corrcoef(w, W_TRUE)[0, 1] > 0.98 and np.abs(w - W_TRUE).max() < 0.25, (w, W_TRUE)
pred = predict(w, te, Rte)
for rid, (pt, trio) in pred.items():
    n = Rte[rid]["n"]; assert abs(pt.sum() - 1) < 1e-9 and abs(trio.sum() - 1) < 1e-9
    assert np.allclose(X.trio_from_tri(pt, n), trio)
ll_ok = trio_ll(pred, te)
ok.append(f"1 学習した係数 {np.round(w, 2)}（真 {W_TRUE}）。3連単・3連複の確率の和が1、3連複＝6通りの3連単の和。テストの3連複の対数損失 {ll_ok:.3f}")

# 市場と混ぜる（重みは学習期間で決める代わりに固定。符号の誤りを見分けるため）
def blended(pred, races, wb):
    out = {}
    for rid, (pt, trio) in pred.items():
        q, okm = X.market_prob(races[rid]["odds_trio"]); b = X.blend([np.log(q + 1e-12), np.log(trio + 1e-12)], np.array(wb), okm)
        out[rid] = (pt, b)
    return out
ll_bl = trio_ll(blended(pred, Rte, [0.5, 0.5]), te)

# 2 採点：期待値1以上の3連複を100円ずつ買い、settle の戻りを独立に数えた値と比べる
tot_settle = tot_indep = n_bets = n_ref = 0
for rid, (pt, trio) in blended(pred, Rte, [0.5, 0.5]).items():
    rc = Rte[rid]; _, C, _ = X.perms(rc["n"]); ev = trio * rc["odds_trio"]
    bets = [(tuple(int(rc["nos"][i]) for i in C[j]), 100) for j in np.where(ev >= 1.0)[0]]
    res = scoring.settle(bets, rc["race"], "3連複"); tot_settle += sum(r for r, _ in res); n_bets += len(bets)
    pay = {p_["combo"]: p_["yen"] for p_ in rc["race"]["pay"]["3連複"]}; scr = {x_["no"] for x_ in rc["race"]["runners"] if x_["pos_text"] == "取消"}
    for combo, st in bets:
        if set(combo) & scr: tot_indep += st; n_ref += 1
        else: tot_indep += pay.get("-".join(map(str, sorted(combo))), 0) * st / 100
assert n_bets > 100 and abs(tot_settle - tot_indep) < 1e-6 and n_ref > 0, (tot_settle, tot_indep, n_bets, n_ref)
ok.append(f"2 採点：{n_bets}点（うち取消の返還 {n_ref}点）の戻りの合計が、独立に数えた値と一致（{tot_settle:.0f}円）")

# 3 壊れた流れは悪くなる（このテストで不合格になる）
bad_shift = trio_ll(predict(w, te, Rte, shift=True), te)
Psw = pl.pack(tr.assign(pos=tr.groupby("rid").pos.transform(lambda s: s.sample(frac=1, random_state=1).to_numpy()).fillna(99)), cols); w_sw = pl.fit(Psw, l2=0.1, name="e2e-swap")
bad_swap = trio_ll(predict(w_sw, te, Rte), te)
bad_sign = trio_ll(blended(pred, Rte, [0.5, -0.5]), te)
for name, v in (("特徴量の行のずれ", bad_shift), ("正解の入れ替え", bad_swap)):
    assert v > ll_ok + 0.05, (name, v, ll_ok)
assert bad_sign > ll_bl + 0.05, (bad_sign, ll_bl)
ok.append(f"3 壊れた流れは対数損失が悪くなる：行のずれ {bad_shift:.3f}、正解の入れ替え {bad_swap:.3f}（正しい流れ {ll_ok:.3f}）、混ぜる重みの符号の誤り {bad_sign:.3f}（正しい {ll_bl:.3f}）")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
