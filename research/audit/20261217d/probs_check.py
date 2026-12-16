"""監査役の確認：F7 の買い目を、自分で書いた確率計算（PL→3連複→実オッズとの組み合わせ）で作り直す。取消・除外馬の扱い（強さ1e-6＋マスク）と、
出走馬だけで計算した場合の差。3連複と3連単の最終確率の食い違い。学習（係数の当てはめ）だけ開発者の pl.fit / stage.fit を使う。"""
import sys, glob, json, pickle, base64, itertools, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); import pl, prod, stage
DF = pd.read_pickle(sorted(glob.glob("/tmp/research/feat_asof_*.pkl"))[-1]); COLS = ["logp_mkt"] + prod.Z
R = pickle.load(open("/tmp/audit4/raw_races.pkl", "rb")); E = pickle.load(open("/tmp/audit4/raw_exo.pkl", "rb"))
M = json.load(open("/tmp/audit4/my_research/wf_meta.json"))["F7"]; TM = json.load(open("/tmp/audit4/my_research/tri_points_meta.json"))["meta"]["F7"]
B = pd.read_pickle("/tmp/audit4/my_research/wf_bets.pkl"); B7 = B[B.fold == "F7"]; T = pd.read_pickle("/tmp/audit4/my_research/tri_points_bets.pkl"); T7 = T[(T.fold == "F7") & T.v.str.startswith("本番")]
tr = DF[(DF.date >= "20220301") & (DF.date <= "20250531")]; te = DF[(DF.date >= "20250601") & (DF.date <= "20260531")]
W3 = pl.fit(pl.pack(tr, COLS), l2=3, stages=3); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3)
print("W3 の再学習と記録（4桁丸め）の最大差", float(np.abs(np.round(W3, 4) - np.array(M["W3"])).max()), "WM", WM.tolist()); bw = np.array(M["bw"])
def dec(s): return np.frombuffer(base64.b64decode(s), dtype="<u4") / 10
def my_trio(s):
    """出走馬だけの強さ s（合計1）から、PL の3連複の確率（組は添字の昇順）"""
    n = len(s); out = {}
    for c in itertools.combinations(range(n), 3):
        p = 0.0
        for a, b, d in itertools.permutations(c): p += s[a] * s[b] / (1 - s[a]) * s[d] / (1 - s[a] - s[b])
        out[c] = p
    return out
mybets = set(); nrace = 0; maxdiff = 0; scr_races = 0; sums = []; flips = 0
for rid, g in te.groupby("rid", sort=False):
    v = E.get(rid); race = R[rid]
    if v is None or not race.get("pay", {}).get("3連複"): continue
    nos = list(v["nos"]); trio = dec(v["trio"]); allc = list(itertools.combinations(nos, 3)); od = dict(zip(allc, trio))
    g = g.sort_values("no"); pres = [int(x) for x in g.no]
    if set(pres) - set(nos): continue
    x = g[COLS].to_numpy(float); sc = x @ W3; sa = np.exp(sc - sc.max()); sa /= sa.sum(); sm = g.logp_mkt.to_numpy(float) * WM[0]; sm = np.exp(sm - sm.max()); sm /= sm.sum()
    pa, pm = my_trio(sa), my_trio(sm); combos = [tuple(pres[i] for i in c) for c in pa]; A = np.array(list(pa.values())); Mk = np.array(list(pm.values()))
    o = np.array([od[c] for c in combos]); ok = o > 0
    if not ok.any(): continue
    q = np.where(ok, 1 / np.where(ok, o, 1), 0); q /= q.sum()
    s = bw[0] * np.log(q + 1e-9) + bw[1] * np.log(A + 1e-12) + bw[2] * np.log(Mk + 1e-12); s = np.where(ok, s, -np.inf); p = np.exp(s - s[ok].max()); p /= p.sum()
    nrace += 1; sel = ok & (p * o >= 1) & (p >= 0.01) & (o >= 10)
    for c in np.array(combos)[sel]: mybets.add((rid, "-".join(map(str, c))))
    if len(pres) < len(nos): scr_races += 1
dev = set(zip(B7.rid, B7.combo))
print(f"F7：自分の計算で対象 {nrace}レース（うち取消・除外のいるレース {scr_races}）。自分の買い目 {len(mybets)}点、開発者の買い目 {len(dev)}点、共通 {len(mybets & dev)}、自分だけ {len(mybets - dev)}、開発者だけ {len(dev - mybets)}")
print("  （差があれば、bw を4桁に丸めた値を使ったための境界の入れ替わり、または取消馬の強さ1e-6の影響）", sorted(mybets ^ dev)[:6])
# 取消・除外のいるレースで、開発者の道筋（全馬番＋強さ1e-6＋マスク）と、出走馬だけの計算の確率の差
sys.path.insert(0, "/home/claude/rs/research"); import walkforward as wf, exotic as X
G = {rid: g for rid, g in te.groupby("rid", sort=False)}; worst = 0; k = 0; ssum = []
for rid, g in G.items():
    race = R[rid]; v = E.get(rid)
    if v is None or len(g) == len(v["nos"]): continue
    a = wf.arrays(g, race, v, W3, WM)
    if not a: continue
    pr, _ = prod.exotic_probs(a["s_ai"], a["s_mk"], a["tri"], np.where(a["mask_f"], a["trio"], 0), {"f": bw, "t": bw}); pf, okf = pr["f"]
    if pf is None: continue
    g2 = g.sort_values("no"); pres = [int(t) for t in g2.no]; x = g2[COLS].to_numpy(float); sc = x @ W3; sa = np.exp(sc - sc.max()); sa /= sa.sum(); sm = g2.logp_mkt.to_numpy(float) * WM[0]; sm = np.exp(sm - sm.max()); sm /= sm.sum()
    pa, pm = my_trio(sa), my_trio(sm); nos = list(v["nos"]); idx = {c: i for i, c in enumerate(itertools.combinations(nos, 3))}; o = a["trio"]
    ii = np.array([idx[tuple(pres[i] for i in c)] for c in pa]); A = np.array(list(pa.values())); Mk = np.array(list(pm.values())); oo = o[ii]; ok = oo > 0
    q = np.where(ok, 1 / np.where(ok, oo, 1), 0); q /= q.sum(); s = bw[0] * np.log(q + 1e-9) + bw[1] * np.log(A + 1e-12) + bw[2] * np.log(Mk + 1e-12); s = np.where(ok, s, -np.inf); p = np.exp(s - s[ok].max()); p /= p.sum()
    worst = max(worst, float(np.abs(pf[ii] - p).max())); ssum.append(a["s_ai"].sum()); k += 1
    assert pf[np.setdiff1d(np.arange(len(pf)), ii)].sum() == 0
