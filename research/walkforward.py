"""年ごとの時系列検証（作り直し版）。
- 基準タイムは時点ごと（四半期の初日より前のデータだけ）で作るので、特徴量は学習期間の区切りに依らない（未来データの混入なし）
- 乱数は信頼区間の入れ替えにだけ使う（種は固定）。実オッズと混ぜる重みは学習レース全部で当てはめる（抜き出しはしない）
- 信頼区間は開催日ごとにまとめて入れ替える（同じ日のレースの依存を考慮）
対象：3連複の本番ルール（期待値1以上・確率1%以上・オッズ10倍以上）、100円均等、確定オッズ。"""
import sys, pickle, base64, json, hashlib, warnings, time, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, prod, feats, scoring  # noqa: E402
from scipy.optimize import minimize

SEED = 20261208
FOLDS = [("F1", "20170301", "20190531", "20190601", "20200531"), ("F2", "20170301", "20200531", "20200601", "20210531"),
         ("F3", "20180301", "20210531", "20210601", "20220531"), ("F4", "20190301", "20220531", "20220601", "20230531"),
         ("F5", "20200301", "20230531", "20230601", "20240531"), ("F6", "20210301", "20240531", "20240601", "20250531"),
         ("F7", "20220301", "20250531", "20250601", "20260531"), ("F8", "20220301", "20250531", "20260601", "20261113")]


def load():
    races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= "20261113"]
    EX = pickle.load(open("/tmp/ten/ex.pkl", "rb"))
    return races, EX


def arrays(g, race, v, W3, WM):
    # 2026-12-16 修正：同着（払戻が複数）のレースを外さない。以前は結果を見て外していた。
    if g is None or race is None or v is None or "3連単" not in race["pay"] or not race["pay"].get("3連複"):
        return None
    nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
    if len(tri) != n * (n - 1) * (n - 2) or set(g["no"]) - set(nos):
        return None
    pos = {no: i for i, no in enumerate(nos)}
    sa, sm = prod.strengths(g, W3, WM); s_ai, s_mk = np.full(n, 1e-6), np.full(n, 1e-6)
    for i, no in enumerate(g["no"]):
        s_ai[pos[no]], s_mk[pos[no]] = sa[i], sm[i]
    P, Cc, M = X.perms(n)
    # 出走表にいる馬だけの組に限る明示のマスク（外部監査 指摘5）。以前は「取消・除外の馬を含む組はオッズが0」というデータ頼みだった。
    have = set(int(x) for x in g["no"]); present = np.array([no in have for no in nos]); mask_f = present[Cc].all(1)
    pays_f = {}   # 当たりの組の番号 → 払戻（同着なら複数）。払戻は採点の共通処理 scoring.pays から取る
    for ck, yen in scoring.pays(race, "3連複").items():
        c = sorted(pos[int(x)] for x in ck.split("-"))
        pays_f[int(np.where((Cc == c).all(1))[0][0])] = yen
    wf = next(iter(pays_f)) if len(pays_f) == 1 else None   # 当てはまりの計算は同着のレースを除く（件数は別に数える）
    return dict(n=n, nos=nos, C=Cc, tri=tri, trio=trio, s_ai=s_ai, s_mk=s_mk, wf=wf, pays_f=pays_f, mask_f=mask_f)


def fit_bw(G, byid, EX, rids, W3, WM):
    dd = []
    for rid in rids:
        a = arrays(G.get(rid), byid.get(rid), EX.get(rid), W3, WM)
        if not a or a["wf"] is None: continue
        n = a["n"]; pt, pmt = X.pl_tri(a["s_ai"]), X.pl_tri(a["s_mk"])
        q, ok = X.market_prob(np.where(a["mask_f"], a["trio"], 0)); ok = ok & a["mask_f"]
        if ok[a["wf"]]:
            dd.append((np.stack([np.log(q + 1e-9), np.log(X.trio_from_tri(pt, n) + 1e-12), np.log(X.trio_from_tri(pmt, n) + 1e-12)], 1).astype(np.float32), ok, a["wf"]))
    def nll(w):
        L = 0; Gr = np.zeros(3)
        for Xm, ok, wi in dd:
            s = np.where(ok, Xm @ w, -1e9); mx = s.max(); e = np.exp(s - mx) * ok; Zs = e.sum(); p = e / Zs
            L += s[wi] - mx - np.log(Zs); Gr += Xm[wi] - (p[:, None] * Xm).sum(0)
        return -L, -Gr
    r = minimize(nll, np.array([0.85, 0.7, -0.5]), jac=True, method="L-BFGS-B", options=pl.OPT); pl.check_fit("walkforward.fit_bw", r, n=len(dd))
    return r.x.tolist()


N_BW = int(__import__("os").environ.get("KEIYOMI_BW_SAMPLE", "0") or 0)   # 0＝学習レース全部（既定）


