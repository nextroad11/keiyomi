import sys, pickle, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
R = pickle.load(open("/tmp/ten/races.pkl", "rb")); BY = {r["id"]: r for r in R}
B = pd.read_pickle("/tmp/research/wf_bets.pkl"); T = pd.read_pickle("/tmp/research/tri_points_bets.pkl"); T = T[T.v.str.startswith("本番")]
def pay(rid, combo, kind):
    for p in BY[rid]["pay"].get(kind, []):
        if p["combo"].replace(" ", "") == combo: return p["yen"]
    return 0
def boot(b, col, n=10000, seed=7):
    d = b.groupby("date").agg(c=(col, "size"), r=(col, "sum")); rng = np.random.default_rng(seed); c, r = d.c.values * 100, d.r.values
    return np.percentile([r[i].sum() / c[i].sum() for i in (rng.integers(0, len(d), len(d)) for _ in range(n))], [2.5, 97.5])
for nm, b, kind in (("trio EV>=1.0", B, "3連複"), ("trio EV>=1.1", B[B.ev >= 1.1], "3連複"), ("trio F1-6", B[B.fold <= "F6"], "3連複"), ("tri prod", T, "3連単"), ("tri prod F1-6", T[T.fold <= "F6"], "3連単")):
    b = b.copy(); b["my"] = [pay(r, c, kind) for r, c in zip(b.rid, b.combo)]
    fr = b.groupby("fold").my.sum() / b.groupby("fold").size() / 100; l, h = boot(b, "my")
    print(nm, len(b), "hits", int((b.my > 0).sum()), "ROI %.4f" % (b.my.sum() / len(b) / 100), "mismatch vs file", int((b.my != b.ret).sum()), "CI(own seed,10000) [%.3f,%.3f]" % (l, h), ">100:", int((fr > 1).sum()), "/", len(fr), "dup", int(b.duplicated(["rid", "combo"]).sum()))
# 検出力の入力（SPEC_evaluation.md の数字の現在値）
d = B.groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); st = d.c * 100; pl_ = d.r - st
top = B.ret.sort_values(ascending=False); k = int(round(len(B) * 0.01))
print("bet days", len(d), "avg stake/day %.0f" % st.mean(), "hits", int((B.ret > 0).sum()), "races bought", B.rid.nunique(), "sd(PL)/mean stake %.3f" % (pl_.std() / st.mean()), "top1%% (%d bets) share %.3f" % (k, top.head(k).sum() / B.ret.sum()), "ROI ex top3 %.4f" % ((B.ret.sum() - top.head(3).sum()) / (len(B) - 3) / 100))
# テスト1の窓で、指数（fig）系の特徴量が実際に値を持つか
import feats
ALL = R
for a, b in (("20190601", "20190825"), ("20250101", "20250323"), ("20260801", "20261025")):
    rs = [r for r in ALL if a <= r["date"] <= b]; df = feats.build(rs, a); last = df[df.date == df.date.max()]
    print("t1 window", a, b, "last-day rows", len(last), "non-NaN share: fig_last %.3f f3_last %.3f pos_last %.3f | nonzero z_fig_last %.3f z_f3_best %.3f z_pos_last %.3f" % (last.fig_last.notna().mean(), last.f3_last.notna().mean(), last.pos_last.notna().mean(), (last.z_fig_last != 0).mean(), (last.z_f3_best != 0).mean(), (last.z_pos_last != 0).mean()))
