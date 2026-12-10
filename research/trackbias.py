"""トラックバイアス（当日の馬場の偏り）の研究。
その日・同じ場・同じ芝ダの「すでに終わったレース」だけから、前有利/差し有利・内有利/外有利の度合いを出し、
次のレースの予想に使えるかを確かめる。終わっていないレースの情報は使わない（未来データなし）。"""
import sys, pickle, json, time
import numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/keiyomi/model"); sys.path.insert(0, "/home/claude/keiyomi/research")
import pl, prod  # noqa: E402
from walkforward import FOLDS, SEED  # noqa: E402

K0 = 2.0  # 縮小の強さ：終わったレースが少ないうちは判断を弱める（ここでは「架空の平均的なレース2つ分」）


def race_table(races):
    """レースごとの実際の偏り：上位3頭の4角の位置・馬番の、出走馬全体との差（負＝前・内が有利）"""
    rows = []
    for r in races:
        if r.get("surface") not in ("芝", "ダート"):
            continue
        rs = [x for x in r["runners"] if isinstance(x.get("pos"), int) and x.get("corner")]
        n = len(rs)
        if n < 6:
            continue
        try:
            c4 = np.array([int(str(x["corner"]).split()[-1]) for x in rs], float)
        except ValueError:
            continue
        no = np.array([x["no"] for x in rs], float); pos = np.array([x["pos"] for x in rs])
        c4r = (c4 - 1) / max(1, n - 1); nor = (no - no.min()) / max(1, no.max() - no.min())
        top = pos <= 3
        if top.sum() < 3:
            continue
        rows.append(dict(rid=r["id"], date=r["date"], jcd=r["jcd"], surface=r["surface"], distance=int(r.get("distance") or 0),
                         rno=int(r["rno"]), n=n, F=c4r[top].mean() - c4r.mean(), I=nor[top].mean() - nor.mean()))
    return pd.DataFrame(rows)


def add_prior(T, base_end):
    """コースごとのふだんの偏り（base_end までのデータで作る）を引いた残差を、同じ日の先のレースから足し上げる"""
    B = T[T.date <= base_end].groupby(["jcd", "surface", "distance"])[["F", "I"]].mean()
    T = T.join(B, on=["jcd", "surface", "distance"], rsuffix="_c")
    T["F_c"] = T["F_c"].fillna(0); T["I_c"] = T["I_c"].fillna(0)
    T["Fr"] = T.F - T.F_c; T["Ir"] = T.I - T.I_c
    T = T.sort_values(["date", "jcd", "surface", "rno"])
    g = T.groupby(["date", "jcd", "surface"])
    T["m"] = g.cumcount()  # 先に終わった同じ芝ダのレース数
    T["sF"] = g.Fr.cumsum() - T.Fr; T["sI"] = g.Ir.cumsum() - T.Ir
    T["pF"] = T.sF / (T.m + K0); T["pI"] = T.sI / (T.m + K0)
    return T


def persistence(T, lo, hi):
    x = T[(T.date >= lo) & (T.date <= hi) & (T.m >= 1)]
    out = {}
    for k in ("F", "I"):
        b = np.polyfit(x["p" + k], x[k + "r"], 1)[0]
        out[k] = dict(corr=float(np.corrcoef(x["p" + k], x[k + "r"])[0, 1]), slope=float(b), n=int(len(x)))
    out["by_m"] = {int(m): float(np.corrcoef(g.pF, g.Fr)[0, 1]) for m, g in x.groupby(np.minimum(x.m, 6)) if len(g) > 200}
    return out


def tb_features(df, T):
    d = df.merge(T[["rid", "pF", "pI", "m"]], on="rid", how="left")
    fr = d["front"].fillna(0.5).clip(0, 1)  # 過去の1角の位置（0＝前）。初出走は中間
    nor = (d["no"] - 1) / (d["n"] - 1).clip(lower=1)
    d["tb_front"] = ((0.5 - fr) * (-d["pF"].fillna(0)) * 10).fillna(0)
    d["tb_inner"] = ((0.5 - nor) * (-d["pI"].fillna(0)) * 10).fillna(0)
    d.index = df.index
    return d


def race_ll(w, P):
    """レースごとの1〜3着の当てはまり（対数尤度）"""
    s = np.einsum("rnk,k->rn", P["X"], w); s = np.where(P["M"], s, -np.inf)
    ll = np.zeros(len(s)); alive = P["M"].copy()
    for k in range(3):
        o = P["O"][:, k]; ok = o >= 0
        z = np.where(alive, s, -np.inf); mx = z.max(1, keepdims=True)
        lse = mx[:, 0] + np.log(np.exp(z - mx).sum(1))
        ll += np.where(ok, s[np.arange(len(s)), np.maximum(o, 0)] - lse, 0)
        alive[np.arange(len(s))[ok], o[ok]] = False
    return ll


def run():
    races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= "20261113"]
    T0 = race_table(races); print("レース", len(T0), flush=True)
    res = {}
    base = ["logp_mkt"] + prod.Z; add = base + ["tb_front", "tb_inner"]
    for name, a0, a1, b0, b1 in FOLDS:
        T = add_prior(T0, a1)
        per = persistence(T, b0, b1)
        df = pd.read_pickle(f"/tmp/research/feat_{a1}_{b1}.pkl")
        df = tb_features(df, T)
        tr = df[(df.date >= a0) & (df.date <= a1)]; te = df[(df.date >= b0) & (df.date <= b1)]
        Wb = pl.fit(pl.pack(tr, base), l2=3, stages=3); Wa = pl.fit(pl.pack(tr, add), l2=3, stages=3)
        Pb, Pa = pl.pack(te, base), pl.pack(te, add)
        d = race_ll(Wa, Pa) - race_ll(Wb, Pb)  # 正＝トラックバイアスで良くなった
        dates = te.groupby("rid", sort=False).date.first().reindex(Pb["rids"]).values
        dd = pd.DataFrame({"d": d, "date": dates}).groupby("date").d.agg(["sum", "size"])
        rng = np.random.default_rng(SEED); s, c = dd["sum"].values, dd["size"].values
        bs = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(dd), len(dd)) for _ in range(2000))]
        res[name] = dict(persist=per, gain=float(d.mean()), lo=float(np.percentile(bs, 2.5)), hi=float(np.percentile(bs, 97.5)),
                         w_front=float(Wa[-2]), w_inner=float(Wa[-1]), races=int(len(d)))
        print(name, json.dumps(res[name], ensure_ascii=False), flush=True)
    json.dump(res, open("/tmp/research/trackbias_v1.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    run()
