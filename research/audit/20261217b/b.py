"""Task3: 単勝オッズだけのモデルに着順ごとの自由度を与えたときの比較（各期間の学習データで学習、採点期間で評価）"""
import sys, pickle, json, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, prod
from scipy.optimize import minimize
FOLDS = [("F1", "20170301", "20190531", "20190601", "20200531"), ("F2", "20170301", "20200531", "20200601", "20210531"),
         ("F3", "20180301", "20210531", "20210601", "20220531"), ("F4", "20190301", "20220531", "20220601", "20230531"),
         ("F5", "20200301", "20230531", "20230601", "20240531"), ("F6", "20210301", "20240531", "20240601", "20250531"),
         ("F7", "20220301", "20250531", "20250601", "20260531"), ("F8", "20220301", "20250531", "20260601", "20261113")]
COLS = ["logp_mkt"] + prod.Z; K = len(COLS)

def design(P, kind):
    """kind: 'm1' 人気1係数 / 'm3' 人気・着順ごと / 'mflex' 人気の曲がり(logp, logp^2, p)×着順ごと / 'a1' AI共通 / 'a3' AI＋人気の係数だけ着順ごと"""
    X = P["X"]; lp = X[:, :, :1]; Zs = X[:, :, 1:]; z0 = np.zeros_like(lp)
    out = []
    for k in range(3):
        e = [lp if j == k else z0 for j in range(3)]
        if kind == "m1": out.append(lp)
        elif kind == "m3": out.append(np.concatenate(e, 2))
        elif kind == "mflex":
            b = np.concatenate([lp, lp ** 2 / 10, np.exp(lp)], 2); zb = np.zeros_like(b)
            out.append(np.concatenate([b if j == k else zb for j in range(3)], 2))
        elif kind == "a1": out.append(X)
        elif kind == "a3": out.append(np.concatenate(e + [Zs], 2))
    return out

def ll(theta, Xs, M, O, l2, per_race=False):
    R = np.arange(len(M)); alive = M.copy(); L = np.zeros(len(M)); g = np.zeros_like(theta); ST = np.zeros((len(M), 3))
    for k in range(3):
        s = Xs[k] @ theta; o = O[:, k]; ok = o >= 0
        sk = np.where(alive, s, -1e9); mx = sk.max(1, keepdims=True); e = np.exp(sk - mx) * alive; Z = e.sum(1, keepdims=True); p = e / Z
        v = s[R[ok], o[ok]] - (np.log(Z[ok, 0]) + mx[ok, 0]); L[ok] += v; ST[ok, k] = v
        g += (Xs[k][R[ok], o[ok]] - (p[ok][:, :, None] * Xs[k][ok]).sum(1)).sum(0)
        alive[R[ok], o[ok]] = False
    if per_race: return -L, -ST
    return -(L.sum() - l2 * theta @ theta), -(g - 2 * l2 * theta)

KINDS = ["m1", "m3", "mflex", "a1", "a3"]; rows = []; meta = json.load(open("/tmp/research/wf_meta.json")); cache = None; par = {}
for name, a0, a1, b0, b1 in FOLDS:
    df = pd.read_pickle(f"/tmp/research/feat3_{a1}_{b1}.pkl")
    te = df[(df.date >= b0) & (df.date <= b1)]; Pte = pl.pack(te, COLS); dates = te.groupby("rid", sort=False).date.first().reindex(Pte["rids"]).to_numpy()
    if name == "F8" and cache: th = cache
    else:
        tr = df[(df.date >= a0) & (df.date <= a1)]; Ptr = pl.pack(tr, COLS); th = {}
        for kd in KINDS:
            Xs = design(Ptr, kd); x0 = np.zeros(Xs[0].shape[2])
            th[kd] = minimize(ll, x0, args=(Xs, Ptr["M"], Ptr["O"], 3.0), jac=True, method="L-BFGS-B", options={"maxiter": 2000}).x
        cache = th; del tr, Ptr
    par[name] = {k: np.round(v, 4).tolist() for k, v in th.items() if k in ("m1", "m3", "mflex")} | {"a3_lam": np.round(th["a3"][:3], 4).tolist(), "a1_lam": round(float(th["a1"][0]), 4)}
    d = {"fold": name, "rid": Pte["rids"], "date": dates, "has3": (Pte["O"] >= 0).all(1)}
    for kd in KINDS:
        L, ST = ll(th[kd], design(Pte, kd), Pte["M"], Pte["O"], 0, per_race=True); d[kd] = L
        for k in range(3): d[f"{kd}_s{k+1}"] = ST[:, k]
    d = pd.DataFrame(d); rows.append(d)
    # 開発者の記録との一致
    print(name, "races", len(d), "nll_top3_mkt mine %.6f theirs %.6f | nll_top3_ai mine %.6f theirs %.6f" % (d.m1.mean(), meta[name]["nll_top3_mkt"], d.a1.mean(), meta[name]["nll_top3_ai"]), flush=True)
    del df, te, Pte
D = pd.concat(rows, ignore_index=True); D.to_pickle("/tmp/audit3/top3_per_race.pkl"); json.dump(par, open("/tmp/audit3/top3_params.json", "w"), indent=1)
print(json.dumps(par))
def boot(x, dates, n=2000, seed=1):
    g = pd.DataFrame({"x": x, "d": dates}).groupby("d").x.agg(["sum", "size"]); s, c = g["sum"].to_numpy(), g["size"].to_numpy()
    rng = np.random.default_rng(seed); v = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(g), len(g)) for _ in range(n))]
    return np.percentile(v, [2.5, 97.5])
PAIRS = [("m1", "a1", "開発者の比較：人気1係数 − AI"), ("m1", "m3", "人気1係数 − 人気・着順ごと(3係数)"), ("m1", "mflex", "人気1係数 − 人気の曲がり×着順ごと(9係数)"),
         ("m3", "a1", "人気・着順ごと − AI"), ("mflex", "a1", "人気の曲がり×着順ごと − AI"), ("m3", "a3", "人気・着順ごと − AI(人気係数を着順ごと)"), ("mflex", "a3", "人気の曲がり×着順ごと − AI(人気係数を着順ごと)")]
for a, b, lab in PAIRS:
    x = (D[a] - D[b]).to_numpy(); l, h = boot(x, D.date.to_numpy())
    pf = D.assign(x=x).groupby("fold").x.mean().round(4).tolist()
    st = [round(float((D[f"{a}_s{k}"] - D[f"{b}_s{k}"]).mean()), 4) for k in (1, 2, 3)]
    print(f"{lab}: 全体 {x.mean():+.4f} 95%[{l:+.4f},{h:+.4f}] プラスの期間 {sum(v > 0 for v in pf)}/8 期間別 {pf} 着順別(1,2,3着) {st}")
for sub, lab in ((D.fold.isin(["F1","F2","F3","F4","F5","F6"]), "F1-F6"),):
    for a, b, l2 in PAIRS:
        x = (D[a] - D[b])[sub].to_numpy(); l, h = boot(x, D.date[sub].to_numpy()); print(f"  {lab} {l2}: {x.mean():+.4f} [{l:+.4f},{h:+.4f}]")
print("レース数", len(D), "開催日", D.date.nunique(), "3着まで揃うレース", int(D.has3.sum()))
