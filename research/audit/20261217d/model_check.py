"""監査役の確認：同着・最適化・数値の修正・基準タイムの境界。開発者の関数を呼ぶ部分と、自分で書いた尤度の両方を使う。"""
import sys, glob, json, importlib.util, itertools, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, prod, stage, exotic as X, features as F
from scipy.optimize import minimize
def old(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
pl_old = old("pl_old", "/tmp/audit4/before/model/pl.py")
DF = pd.read_pickle(sorted(glob.glob("/tmp/research/feat_asof_*.pkl"))[-1]); COLS = ["logp_mkt"] + prod.Z
tr = DF[(DF.date >= "20220301") & (DF.date <= "20250531")].reset_index(drop=True)
print("== F7 の学習データ", len(tr), "行", tr.rid.nunique(), "レース")
# ---------- 同着 ----------
g = tr[tr.pos <= 3].groupby("rid").pos.apply(lambda s: tuple(sorted(int(v) for v in s)))
pat = g.value_counts(); print("上位3着の着順の並び方（学習データ）", pat.to_dict())
tie_r = set(g[g.map(lambda t: len(set(t)) < len(t) or len(t) != 3)].index)
P = pl.pack(tr, COLS); Po = pl_old.pack(tr, COLS)
rev = tr.sort_values(["date", "rid", "no"], ascending=[True, True, False]).reset_index(drop=True); Pr = pl.pack(rev, COLS)
print("段が抜けている(-1)レース数：新", int((P["O"] < 0).any(1).sum()), "旧", int((Po["O"] < 0).any(1).sum()), "　うち3段とも-1：新", int((P["O"] < 0).all(1).sum()))
def myll(w, P, rows=None):   # 自分で書いた素朴な PL の対数尤度（レースごとのループ、正則化なし）
    L = 0.0
    for r in (range(len(P["X"])) if rows is None else rows):
        n = int(P["M"][r].sum()); s = P["X"][r, :n] @ w; alive = np.ones(n, bool)
        for k in range(3):
            o = P["O"][r, k]
            if o < 0: continue
            m = s[alive].max(); L += s[o] - m - np.log(np.exp(s[alive] - m).sum()); alive[o] = False
    return L
rng = np.random.default_rng(1); w0 = np.r_[0.85, rng.normal(0, 0.05, len(COLS) - 1)]
sub = list(range(0, len(P["X"]), 7)); Ps = {k: (v[sub] if isinstance(v, np.ndarray) else v) for k, v in P.items()}
a = -pl._loglik(w0, Ps, 0, 3)[0]; b = myll(w0, Ps); print(f"pl._loglik と自分の実装（{len(sub)}レース、正則化なし）: {a:.6f} / {b:.6f} 差 {abs(a-b):.2e}")
gr = pl._loglik(w0, Ps, 3, 3)[1]; num = np.array([(pl._loglik(w0 + 1e-5 * e, Ps, 3, 3)[0] - pl._loglik(w0 - 1e-5 * e, Ps, 3, 3)[0]) / 2e-5 for e in np.eye(len(w0))])
print(f"解析勾配と数値微分の最大差（相対）: {np.abs(gr-num).max()/np.abs(num).max():.2e}")
def fit(P, x0=None, **opt):
    r = minimize(pl._loglik, np.zeros(len(COLS)) if x0 is None else x0, args=(P, 3, 3), jac=True, method="L-BFGS-B", options=opt or None); return r
r_new = fit(P); r_rev = fit(Pr); r_old = fit(Po); T = dict(ftol=1e-15, gtol=1e-9, maxiter=5000, maxfun=100000)
t_new = fit(P, **T); t_rev = fit(Pr, **T); t_old = fit(Po, **T)
print(f"同じ係数での対数尤度：表の並び順 {-pl._loglik(t_new.x,P,0,3)[0]:.4f} / 同着を逆順 {-pl._loglik(t_new.x,Pr,0,3)[0]:.4f} / 旧 pack {-pl._loglik(t_new.x,Po,0,3)[0]:.4f}")
print(f"係数の最大差（厳しい収束条件どうし）：並び順↔逆順 {np.abs(t_new.x-t_rev.x).max():.2e}、新↔旧pack {np.abs(t_new.x-t_old.x).max():.2e}")
print(f"係数の最大差（開発者の既定の収束条件どうし）：並び順↔逆順 {np.abs(r_new.x-r_rev.x).max():.2e}、新↔旧pack {np.abs(r_new.x-r_old.x).max():.2e}")
# 同着の厳密な扱い：同着の順番をすべて足し合わせた尤度（自分の実装）。同着の無いレースは pl._loglik をそのまま使う
ridx = {rid: i for i, rid in enumerate(P["rids"])}; tr_i = sorted(ridx[r] for r in tie_r if r in ridx); nt = np.setdiff1d(np.arange(len(P["X"])), tr_i)
Pn = {k: (v[nt] if isinstance(v, np.ndarray) else v) for k, v in P.items()}
pos_by = {rid: gg.pos.to_numpy(float) for rid, gg in tr[tr.rid.isin(tie_r)].groupby("rid", sort=False)}
def tie_orders(pos):
    """着順（同着あり）と矛盾しない『上位3頭の並び』をすべて返す"""
    fin = [i for i in np.argsort(np.where(np.isfinite(pos), pos, np.inf), kind="stable") if np.isfinite(pos[i]) and pos[i] <= 3]
    out = set()
    for perm in itertools.permutations(fin, min(3, len(fin))):
        if all(pos[perm[i]] <= pos[perm[i + 1]] for i in range(len(perm) - 1)):
            rest = [i for i in fin if i not in perm]
            if all(pos[i] >= pos[perm[-1]] for i in rest): out.add(perm)
    return sorted(out)
ORD = {i: tie_orders(pos_by[P["rids"][i]]) for i in tr_i}
print("同着レース", len(tr_i), "　矛盾しない並びの数の分布", pd.Series([len(v) for v in ORD.values()]).value_counts().to_dict())
def tie_ll(w):
    L = 0.0
    for r, orders in ORD.items():
        n = int(P["M"][r].sum()); s = P["X"][r, :n] @ w; e = np.exp(s - s.max()); tot = 0.0
        for o in orders:
            p = 1.0; rem = e.sum()
            for h in o: p *= e[h] / rem; rem -= e[h]
            tot += p
        L += np.log(tot / 1.0)
    return L
def exact(w):
    f, gq = pl._loglik(w, Pn, 3, 3); t = tie_ll(w)
    gt = np.array([(tie_ll(w + 1e-5 * e) - tie_ll(w - 1e-5 * e)) / 2e-5 for e in np.eye(len(w))])
    return f - t, gq - gt
r_ex = minimize(exact, t_new.x, jac=True, method="L-BFGS-B", options=T)
print(f"同着を厳密に扱った場合（並びを全部足す。注：同着の確率の合計なので単純な平均とは定数だけ違う）との係数の最大差 {np.abs(r_ex.x-t_new.x).max():.2e}（係数の大きさの目安 {np.abs(t_new.x).max():.3f}、最小の非ゼロ係数 {np.abs(t_new.x).min():.4f}）")
# ---------- 最適化の安定性 ----------
print("\n== 最適化（F7 勝ち馬モデル）")
f0 = pl._loglik(t_new.x, P, 3, 3)[0]
print(f"既定：反復{r_new.nit} 収束{r_new.success} 勾配最大{np.abs(r_new.jac).max():.3g} 目的関数−最良 {r_new.fun-f0:.3e}　厳密：反復{t_new.nit} 勾配最大{np.abs(t_new.jac).max():.3g}　係数の最大差(既定↔厳密) {np.abs(r_new.x-t_new.x).max():.2e}")
for sd in (1, 2, 3):
    x0 = np.random.default_rng(sd).normal(0, 0.5, len(COLS)); rd = fit(P, x0); rt = fit(P, x0, **T)
    print(f"  初期値 乱数{sd}：既定の条件 係数の最大差(対 厳密解) {np.abs(rd.x-t_new.x).max():.2e} 目的関数の差 {rd.fun-f0:.2e} 勾配最大 {np.abs(rd.jac).max():.3g}／厳密な条件 係数の最大差 {np.abs(rt.x-t_new.x).max():.2e}")
te = DF[(DF.date >= "20250601") & (DF.date <= "20260531")]; va = pl.pack(te, COLS); Rn = te.rid.nunique()
print(f"  採点期間の3着以内の対数損失：既定の解 {pl._loglik(r_new.x,va,0,3)[0]/Rn:.6f} 厳密な解 {pl._loglik(t_new.x,va,0,3)[0]/Rn:.6f}")
wp = pl.win_prob(r_new.x, va) ; wq = pl.win_prob(t_new.x, va); print(f"  採点期間の1着確率の最大差（既定↔厳密） {np.abs(wp-wq).max():.2e}")
print("== 最適化（F7 着順ごとの重み stage.fit / fit_market）")
K = len(COLS); s_d = minimize(stage._ll, np.zeros(3 * K), args=(P, K), jac=True, method="L-BFGS-B"); s_t = minimize(stage._ll, np.zeros(3 * K), args=(P, K), jac=True, method="L-BFGS-B", options=T)
s_r = minimize(stage._ll, np.random.default_rng(5).normal(0, 0.3, 3 * K), args=(P, K), jac=True, method="L-BFGS-B", options=T)
print(f"  既定：反復{s_d.nit} 勾配最大{np.abs(s_d.jac).max():.3g}　厳密：反復{s_t.nit} 勾配最大{np.abs(s_t.jac).max():.3g}　係数の最大差 既定↔厳密 {np.abs(s_d.x-s_t.x).max():.2e}、厳密(初期値0)↔厳密(乱数) {np.abs(s_r.x-s_t.x).max():.2e}、目的関数の差 {s_d.fun-s_t.fun:.2e}")
Pm = pl.pack(tr, ["logp_mkt"]); pl.FITS.clear(); wm = stage.fit_market(Pm)
def fm(t):
    Xa, M, O = Pm["X"], Pm["M"], Pm["O"]; R = np.arange(len(Xa)); alive = M.copy(); L = 0
    for k in range(3):
        s = t[k] * Xa[:, :, 0]; o = O[:, k]; ok = o >= 0; sk = np.where(alive, s, -1e9); mx = sk.max(1, keepdims=True); e = np.exp(sk - mx) * alive
        L += (s[R[ok], o[ok]] - np.log(e.sum(1)[ok]) - mx[ok, 0]).sum(); alive[R[ok], o[ok]] = False
    return -L
alt = [minimize(fm, x0, method="Nelder-Mead", options={"xatol": 1e-9, "fatol": 1e-10, "maxiter": 20000}).x for x0 in ([1, 1, 1], [0.3, 1.5, 0.2], [2, 0.5, 1.5])]
alt.append(minimize(fm, [1, 1, 1], method="BFGS").x)
print("  fit_market（Nelder-Mead）", np.round(wm, 5).tolist(), "別の初期値・別の方法との最大差", f"{max(np.abs(np.array(a)-np.array(wm)).max() for a in alt):.2e}")
# ---------- 数値の修正が通常の入力を変えていないか ----------
print("\n== 数値の修正（新旧の関数を同じ入力で比べる）")
st_old = old("stage_old", "/tmp/audit4/before/model/stage.py"); ex_old = old("exotic_old2", "/tmp/audit4/before/model/exotic.py")
rng = np.random.default_rng(8); d1 = d2 = d3 = d4 = 0; cnt = 0
ST = {"w": s_d.x[:K], "D": s_d.x[K:].reshape(2, K)}
for rid in rng.choice(te.rid.unique(), 400, replace=False):
    gq = te[te.rid == rid]; n = len(gq)
    if n < 4: continue
    Xg = gq[COLS].to_numpy(float); S = [Xg @ ST["w"], Xg @ (ST["w"] + ST["D"][0]), Xg @ (ST["w"] + ST["D"][1])]
    a_, b_ = stage.tri_from_scores(S, n), st_old.tri_from_scores(S, n); d1 = max(d1, np.abs(a_ - b_).max()); d4 = max(d4, abs(a_.sum() - 1))
    o = np.round(1 / np.maximum(a_, 1e-7) * 0.725, 1); o[rng.random(len(o)) < 0.02] = 0
    qa, oka = X.market_prob(o); qb, okb = ex_old.market_prob(o); d2 = max(d2, np.abs(qa - qb).max()); assert (oka == okb).all()
    la = X.blend([np.log(qa + 1e-9), np.log(a_ + 1e-12)], np.array([0.7, 0.8]), oka); lb = ex_old.blend([np.log(qb + 1e-9), np.log(b_ + 1e-12)], np.array([0.7, 0.8]), okb); d3 = max(d3, np.abs(la - lb).max()); cnt += 1
print(f"  通常の入力 {cnt}レース：tri_from_scores の新旧の最大差 {d1:.1e}（合計1からのずれ {d4:.1e}）、market_prob {d2:.1e}、blend {d3:.1e}")
for nm, S in (("差800", [np.array([0.0, -800.0, -800.0, -800.0])] * 3), ("差1e6", [np.array([0.0, -1e6, -5e5, -2e6, 3.0])] * 3), ("NaNを含む", [np.array([0.0, np.nan, 1.0, 2.0])] * 3), ("+inf", [np.array([0.0, np.inf, 1.0, 2.0])] * 3), ("差40（桁落ちしやすい）", [np.array([40.0, 0.0, -1.0, -2.0, 0.5])] * 3)):
    t = stage.tri_from_scores(S, len(S[0])); to = st_old.tri_from_scores(S, len(S[0]))
    print(f"  tri_from_scores {nm}：新 有限={bool(np.isfinite(t).all())} 合計={t.sum():.6g} 負={int((t<0).sum())}／旧 有限={bool(np.isfinite(to).all())} 合計={to.sum():.6g}")
for nm, s in (("1頭だけ正", np.array([1.0, 0, 0, 0])), ("極端 [1-3e-12,1e-12×3]", np.array([1 - 3e-12, 1e-12, 1e-12, 1e-12])), ("[0.999999, 1e-6, 1e-9, 1e-13, 1e-15]", np.array([0.999999, 1e-6, 1e-9, 1e-13, 1e-15])), ("NaN", np.array([0.5, np.nan, 0.3, 0.2]))):
    p = X.pl_tri(s); print(f"  pl_tri {nm}：有限={bool(np.isfinite(p).all())} 合計={p.sum():.6g} 最大={np.nanmax(p):.4g}")
for nm, o in (("全部0", np.zeros(6)), ("負の値", np.array([-5.0, 10, 20])), ("NaN/inf入り", np.array([np.nan, np.inf, 10, 20])), ("極小 1e-300", np.array([1e-300, 10.0]))):
    q, ok = X.market_prob(o); print(f"  market_prob {nm}：q={np.round(q,4).tolist()} ok={ok.tolist()}")
# ---------- 基準タイムの境界（開発者の add_figures に対する摂動テスト） ----------
print("\n== 基準タイム asof の境界（摂動）")
import pickle, copy
RW = [r for r in pickle.load(open("/tmp/audit4/raw_races.pkl", "rb")).values() if "20210601" <= r["date"] <= "20231231"]
ds = sorted({r["date"] for r in RW}); q = "20230401"; before = max(d for d in ds if d < q); first = min(d for d in ds if d >= q); nxt = min(d for d in ds if d > first)
base = F.add_figures(F.runners_frame(RW), "", asof=True).set_index(["rid", "no"])
def pert(day):
    rs = copy.deepcopy(RW)
    for r in rs:
        if r["date"] == day:
            for x in r["runners"]:
                if x.get("time"):
                    import re; m = re.match(r"(?:(\d+):)?(\d+)\.(\d)", x["time"]); x["time"] = f"{int(m.group(1) or 0)}:{(int(m.group(2)) + 3) % 60:02d}.{m.group(3)}"
    p = F.add_figures(F.runners_frame(rs), "", asof=True).set_index(["rid", "no"]).loc[base.index]
    ch = (np.abs(p.fig - base.fig) > 1e-9) | (p.fig.isna() != base.fig.isna()) | (np.abs(p.t_mu - base.t_mu) > 1e-9)
    return sorted(base[ch.values].date.unique())
c1 = pert(before); c2 = pert(first)
print(f"  四半期の区切り {q}。直前の開催日 {before} のタイムを変える → 値が変わった日付：{c1[0]}〜{c1[-1]}（{len(c1)}日）。{before} より前の日付が変わった数 {sum(d < before for d in c1)}。区切り以降が変わったか {any(d >= q for d in c1)}")
print(f"  区切り後の最初の開催日 {first} のタイムを変える → 値が変わった日付：{c2[:3]}…（{len(c2)}日）。{first} より前が変わった数 {sum(d < first for d in c2)}。同じ四半期の後の日（{nxt}〜）が変わった数 {sum(first < d < '20230701' for d in c2)}。次の四半期が変わった数 {sum(d >= '20230701' for d in c2)}")
print("  区切りの当日が開催日の例（全期間）", [d for d in sorted({r['date'] for r in pickle.load(open('/tmp/audit4/raw_races.pkl','rb')).values()}) if d[4:] in ('0101','0401','0701','1001')])
