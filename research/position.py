"""位置取り予測：各馬が序盤（1つ目のコーナー）に前から何割の位置にいるか（0＝先頭、1＝最後方）を、発走前の情報だけで予測する。
使う情報（すべてそのレースより前に分かるもの）：その馬の過去の序盤の位置（直近・平均・ばらつき・回数）、騎手のふだんの位置取り、
馬番、頭数、距離、芝ダ、競馬場、距離の変更、初出走、同じレースの他の馬の先行力（ハナを争う相手の数）。
学習はその期間の学習データだけ（年ごとの時系列検証）。"""
import sys, json
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
sys.path.insert(0, "/home/claude/keiyomi/model"); sys.path.insert(0, "/home/claude/keiyomi/research")
import pl, prod  # noqa: E402
from walkforward import FOLDS, SEED  # noqa: E402
from trackbias import race_ll  # noqa: E402

FEATS = ["h_last", "h_mean3", "h_mean5", "h_sd", "h_n", "jk_pos", "jkp_n", "nor", "n", "distance", "turf", "jcd_i",
         "dist_chg", "debut", "f_lead", "f_rank", "f_min_other", "f_mean_other", "days"]


def build(df):
    d = df.copy()
    d["c1r"] = (d.corner1 - 1) / (d.n - 1).clip(lower=1)
    d = d.sort_values(["hid", "date", "rid"])
    g = d.groupby("hid").c1r
    d["h_last"] = g.shift(1)
    d["h_mean3"] = g.transform(lambda s: s.shift(1).rolling(3, min_periods=1).mean())
    d["h_mean5"] = g.transform(lambda s: s.shift(1).rolling(5, min_periods=1).mean())
    d["h_sd"] = g.transform(lambda s: s.shift(1).rolling(5, min_periods=2).std())
    d["h_n"] = g.transform(lambda s: s.shift(1).notna().cumsum())
    # 騎手のふだんの位置取り：前日までの全騎乗の平均（当日のほかのレースは使わない）
    jd = d.groupby(["jockey", "date"]).c1r.agg(["sum", "count"]).reset_index().sort_values(["jockey", "date"])
    jd["cs"] = jd.groupby("jockey")["sum"].cumsum() - jd["sum"]; jd["cn"] = jd.groupby("jockey")["count"].cumsum() - jd["count"]
    jd["jk_pos"] = (jd.cs + 0.5 * 20) / (jd.cn + 20); jd["jkp_n"] = jd.cn
    d = d.merge(jd[["jockey", "date", "jk_pos", "jkp_n"]], on=["jockey", "date"], how="left")
    d["nor"] = (d.no - 1) / (d.n - 1).clip(lower=1)
    d["turf"] = (d.surface == "芝").astype(int); d["jcd_i"] = d.jcd.astype(int)
    hm = d.h_mean3.fillna(0.55)
    d["_hm"] = hm
    d["f_lead"] = d.groupby("rid")._hm.transform(lambda s: (s < 0.2).sum()) - (hm < 0.2).astype(int)
    d["f_rank"] = d.groupby("rid")._hm.rank(pct=True)
    d["f_min_other"] = d.groupby("rid")._hm.transform(lambda s: s.nsmallest(2).iloc[-1] if len(s) > 1 else s.min())
    d.loc[hm > d.f_min_other, "f_min_other"] = d.groupby("rid")._hm.transform("min")
    d["f_mean_other"] = (d.groupby("rid")._hm.transform("sum") - hm) / (d.n - 1).clip(lower=1)
    return d


