"""フォーメーションの改善（第2回）：着順ごとに馬を選ぶ／レースごとに形（6〜36点）を選ぶ。
基準（期待値の平均の下限）は F1〜F5 だけで決め、F6〜F8 で確かめる（選び直しによる良く見えすぎを抑える）。ペーパーのみ。"""
import sys, json, time, itertools, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, stage, feats  # noqa: E402
from walkforward import FOLDS, SEED, load
from tri_points import arrays, fit_t2, COLS
from tri_wide import idx_of
from tri_form import bt

GRIDS = [(1, 2, 3), (1, 3, 4), (1, 3, 5), (1, 4, 6), (2, 3, 4), (2, 3, 5), (2, 4, 5), (2, 4, 6), (2, 5, 6), (3, 4, 5), (3, 5, 6), (1, 5, 7), (2, 4, 7)]


def combos(A, B, C):
    return [(a, b, c) for a in A for b in B for c in C if len({a, b, c}) == 3]


def run():
    races, EX = load(); byid = {r["id"]: r for r in races}; rng = np.random.default_rng(SEED); bets = []; NR = {}
    for name, a0, a1, b0, b1 in FOLDS:
        t0 = time.time(); df = feats.cached(races, a1, b1); G = {rid: g for rid, g in df.groupby("rid", sort=False)}
        if name != "F8":
            tr = df[(df.date >= a0) & (df.date <= a1)]
            ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
            trr = sorted(r for r in tr.rid.unique() if r in EX); samp = rng.choice(trr, min(6000, len(trr)), replace=False)
            bw = fit_t2([a for a in (arrays(G.get(r), byid.get(r), EX.get(r)) for r in samp) if a], ST)
        te = df[(df.date >= b0) & (df.date <= b1)]; NR[name] = 0
        for rid in te.rid.unique():
            a = arrays(G.get(rid), byid[rid], EX.get(rid))
            if not a or a["n"] < 8: continue
            n = a["n"]; P, _, _ = X.perms(n); o = a["tri"]
            st_t, st_m = stage.tri_probs(a["Xg"], a["lm"], ST); q, ok = X.market_prob(o)
            if ok.sum() == 0: continue
            NR[name] += 1; d = byid[rid]["date"]
            p = X.blend([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], bw, ok); ev = np.where(ok, p * o, 0)
            for gth in (1.0, 1.1):  # 「割に合う並び」の基準
                gp = np.where(ok & (ev >= gth) & (p >= 0.001), p, 0)
                v = [np.bincount(P[:, k], weights=gp, minlength=n) + 1e-9 * np.bincount(P[:, k], weights=p, minlength=n) for k in range(3)]
                r = [list(np.argsort(-x)) for x in v]; va = v[0] + v[1] + v[2]; r_va = list(np.argsort(-va)); r_nest = r[0][:2] + [h for h in r_va if h not in r[0][:2]]
                def rec(label, cs):
                    idx = idx_of(P, n, cs); idx = idx[ok[idx]]
                    if 6 <= len(idx) <= 36:
                        bets.append((f"{label}（基準{gth}）", name, rid, d, len(idx), float(ev[idx].mean()), a["pay"] if a["wt"] in idx else 0))
                        return float(ev[idx].mean()), idx
                    return None, None
                rec("前回の作り方 2×4×6", combos(r_nest[:2], r_nest[:4], r_nest[:6]))
                rec("着順ごとに馬を選ぶ 2×4×6", combos(r[0][:2], r[1][:4], r[2][:6]))
                best = None
                for ga, gb, gc in GRIDS:
                    cs = combos(r[0][:ga], r[1][:gb], r[2][:gc]); idx = idx_of(P, n, cs); idx = idx[ok[idx]]
                    if 6 <= len(idx) <= 36:
                        m = float(ev[idx].mean())
                        if best is None or m > best[0]: best = (m, idx)
                if best:
                    bets.append((f"着順ごと＋レースごとに形を選ぶ 6〜36点（基準{gth}）", name, rid, d, len(best[1]), best[0], a["pay"] if a["wt"] in best[1] else 0))
        print(name, f"{time.time()-t0:.0f}秒", flush=True)
    pd.DataFrame(bets, columns=["c", "fold", "rid", "date", "pts", "mev", "ret"]).to_pickle("/tmp/research/tri_form2.pkl"); json.dump(NR, open("/tmp/research/tri_form2_n.json", "w"))


def summary():
    B = pd.read_pickle("/tmp/research/tri_form2.pkl"); NR = json.load(open("/tmp/research/tri_form2_n.json"))
    DEV = ["F1", "F2", "F3", "F4", "F5"]; TEST = ["F6", "F7", "F8"]; nd = sum(NR[f] for f in DEV); nt = sum(NR[f] for f in TEST); rows = []
    roi = lambda b: b.ret.sum() / b.pts.sum() / 100 if len(b) else np.nan
    for cn, b in B.groupby("c", sort=False):
        dev, te = b[b.fold.isin(DEV)], b[b.fold.isin(TEST)]
        best = max(((roi(dev[dev.mev >= th]), th) for th in (0.9, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2) if (dev.mev >= th).sum() >= 0.05 * nd), default=(np.nan, None))
        th = best[1]
        if th is None: continue
        s = te[te.mev >= th]; lo, hi = bt(s) if len(s) > 30 else (np.nan, np.nan); allb = b[b.mev >= th]; la, ha = bt(allb)
        rows.append(dict(買い方=cn, 全レース回収率=round(roi(b), 3), 選んだ基準=th, 基準決め期間=round(best[0], 3), 確かめ期間=round(roi(s), 3), 下限=round(lo, 3), 上限=round(hi, 3),
                         確かめ買うレース=f"{len(s)/nt:.1%}", 平均点数=round(s.pts.mean(), 1), 的中率=f"{(s.ret>0).mean():.1%}", 的中数=int((s.ret > 0).sum()),
                         通し8期間=round(roi(allb), 3), 通し下限=round(la, 3), 通し上限=round(ha, 3)))
    R = pd.DataFrame(rows); pd.set_option("display.width", 320); print(R.to_string(index=False)); json.dump(rows, open("/tmp/research/tri_form2_summary.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    summary() if sys.argv[1:] == ["summary"] else run()