print(f"取消・除外のいるレース {k}：開発者の道筋と『出走馬だけ』の確率の最大差 {worst:.2e}。強さの合計の最大 {max(ssum):.8f}。出走馬以外の組の確率は 0")
# 3連複と3連単の最終確率の食い違い（自分の計算）
ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"])); w = np.array(ST["w"]); Dm = np.array(ST["D"]); bt = np.array(TM["bw_t2"])
rng = np.random.default_rng(66); ratios = []; l1 = []; both = 0; contra = 0; mytri = set(); done_r = set()
def stage_tri(S):
    n = len(S[0]); e = [np.exp(s - s.max()) for s in S]; out = {}
    for a, b, c in itertools.permutations(range(n), 3):
        out[(a, b, c)] = e[0][a] / e[0].sum() * e[1][b] / (e[1].sum() - e[1][a]) * e[2][c] / (e[2].sum() - e[2][a] - e[2][b])
    return out
rids = [r for r in te.rid.unique() if r in E]
for rid in rng.choice(rids, 500, replace=False):
    g = G[rid].sort_values("no"); v = E[rid]; nos = list(v["nos"]); pres = [int(t) for t in g.no]
    if pres != nos or not R[rid].get("pay"): continue
    n = len(nos); tri = dec(v["tri"]); trio = dec(v["trio"])
    if len(tri) != n * (n - 1) * (n - 2): continue
    x = g[COLS].to_numpy(float); lm = g.logp_mkt.to_numpy(float)
    ta = stage_tri([x @ w, x @ (w + Dm[0]), x @ (w + Dm[1])]); tm = stage_tri([t * lm for t in ST["wm"]]); perms = list(ta); A = np.array(list(ta.values())); Mk = np.array(list(tm.values()))
    ok = tri > 0
    if not ok.any() or not (trio > 0).any(): continue
    q = np.where(ok, 1 / np.where(ok, tri, 1), 0); q /= q.sum(); s = bt[0] * np.log(q + 1e-9) + bt[1] * np.log(A + 1e-12) + bt[2] * np.log(Mk + 1e-12); s = np.where(ok, s, -np.inf); pt = np.exp(s - s[ok].max()); pt /= pt.sum()
    sc = x @ W3; sa = np.exp(sc - sc.max()); sa /= sa.sum(); sm = lm * WM[0]; sm = np.exp(sm - sm.max()); sm /= sm.sum(); pa, pm = my_trio(sa), my_trio(sm)
    okf = trio > 0; qf = np.where(okf, 1 / np.where(okf, trio, 1), 0); qf /= qf.sum(); s = bw[0] * np.log(qf + 1e-9) + bw[1] * np.log(np.array(list(pa.values())) + 1e-12) + bw[2] * np.log(np.array(list(pm.values())) + 1e-12); s = np.where(okf, s, -np.inf); pf = np.exp(s - s[okf].max()); pf /= pf.sum()
    cidx = {c: i for i, c in enumerate(pa)}; f2 = np.zeros(len(pf))
    for (a, b, c), p in zip(perms, pt): f2[cidx[tuple(sorted((a, b, c)))]] += p
    done_r.add(rid); kk = pf > 0.005; ratios += (f2[kk] / pf[kk]).tolist(); l1.append(float(np.abs(f2 - pf).sum()))
    for (a, b, c), p, o in zip(perms, pt, tri):
        if o > 0 and p * o >= 1 and p >= 0.01: mytri.add((rid, f"{nos[a]}-{nos[b]}-{nos[c]}"))
print(f"3連複と3連単の最終確率（自分の計算、F7 から {len(l1)}レース）：同じ3頭の3連単6通りの合計÷3連複 の 5・25・50・75・95%点 {np.percentile(ratios,[5,25,50,75,95]).round(3).tolist()}、1レースあたりの食い違いの合計の平均 {np.mean(l1):.4f}")
samp = done_r; dv = set(zip(T7.rid, T7.combo)); cand = {x for x in T[(T.fold == "F7") & (T.v == "同じ条件で上限なし")][["rid", "combo"]].itertuples(index=False, name=None)}
rs_ = {rid for rid in rng.choice(rids, 0)}
print(f"3連単：抜き取ったレースでの自分の『期待値1以上・確率1%以上』の並び {len(mytri)}点。開発者の『同じ条件で上限なし』の買い目のうち同じレースのもの {len({x for x in cand if x[0] in samp})}点、共通 {len(mytri & cand)}点")
