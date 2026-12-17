# 監査役：fit_bw（3連複の混ぜる重み）と fit_t2（3連単）の初期値の安定性。開発者の関数をそのまま呼び、中の minimize を「初期値を変えて何回も解く」ものに差し替える。
import sys, json, numpy as np
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import scipy.optimize as so
import walkforward as wf, tri_points as tp, pl, prod, stage, feats
REC = {}
def multi(tag):
    def m(fun, x0, **kw):
        rng = np.random.default_rng(1); outs = []
        for x in [np.asarray(x0, float), np.zeros(3), np.array([1.0, 0.0, 0.0]), np.array([0.2, 1.5, 0.5]), rng.normal(0, 1, 3), rng.normal(0, 2, 3)]:
            r = so.minimize(fun, x, **kw); outs.append(dict(x0=np.round(x, 3).tolist(), x=r.x.tolist(), fun=float(r.fun), gmax=float(np.abs(r.jac).max()), nit=int(r.nit), ok=bool(r.success), msg=str(r.message)))
            if len(outs) == 1: first = r
        # ヘッセ行列（数値）で凸かどうか
        x = first.x; h = 1e-4; H = np.array([(fun(x + h * e)[1] - fun(x - h * e)[1]) / (2 * h) for e in np.eye(3)]); ev = np.linalg.eigvalsh((H + H.T) / 2)
        REC[tag] = dict(runs=outs, hess_eig=ev.tolist(), coef_maxdiff=float(max(np.abs(np.array(o["x"]) - np.array(outs[0]["x"])).max() for o in outs)), fun_reldiff=float((max(o["fun"] for o in outs) - min(o["fun"] for o in outs)) / abs(outs[0]["fun"])))
        return first
    return m
races, EX = wf.load(); byid = {r["id"]: r for r in races}
for name, a0, a1, b0, b1 in wf.FOLDS:
    if name not in sys.argv[1:]: continue
    df = feats.cached(races, a1, b1); G = {rid: g for rid, g in df.groupby("rid", sort=False)}; tr = df[(df.date >= a0) & (df.date <= a1)]
    W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3)
    trr = sorted(r for r in tr.rid.unique() if r in EX)
    wf.minimize = multi(name + " fit_bw"); bw = wf.fit_bw(G, byid, EX, trr, W3, WM); print(name, "fit_bw", np.round(bw, 4), json.dumps(REC[name + " fit_bw"], ensure_ascii=False)[:1500], flush=True)
    ST = stage.fit(pl.pack(tr, tp.COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
    items = [a for a in (tp.arrays2(G.get(r), byid.get(r), EX.get(r)) for r in trr) if a]
    tp.minimize = multi(name + " fit_t2"); t2 = tp.fit_t2(items, ST); print(name, "fit_t2", np.round(t2, 4), json.dumps(REC[name + " fit_t2"], ensure_ascii=False)[:1500], flush=True)
    del G, items
json.dump(REC, open("/tmp/audit9/bw_stab.json", "w"), ensure_ascii=False, indent=1)
for k, v in REC.items(): print(k, "係数の差の最大", v["coef_maxdiff"], "関数値の相対差", v["fun_reldiff"], "ヘッセ行列の固有値", np.round(v["hess_eig"], 1).tolist(), "収束", all(o["ok"] for o in v["runs"]))
