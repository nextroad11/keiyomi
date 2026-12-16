import sys, numpy as np, pandas as pd
sys.path.insert(0, "/tmp/audit3"); sys.argv = ["x"]
import importlib.util, types
src = open("/tmp/audit3/b.py").read().split("KINDS = [")[0]
exec(src)
def design2(P):
    X = P["X"]; lp = X[:, :, :1]; Zs = X[:, :, 1:]; b = np.concatenate([lp, lp ** 2 / 10, np.exp(lp)], 2); zb = np.zeros_like(b)
    return [np.concatenate([b if j == k else zb for j in range(3)] + [Zs], 2) for k in range(3)]
D = pd.read_pickle("/tmp/audit3/top3_per_race.pkl"); out = []; cache = None
for name, a0, a1, b0, b1 in FOLDS:
    df = pd.read_pickle(f"/tmp/research/feat3_{a1}_{b1}.pkl"); te = df[(df.date >= b0) & (df.date <= b1)]; Pte = pl.pack(te, COLS)
    if not (name == "F8" and cache is not None):
        tr = df[(df.date >= a0) & (df.date <= a1)]; Ptr = pl.pack(tr, COLS); Xs = design2(Ptr)
        cache = minimize(ll, np.zeros(Xs[0].shape[2]), args=(Xs, Ptr["M"], Ptr["O"], 3.0), jac=True, method="L-BFGS-B", options={"maxiter": 3000}).x
    L, ST = ll(cache, design2(Pte), Pte["M"], Pte["O"], 0, per_race=True)
    out.append(pd.DataFrame({"rid": Pte["rids"], "aflex": L, "aflex_s1": ST[:, 0], "aflex_s2": ST[:, 1], "aflex_s3": ST[:, 2]})); del df, te, Pte
O = pd.concat(out, ignore_index=True); assert (O.rid.values == D.rid.values).all(); D = pd.concat([D, O.drop(columns="rid")], axis=1); D.to_pickle("/tmp/audit3/top3_per_race.pkl")
def boot(x, dates, n=2000, seed=1):
    g = pd.DataFrame({"x": x, "d": dates}).groupby("d").x.agg(["sum", "size"]); s, c = g["sum"].to_numpy(), g["size"].to_numpy()
    rng = np.random.default_rng(seed); v = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(g), len(g)) for _ in range(n))]
    return np.percentile(v, [2.5, 97.5])
for a, b in (("mflex", "aflex"), ("m1", "aflex"), ("a1", "aflex")):
    x = (D[a] - D[b]).to_numpy(); l, h = boot(x, D.date.to_numpy()); pf = D.assign(x=x).groupby("fold").x.mean().round(4).tolist()
    st = [round(float((D[f"{a}_s{k}"] - D[f"{b}_s{k}"]).mean()), 4) for k in (1, 2, 3)]
    print(f"{a} - {b}: {x.mean():+.4f} [{l:+.4f},{h:+.4f}] plus {sum(v > 0 for v in pf)}/8 {pf} stages {st}")
    s = D.fold.isin(["F1","F2","F3","F4","F5","F6"]).to_numpy(); l, h = boot(x[s], D.date.to_numpy()[s]); print(f"   F1-F6 {x[s].mean():+.4f} [{l:+.4f},{h:+.4f}]")
print("mean NLL/race:", {k: round(float(D[k].mean()), 4) for k in ["m1", "m3", "mflex", "a1", "a3", "aflex"]})
# 3連複：混ぜた確率 vs 3連複オッズの市場（wf_races.pkl に1レースごとの値あり）
W = pd.read_pickle("/tmp/research/wf_races.pkl"); print("wf_races columns", list(W.columns))
w = W.dropna(subset=["nll_trio", "nll_trio_mkt"]); x = (w.nll_trio_mkt - w.nll_trio).to_numpy(); l, h = boot(x, w.date.to_numpy())
print(f"trio: market(3連複オッズ) - blend: n={len(w)} {x.mean():+.4f} [{l:+.4f},{h:+.4f}] per fold {w.assign(x=x).groupby('fold').x.mean().round(4).tolist()}")
