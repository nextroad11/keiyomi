# audit re-run of trifecta production rule (B) and value-horse formation (C); arg1 feature dir, arg2 tag
import sys, pickle, time, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, prod, stage
from walkforward import FOLDS, SEED, load
from tri_points import arrays, fit_t2, COLS
from tri_wide import idx_of
from tri_form import form
FD, TAG = sys.argv[1], sys.argv[2]
races, EX = load(); byid = {r["id"]: r for r in races}; rng = np.random.default_rng(SEED); bets, fb, nr = [], [], {}
for name, a0, a1, b0, b1 in FOLDS:
    t0 = time.time(); df = pd.read_pickle(f"{FD}/feat_{a1}_{b1}.pkl"); G = {rid: g for rid, g in df.groupby("rid", sort=False)}
    if name != "F8":
        tr = df[(df.date >= a0) & (df.date <= a1)]
        ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
        trr = sorted(r for r in tr.rid.unique() if r in EX); samp = rng.choice(trr, min(6000, len(trr)), replace=False)
        bw = fit_t2([a for a in (arrays(G.get(r), byid.get(r), EX.get(r)) for r in samp) if a], ST)
    te = df[(df.date >= b0) & (df.date <= b1)]; nr[name] = 0
    for rid in te.rid.unique():
        a = arrays(G.get(rid), byid[rid], EX.get(rid))
        if not a: continue
        nr[name] += 1; n = a["n"]; o = a["tri"]; d = byid[rid]["date"]
        st_t, st_m = stage.tri_probs(a["Xg"], a["lm"], ST); q, ok = X.market_prob(o)
        if ok.sum() == 0: continue
        p = X.blend([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], bw, ok); ev = p * o
        idx = np.where(ok & (ev >= 1) & (p >= 0.01))[0]; idx = idx[np.argsort(-p[idx])][:5]
        for i in idx: bets.append((name, rid, d, float(p[i]), float(o[i]), a["pay"] if i == a["wt"] else 0))
        if n >= 8:
            P, _, _ = X.perms(n); ev0 = np.where(ok, ev, 0); win_ai = np.bincount(P[:, 0], weights=p, minlength=n)
            gp = np.where(ok & (ev0 >= 1.0) & (p >= 0.001), p, 0)
            v1 = np.bincount(P[:, 0], weights=gp, minlength=n); va = v1 + np.bincount(P[:, 1], weights=gp, minlength=n) + np.bincount(P[:, 2], weights=gp, minlength=n)
            r_v1 = list(np.argsort(-(v1 + 1e-9 * win_ai))); r_va = list(np.argsort(-(va + 1e-9 * win_ai))); r_val = r_v1[:2] + [h for h in r_va if h not in r_v1[:2]]
            ix = idx_of(P, n, form(r_val)); ix = ix[ok[ix]]
            if len(ix) >= 6: fb.append((name, rid, d, len(ix), float(ev0[ix].mean()), a["pay"] if a["wt"] in ix else 0))
    print(name, nr[name], np.round(bw, 3), f"{time.time()-t0:.0f}s", flush=True)
pd.DataFrame(bets, columns=["fold", "rid", "date", "p", "odds", "ret"]).to_pickle(f"/tmp/audit/tri_bets_{TAG}.pkl")
pd.DataFrame(fb, columns=["fold", "rid", "date", "pts", "mev", "ret"]).to_pickle(f"/tmp/audit/form_{TAG}.pkl")
print("N", sum(nr.values()))