def run():
    res = {}; out = []
    base = ["logp_mkt"] + prod.Z
    for name, a0, a1, b0, b1 in FOLDS:
        df = pd.read_pickle(f"/tmp/research/feat_{a1}_{b1}.pkl")
        d = build(df)
        tr = d[(d.date >= a0) & (d.date <= a1) & d.c1r.notna()]
        m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.06, max_leaf_nodes=31, min_samples_leaf=80, random_state=SEED,
                                          categorical_features=[FEATS.index("jcd_i")])
        # 学習期間の行は「その行を含まない部分で学習したモデル」で予測する（交差予測）。採点期間は学習期間全体のモデル
        d["p_pos"] = np.nan
        blocks = pd.qcut(tr.date.rank(method="dense"), 5, labels=False)
        for k in range(5):
            mk = HistGradientBoostingRegressor(**m.get_params()); mk.fit(tr[FEATS][blocks != k], tr.c1r[blocks != k])
            d.loc[tr.index[blocks == k], "p_pos"] = mk.predict(tr[FEATS][blocks == k])
        m.fit(tr[FEATS], tr.c1r)
        rest = d.p_pos.isna()
        d.loc[rest, "p_pos"] = m.predict(d.loc[rest, FEATS])
        te = d[(d.date >= b0) & (d.date <= b1) & d.c1r.notna()]
        base_pred = te.h_mean5.fillna(te.h_mean5.mean())
        r_model = te.groupby("rid").apply(lambda g: g.p_pos.corr(g.c1r, method="spearman")).mean()
        r_base = te.assign(b=base_pred).groupby("rid").apply(lambda g: g.b.corr(g.c1r, method="spearman")).mean()
        mae_m = (te.p_pos - te.c1r).abs().mean(); mae_b = (base_pred - te.c1r).abs().mean()
        # 予想への反映：予測した位置（レース内で標準化）を足す
        d["z_ppos"] = d.groupby("rid").p_pos.transform(lambda s: (s - s.mean()) / (s.std() if s.std() > 0 else 1)).fillna(0)
        B = pd.read_pickle("/tmp/research/tb3_priors.pkl"); d = d.merge(B, on="rid", how="left")
        d["tb_pp"] = ((d.p_pos - 0.5) * d.bF.fillna(0) * 10).fillna(0)   # 予測した序盤の位置 × その日の前後の偏り
        d["tb_in"] = (((d.no - 1) / (d.n - 1).clip(lower=1) - 0.5) * d.bI.fillna(0) * 10).fillna(0)
        tr2 = d[(d.date >= a0) & (d.date <= a1)]; te2 = d[(d.date >= b0) & (d.date <= b1)]
        Wb = pl.fit(pl.pack(tr2, base), l2=3, stages=3); ADD = ["z_ppos", "tb_pp", "tb_in"]
        Wa = pl.fit(pl.pack(tr2, base + ADD), l2=3, stages=3)
        Pb, Pa = pl.pack(te2, base), pl.pack(te2, base + ADD)
        dl = race_ll(Wa, Pa) - race_ll(Wb, Pb)
        dates = te2.groupby("rid", sort=False).date.first().reindex(Pb["rids"]).values
        dd = pd.DataFrame({"d": dl, "date": dates}).groupby("date").d.agg(["sum", "size"])
        rng = np.random.default_rng(SEED); s, c = dd["sum"].values, dd["size"].values
        bs = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(dd), len(dd)) for _ in range(2000))]
        res[name] = dict(spearman_model=float(r_model), spearman_past5=float(r_base), mae_model=float(mae_m), mae_past5=float(mae_b),
                         gain=float(dl.mean()), lo=float(np.percentile(bs, 2.5)), hi=float(np.percentile(bs, 97.5)), w_ppos=float(Wa[-3]), w_tbpp=float(Wa[-2]), w_tbin=float(Wa[-1]))
        print(name, json.dumps(res[name]), flush=True)
        out.append(te2[["rid", "no", "date", "p_pos", "c1r"]].assign(fold=name))
    json.dump(res, open("/tmp/research/position_v2.json", "w"), indent=1)
    pd.concat(out).to_pickle("/tmp/research/position_v2_pred.pkl")


if __name__ == "__main__":
    run()
