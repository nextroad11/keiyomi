"""トラックバイアス v3（序盤の位置＝1つ目のコーナーで測る）：『人気（市場）の期待より走ったか』で偏りを測る。
- 先に終わったレースの各馬について、3着内に来たか − 市場が見ていた3着内の確率（＝人気以上に走った分）
- その「走った分」が4角の位置・馬番とどれだけ連動したか（傾き）を、その日の先のレースから推定（縮小つき）
- 前日の同じ場・同じ芝ダの傾きも半分の重みで足す（土→日の持ち越し）
未来データなし：その日のそのレースより後のレース、当日以外の未来の日は使わない。"""
import sys, pickle, json
import numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/keiyomi/model"); sys.path.insert(0, "/home/claude/keiyomi/research")
import pl, prod, exotic as X  # noqa: E402
from walkforward import FOLDS, SEED  # noqa: E402
from trackbias import race_ll  # noqa: E402

LAM = 2.0; CARRY = 0.5


def horse_table(races):
    rows = []
    for r in races:
        if r.get("surface") not in ("芝", "ダート"):
            continue
        rs = [x for x in r["runners"] if isinstance(x.get("pos"), int) and x.get("corner") and (r.get("odds_final") or {}).get(str(x["no"]), {}).get("win")]
        n = len(rs)
        if n < 6:
            continue
        try:
            c4 = np.array([int(str(x["corner"]).split()[0]) for x in rs], float)
        except ValueError:
            continue
        w = np.array([1 / r["odds_final"][str(x["no"])]["win"] for x in rs]); w = w / w.sum()
        Pm, _, _ = X.perms(n); pt = X.pl_tri(w); t3 = np.zeros(n)
        for k in range(3):
            t3 += np.bincount(Pm[:, k], weights=pt, minlength=n)
        no = np.array([x["no"] for x in rs], float)
        for j, x in enumerate(rs):
            rows.append((r["id"], r["date"], r["jcd"], r["surface"], int(r["rno"]), (c4[j] - 1) / (n - 1) - 0.5,
                         (no[j] - no.min()) / max(1, no.max() - no.min()) - 0.5, float(x["pos"] <= 3) - t3[j]))
    return pd.DataFrame(rows, columns=["rid", "date", "jcd", "surface", "rno", "c", "i", "s"])


def priors(H):
    """レースごとに、その日の先のレース（＋前日）から傾き bF（後ろほど得）・bI（外ほど得）を出す"""
    R = H.groupby("rid").agg(date=("date", "first"), jcd=("jcd", "first"), surface=("surface", "first"), rno=("rno", "first"),
                             sc=("s", lambda v: 0), n=("s", "size"))
    H = H.assign(cs=H.c * H.s, cc=H.c * H.c, is_=H.i * H.s, ii=H.i * H.i)
    A = H.groupby("rid")[["cs", "cc", "is_", "ii"]].sum().join(R[["date", "jcd", "surface", "rno"]]).sort_values(["date", "jcd", "surface", "rno"])
    g = A.groupby(["date", "jcd", "surface"])
    for k in ("cs", "cc", "is_", "ii"):
        A["p_" + k] = g[k].cumsum() - A[k]
    D = A.groupby(["date", "jcd", "surface"])[["cs", "cc", "is_", "ii"]].sum().reset_index()
    D["dt"] = pd.to_datetime(D.date)
    D = D.sort_values("dt"); prev = D.copy(); prev["dt"] = prev["dt"] + pd.Timedelta(days=1)
    D = D.merge(prev[["dt", "jcd", "surface", "cs", "cc", "is_", "ii"]], on=["dt", "jcd", "surface"], how="left", suffixes=("", "_y")).fillna(0)
    A = A.reset_index().merge(D[["date", "jcd", "surface", "cs_y", "cc_y", "is__y", "ii_y"]], on=["date", "jcd", "surface"], how="left").fillna(0)
    rc = H.groupby("rid").cc.sum().mean(); ri = H.groupby("rid").ii.sum().mean()
    A["bF"] = (A.p_cs + CARRY * A.cs_y) / (A.p_cc + CARRY * A.cc_y + LAM * rc)
    A["bI"] = (A.p_is_ + CARRY * A.is__y) / (A.p_ii + CARRY * A.ii_y + LAM * ri)
    return A[["rid", "bF", "bI"]]


def run():
    races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= "20261113"]
    H = horse_table(races); print("頭数", len(H), flush=True)
    B = priors(H)
    res = {}
    base = ["logp_mkt"] + prod.Z; add = base + ["tb2_front", "tb2_inner"]
    for name, a0, a1, b0, b1 in FOLDS:
        df = pd.read_pickle(f"/tmp/research/feat_{a1}_{b1}.pkl")
        d = df.merge(B, on="rid", how="left"); d.index = df.index
        fr = d["front"].fillna(0.5).clip(0, 1) - 0.5; nor = (d["no"] - 1) / (d["n"] - 1).clip(lower=1) - 0.5
        df["tb2_front"] = (fr * d.bF.fillna(0) * 10).fillna(0); df["tb2_inner"] = (nor * d.bI.fillna(0) * 10).fillna(0)
        tr = df[(df.date >= a0) & (df.date <= a1)]; te = df[(df.date >= b0) & (df.date <= b1)]
        Wb = pl.fit(pl.pack(tr, base), l2=3, stages=3); Wa = pl.fit(pl.pack(tr, add), l2=3, stages=3)
        Pb, Pa = pl.pack(te, base), pl.pack(te, add)
        dl = race_ll(Wa, Pa) - race_ll(Wb, Pb)
        dates = te.groupby("rid", sort=False).date.first().reindex(Pb["rids"]).values
        dd = pd.DataFrame({"d": dl, "date": dates}).groupby("date").d.agg(["sum", "size"])
        rng = np.random.default_rng(SEED); s, c = dd["sum"].values, dd["size"].values
        bs = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(dd), len(dd)) for _ in range(2000))]
        res[name] = dict(gain=float(dl.mean()), lo=float(np.percentile(bs, 2.5)), hi=float(np.percentile(bs, 97.5)),
                         w_front=float(Wa[-2]), w_inner=float(Wa[-1]), races=int(len(dl)))
        print(name, json.dumps(res[name]), flush=True)
    json.dump(res, open("/tmp/research/trackbias_v3.json", "w"), indent=1)
    B.to_pickle("/tmp/research/tb3_priors.pkl")


if __name__ == "__main__":
    run()
