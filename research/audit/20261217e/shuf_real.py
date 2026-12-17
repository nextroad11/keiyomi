# 監査役：実データ（F7 の学習期間）で、レース内の行の順を入れ替えて3つのモデルを学習し直し、係数と採点期間の対数損失が変わらないかを見る。
import sys, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, stage, prod, feats
df = feats.cached(None, "", feats.CUT); tr = df[(df.date >= "20220301") & (df.date <= "20250531")]; te = df[(df.date >= "20250601") & (df.date <= "20260531")]
C = ["logp_mkt"] + prod.Z
def fitall(d):
    P = pl.pack(d, C); PM = pl.pack(d, ["logp_mkt"]); return pl.fit(P, l2=3, stages=3), pl.fit(PM, l2=3, stages=3), stage.fit(P), stage.fit_market(PM), len(P["T"])
def ev(d, w, wm):
    return pl._loglik(w, pl.pack(d, C), 0, 3)[0], pl._loglik(wm, pl.pack(d, ["logp_mkt"]), 0, 3)[0], pl._loglik(w, pl.pack(d, C), 0, 1)[0]
b = fitall(tr); eb = ev(te, b[0], b[1]); print("同着のある学習レース", b[4], "基準の採点", np.round(eb, 6))
for seed in (1, 2):
    r = np.random.default_rng(seed); sh = lambda d: d.assign(_k=r.random(len(d))).sort_values(["date", "rid", "_k"], kind="stable").drop(columns="_k").reset_index(drop=True)
    s = fitall(sh(tr)); es = ev(sh(te), s[0], s[1])
    print("入れ替え", seed, "係数の差：勝ち馬", np.abs(s[0] - b[0]).max(), "人気", np.abs(s[1] - b[1]).max(), "着順別", max(np.abs(np.array(s[2]["w"]) - b[2]["w"]).max(), np.abs(np.array(s[2]["D"]) - b[2]["D"]).max()), "人気(着順別)", np.abs(np.array(s[3]) - b[3]).max(), "採点の差", np.abs(np.array(es) - np.array(eb)).max())
# 逆順
rv = lambda d: d.iloc[::-1].sort_values(["date", "rid"], kind="stable").reset_index(drop=True)
s = fitall(rv(tr)); print("逆順 係数の差", np.abs(s[0] - b[0]).max(), np.abs(s[1] - b[1]).max(), max(np.abs(np.array(s[2]["w"]) - b[2]["w"]).max(), np.abs(np.array(s[2]["D"]) - b[2]["D"]).max()), np.abs(np.array(s[3]) - b[3]).max())
