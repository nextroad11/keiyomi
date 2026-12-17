# 監査役の独立計算：市場基準モデル（1期間）。開発者の pl.py・stage.py・market_baselines.py・exotic.py・odds_codec.py は使わない。
# 入力：作業用データ（races.pkl・ex.pkl・pairs.pkl）と、特徴量キャッシュの列 rid/date/no/pos/odds と 19項目の z_*（z_* は開発者の特徴量。単勝の確率は自分で作る）。
import sys, pickle, base64, itertools, json, time, array
import numpy as np, pandas as pd
from scipy.optimize import minimize
FOLD = sys.argv[1] if len(sys.argv) > 1 else "F7"
FOLDS = {"F1": ("20170301", "20190531", "20190601", "20200531"), "F7": ("20220301", "20250531", "20250601", "20260531"), "F8": ("20220301", "20250531", "20260601", "20261113"), "F4": ("20190301", "20220531", "20220601", "20230531")}
a0, a1, b0, b1 = FOLDS[FOLD]; CUT = "20261113"
import glob
fp = sys.argv[2]; df = pd.read_pickle(fp); df = df[df.date <= CUT]
FE = ["fig_last", "fig_best", "fig_mean", "f3_last", "f3_best", "pos_last", "pos_mean", "front", "days", "dist_chg", "cls_chg", "surf_new", "debut", "runs_log", "jk_rate", "weight", "body_diff", "age", "female"]
Zc = ["z_" + c for c in FE]
df = df[(df.date >= a0) & (df.date <= b1)][["rid", "date", "no", "pos", "odds"] + Zc].copy()
n_all_tr = df[(df.date <= a1)].rid.nunique(); n_all_te = df[(df.date >= b0) & (df.date <= b1)].rid.nunique()
races = {r["id"]: r.get("odds_final") or {} for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if a0 <= r["date"] <= b1}
EX = pickle.load(open("/tmp/ten/ex.pkl", "rb")); PAIRS = pickle.load(open("/tmp/ten/pairs.pkl", "rb"))
def u4(s): a = array.array("I"); a.frombytes(base64.b64decode(s)); return np.array(a, float)
rows = []; MK = {}; why = {"複勝": 0, "馬連ワイド": 0, "3連": 0, "上位3頭": 0}
for rid, g in df.groupby("rid", sort=False):
    nos = [int(x) for x in g.no]; n = len(nos); of = races[rid]; ok = True
    inv = 1 / g.odds.to_numpy(float); lw = np.log(inv / inv.sum())
    pm = np.array([(of.get(str(x)) or {}).get("pmin") or np.nan for x in nos], float); px = np.array([(of.get(str(x)) or {}).get("pmax") or np.nan for x in nos], float)
    if not (np.isfinite(pm).all() and np.isfinite(px).all() and (pm > 0).all() and (px > 0).all()): why["複勝"] += 1; ok = False
    pv = PAIRS.get(rid); mq = np.zeros(n); mw = np.zeros(n)
    if pv and pv.get("umaren") and pv.get("wide") and set(nos) <= set(pv["nos"]):
        ks = list(itertools.combinations(sorted(pv["nos"]), 2)); um = u4(pv["umaren"]) / 10; wd = u4(pv["wide"]) / 10; at = {x: i for i, x in enumerate(nos)}
        for i, (a, b) in enumerate(ks):
            if a in at and b in at:
                if um[i] > 0: mq[at[a]] += 1 / um[i]; mq[at[b]] += 1 / um[i]
                if wd[2 * i] > 0: v = 2 / (wd[2 * i] + wd[2 * i + 1]); mw[at[a]] += v; mw[at[b]] += v
    if not ((mq > 0).all() and (mw > 0).all()): why["馬連ワイド"] += 1; ok = False
    v = EX.get(rid); m3 = None
    if v:
        en = list(v["nos"]); ne = len(en); tri = u4(v["tri"]) / 10; trio = u4(v["trio"]) / 10
        if len(tri) == ne * (ne - 1) * (ne - 2) and len(trio) == ne * (ne - 1) * (ne - 2) // 6 and set(nos) <= set(en) and (tri > 0).any() and (trio > 0).any():
            q = np.where(tri > 0, 1 / np.where(tri > 0, tri, 1), 0); q /= q.sum()
            PE = np.array(list(itertools.permutations(range(ne), 3))); m3 = np.stack([np.bincount(PE[:, k], weights=q, minlength=ne) for k in range(3)], 1)[[en.index(x) for x in nos]]
            MK[rid] = (en, q, PE)
    if m3 is None: why["3連"] += 1; ok = False
    if (g.pos <= 3).sum() < 3: why["上位3頭"] += 1; ok = False
    if not ok: continue
    a = 1 / pm; b = 1 / px
    F = np.column_stack([lw, np.log(a / a.sum()), np.log(b / b.sum()), np.log(mq / mq.sum()), np.log(mw / mw.sum()), np.log(np.clip(m3, 1e-6, None))])
    for i in range(n): rows.append((rid, g.date.iloc[0], nos[i], g.pos.iloc[i], *F[i], *g[Zc].iloc[i].to_numpy(float)))
