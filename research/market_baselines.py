"""市場基準モデルの段階比較（第2回指示書 第6条・第7条の一部）。

【重要】ここで使うオッズはすべて確定オッズ（発走後に確定した値）。過去データには発走前のオッズが無いため。
確定オッズは予測時点では手に入らないので、この比較は「予測時点で取得可能な情報のみ」の条件を満たさない参考値。
市場側のモデルにも AI 側のモデルにも同じ確定オッズを入れているので、モデルどうしの比較としては対等だが、
発走前オッズでの優劣・収益性の根拠にはならない。発走前オッズでの比較は、12/19 以降に保存するデータがたまってから行う。

モデル（以前の A〜G との対応）
 A  単勝オッズ・1係数（着順によらず同じ係数）                         ＝以前の A
 B  単勝オッズ・着順別3係数                                         ＝以前の B
 C  B＋複勝オッズ（下限・上限）                                     ＝以前の C
 D  C＋馬連・ワイド（各馬について、その馬を含む組の市場確率の合計）     ＝以前の D
 E1 3連単・3連複オッズそのものの市場確率（係数なし）                  ＝新しい指示の「3連複・3連単の市場確率」
 E2 D＋3連単オッズから出した各馬の1・2・3着の市場確率               ＝以前の E（複数券種の統合：単勝・複勝・馬連・ワイド・3連単）
 F  オッズを使わない19項目だけ                                      ＝以前の F
 G_B B＋19項目（今の AI の着順別モデルと同じ入力）                    ＝以前の G（市場＋AI特徴量）
 G_C C＋19項目、G_D D＋19項目、G_E E2＋19項目
 どれも、同じ学習期間・同じレース・同じ正則化（model/stage.py の l2=3、着順の差 l2=30）で学習する（A だけ pl.fit の l2=3）。

評価（年ごとの時系列検証 F1〜F8 の採点期間。学習は各期間の学習期間）
 - 3連単の当たりの対数損失（＝上位3頭の並び。同着は矛盾しない並びの合計）、3連複の当たりの対数損失、1着の対数損失
 - Brier：1着（レース内の全馬の二乗誤差の合計）、3着以内（各馬の二乗誤差の平均）
 - 確率の校正：1着・3着以内の確率を10段階に分けたときの、予測と実際のずれ（ECE）と、校正の傾き
 - 期間ごとの値、B との差の開催日単位の信頼区間
対象のレース：全モデルに必要な市場データ（複勝オッズ、3連単・3連複の確定オッズ）がそろい、上位3頭が決まったレース。
外したレースの数と理由は出力に書く。A・B は外す前の全レースでの値も出す。
使い方：python3 research/market_baselines.py  → /tmp/research/market_baselines.json
"""
import sys, json, pickle, base64, time, pathlib
import numpy as np, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "research")); sys.path.insert(0, str(ROOT / "scraper"))
import pl, stage, prod, exotic as X, feats  # noqa: E402
from walkforward import FOLDS, SEED  # noqa: E402

Z = prod.Z
_C = ["lw", "lpl", "lph"]; _D = _C + ["lq", "lwd"]; _E = _D + ["lm1", "lm2", "lm3"]
SETS = {"A": ["lw"], "B": ["lw"], "C": _C, "D": _D, "E2": _E, "F": Z, "G_B": ["lw"] + Z, "G_C": _C + Z, "G_D": _D + Z, "G_E": _E + Z}


