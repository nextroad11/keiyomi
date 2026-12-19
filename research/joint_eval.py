"""着順の結合分布（joint.py）と、いまの別々の作り方（3連複＝walkforward.py、3連単＝tri_points.py）を、同じレース・同じ期間で比べる。
第6回指示書 第6項。研究環境だけ。本番のモデルには入れない。買い方の規則は変えない（同じ規則で数え直すだけ）。
- 期間・学習の作り方は walkforward.py・tri_points.py と同じ（F1〜F8。F8 は F7 と同じ学習）。確定オッズ（発走前オッズではない）
- 結合分布の部品：市場の3連単（欠けた組は補う）・段ごとのモデル（AI・人気だけ）・PL（AI・人気だけ）の対数。重みは学習レースで
  3連単と3連複の負の対数尤度の和を最小にして1組だけ学ぶ
- 出すもの：3連複・3連単の負の対数尤度（同着は当たりの組の和）、整合（6通りの和 ÷ 3連複）の分布、補完の記録、
  同じ規則での買い目の数・当たり・払戻、「3連複は買わないのに、その3頭の3連単は買う」矛盾の数、補完できなかったレースの数と理由
使い方：python3 research/joint_eval.py [F1,F2,...]（既定は全部）。出力 /tmp/research/joint_eval_*.pkl・json"""
import sys, json, time, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, prod, stage, feats, scoring, joint as J  # noqa: E402
import walkforward as WF, tri_points as TP  # noqa: E402

NAMES = ["市場の3連単（補完つき）", "段ごと（AI）", "段ごと（人気だけ）", "PL（AI）", "PL（人気だけ）"]


def race_items(G, byid, EX, rid, W3, WM, ST):
    """1レースの材料。どちらかの作り方で材料が足りなければ None と理由"""
    race = byid.get(rid); g = G.get(rid); v = EX.get(rid)
    a = WF.arrays(g, race, v, W3, WM); b = TP.arrays2(g, race, v)
    if not a or not b:
        return None, "材料なし（オッズ・出走表・払戻のどれか）"
    n = a["n"]; Pm, C, M = X.perms(n)
    if list(a["nos"]) != list(b["nos"]):
        return None, "馬番の並びが合わない"
    mask = b["mask"]   # 出走表にいる馬だけ（取消・除外を除く）
    st_t, st_m = TP.stage_full(b, ST)
    pa, pm = X.pl_tri(a["s_ai"]), X.pl_tri(a["s_mk"])
    q, okq = X.market_prob(np.where(mask, a["tri"], 0))
    wp = J.win(q / q.sum(), n) if q.sum() > 0 else None
    try:
        Q, rec = J.impute_market(a["tri"], np.where(a["mask_f"], a["trio"], 0), wp, mask)
    except J.Unimputable as e:
        return None, f"補完不能：{e}"
    Xm = np.stack([np.log(np.maximum(Q, 1e-300)), np.log(np.maximum(st_t, 1e-300)), np.log(np.maximum(st_m, 1e-300)),
                   np.log(np.maximum(pa, 1e-300)), np.log(np.maximum(pm, 1e-300))], 1)
    Xm = np.where(mask[:, None], Xm, 0.0).astype(np.float64)
    tri_hit = list(b["pays"].keys()); trio_hit = list(a["pays_f"].keys())
    return dict(rid=rid, date=race["date"], n=n, nos=a["nos"], mask=mask, X=Xm, tri=tri_hit, trio=trio_hit,
                tri_odds=a["tri"], trio_odds=a["trio"], mask_f=a["mask_f"], pays_t=b["pays"], pays_f=a["pays_f"],
                s_ai=a["s_ai"], s_mk=a["s_mk"], st_t=st_t, st_m=st_m, imp=rec), None


def current_probs(it, BWf, bw_t2):
    """いまの作り方：3連複は walkforward と同じ（prod.exotic_probs の f）、3連単は tri_points と同じ（段ごと＋市場の3連単の混合）"""
    pr, _ = prod.exotic_probs(it["s_ai"], it["s_mk"], it["tri_odds"], np.where(it["mask_f"], it["trio_odds"], 0), {"f": BWf, "t": BWf})
    pf, okf = pr["f"]
    q, ok = X.market_prob(it["tri_odds"]); ok = ok & it["mask"]
    if ok.sum() == 0 or pf is None:
        return None, None, None, None
    q = np.where(ok, q, 0); q = q / q.sum()
    pt = X.blend([np.log(q + 1e-9), np.log(it["st_t"] + 1e-12), np.log(it["st_m"] + 1e-12)], bw_t2, ok)
    return pf, okf, pt, ok


def nll_hits(p, hits):
    return float(-np.log(sum(p[h] for h in hits) + 1e-300)) if hits else np.nan