MC = ["lw", "lpl", "lph", "lq", "lwd", "lm1", "lm2", "lm3"]
D = pd.DataFrame(rows, columns=["rid", "date", "no", "pos"] + MC + Zc)
tr = D[D.date <= a1]; te = D[(D.date >= b0) & (D.date <= b1)]
print(FOLD, "特徴量のあるレース 学習", n_all_tr, "採点", n_all_te, "| そろうレース 学習", tr.rid.nunique(), "採点", te.rid.nunique(), "外した理由（重なりあり、期間全体）", why, flush=True)

def pack(d, cols):
    gs = [g for _, g in d.groupby("rid", sort=False)]; R = len(gs); N = max(len(g) for g in gs); X = np.zeros((R, N, len(cols))); M = np.zeros((R, N), bool); O = []; Orace = []
    for r, g in enumerate(gs):
        n = len(g); X[r, :n] = g[cols].to_numpy(float); M[r, :n] = True; pos = g.pos.to_numpy(float)
        grp = [[i for i in range(n) if pos[i] == v] for v in (1, 2, 3)]; grp = [x for x in grp if x]
        seqs = {tuple(itertools.chain.from_iterable(c))[:3] for c in itertools.product(*[itertools.permutations(x) for x in grp])}
        for q in sorted(seqs): O.append(q); Orace.append(r)
    return X, M, np.array(O), np.array(Orace), [g.rid.iloc[0] for g in gs], [g.date.iloc[0] for g in gs]

def nll_grad(S, M, O, Orace, R):
    """S: [3][R,N] 着順ごとのスコア。戻り値：−Σ_r log Σ_{並び} P(並び)、各 S_k への勾配 [3][R,N]"""
    A = len(O); ar = np.arange(A); alive = M[Orace].copy(); lp = np.zeros(A); parts = []
    for k in range(3):
        s = np.where(alive, S[k][Orace], -np.inf); mx = s.max(1, keepdims=True); e = np.exp(s - mx); Zs = e.sum(1)
        lp += S[k][Orace, O[:, k]] - mx[:, 0] - np.log(Zs); P = e / Zs[:, None]; g = -P; g[ar, O[:, k]] += 1; parts.append(g); alive[ar, O[:, k]] = False
    mxr = np.full(R, -np.inf); np.maximum.at(mxr, Orace, lp); w = np.exp(lp - mxr[Orace]); tot = np.bincount(Orace, weights=w, minlength=R); ll = (mxr + np.log(tot)).sum(); w = w / tot[Orace]
    G = []
    for k in range(3):
        g = np.zeros_like(S[k]); np.add.at(g, Orace, parts[k] * w[:, None]); G.append(g)
    return -ll, G, mxr + np.log(tot)

def fit(d, cols, single=False):
    X, M, O, Orace, _, _ = pack(d, cols); R, N, K = X.shape
    def f(th):
        if single:
            s = X @ th; v, G, _ = nll_grad([s, s, s], M, O, Orace, R); g = -np.einsum("rnk,rn->k", X, G[0] + G[1] + G[2])
            return v + 3 * th @ th, g + 6 * th
        w = th[:K]; d2 = th[K:2 * K]; d3 = th[2 * K:]
        v, G, _ = nll_grad([X @ w, X @ (w + d2), X @ (w + d3)], M, O, Orace, R)
        gk = [-np.einsum("rnk,rn->k", X, G[k]) for k in range(3)]
        return v + 3 * w @ w + 30 * (d2 @ d2 + d3 @ d3), np.r_[gk[0] + gk[1] + gk[2] + 6 * w, gk[1] + 60 * d2, gk[2] + 60 * d3]
    r = minimize(f, np.zeros(K if single else 3 * K), jac=True, method="L-BFGS-B", options={"maxiter": 5000, "maxfun": 20000, "ftol": 1e-14, "gtol": 1e-8})
    th = r.x; return (th, th * 0, th * 0) if single else (th[:K], th[K:2 * K], th[2 * K:]), r

