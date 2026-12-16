# audit re-run of walkforward.run() logic; writes only under /tmp/audit. arg1: feature dir, arg2: out tag
import sys, pickle, json, time, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/research")
import walkforward as WF
from walkforward import pl, X, prod, FOLDS, SEED, arrays, fit_bw
FD, TAG = sys.argv[1], sys.argv[2]
races, EX = WF.load(); byid = {r["id"]: r for r in races}
rng = np.random.default_rng(SEED); bets, rows = [], []; cache = None
for name, a0, a1, b0, b1 in FOLDS:
    t0 = time.time(); df = pd.read_pickle(f"{FD}/feat_{a1}_{b1}.pkl")
    G = {rid: g for rid, g in df.groupby("rid", sort=False)}
    if name == "F8" and cache: W3, WM, bw = cache
    else:
        tr = df[(df.date >= a0) & (df.date <= a1)]
        W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3)
        trr = sorted(r for r in tr.rid.unique() if r in EX); samp = rng.choice(trr, min(6000, len(trr)), replace=False)
        bw = fit_bw(G, byid, EX, samp, W3, WM); cache = (W3, WM, bw)
    BW = {"f": bw, "t": bw}; te = df[(df.date >= b0) & (df.date <= b1)]
    print(name, "train", tr.date.min(), tr.date.max(), "test", te.date.min(), te.date.max(), "bw", np.round(bw, 3), flush=True)
    for rid in te.rid.unique():
        race = byid[rid]; a = arrays(G.get(rid), race, EX.get(rid), W3, WM)
        if not a: rows.append((name, rid, "na")); continue
        pr, _ = prod.exotic_probs(a["s_ai"], a["s_mk"], a["tri"], a["trio"], BW); pf, okf = pr["f"]
        if pf is None: rows.append((name, rid, "na")); continue
        o = a["trio"]; ev = pf * o; c3 = okf & (ev >= 1) & (pf >= 0.01) & (o >= 10)
        rows.append((name, rid, "buy" if c3.any() else "skip"))
        for i in np.where(c3)[0]:
            bets.append(dict(fold=name, rid=rid, date=race["date"], idx=int(i), odds=float(o[i]), p=float(pf[i]), ev=float(ev[i]), ret=a["pay_f"] if i == a["wf"] else 0))
    print(name, f"{time.time()-t0:.0f}s", flush=True)
pd.DataFrame(bets).to_pickle(f"/tmp/audit/wf_bets_{TAG}.pkl"); pd.DataFrame(rows, columns=["fold", "rid", "status"]).to_pickle(f"/tmp/audit/wf_races_{TAG}.pkl")
