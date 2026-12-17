"""同着の扱い（第2回指示書 第5条）のテスト。
 1. orderings：着順と矛盾しない並びの列挙（同着なし1通り、1着同着2通り、2着同着2通り、3着同着2通り、1着3頭同着6通り、1着4頭同着24通り）
 2. 同着が無いデータでは、以前の計算（1通りの並び）と尤度・勾配が同じ
 3. 同着のあるレースの尤度は、矛盾しない並びの確率の合計の対数（全部の3連単の確率を自分で足して照合）
 4. 勾配が数値微分と一致（pl._loglik、stage._ll）
 5. 同着馬の並び順（表の行の順）を入れ替えても、尤度・勾配・学習した係数が変わらない（pl.fit、stage.fit、stage.fit_market）
このテストのデータは乱数で作った試験用（架空）。実データでの確認は別（run_all のテスト12）。"""
import sys, itertools
import numpy as np, pandas as pd
import pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "model"))
import pl, stage  # noqa: E402

out = []
O = pl.orderings
assert O([1, 2, 3, 4]) == [(0, 1, 2)] and O([3, 1, 2, np.nan]) == [(1, 2, 0)]
assert O([1, 1, 3, 4, np.nan]) == [(0, 1, 2), (1, 0, 2)]
assert O([1, 2, 2, 4]) == [(0, 1, 2), (0, 2, 1)]
assert O([1, 2, 3, 3, 5]) == [(0, 1, 2), (0, 1, 3)]
assert len(O([1, 1, 1, 4])) == 6 and len(O([1, 1, 1, 1, 5])) == 24 and len(O([1, 2, 2, 2])) == 6 and len(O([1, 1, 3, 3])) == 4
assert O([np.nan, np.nan]) == [] and O([1, 2, np.nan]) == [(0, 1)] and O([5, 4, 6]) == []
out.append("1 並びの列挙：同着なし1、1着同着2、2着同着2、3着同着2、1着3頭同着6、1着4頭同着24通り")

rng = np.random.default_rng(20261217)


def make(R, ties=True):
    rows = []
    for r in range(R):
        n = int(rng.integers(5, 12)); x = rng.normal(size=(n, 3))
        pos = np.empty(n); pos[np.argsort(-(x @ np.array([0.8, -0.5, 0.3]) + rng.gumbel(size=n)))] = np.arange(1, n + 1.0)   # 強さに応じた着順（係数が0でない学習になるように）
        if ties and r % 3 == 0: pos[pos == 2] = 1; pos[pos == 3] = 3            # 1着同着
        if ties and r % 3 == 1: pos[pos == 3] = 2                               # 2着同着
        if ties and r % 7 == 2: pos[pos == 4] = 3                               # 3着同着
        if ties and r % 11 == 5: pos[pos == 2] = 1; pos[pos == 3] = 1          # 1着3頭同着
        if r % 5 == 0: pos[int(rng.integers(n))] = np.nan                       # 中止など
        for i in range(n): rows.append({"rid": f"r{r:03d}", "pos": pos[i], "a": x[i, 0], "b": x[i, 1], "c": x[i, 2]})
    return pd.DataFrame(rows)


COLS = ["a", "b", "c"]
# 2. 同着なし：以前の式（1通りの並び）と同じ
df0 = make(120, ties=False); P0 = pl.pack(df0, COLS); assert not P0["T"]
w = rng.normal(size=3) * 0.3
def old_ll(w, P):
    X, M, O_ = P["X"], P["M"], P["O"]; s = np.where(M, X @ w, -1e9); alive = M.copy(); ll = 0; R = np.arange(len(X))
    for k in range(3):
        o = O_[:, k]; ok = o >= 0; sk = np.where(alive, s, -1e9); mx = sk.max(1, keepdims=True); e = np.exp(sk - mx) * alive
        ll += (s[R[ok], o[ok]] - np.log(e.sum(1)[ok]) - mx[ok, 0]).sum(); alive[R[ok], o[ok]] = False
    return -ll
assert abs(pl._loglik(w, P0, 0.0, 3)[0] - old_ll(w, P0)) < 1e-9
out.append("2 同着なし：以前の計算と尤度が一致（差 %.1e）" % abs(pl._loglik(w, P0, 0.0, 3)[0] - old_ll(w, P0)))

