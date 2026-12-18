"""重みの推定の不確実性を信頼区間に入れる（第5回指示書 第6項、研究側の独立監査 #22）。研究環境だけ。
対象：3連複・期待値1.0以上（walkforward.py と同じ買い方・同じ期間 F1〜F8・同じデータ）。確定オッズ。

やり方：
- 期間ごとに、勝ち馬モデル（W3・WM）は walkforward と同じに当てはめる（ここは固定）。
- 市場と混ぜる重み（BW）を、学習期間の**開催日の復元抽出**で B 回当てはめ直す（開催日ごとにまとめて引き、引かれた回数だけ重みをつける）。
- それぞれの重みで評価期間の買い目と払戻を出す。
- 信頼区間：重みの組 b を1つ選び、評価期間の開催日を復元抽出して回収率を出す、を繰り返した分布の2.5〜97.5%（重みの揺れと日の揺れの両方を含む）。
  比べるため、重みを固定した（いまの）日の復元抽出だけの幅も出す。
使い方：python3 research/weight_unc.py [B=20]  → /tmp/research/weight_unc.json と標準出力（時間がかかる：期間ごとに数分〜十数分）
"""
import sys, json, time
import numpy as np, pandas as pd
sys.path[:0] = ["/home/claude/rs/model", "/home/claude/rs/research"]
import walkforward as WF, pl, prod, exotic as X, feats  # noqa: E402
from scipy.optimize import minimize  # noqa: E402

B = int(sys.argv[1]) if len(sys.argv) > 1 else 20
SEED = 20261219
rng = np.random.default_rng(SEED)
races, EX = WF.load(); byid = {r["id"]: r for r in races}
out = {"B": B, "folds": {}}; all_bets = {b: [] for b in range(B + 1)}   # b=0 は重みを当てはめ直さない（いまの重み）


def prep_train(G, rids, W3, WM):
    dd = []
    for rid in rids:
        a = WF.arrays(G.get(rid), byid.get(rid), EX.get(rid), W3, WM)
        if not a or a["wf"] is None: continue
        n = a["n"]; pt, pmt = X.pl_tri(a["s_ai"]), X.pl_tri(a["s_mk"])
        q, ok = X.market_prob(np.where(a["mask_f"], a["trio"], 0)); ok = ok & a["mask_f"]
        if ok[a["wf"]]:
            dd.append((byid[rid]["date"], np.stack([np.log(q + 1e-9), np.log(X.trio_from_tri(pt, n) + 1e-12), np.log(X.trio_from_tri(pmt, n) + 1e-12)], 1).astype(np.float32), ok, a["wf"]))
    return dd


def fit_w(dd, wts):
    def nll(w):
        L = 0; Gr = np.zeros(3)
        for (d, Xm, ok, wi), k in zip(dd, wts):
            if k == 0: continue
            s = np.where(ok, Xm @ w, -1e9); mx = s.max(); e = np.exp(s - mx) * ok; Zs = e.sum(); p = e / Zs
            L += k * (s[wi] - mx - np.log(Zs)); Gr += k * (Xm[wi] - (p[:, None] * Xm).sum(0))
        return -L, -Gr
    r = minimize(nll, np.array([0.85, 0.7, -0.5]), jac=True, method="L-BFGS-B", options=pl.OPT)
    return r.x, bool(r.success)