def market_features(df, races, EX, PAIRS):
    """各馬の市場の特徴量を足す。lw：単勝、lpl・lph：複勝の下限・上限、lm1〜3：3連単オッズから出した1・2・3着の確率（すべてレース内で合計をそろえた対数）。
    戻り値：(df, 3連単・3連複の市場確率 {rid: (馬番の並び, 3連単の確率, 3連複の確率)}, 外した理由の数)"""
    byid = {r["id"]: r for r in races}; df = df.copy(); df["lw"] = df["logp_mkt"]
    for c in ("lpl", "lph", "lq", "lwd", "lm1", "lm2", "lm3"): df[c] = np.nan
    MK = {}; why = {"複勝オッズが無い": 0, "馬連・ワイドオッズが無い": 0, "3連単・3連複オッズが無い": 0, "オッズ表の馬番が合わない": 0}
    lpl = np.full(len(df), np.nan); lph = lpl.copy(); L = np.full((len(df), 3), np.nan); lq = lpl.copy(); lwd = lpl.copy()
    import odds_codec
    pos_of = {i: k for k, i in enumerate(df.index)}
    for rid, g in df.groupby("rid", sort=False):
        ix = [pos_of[i] for i in g.index]; nos = g.no.to_numpy(int); of = byid[rid].get("odds_final") or {}
        pm = np.array([(of.get(str(n)) or {}).get("pmin") or np.nan for n in nos], float); px = np.array([(of.get(str(n)) or {}).get("pmax") or np.nan for n in nos], float)
        if np.isfinite(pm).all() and np.isfinite(px).all() and (pm > 0).all() and (px > 0).all():
            a, b = 1 / pm, 1 / px; lpl[ix] = np.log(a / a.sum()); lph[ix] = np.log(b / b.sum())
        else:
            why["複勝オッズが無い"] += 1
        pv = PAIRS.get(rid)
        if pv and pv.get("umaren") and pv.get("wide") and set(nos) <= set(pv["nos"]):
            um = odds_codec.unpack_pairs(pv["nos"], pv["umaren"], "umaren"); wd = odds_codec.unpack_pairs(pv["nos"], pv["wide"], "wide")
            mq = np.zeros(len(nos)); mw = np.zeros(len(nos)); at = {n_: k for k, n_ in enumerate(nos)}
            for (a_, b_), o in um.items():
                if a_ in at and b_ in at and o > 0: mq[at[a_]] += 1 / o; mq[at[b_]] += 1 / o
            for (a_, b_), (lo, hi) in wd.items():
                if a_ in at and b_ in at and lo > 0: mw[at[a_]] += 2 / (lo + hi); mw[at[b_]] += 2 / (lo + hi)
            if (mq > 0).all() and (mw > 0).all():
                lq[ix] = np.log(mq / mq.sum()); lwd[ix] = np.log(mw / mw.sum())
            else:
                why["馬連・ワイドオッズが無い"] += 1
        else:
            why["馬連・ワイドオッズが無い"] += 1
        v = EX.get(rid)
        if not v:
            why["3連単・3連複オッズが無い"] += 1; continue
        en = list(v["nos"]); n = len(en)
        tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
        P, C, _ = X.perms(n)
        if len(tri) != len(P) or len(trio) != len(C) or not set(nos) <= set(en):
            why["オッズ表の馬番が合わない"] += 1; continue
        if not (tri > 0).any() or not (trio > 0).any():
            why["3連単・3連複オッズが無い"] += 1; continue
        qt = np.where(tri > 0, 1 / np.maximum(tri, 1e-9), 0); qt /= qt.sum(); qf = np.where(trio > 0, 1 / np.maximum(trio, 1e-9), 0); qf /= qf.sum()
        m = np.stack([np.bincount(P[:, k], weights=qt, minlength=n) for k in range(3)], 1)     # [オッズ表の馬, 着順]
        row = [en.index(x) for x in nos]
        L[ix] = np.log(np.clip(m[row], 1e-6, None))
        MK[rid] = (en, qt, qf)
    df["lpl"], df["lph"], df["lq"], df["lwd"] = lpl, lph, lq, lwd; df[["lm1", "lm2", "lm3"]] = L
    return df, MK, why


def fit_model(name, tr):
    cols = SETS[name]; P = pl.pack(tr, cols)
    if name == "A":
        w = pl.fit(P, l2=3, stages=3, name=f"基準 {name}"); return {"w": w.tolist(), "D": np.zeros((2, len(cols))).tolist()}
    n0 = len(pl.FITS); st = stage.fit(P); pl.FITS[-1]["name"] = f"基準 {name}"; assert len(pl.FITS) == n0 + 1
    return st


