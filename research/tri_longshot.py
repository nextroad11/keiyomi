"""3連単の高配当（500倍以上など）を狙えるか（年ごとの時系列検証、ペーパーのみ）。
tri_points.py と同じ学習の作り方。オッズ帯ごとに「AIの確率の合計・人気の確率の合計・実際に来た割合」と、高配当だけを買う買い方の成績を見る。"""
import sys, json, time, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, stage, feats  # noqa: E402
from walkforward import FOLDS, SEED, load
from tri_points import arrays, fit_t2, COLS, boot

BANDS = [0, 30, 100, 500, 2000, 1e9]
VAR = {"500倍以上・期待値1以上・確率0.1%以上・5点まで": (500, 1.0, 0.001, 5),
       "500倍以上・期待値1以上・確率0.1%以上・10点まで": (500, 1.0, 0.001, 10),
       "500倍以上・期待値1.25以上・確率0.1%以上・5点まで": (500, 1.25, 0.001, 5),
       "100倍以上・期待値1以上・確率0.3%以上・5点まで": (100, 1.0, 0.003, 5),
       "500倍以上・期待値を見ずAIの確率の高い順10点": (500, 0.0, 0.0, 10)}


def run():
    races, EX = load(); byid = {r["id"]: r for r in races}; rng = np.random.default_rng(SEED)
    cal, bets = [], []
    for name, a0, a1, b0, b1 in FOLDS:
        t0 = time.time(); df = feats.cached(races, a1, b1); G = {rid: g for rid, g in df.groupby("rid", sort=False)}
        if name != "F8":
            tr = df[(df.date >= a0) & (df.date <= a1)]
            ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
            trr = sorted(r for r in tr.rid.unique() if r in EX); samp = rng.choice(trr, min(6000, len(trr)), replace=False)
            bw = fit_t2([a for a in (arrays(G.get(r), byid.get(r), EX.get(r)) for r in samp) if a], ST)
        te = df[(df.date >= b0) & (df.date <= b1)]
        for rid in te.rid.unique():
            a = arrays(G.get(rid), byid[rid], EX.get(rid))
            if not a: continue
            st_t, st_m = stage.tri_probs(a["Xg"], a["lm"], ST); q, ok = X.market_prob(a["tri"])
            if ok.sum() == 0: continue
            p = X.blend([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], bw, ok); o = a["tri"]; ev = p * o
            b = np.digitize(o, BANDS) - 1
            for k in range(len(BANDS) - 1):
                m = ok & (b == k)
                cal.append((name, rid, k, float(p[m].sum()), float(q[m].sum()), int(m[a["wt"]]), int(m.sum())))
            for vn, (omin, th, pmin, cap) in VAR.items():
                idx = np.where(ok & (o >= omin) & (ev >= th) & (p >= pmin))[0]
                idx = idx[np.argsort(-(ev[idx] if th > 0 else p[idx]))][:cap]
                for i in idx:
                    bets.append((vn, name, rid, byid[rid]["date"], float(p[i]), float(o[i]), a["pay"] if i == a["wt"] else 0))
        print(name, f"{time.time()-t0:.0f}秒", flush=True)
    C = pd.DataFrame(cal, columns=["fold", "rid", "band", "p_ai", "p_mkt", "hit", "n"]); B = pd.DataFrame(bets, columns=["v", "fold", "rid", "date", "p", "odds", "ret"])
    C.to_pickle("/tmp/research/tri_ls_cal.pkl"); B.to_pickle("/tmp/research/tri_ls_bets.pkl")


def summary():
    C = pd.read_pickle("/tmp/research/tri_ls_cal.pkl"); B = pd.read_pickle("/tmp/research/tri_ls_bets.pkl"); N = C.rid.nunique()
    lab = ["30倍未満", "30〜100倍", "100〜500倍", "500〜2000倍", "2000倍以上"]
    t = C.groupby("band").agg(実際に来た割合=("hit", "mean"), AIの確率=("p_ai", "mean"), 人気の確率=("p_mkt", "mean"), 組数=("n", "mean"))
    t.index = lab; print("対象", N, "レース"); print(t.round(3).to_string())
    out = {"cal": t.round(4).reset_index().to_dict("records"), "bets": []}
    for vn in VAR:
        b = B[B.v == vn]; rr = b.groupby("rid").ret.sum(); lo, hi = boot(b); s = np.sort(b.ret.values)[::-1]
        fr = b.groupby("fold").apply(lambda x: x.ret.sum() / (len(x) * 100))
        r = dict(買い方=vn, 買ったレース割合=round(len(rr) / N, 3), 平均点数=round(len(b) / len(rr), 2), 的中レース=int((rr > 0).sum()),
                 的中率=round((rr > 0).mean(), 4), 回収率=round(b.ret.sum() / len(b) / 100, 3), 下限=round(lo, 3), 上限=round(hi, 3),
                 上位3つ除く=round((b.ret.sum() - s[:3].sum()) / len(b) / 100, 3), 百超え期間=f"{int((fr > 1).sum())}/{len(fr)}")
        out["bets"].append(r); print(r)
    json.dump(out, open("/tmp/research/tri_longshot_summary.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    summary() if sys.argv[1:] == ["summary"] else run()