def run(folds):
    races, EX = WF.load(); byid = {r["id"]: r for r in races}
    rows, meta, skipped = [], {}, []
    cache = None
    for name, a0, a1, b0, b1 in WF.FOLDS:
        if folds and name not in folds: continue
        t0 = time.time(); df = feats.cached(races, a1, b1); G = {rid: g for rid, g in df.groupby("rid", sort=False)}
        if name == "F8" and cache:
            W3, WM, BWf, ST, bw_t2, wj, fitinfo = cache
        else:
            tr = df[(df.date >= a0) & (df.date <= a1)]
            W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3, name=f"{name} 勝ち馬モデル"); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3, name=f"{name} 人気だけ")
            trr = sorted(r for r in tr.rid.unique() if r in EX)
            BWf = WF.fit_bw(G, byid, EX, trr, W3, WM)
            ST = stage.fit(pl.pack(tr, TP.COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
            bw_t2 = TP.fit_t2([a for a in (TP.arrays2(G.get(r), byid.get(r), EX.get(r)) for r in trr) if a], ST)
            items = []
            for r in trr:
                it, why = race_items(G, byid, EX, r, W3, WM, ST)
                if it and (it["tri"] or it["trio"]):
                    items.append({"X": it["X"].astype(np.float32), "mask": it["mask"], "n": it["n"], "tri": it["tri"], "trio": it["trio"]})
            wj, fitinfo = J.fit_weights(items, np.array([0.8, 0.3, -0.2, 0.0, 0.0]))
            del items
            cache = (W3, WM, BWf, ST, bw_t2, wj, fitinfo)
        meta[name] = {"BWf": np.round(BWf, 4).tolist(), "bw_t2": np.round(bw_t2, 4).tolist(), "w_joint": dict(zip(NAMES, np.round(wj, 4).tolist())), "fit": fitinfo}
        te = df[(df.date >= b0) & (df.date <= b1)]
        for rid in te.rid.unique():
            it, why = race_items(G, byid, EX, rid, W3, WM, ST)
            if not it:
                skipped.append(dict(fold=name, rid=rid, why=why)); continue
            pf, okf, pt, okt = current_probs(it, BWf, bw_t2)
            if pf is None:
                skipped.append(dict(fold=name, rid=rid, why="いまの作り方で確率が出ない（オッズなし）")); continue
            n = it["n"]; Pm, C, M = X.perms(n)
            Pj = J.mix([it["X"][:, k] for k in range(5)], wj, it["mask"]); J.check(Pj, it["mask"])
            Qm = np.exp(it["X"][:, 0]) * it["mask"]; Qm = Qm / Qm.sum()   # 市場だけ（基準）
            tj = J.trio(Pj, n); tq = J.trio(Qm, n)
            # 整合：いまの3連単の6通りの和 ÷ いまの3連複（3連複の確率が1e-6以上の組だけ。全組）
            six = np.bincount(M, weights=pt, minlength=len(C)); sel = okf & (pf > 1e-6)
            ratio = six[sel] / pf[sel]
            # 同じ規則での買い目（3連複：期待値1以上・確率1%以上・オッズ10倍以上。3連単：期待値1以上・確率1%以上・確率の高い順5点）
            o_f, o_t = it["trio_odds"], it["tri_odds"]
            def buys(p_f, p_t):
                bf = np.where(okf & (p_f * o_f >= 1) & (p_f >= 0.01) & (o_f >= 10))[0]
                ct = np.where(okt & (p_t * o_t >= 1) & (p_t >= 0.01))[0]; bt = ct[np.argsort(-p_t[ct])][:5]
                contra = int(sum(1 for i in bt if M[i] not in set(bf) and p_f[M[i]] * o_f[M[i]] < 1))   # 3連複は期待値1未満なのに、その3頭の3連単は買う
                return bf, bt, contra
            bf0, bt0, c0 = buys(pf, pt); bf1, bt1, c1 = buys(tj, Pj)
            rows.append(dict(fold=name, rid=rid, date=it["date"], n=n, deadheat_tri=len(it["tri"]) > 1, deadheat_trio=len(it["trio"]) > 1,
                             nll_trio_cur=nll_hits(pf, it["trio"]), nll_trio_joint=nll_hits(tj, it["trio"]), nll_trio_mkt=nll_hits(tq, it["trio"]),
                             nll_tri_cur=nll_hits(pt, it["tri"]), nll_tri_joint=nll_hits(Pj, it["tri"]), nll_tri_mkt=nll_hits(Qm, it["tri"]),
                             ratio_med=float(np.median(ratio)) if len(ratio) else np.nan, ratio_p10=float(np.percentile(ratio, 10)) if len(ratio) else np.nan,
                             ratio_p90=float(np.percentile(ratio, 90)) if len(ratio) else np.nan, sum_tri_cur=float(pt.sum()), sum_trio_cur=float(pf.sum()),
                             joint_consistent=bool(np.allclose(J.trio(Pj, n), tj)), imp_missing=it["imp"]["missing"], imp_rate=it["imp"]["rate"],
                             imp_by_combo=it["imp"]["by_combo"], imp_by_trio=it["imp"]["by_trio"], imp_by_global=it["imp"]["by_global"],
                             trio_bets_cur=len(bf0), trio_ret_cur=sum(it["pays_f"].get(int(i), 0) for i in bf0), trio_bets_joint=len(bf1), trio_ret_joint=sum(it["pays_f"].get(int(i), 0) for i in bf1),
                             tri_bets_cur=len(bt0), tri_ret_cur=sum(it["pays_t"].get(int(i), 0) for i in bt0), tri_bets_joint=len(bt1), tri_ret_joint=sum(it["pays_t"].get(int(i), 0) for i in bt1),
                             contra_cur=c0, contra_joint=c1))
        print(name, f"{time.time() - t0:.0f}秒", meta[name]["w_joint"], meta[name]["fit"]["success"], flush=True)
    tag = "_".join(folds) if folds else "all"
    pd.DataFrame(rows).to_pickle(f"/tmp/research/joint_eval_{tag}.pkl"); pd.DataFrame(skipped).to_pickle(f"/tmp/research/joint_eval_{tag}_skipped.pkl")
    json.dump(meta, open(f"/tmp/research/joint_eval_{tag}_meta.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    run([x for x in (sys.argv[1].split(",") if len(sys.argv) > 1 else []) if x])
