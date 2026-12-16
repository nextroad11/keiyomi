"""3連単の点数を広げたら、的中率と回収率はどう変わるか（年ごとの時系列検証、ペーパーのみ）。
- 期間・学習の作り方は walkforward.py と同じ（F1〜F8、基準タイムは時点ごと）
- 3連単の確率は本番と同じ形（着順ごとの重み ST ＋ 実オッズとの組み合わせ BW["t2"]）を期間ごとに学習し直す
- 100円均等・確定オッズ。本番は発走5分前のオッズで決めるので、ここの数字はやや良く出やすい
- 信頼区間は開催日ごとにまとめて入れ替え（乱数の種は固定）"""
import sys, json, time, base64, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, prod, stage, feats, scoring  # noqa: E402
from walkforward import FOLDS, SEED, load
from scipy.optimize import minimize

COLS = ["logp_mkt"] + prod.Z
VARIANTS = {  # 名前: (期待値の下限, 確率の下限, 最大点数)
    "本番（期待値1以上・確率1%以上・5点まで）": (1.0, 0.01, 5),
    "同じ条件で10点まで": (1.0, 0.01, 10),
    "同じ条件で20点まで": (1.0, 0.01, 20),
    "同じ条件で上限なし": (1.0, 0.01, 999),
    "確率0.5%以上に下げて10点まで": (1.0, 0.005, 10),
    "確率0.5%以上に下げて20点まで": (1.0, 0.005, 20),
    "期待値を見ずに確率の高い順5点": (0.0, 0.0, 5),
    "期待値を見ずに確率の高い順10点": (0.0, 0.0, 10),
    "期待値を見ずに確率の高い順20点": (0.0, 0.0, 20),
}


def arrays(g, race, v):
    if g is None or race is None or v is None or "3連単" not in race["pay"] or len(race["pay"]["3連単"]) > 1:
        return None
    nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10
    if len(tri) != n * (n - 1) * (n - 2) or len(g) != n or set(g["no"]) != set(nos):
        return None
    gs = g.set_index("no").loc[nos]; pos = {no: i for i, no in enumerate(nos)}
    P, _, _ = X.perms(n); w3 = [pos[int(x)] for x in race["pay"]["3連単"][0]["combo"].split("-")]
    wt = int(np.where((P[:, 0] == w3[0]) & (P[:, 1] == w3[1]) & (P[:, 2] == w3[2]))[0][0])
    return dict(n=n, tri=tri, Xg=gs[COLS].to_numpy(float), lm=gs["logp_mkt"].to_numpy(float), wt=wt, pay=race["pay"]["3連単"][0]["yen"])


def arrays2(g, race, v):
    """修正版（2026-12-16）：取消・除外の馬がいるレース、同着のレースを外さない。競走中止の馬は出走表に残る（feats 側）。
    取消・除外の馬（g に居ない）を含む並びは確率0。当たりの並びは同着なら複数。"""
    if g is None or race is None or v is None or not (race.get("pay") or {}).get("3連単"):
        return None
    nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10
    if len(tri) != n * (n - 1) * (n - 2) or set(g["no"]) - set(nos) or len(g) < 3:
        return None
    have = set(int(x) for x in g["no"]); pres = np.array([no in have for no in nos]); sub = [no for no in nos if no in have]
    gs = g.set_index(g["no"].astype(int)).loc[sub]; pos = {no: i for i, no in enumerate(nos)}
    P, _, _ = X.perms(n); mask = pres[P[:, 0]] & pres[P[:, 1]] & pres[P[:, 2]]
    pays = {}
    for ck, yen in scoring.pays(race, "3連単").items():   # 払戻は採点の共通処理から取る
        w3 = [pos[int(x)] for x in ck.split("-")]
        pays[int(np.where((P[:, 0] == w3[0]) & (P[:, 1] == w3[1]) & (P[:, 2] == w3[2]))[0][0])] = yen
    return dict(n=n, nos=nos, P=P, mask=mask, tri=tri, Xg=gs[COLS].to_numpy(float), lm=gs["logp_mkt"].to_numpy(float),
                pays=pays, wt=next(iter(pays)) if len(pays) == 1 else None)


def stage_full(a, ST):
    """出走表にいる馬だけで着順ごとの確率を作り、全部の並びの番号に戻す（居ない馬を含む並びは0）"""
    t, m = stage.tri_probs(a["Xg"], a["lm"], ST); ft = np.zeros(len(a["mask"])); fm = np.zeros(len(a["mask"]))
    ft[a["mask"]] = t; fm[a["mask"]] = m
    return ft, fm


def fit_t2(items, ST):
    dd = []
    for a in items:
        if "mask" in a:
            if a["wt"] is None: continue
            st_t, st_m = stage_full(a, ST); q, ok = X.market_prob(a["tri"]); ok = ok & a["mask"]
        else:
            st_t, st_m = stage.tri_probs(a["Xg"], a["lm"], ST); q, ok = X.market_prob(a["tri"])
        if ok[a["wt"]]:
            dd.append((np.stack([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], 1).astype(np.float32), ok, a["wt"]))
    def nll(w):
        L = 0; Gr = np.zeros(3)
        for Xm, ok, wi in dd:
            s = np.where(ok, Xm @ w, -1e9); mx = s.max(); e = np.exp(s - mx) * ok; Zs = e.sum(); p = e / Zs
            L += s[wi] - mx - np.log(Zs); Gr += Xm[wi] - (p[:, None] * Xm).sum(0)
        return -L, -Gr
    r = minimize(nll, np.array([0.85, 0.7, -0.5]), jac=True, method="L-BFGS-B", options=pl.OPT); pl.check_fit("tri_points.fit_t2", r)
    return r.x