# 3. 同着あり：矛盾しない並びの確率を、全部の並びの確率から自分で足して照合
df = make(150); P = pl.pack(df, COLS); assert len(P["T"]) > 60
def brute(w, df):
    tot = 0.0
    for _, g in df.groupby("rid", sort=False):
        s = g[COLS].to_numpy() @ w; pos = g.pos.to_numpy(); n = len(g); fin = [i for i in range(n) if np.isfinite(pos[i]) and pos[i] <= 3]
        L = min(3, len(fin))
        if L == 0: continue
        p_ok = 0.0
        for q in itertools.permutations(range(n), L):
            # 並び q が着順と矛盾しないか：q の馬は着順3以内で、着順が後戻りせず、q に入らなかった着順3以内の馬は q の最後の馬より着順が前でない
            pq = [pos[i] for i in q]
            if not all(np.isfinite(v) and v <= 3 for v in pq) or any(pq[k] > pq[k + 1] for k in range(L - 1)): continue
            rest = [pos[i] for i in fin if i not in q]
            if any(v < pq[-1] for v in rest): continue
            e = np.exp(s - s.max()); pr = 1.0; alive = np.ones(n, bool)
            for i in q: pr *= e[i] / e[alive].sum(); alive[i] = False
            p_ok += pr
        tot += np.log(p_ok)
    return -tot
d = abs(pl._loglik(w, P, 0.0, 3)[0] - brute(w, df)); assert d < 1e-8, d
out.append(f"3 同着あり（{len(P['T'])}レース）：尤度が「矛盾しない並びの確率の合計」の総当たり計算と一致（差 {d:.1e}）")

# 4. 勾配
def numgrad(f, x, h=1e-6): return np.array([(f(x + h * e) - f(x - h * e)) / (2 * h) for e in np.eye(len(x))])
g = pl._loglik(w, P, 3.0, 3)[1]; gn = numgrad(lambda v: pl._loglik(v, P, 3.0, 3)[0], w); e1 = np.abs(g - gn).max()
th = rng.normal(size=9) * 0.2; g2 = stage._ll(th, P, 3)[1]; gn2 = numgrad(lambda v: stage._ll(v, P, 3)[0], th); e2 = np.abs(g2 - gn2).max()
assert e1 < 1e-5 and e2 < 1e-5, (e1, e2)
out.append(f"4 勾配：数値微分との差 最大 {e1:.1e}（勝ち馬モデル）、{e2:.1e}（着順別モデル）")

# 5. 行の並び替えに対する不変性
def shuffled(df, seed):
    r = np.random.default_rng(seed)
    return pd.concat([g.iloc[r.permutation(len(g))] for _, g in df.groupby("rid", sort=False)]).reset_index(drop=True)
res = []
for seed in (1, 2, 3):
    d2 = shuffled(df, seed); P2 = pl.pack(d2, COLS); pl.FITS.clear()
    res.append((pl._loglik(w, P2, 3.0, 3), stage._ll(th, P2, 3), pl.fit(P2, l2=3), stage.fit(P2), stage.fit_market(pl.pack(d2, ["a"]))))
base = (pl._loglik(w, P, 3.0, 3), stage._ll(th, P, 3), pl.fit(P, l2=3), stage.fit(P), stage.fit_market(pl.pack(df, ["a"])))
dl = max(abs(r[0][0] - base[0][0]) for r in res); dg = max(np.abs(r[0][1] - base[0][1]).max() for r in res)
ds = max(abs(r[1][0] - base[1][0]) for r in res)
dw = max(np.abs(r[2] - base[2]).max() for r in res)
dst = max(max(np.abs(np.array(r[3]["w"]) - np.array(base[3]["w"])).max(), np.abs(np.array(r[3]["D"]) - np.array(base[3]["D"])).max()) for r in res)
dm = max(np.abs(np.array(r[4]) - np.array(base[4])).max() for r in res)
assert dl < 1e-9 and dg < 1e-9 and ds < 1e-9, (dl, dg, ds)
assert dw < 1e-5 and dst < 1e-5 and dm < 1e-4, (dw, dst, dm)
assert np.abs(base[2]).min() > 0.1 and np.abs(np.array(base[3]["w"])).min() > 0.1, base[2]   # 係数が0でない学習であること
out.append(f"5 並び順を3通り入れ替え：尤度の差 {dl:.1e}、勾配の差 {dg:.1e}、係数の差 勝ち馬モデル {dw:.1e}・着順別モデル {dst:.1e}・人気だけ {dm:.1e}（学習した係数 {np.round(base[2], 3).tolist()}）")
# 6. 1着だけの尤度（stages=1）でも、1着同着は両方を数える（独立監査 第5回で見逃しが見つかった誤り：1頭だけ数える）
d1 = pd.DataFrame([{"rid": "x", "pos": p, "a": v, "b": 0.0, "c": 0.0} for p, v in ((1, 0.3), (1, -0.2), (3, 0.5), (4, 0.0))])
P1 = pl.pack(d1, COLS); w1 = np.array([1.0, 0.0, 0.0]); e = np.exp(d1.a.to_numpy()); pr = e / e.sum()
assert abs(-pl._loglik(w1, P1, 0.0, 1)[0] - np.log(pr[0] + pr[1])) < 1e-12, (pl._loglik(w1, P1, 0.0, 1)[0], np.log(pr[0] + pr[1]))
out.append("6 1着だけの尤度でも、1着同着の2頭の確率の合計になる")
print("\n".join("合格 " + x for x in out)); print("結果：全項目合格")
