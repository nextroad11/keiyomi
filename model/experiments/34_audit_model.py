"""全面監査A：モデルの比較・項目ごとの寄与・確率の校正・人気との比較・得意不得意（基準決め期間 2025-06〜2026-05）。"""
import sys, pickle, warnings, time, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/keiyomi/model")
import pl, exotic as X, prod, features as F
df = pd.read_pickle("/tmp/ten/df.pkl")
tr = df[(df.date >= "20220301") & (df.date <= "20250531")]
va = df[(df.date >= "20250601") & (df.date <= "20260531")].copy()
out = {}
def nlls(w, cols):
    P = pl.pack(va, cols); R = va.rid.nunique()
    return pl._loglik(w, P, 0, 1)[0] / R, pl._loglik(w, P, 0, 3)[0] / R
full = ["logp_mkt"] + prod.Z
t0 = time.time()
W3 = pl.fit(pl.pack(tr, full), l2=3, stages=3); print("fit", time.time() - t0, flush=True)
WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3)
WA = pl.fit(pl.pack(tr, prod.Z), l2=3, stages=3)
out["models"] = {"人気のみ": nlls(WM, ["logp_mkt"]), "AIの項目のみ": nlls(WA, prod.Z), "人気＋AI": nlls(W3, full)}
print(out["models"], flush=True)
out["weights"] = dict(zip(full, np.round(W3, 3).tolist()))
GROUPS = {"能力（走破・上がり指数）": ["fig_last", "fig_best", "fig_mean", "f3_last", "f3_best"], "前走までの着順": ["pos_last", "pos_mean"],
          "脚質（1角の位置）": ["front"], "休み明け": ["days"], "条件替わり（距離・クラス・芝ダ）": ["dist_chg", "cls_chg", "surf_new"],
          "経験（初出走・出走数）": ["debut", "runs_log"], "騎手": ["jk_rate"], "斤量・馬体重増減": ["weight", "body_diff"], "年齢・性": ["age", "female"]}
base = out["models"]["人気＋AI"]; abl = {}
for gname, cols in GROUPS.items():
    keep = ["logp_mkt"] + ["z_" + c for c in F.FEATURES if c not in cols]
    w = pl.fit(pl.pack(tr, keep), l2=3, stages=3); r = nlls(w, keep)
    abl[gname] = (r[0] - base[0], r[1] - base[1]); print(gname, abl[gname], flush=True)
out["ablation"] = abl
# 各馬の1着確率・3着内確率
P = pl.pack(va, full); pa = pl.win_prob(W3, P); pm = pl.win_prob(WM, pl.pack(va, ["logp_mkt"]))
rows = []
for r, rid in enumerate(P["rids"]):
    n = P["M"][r].sum(); idx = P["idx"][r, :n]
    s = pa[r, :n]; sm = pm[r, :n]
    pt = X.pl_tri(s); pmt = X.pl_tri(sm); Pm, _, _ = X.perms(n)
    t3 = np.zeros(n); t3m = np.zeros(n)
    for k in range(3):
        t3 += np.bincount(Pm[:, k], weights=pt, minlength=n); t3m += np.bincount(Pm[:, k], weights=pmt, minlength=n)
    for j in range(n):
        rows.append((rid, idx[j], s[j], sm[j], t3[j], t3m[j]))
h = pd.DataFrame(rows, columns=["rid", "i", "pa", "pm", "t3a", "t3m"]).set_index("i").join(va[["pos", "p_mkt", "surface", "distance", "n", "cls", "date", "odds", "pop"]])
h["win"] = (h.pos == 1).astype(int); h["top3"] = (h.pos <= 3).astype(int)
bins = [0, .02, .05, .1, .2, .35, 1]
cal = {}
for col, y in (("pa", "win"), ("pm", "win"), ("t3a", "top3"), ("t3m", "top3")):
    b = pd.cut(h[col], bins if y == "win" else [0, .05, .1, .2, .35, .5, .7, 1])
    t = h.groupby(b).agg(pred=(col, "mean"), act=(y, "mean"), n=(y, "size"))
    cal[col] = t; print(col, t, flush=True)
out["cal"] = cal
out["brier"] = {c: float(((h[c] - h[y]) ** 2).mean()) for c, y in (("pa", "win"), ("pm", "win"), ("t3a", "top3"), ("t3m", "top3"))}
# AIの1番手と1番人気
g = h.groupby("rid")
top_ai = h.loc[g.pa.idxmax()]; top_mk = h.loc[g.pm.idxmax()]
same = (top_ai.index.values == top_mk.index.values)
out["top"] = {"AI1番手の勝率": float(top_ai.win.mean()), "1番人気の勝率": float(top_mk.win.mean()), "一致率": float(same.mean()),
              "食い違い時のAI1番手の勝率": float(top_ai.win.values[~same].mean()), "食い違い時の1番人気の勝率": float(top_mk.win.values[~same].mean()),
              "食い違いのレース数": int((~same).sum()), "AI1番手の単勝回収率": float((top_ai.win * top_ai.odds).mean()), "1番人気の単勝回収率": float((top_mk.win * top_mk.odds).mean())}
print(out["top"], flush=True)
# 得意・不得意：1着の当てはまりの改善（人気のみ − 人気＋AI、レースあたり、大きいほどAIが効いている）
w = h[h.win == 1].copy(); w["gain"] = np.log(w.pa) - np.log(w.pm)
w["dist"] = pd.cut(w.distance.astype(float), [0, 1400, 1800, 2200, 4000], labels=["〜1400", "1401〜1800", "1801〜2200", "2201〜"])
w["field"] = pd.cut(w.n.astype(float), [0, 10, 14, 18], labels=["〜10頭", "11〜14頭", "15〜18頭"])
w["clsg"] = w.cls.map(lambda c: "新馬・未勝利" if c == 0 else ("1〜3勝" if c <= 3 else "オープン・重賞"))
seg = {}
for k in ("surface", "dist", "field", "clsg"):
    seg[k] = w.groupby(k).gain.agg(["mean", "sem", "size"]); print(seg[k], flush=True)
out["seg"] = seg
pickle.dump(out, open("/tmp/audit/a_out.pkl", "wb")); print("done", flush=True)