def race_eval(g, st, cols, mk=None):
    """1レースの評価値。mk があれば、係数なしの市場確率（E1）で評価する。"""
    n = len(g); pos = g.pos.to_numpy(float); seqs = pl.orderings(pos)
    P, C, MAP = X.perms(n)
    if mk is None:
        Xg = g[cols].to_numpy(float); w = np.asarray(st["w"]); D = np.asarray(st["D"])
        S = [Xg @ w, Xg @ (w + D[0]), Xg @ (w + D[1])]
        pt = stage.tri_from_scores(S, n); e = np.exp(S[0] - S[0].max()); p1 = e / e.sum()
    else:
        en, qt, qf = mk; nos = g.no.to_numpy(int); idx = np.array([en.index(x) for x in nos]); Pe, Ce, _ = X.perms(len(en))
        # オッズ表の並びから、出走した馬だけの並びへ写す（表にしか無い馬＝取消・除外を含む並びは確率0のはず）
        inv = -np.ones(len(en), int); inv[idx] = np.arange(n); pe = inv[Pe]; keep = (pe >= 0).all(1)
        pt = np.zeros(len(P)); key = lambda a: a[:, 0] * 10000 + a[:, 1] * 100 + a[:, 2]
        order = np.argsort(key(P)); pt[order[np.searchsorted(key(P)[order], key(pe[keep]))]] = qt[keep]; pt /= pt.sum()
        p1 = np.bincount(P[:, 0], weights=pt, minlength=n)
    pf = np.bincount(MAP, weights=pt, minlength=len(C))
    if mk is not None:   # 3連複は3連複オッズそのものの市場確率で評価する（3連単からの合計ではなく）
        en, qt, qf = mk; inv = -np.ones(len(en), int); inv[np.array([en.index(x) for x in g.no.to_numpy(int)])] = np.arange(n)
        Pe, Ce, _ = X.perms(len(en)); ce = np.sort(inv[Ce], 1); keep = (inv[Ce] >= 0).all(1); keyc = lambda a: a[:, 0] * 10000 + a[:, 1] * 100 + a[:, 2]
        pf2 = np.zeros(len(C)); pf2[np.searchsorted(keyc(C), keyc(ce[keep]))] = qf[keep]; pf = pf2 / pf2.sum()
    p3 = np.zeros(n)
    for k in range(3): p3 += np.bincount(P[:, k], weights=pt, minlength=n)
    out = {}
    full = [q for q in seqs if len(q) == 3]
    if full:
        keyp = P[:, 0] * 10000 + P[:, 1] * 100 + P[:, 2]
        out["nll_tri"] = -np.log(max(1e-12, sum(pt[np.searchsorted(keyp, q[0] * 10000 + q[1] * 100 + q[2])] for q in full)))
        keyc2 = C[:, 0] * 10000 + C[:, 1] * 100 + C[:, 2]; tr = {tuple(sorted(q)) for q in full}
        out["nll_trio"] = -np.log(max(1e-12, sum(pf[np.searchsorted(keyc2, c[0] * 10000 + c[1] * 100 + c[2])] for c in tr)))
    win = np.isfinite(pos) & (pos == 1); top = np.isfinite(pos) & (pos <= 3)
    if win.any():
        out["nll_win"] = -np.log(max(1e-12, p1[win].sum())); out["brier_win"] = float(((p1 - win / win.sum()) ** 2).sum())
    out["brier_top3"] = float(((p3 - top) ** 2).mean())
    wt = wf_ = []
    if full:
        wt = [int(np.searchsorted(keyp, q[0] * 10000 + q[1] * 100 + q[2])) for q in full]
        wf_ = [int(np.searchsorted(keyc2, c[0] * 10000 + c[1] * 100 + c[2])) for c in tr]
    return out, p1, win, p3, top, (pt, wt, pf, wf_)


EDGES = np.r_[-np.inf, np.arange(-5.0, 0.01, 0.5)]   # 組の確率の段階（log10）。1e-5 未満・…・0.5〜1