def run():
    races, EX = load(); byid = {r["id"]: r for r in races}
    rng = np.random.default_rng(SEED); bets, nraces, meta = [], {}, {}
    for name, a0, a1, b0, b1 in FOLDS:
        t0 = time.time(); df = feats.cached(races, a1, b1)
        G = {rid: g for rid, g in df.groupby("rid", sort=False)}
        if name != "F8":  # F8 は F7 と同じ学習期間
            tr = df[(df.date >= a0) & (df.date <= a1)]
            ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
            import walkforward as _wf   # 重みの当てはめは学習レース全部で（walkforward.py と同じ。KEIYOMI_BW_SAMPLE で以前の抜き出し方を再現できる）
            trr = sorted(r for r in tr.rid.unique() if r in EX); samp = trr if not _wf.N_BW or _wf.N_BW >= len(trr) else rng.choice(trr, _wf.N_BW, replace=False)
            items = [a for a in (arrays2(G.get(r), byid.get(r), EX.get(r)) for r in samp) if a]
            bw = fit_t2(items, ST)
        meta[name] = {"bw_t2": np.round(bw, 4).tolist()}
        te = df[(df.date >= b0) & (df.date <= b1)]; n_ok = 0
        for rid in te.rid.unique():
            a = arrays2(G.get(rid), byid[rid], EX.get(rid))
            if not a: continue
            n_ok += 1
            st_t, st_m = stage_full(a, ST); q, ok = X.market_prob(a["tri"]); ok = ok & a["mask"]
            if ok.sum() == 0: continue
            q = np.where(ok, q, 0); q = q / q.sum()
            p = X.blend([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], bw, ok); ev = p * a["tri"]
            for vn, (th, pmin, cap) in VARIANTS.items():
                idx = np.where(ok & (ev >= th) & (p >= pmin))[0]; idx = idx[np.argsort(-p[idx])][:cap]
                for i in idx:
                    bets.append((vn, name, rid, byid[rid]["date"], float(p[i]), float(a["tri"][i]), a["pays"].get(int(i), 0), "-".join(str(a["nos"][j]) for j in a["P"][i])))
        nraces[name] = n_ok; print(name, n_ok, "レース", meta[name], f"{time.time()-t0:.0f}秒", flush=True)
    json.dump(pl.FITS, open("/tmp/research/tri_fits.json", "w"), ensure_ascii=False, indent=1)
    B = pd.DataFrame(bets, columns=["v", "fold", "rid", "date", "p", "odds", "ret", "combo"])
    B.to_pickle("/tmp/research/tri_points_bets.pkl"); json.dump({"meta": meta, "nraces": nraces}, open("/tmp/research/tri_points_meta.json", "w"), ensure_ascii=False)


def boot(b, n=2000):
    d = b.groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); rng = np.random.default_rng(SEED)
    c, r = d.c.values * 100, d.r.values
    return np.percentile([r[i].sum() / c[i].sum() for i in (rng.integers(0, len(d), len(d)) for _ in range(n))], [2.5, 97.5])


def summary():
    B = pd.read_pickle("/tmp/research/tri_points_bets.pkl"); M = json.load(open("/tmp/research/tri_points_meta.json"))
    N = sum(M["nraces"].values()); out = []
    for vn in VARIANTS:
        b = B[B.v == vn]; rr = b.groupby("rid").ret.sum(); lo, hi = boot(b); s = np.sort(b.ret.values)[::-1]
        fr = b.groupby("fold").apply(lambda x: x.ret.sum() / (len(x) * 100))
        out.append(dict(買い方=vn, 買ったレース=len(rr), 買ったレースの割合=len(rr) / N, 平均点数=len(b) / len(rr),
                        的中レース=int((rr > 0).sum()), レースあたり的中率=(rr > 0).mean(), 予想的中率=b.groupby("rid").apply(lambda x: x.p[x.ret.index].sum()).mean() if False else b.groupby("rid").p.sum().mean(),
                        回収率=b.ret.sum() / (len(b) * 100), 下限=lo, 上限=hi, 上位3つ除く=(b.ret.sum() - s[:3].sum()) / (len(b) * 100),
                        百超え期間=int((fr > 1).sum()), 期間数=len(fr), 投資=len(b) * 100))
    R = pd.DataFrame(out); pd.set_option("display.width", 250); print("対象", N, "レース"); print(R.round(3).to_string(index=False))
    R.to_json("/tmp/research/tri_points_summary.json", force_ascii=False, orient="records", indent=1)
    print(B[B.v.str.startswith("本番")].groupby("fold").apply(lambda x: pd.Series(dict(点=len(x), 的中=int((x.ret > 0).sum()), 回収率=x.ret.sum() / len(x) / 100))).round(3))


if __name__ == "__main__":
    summary() if sys.argv[1:] == ["summary"] else run()