def evaluate(d, cols, par):
    X, M, O, Orace, rids, dates = pack(d, cols); w, d2, d3 = par
    _, _, ll = nll_grad([X @ w, X @ (w + d2), X @ (w + d3)], M, O, Orace, len(X)); return pd.Series(-ll, index=rids), dates

SETS = {"A": ["lw"], "B": ["lw"], "C": MC[:3], "D": MC[:5], "E2": MC, "G_B": ["lw"] + Zc, "G_E": MC + Zc}
res = {}; coef = {}
for m, cols in SETS.items():
    t = time.time(); par, r = fit(tr, cols, single=(m == "A")); s, dates = evaluate(te, cols, par); res[m] = s; coef[m] = [np.round(p, 4).tolist() for p in par]
    print(m, "3連単の対数損失", round(float(s.mean()), 5), "反復", r.nit, r.message[:40] if isinstance(r.message, str) else r.message, f"{time.time()-t:.0f}秒", "係数(先頭)", np.round(par[0][:8], 4).tolist(), np.round(par[1][:3], 4).tolist(), np.round(par[2][:3], 4).tolist(), flush=True)
# E1：3連単オッズそのもの（係数なし）。出走した馬だけの並びに限って合計1にし、当たりの並び（同着は全部）の確率を足す
e1 = {}; e1raw = {}
for rid, g in te.groupby("rid", sort=False):
    en, q, PE = MK[rid]; nos = [int(x) for x in g.no]; pos = dict(zip(nos, g.pos.to_numpy(float)))
    present = np.array([x in set(nos) for x in en]); keep = present[PE].all(1); tot = q[keep].sum()
    grp = [[x for x in nos if pos[x] == v] for v in (1, 2, 3)]; grp = [x for x in grp if x]
    seqs = {tuple(itertools.chain.from_iterable(c))[:3] for c in itertools.product(*[itertools.permutations(x) for x in grp])}
    idx = {tuple(p): i for i, p in enumerate(PE.tolist())}; p = sum(q[idx[tuple(en.index(x) for x in s)]] for s in seqs)
    e1[rid] = -np.log(max(1e-12, p / tot)); e1raw[rid] = (p, tot)
res["E1"] = pd.Series(e1); print("E1", round(float(res["E1"].mean()), 5), "当たりの並びのオッズが0のレース", sum(1 for p, t in e1raw.values() if p == 0), "出走馬以外を含む並びに確率があるレース", sum(1 for p, t in e1raw.values() if t < 1 - 1e-9))
R = pd.DataFrame(res); R["date"] = dates if len(dates) == len(R) else None
R.to_pickle(f"/tmp/audit9/mb_own_{FOLD}.pkl"); json.dump(coef, open(f"/tmp/audit9/mb_own_{FOLD}_coef.json", "w"))
print(R.drop(columns="date").mean().round(5).to_dict())
dev = json.load(open("/home/claude/rs/research/results/20261217_market_baselines.json"))
print("開発者の記録", {m: dev["期間ごとの平均"]["nll_tri"][m][FOLD] for m in list(SETS) + ["E1"]}, dev["folds"][FOLD]["学習レース"], dev["folds"][FOLD]["採点レース"])
print("開発者の係数 B", dev["folds"][FOLD]["係数"]["B"], "E2 w", dev["folds"][FOLD]["係数"]["E2"]["w"])
def ci(a, b, n=3000):
    x = pd.DataFrame({"date": R.date, "d": R[a] - R[b]}).groupby("date").d.agg(["sum", "size"]); rng = np.random.default_rng(11); s, c = x["sum"].values, x["size"].values
    bt = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(x), len(x)) for _ in range(n))]; return [round(float(s.sum() / c.sum()), 5)] + np.percentile(bt, [2.5, 97.5]).round(5).tolist()
for a, b in (("G_B", "B"), ("G_B", "D"), ("G_B", "E1"), ("G_B", "E2"), ("G_E", "E2"), ("E1", "E2"), ("D", "B")): print(f"{a}−{b}", ci(a, b))