class ComboCal:
    """3連単・3連複の全部の組の校正：確率の段階ごとに、予測の合計と実際の当たりの数を足していく（組の数が多いので段階で集める）"""
    def __init__(self):
        self.sp = np.zeros(len(EDGES)); self.sy = np.zeros(len(EDGES)); self.n = np.zeros(len(EDGES))

    def add(self, p, wins):
        b = np.searchsorted(EDGES, np.log10(np.maximum(p, 1e-12)), side="right") - 1; y = np.zeros(len(p)); y[list(wins)] = 1
        self.sp += np.bincount(b, weights=p, minlength=len(EDGES)); self.sy += np.bincount(b, weights=y, minlength=len(EDGES)); self.n += np.bincount(b, minlength=len(EDGES))

    def table(self):
        rows = []
        for k in range(len(EDGES)):
            if self.n[k]:
                rows.append({"段階": f"10^{EDGES[k]:.1f}〜" if np.isfinite(EDGES[k]) else "〜10^-5", "組の数": int(self.n[k]), "予測の合計": round(float(self.sp[k]), 2), "実際の当たり": int(self.sy[k])})
        tot = self.sy.sum()
        return {"段階ごと": rows, "ずれ（予測と実際の差の絶対値の合計÷当たりの数）": round(float(np.abs(self.sp - self.sy).sum() / max(tot, 1)), 4)}


def calib(p, y, bins=10):
    """校正：10段階（等しい頭数）に分けた予測の平均と実際の割合のずれ（ECE）、対数オッズでの傾き（1なら校正されている）"""
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6); y = np.asarray(y, float); q = np.quantile(p, np.linspace(0, 1, bins + 1)); b = np.clip(np.searchsorted(q, p, side="right") - 1, 0, bins - 1)
    ece = sum(abs(p[b == k].mean() - y[b == k].mean()) * (b == k).mean() for k in range(bins) if (b == k).any())
    x = np.log(p / (1 - p)); a, s = 0.0, 1.0
    for _ in range(50):   # ロジスティック回帰（切片と傾き）をニュートン法で
        mu = 1 / (1 + np.exp(-(a + s * x))); W = mu * (1 - mu); g0, g1 = (y - mu).sum(), ((y - mu) * x).sum()
        h00, h01, h11 = W.sum(), (W * x).sum(), (W * x * x).sum(); det = h00 * h11 - h01 ** 2
        a += (h11 * g0 - h01 * g1) / det; s += (h00 * g1 - h01 * g0) / det
    return {"ece": round(float(ece), 5), "slope": round(float(s), 4), "intercept": round(float(a), 4)}


def day_ci(d, col, ref, n=2000, seed=SEED):
    """モデル col と ref の差（レース平均）の、開催日単位の入れ替えによる95%の幅"""
    x = d[["date", col, ref]].dropna(); x = x.assign(diff=x[col] - x[ref]).groupby("date")["diff"].agg(["sum", "size"])
    s, c = x["sum"].to_numpy(), x["size"].to_numpy(); rng = np.random.default_rng(seed)
    b = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(x), len(x)) for _ in range(n))]
    return [round(float(s.sum() / c.sum()), 5), round(float(np.percentile(b, 2.5)), 5), round(float(np.percentile(b, 97.5)), 5)]