cache = None
for name, a0, a1, b0, b1 in WF.FOLDS:
    t0 = time.time()
    df = feats.cached(races, a1, b1); G = {rid: g for rid, g in df.groupby("rid", sort=False)}
    if name == "F8" and cache:
        W3, WM, dd = cache
    else:
        tr = df[(df.date >= a0) & (df.date <= a1)]
        W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3, name=f"{name} 勝ち馬モデル"); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3, name=f"{name} 人気だけ")
        dd = prep_train(G, sorted(r for r in tr.rid.unique() if r in EX), W3, WM); cache = (W3, WM, dd)
    days = np.array(sorted({d for d, *_ in dd})); dix = {d: i for i, d in enumerate(days)}; ri = np.array([dix[d] for d, *_ in dd])
    ws = []; nfail = 0
    for b in range(B + 1):
        if b == 0:
            wts = np.ones(len(dd))
        else:
            cnt = np.bincount(rng.integers(0, len(days), len(days)), minlength=len(days)); wts = cnt[ri].astype(float)
        w, okf = fit_w(dd, wts); ws.append(w); nfail += (not okf)
    te = df[(df.date >= b0) & (df.date <= b1)]
    ev_arr = []
    for rid in te.rid.unique():
        a = WF.arrays(G.get(rid), byid[rid], EX.get(rid), W3, WM)
        if a: ev_arr.append((rid, byid[rid]["date"], a))
    for b, w in enumerate(ws):
        BW = {"f": list(w), "t": list(w)}
        for rid, date, a in ev_arr:
            pr, _ = prod.exotic_probs(a["s_ai"], a["s_mk"], a["tri"], np.where(a["mask_f"], a["trio"], 0), BW)
            pf, okf = pr["f"]
            if pf is None: continue
            o = a["trio"]; ev = pf * o; c3 = okf & (ev >= 1) & (pf >= 0.01) & (o >= 10)
            for i in np.where(c3)[0]:
                all_bets[b].append((name, date, a["pays_f"].get(int(i), 0)))
    rois = []
    for b in range(B + 1):
        x = [r for f, d, r in all_bets[b] if f == name]
        rois.append(sum(x) / (100 * len(x)) if x else float("nan"))
    out["folds"][name] = {"重み（いまの）": np.round(ws[0], 3).tolist(), "重みの標準偏差": np.round(np.std(ws[1:], axis=0), 3).tolist(),
                          "回収率（いまの重み）": round(rois[0], 4), "回収率（当てはめ直し）中央値・最小・最大": [round(float(np.nanmedian(rois[1:])), 4), round(float(np.nanmin(rois[1:])), 4), round(float(np.nanmax(rois[1:])), 4)],
                          "買い目の数（いまの・最小・最大）": [sum(1 for f, *_ in all_bets[0] if f == name), min(sum(1 for f, *_ in all_bets[b] if f == name) for b in range(1, B + 1)), max(sum(1 for f, *_ in all_bets[b] if f == name) for b in range(1, B + 1))],
                          "当てはめの失敗": nfail, "秒": round(time.time() - t0)}
    print(name, out["folds"][name], flush=True)
    json.dump(out, open("/tmp/research/weight_unc.json", "w"), ensure_ascii=False, indent=1)

# 全期間の信頼区間：固定の重み（日の入れ替えだけ）と、重みの揺れ込み
def per_day(bets):
    d = pd.DataFrame(bets, columns=["fold", "date", "ret"]).groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); d["c"] *= 100; return d
D0 = per_day(all_bets[0]); alld = sorted(set(D0.index) | {d for b in range(1, B + 1) for _, d, _ in all_bets[b]})
Ds = [per_day(all_bets[b]).reindex(alld, fill_value=0) for b in range(B + 1)]
fixed, mixed = [], []
for k in range(4000):
    idx = rng.integers(0, len(alld), len(alld))
    d = Ds[0].iloc[idx]; fixed.append(d.r.sum() / d.c.sum())
    d = Ds[1 + k % B].iloc[idx]; mixed.append(d.r.sum() / d.c.sum())
out["全期間"] = {"回収率（いまの重み）": round(float(Ds[0].r.sum() / Ds[0].c.sum()), 4),
                "95%の幅（日の入れ替えだけ）": [round(float(x), 4) for x in np.percentile(fixed, [2.5, 97.5])],
                "95%の幅（重みの揺れ込み）": [round(float(x), 4) for x in np.percentile(mixed, [2.5, 97.5])],
                "回収率（当てはめ直しごと）": [round(float(Ds[b].r.sum() / Ds[b].c.sum()), 4) for b in range(1, B + 1)]}
print("全期間", out["全期間"])
json.dump(out, open("/tmp/research/weight_unc.json", "w"), ensure_ascii=False, indent=1)