def run():
    races, EX = load(); byid = {r["id"]: r for r in races}
    rng = np.random.default_rng(int(__import__("os").environ.get("KEIYOMI_SEED", SEED))); bets, rows, meta = [], [], {}
    cache = None
    for name, a0, a1, b0, b1 in FOLDS:
        t0 = time.time()
        df = feats.cached(races, a1, b1)  # 特徴量は全期間を1回作って使い回す（基準タイムは時点ごと。学習期間の区切りには依らない）
        if __import__("os").environ.get("KEIYOMI_TRUTH"):   # 第6回指示書 第7項：学習の上位3頭の順も公式の払戻の組にそろえる（研究用。既定は以前のまま）
            import truth as _T; df, _ch = _T.apply_to_frame(df, byid); meta.setdefault("_truth_changed", {})[name] = _ch
        G = {rid: g for rid, g in df.groupby("rid", sort=False)}
        if name == "F8" and cache:
            W3, WM, bw = cache
        else:
            tr = df[(df.date >= a0) & (df.date <= a1)]
            W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3, name=f"{name} 勝ち馬モデル"); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3, name=f"{name} 人気だけ")
            # 2026-12-17（独立監査 第4回）：実オッズと混ぜる重みは、学習レースから6,000を抜き出さず、全部で当てはめる。
            # 抜き出しの乱数の種だけで回収率が 91〜99% と動いていたため。環境変数 KEIYOMI_BW_SAMPLE に数を入れると以前の抜き出し方を再現できる（切り分け用）。
            trr = sorted(r for r in tr.rid.unique() if r in EX); samp = trr if not N_BW or N_BW >= len(trr) else rng.choice(trr, N_BW, replace=False)
            bw = fit_bw(G, byid, EX, samp, W3, WM); cache = (W3, WM, bw)
        BW = {"f": bw, "t": bw}
        te = df[(df.date >= b0) & (df.date <= b1)]
        va = pl.pack(te, ["logp_mkt"] + prod.Z); vm = pl.pack(te, ["logp_mkt"]); R = te.rid.nunique()
        meta[name] = {"bw": np.round(bw, 4).tolist(), "W3": np.round(W3, 4).tolist(),
                      "nll_top3_ai": pl._loglik(W3, va, 0, 3)[0] / R, "nll_top3_mkt": pl._loglik(WM, vm, 0, 3)[0] / R,
                      "nll_win_ai": pl._loglik(W3, va, 0, 1)[0] / R, "nll_win_mkt": pl._loglik(WM, vm, 0, 1)[0] / R}
        for rid in te.rid.unique():
            race = byid[rid]; a = arrays(G.get(rid), race, EX.get(rid), W3, WM)
            base = dict(fold=name, rid=rid, date=race["date"])
            if __import__("os").environ.get("KEIYOMI_TRUTH"):
                import truth as _T
                if _T.status(race, "3連複").startswith("判定不能"):   # 公式の結果を確かめられないレースは、採点にも使わない（第6回指示書 第7項）
                    rows.append(dict(base, status=_T.status(race, "3連複"))); continue
            if not a:
                rows.append(dict(base, status="データ不足")); continue
            pr, _ = prod.exotic_probs(a["s_ai"], a["s_mk"], a["tri"], np.where(a["mask_f"], a["trio"], 0), BW)
            pf, okf = pr["f"]
            if pf is not None:
                assert pf[~a["mask_f"]].sum() == 0 and np.isfinite(pf).all() and abs(pf.sum() - 1) < 1e-9, (rid, "3連複の確率が不正")
            if pf is None:
                rows.append(dict(base, status="データ不足")); continue
            o = a["trio"]; ev = pf * o; c3 = okf & (ev >= 1) & (pf >= 0.01) & (o >= 10)
            q, _ = X.market_prob(o)
            rows.append(dict(base, status="買い" if c3.any() else "見送り",
                             deadheat=len(a["pays_f"]) > 1,
                             nll_trio=float(-np.log(pf[a["wf"]] + 1e-12)) if a["wf"] is not None and okf[a["wf"]] else np.nan,
                             nll_trio_mkt=float(-np.log(q[a["wf"]] + 1e-12)) if a["wf"] is not None and okf[a["wf"]] else np.nan))
            for i in np.where(c3)[0]:
                bets.append(dict(base, odds=float(o[i]), p=float(pf[i]), ev=float(ev[i]), ret=a["pays_f"].get(int(i), 0),
                                 combo="-".join(str(a["nos"][j]) for j in a["C"][i])))
        print(name, meta[name], f"{time.time()-t0:.0f}秒", flush=True)
    pd.DataFrame(bets).to_pickle("/tmp/research/wf_bets.pkl"); pd.DataFrame(rows).to_pickle("/tmp/research/wf_races.pkl")
    json.dump(pl.FITS, open("/tmp/research/wf_fits.json", "w"), ensure_ascii=False, indent=1)
    json.dump(meta, open("/tmp/research/wf_meta.json", "w"), ensure_ascii=False, indent=1)


def day_boot(b, n=2000, seed=SEED):
    """開催日ごとにまとめて入れ替えた回収率の95%の幅"""
    d = b.groupby("date").agg(c=("ret", "size"), r=("ret", "sum"))
    rng = np.random.default_rng(seed); c, r = d.c.values * 100, d.r.values
    s = [r[i].sum() / c[i].sum() for i in (rng.integers(0, len(d), len(d)) for _ in range(n))]
    return np.percentile(s, [2.5, 97.5])


if __name__ == "__main__":
    run()