def run():
    t0 = time.time()
    races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= feats.CUT]; EX = pickle.load(open("/tmp/ten/ex.pkl", "rb"))
    df = feats.cached(None, "", feats.CUT); n_all = df.rid.nunique()
    if __import__("os").environ.get("KEIYOMI_TRUTH"):   # 第6回指示書 第7項：正解（上位3頭の順）を公式の払戻の組にそろえる（研究用。既定は以前のまま）
        import truth as _T; df, _ch = _T.apply_to_frame(df, {r["id"]: r for r in races}); print("正解の置き換え", _ch, flush=True)
    PAIRS = pickle.load(open("/tmp/ten/pairs.pkl", "rb"))
    df, MK, why = market_features(df, races, EX, PAIRS); del EX, PAIRS
    need = _E + Z
    okr = pd.Series(np.isfinite(df[need].to_numpy(float)).all(1)).groupby(df.rid.to_numpy()).all()
    has3 = df.assign(_t=df.pos.le(3)).groupby("rid")["_t"].sum() >= 3      # 上位3頭が決まったレース
    common = set(okr.index[okr.values]) & set(has3.index[has3.values]); dfc = df[df.rid.isin(common)]
    out = {"注意": "すべて確定オッズ（予測時点では手に入らない）。参考値。", "レース数": {"特徴量のある全レース": int(n_all), "全モデルのデータがそろうレース": len(common)},
           "外した理由（重なりあり）": why, "folds": {}, "seed": SEED}
    rows = []; cal = {m: {"p1": [], "y1": [], "p3": [], "y3": [], "tri": ComboCal(), "trio": ComboCal()} for m in list(SETS) + ["E1"]}
    cov = {}
    for name, a0, a1, b0, b1 in FOLDS:
        tr = dfc[(dfc.date >= a0) & (dfc.date <= a1)]; te = dfc[(dfc.date >= b0) & (dfc.date <= b1)]
        assert tr.date.max() < te.date.min() and not (set(tr.rid) & set(te.rid)), (name, "学習と採点の期間が重なっている")   # 学習と採点の分離
        M = {m: fit_model(m, tr) for m in SETS}
        # A・B は、外す前の全レースでも学習・評価する（外したことで結論が変わらないかの確認）
        tr_all = df[(df.date >= a0) & (df.date <= a1)]; te_all = df[(df.date >= b0) & (df.date <= b1)]
        Mall = {m: fit_model(m, tr_all) for m in ("A", "B")}
        out["folds"][name] = {"学習レース": int(tr.rid.nunique()), "採点レース": int(te.rid.nunique()), "学習レース（全）": int(tr_all.rid.nunique()), "採点レース（全）": int(te_all.rid.nunique()),
                              "係数": {m: {"w": np.round(M[m]["w"], 4).tolist(), "D": np.round(M[m]["D"], 4).tolist()} for m in ("A", "B", "C", "D", "E2")}}
        for rid, g in te.groupby("rid", sort=False):
            rec = {"fold": name, "rid": rid, "date": g.date.iloc[0], "set": "common"}
            for m in list(SETS) + ["E1"]:
                ev, p1, y1, p3, y3, cb = race_eval(g, M.get(m), SETS.get(m), MK[rid] if m == "E1" else None)
                for k, v in ev.items(): rec[f"{k}:{m}"] = v
                cal[m]["p1"].append(p1); cal[m]["y1"].append(y1); cal[m]["p3"].append(p3); cal[m]["y3"].append(y3)
                if cb[1]: cal[m]["tri"].add(cb[0], cb[1]); cal[m]["trio"].add(cb[2], cb[3])
            rows.append(rec)
        for rid, g in te_all.groupby("rid", sort=False):
            rec = {"fold": name, "rid": rid, "date": g.date.iloc[0], "set": "all"}
            for m in ("A", "B"):
                for k, v in race_eval(g, Mall[m], SETS[m])[0].items(): rec[f"{k}:{m}"] = v
            rows.append(rec)
        # 対象から外れたレースの偏り：期間ごとの割合と、外したレースを含めたときの B の値
        cov[name] = {"採点レース（全）": int(te_all.rid.nunique()), "対象": int(te.rid.nunique()), "割合": round(te.rid.nunique() / max(1, te_all.rid.nunique()), 3)}
        print(name, f"{time.time()-t0:.0f}秒", flush=True)
    R = pd.DataFrame(rows); R.to_pickle("/tmp/research/market_baselines_races.pkl")
    Rc = R[R.set == "common"]; Ra = R[R.set == "all"]; models = list(SETS) + ["E1"]; mets = ["nll_tri", "nll_trio", "nll_win", "brier_win", "brier_top3"]
    out["全期間の平均"] = {m: {k: round(float(Rc[f"{k}:{m}"].mean()), 5) for k in mets} for m in models}
    out["全期間の平均（外す前の全レース）"] = {m: {k: round(float(Ra[f"{k}:{m}"].mean()), 5) for k in mets} for m in ("A", "B")}
    out["期間ごとの平均"] = {k: {m: {f: round(float(v), 5) for f, v in Rc.groupby("fold")[f"{k}:{m}"].mean().items()} for m in models} for k in mets}
    out["Bとの差と95%の幅（負ならBより良い）"] = {k: {m: day_ci(Rc, f"{k}:{m}", f"{k}:B") for m in models if m != "B"} for k in mets}
    out["B より良かった期間の数"] = {k: {m: int(sum(out["期間ごとの平均"][k][m][f] < out["期間ごとの平均"][k]["B"][f] for f in out["期間ごとの平均"][k]["B"])) for m in models if m != "B"} for k in mets}
    out["19項目の上乗せ（負なら19項目を足した方が良い）"] = {k: {f"{a}−{b}": day_ci(Rc, f"{k}:{a}", f"{k}:{b}") for a, b in (("G_B", "B"), ("G_C", "C"), ("G_D", "D"), ("G_E", "E2"))} for k in mets}
    out["校正"] = {m: {"1着": calib(np.concatenate(cal[m]["p1"]), np.concatenate(cal[m]["y1"])), "3着以内": calib(np.concatenate(cal[m]["p3"]), np.concatenate(cal[m]["y3"]))} for m in models}
    out["校正（組）"] = {m: {"3連単": cal[m]["tri"].table(), "3連複": cal[m]["trio"].table()} for m in models}
    out["期間ごとの対象の割合"] = cov
    # 外したレースによる偏り：A・B を、全レースで学習・採点した値と、対象のレースだけの値で比べる（同じ期間）
    sub = Ra[Ra.rid.isin(set(Rc.rid))]; rest = Ra[~Ra.rid.isin(set(Rc.rid))]
    out["外したレースによる偏り（A・B、全レースで学習）"] = {f"{k}:{m}": {"対象のレース": round(float(sub[f"{k}:{m}"].mean()), 5), "外したレース": round(float(rest[f"{k}:{m}"].mean()), 5), "外したレースの数": int(rest[f"{k}:{m}"].notna().sum())}
                                                    for k in ("nll_tri", "nll_win") for m in ("A", "B")}
    out["外したレースによる偏り（B−A の差）"] = {"対象のレース": day_ci(sub.assign(x=0), "nll_tri:B", "nll_tri:A"), "外したレース": day_ci(rest, "nll_tri:B", "nll_tri:A") if len(rest) else None}
    # 買い目に使う最終の3連複確率（AI と実オッズを混ぜた後。walkforward.py の wf_races.pkl）との比較。同着のレースは wf_races 側で対数損失が無いので外れる
    try:
        F = pd.read_pickle("/tmp/research/wf_races.pkl")[["rid", "nll_trio", "nll_trio_mkt"]]
        J = Rc.merge(F, on="rid", how="inner").dropna(subset=["nll_trio", "nll_trio:E1"])
        out["最終の3連複確率との比較（負なら最終の確率の方が良い）"] = {"レース数": int(len(J)),
            "最終の確率の平均": round(float(J.nll_trio.mean()), 5), "walkforward 側の市場（3連複オッズ）": round(float(J.nll_trio_mkt.mean()), 5),
            **{f"最終−{m}": day_ci(J, "nll_trio", f"nll_trio:{m}") for m in ("E1", "E2", "G_E", "G_B", "B")},
            "walkforward 側の市場と E1 の差（同じもののはず）": round(float((J.nll_trio_mkt - J["nll_trio:E1"]).abs().max()), 6),
            "最終の確率が E1 より良い期間": int(sum(J.groupby("fold").apply(lambda x: x.nll_trio.mean() < x["nll_trio:E1"].mean())))}
    except Exception as e:  # noqa: BLE001
        out["最終の3連複確率との比較（負なら最終の確率の方が良い）"] = {"できなかった": type(e).__name__}
    out["最適化"] = [f for f in pl.FITS if f["name"].startswith("基準")]
    json.dump(out, open("/tmp/research/market_baselines.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("レース数", "外した理由（重なりあり）", "全期間の平均", "全期間の平均（外す前の全レース）", "Bとの差と95%の幅（負ならBより良い）", "B より良かった期間の数", "19項目の上乗せ（負なら19項目を足した方が良い）", "校正", "期間ごとの対象の割合", "外したレースによる偏り（B−A の差）", "最終の3連複確率との比較（負なら最終の確率の方が良い）")}, ensure_ascii=False, indent=1))
    bad = [f for f in out["最適化"] if not (f["success"] and f["finite"])]
    print("最適化", len(out["最適化"]), "回、収束しなかったもの", len(bad), f"  {time.time()-t0:.0f}秒")


if __name__ == "__main__":
    run()
