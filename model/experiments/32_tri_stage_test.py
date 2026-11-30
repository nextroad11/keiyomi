"""第11回②③：段ごとの重み（C）で作った3連単の確率を、実オッズと組み合わせて買い目にする。基準決め期間だけで選ぶ。"""
import sys, pickle, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
src = open("/home/claude/keiyomi/model/experiments/26_ten_years.py").read()
exec(src.split("def arrays")[0].split("C = pathlib.Path")[0])
C = pathlib.Path("/tmp/ten")
races = pickle.load(open(C / "races.pkl", "rb")); EX = pickle.load(open(C / "ex.pkl", "rb"))
df = pd.read_pickle(C / "df.pkl"); byid = {r["id"]: r for r in races}
G = {rid: g for rid, g in df.groupby("rid", sort=False)}
ST = pickle.load(open(C / "stage.pkl", "rb")); COLS = ["logp_mkt"] + prod.Z; K = len(COLS)
# 人気だけの段ごとモデル（比べる相手。人気の確率だけ・温度つき）
import pl
from scipy.optimize import minimize
tr = df[(df.date >= "20220301") & (df.date <= "20250531")]
exec(open("/home/claude/keiyomi/model/experiments/30_tri_stage.py").read().split("res = {}")[0].split("df = pd.read_pickle")[0])
Pm = pl.pack(tr, ["logp_mkt"])
def stage_m(theta, P):
    X, M, O = P["X"], P["M"], P["O"]; R = np.arange(len(X)); S = [theta[k] * X[:, :, 0] for k in range(3)]
    alive = M.copy(); L = 0
    for k in range(3):
        o = O[:, k]; ok = o >= 0; sk = np.where(alive, S[k], -1e9); mx = sk.max(1, keepdims=True); e = np.exp(sk - mx) * alive; Z = e.sum(1)
        L += (S[k][R[ok], o[ok]] - np.log(Z[ok]) - mx[ok, 0]).sum(); alive[R[ok], o[ok]] = False
    return -L
WMs = minimize(stage_m, np.ones(3), args=(Pm,), method="Nelder-Mead").x
print("人気だけの段ごとの重み", np.round(WMs, 3), flush=True)


def tri_from_scores(S, n):
    P_, _, _ = X.perms(n); i, j, l = P_[:, 0], P_[:, 1], P_[:, 2]
    e = [np.exp(s - s.max()) for s in S]
    return e[0][i] / e[0].sum() * e[1][j] / (e[1].sum() - e[1][i]) * e[2][l] / (e[2].sum() - e[2][i] - e[2][j])


def arrays(rid, kind):
    g = G.get(rid); race = byid.get(rid); v = EX.get(rid)
    if g is None or race is None or v is None or "3連単" not in race["pay"] or len(race["pay"]["3連単"]) > 1 or len(race["pay"].get("3連複", [])) > 1:
        return None
    nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
    if len(tri) != n * (n - 1) * (n - 2) or set(g["no"]) - set(nos) or len(g) != n:
        return None
    gg = g.set_index("no").loc[nos]; Xg = gg[COLS].to_numpy(float); lm = gg["logp_mkt"].to_numpy(float)
    th = ST[kind]; w = th[:K]
    if kind == "C":
        D = th[K:].reshape(2, K); S = [Xg @ w, Xg @ (w + D[0]), Xg @ (w + D[1])]
    elif kind == "B":
        S = [Xg @ w, th[K] * (Xg @ w), th[K + 1] * (Xg @ w)]
    else:
        S = [Xg @ w] * 3
    pt = tri_from_scores(S, n)
    Sm = [WMs[k] * lm for k in range(3)] if kind != "A" else [ST["A"][0] * 0 + lm * 1.0] * 3
    if kind == "A":
        wm = pickle.load(open(C / "models.pkl", "rb"))["A 2022-03〜"][1]; Sm = [wm[0] * lm] * 3
    pmt = tri_from_scores(Sm, n)
    P_, Cc, M_ = X.perms(n)
    pos = {no: i for i, no in enumerate(nos)}
    w3 = [pos[int(x)] for x in race["pay"]["3連単"][0]["combo"].split("-")]
    wt = int(np.where((P_ == w3).all(1))[0][0]); wf = int(np.where((Cc == sorted(w3)).all(1))[0][0])
    win_ai = np.exp(S[0] - S[0].max()); win_ai /= win_ai.sum(); win_mk = np.exp(lm - lm.max()); win_mk /= win_mk.sum()
    return dict(n=n, tri=tri, trio=trio, pt=pt, pmt=pmt, wt=wt, wf=wf, pay_t=race["pay"]["3連単"][0]["yen"], pay_f=race["pay"]["3連複"][0]["yen"], win_ai=win_ai, win_mk=win_mk)


def fit_bw(rids, kind):
    data = {"t": [], "f": []}
    for rid in rids:
        a = arrays(rid, kind)
        if not a: continue
        n = a["n"]
        for k, o, p, m, wi in (("t", a["tri"], a["pt"], a["pmt"], a["wt"]), ("f", a["trio"], X.trio_from_tri(a["pt"], n), X.trio_from_tri(a["pmt"], n), a["wf"])):
            q, ok = X.market_prob(o)
            if ok[wi]: data[k].append((np.stack([np.log(q + 1e-9), np.log(p + 1e-12), np.log(m + 1e-12)], 1).astype(np.float32), ok, wi))
    BW = {}
    for k in "tf":
        dd = data[k]
        def nll(w):
            L = 0; Gr = np.zeros(3)
            for Xm, ok, wi in dd:
                s = np.where(ok, Xm @ w, -1e9); mx = s.max(); e = np.exp(s - mx) * ok; Zs = e.sum(); p = e / Zs
                L += s[wi] - mx - np.log(Zs); Gr += Xm[wi] - (p[:, None] * Xm).sum(0)
            return -L, -Gr
        BW[k] = minimize(nll, np.array([0.85, 0.7, -0.5]), jac=True, method="L-BFGS-B").x.tolist()
    return BW



"""第11回④：基準決めで候補にした3つを、採点期間（2026-06〜）で1回だけ確かめる。"""
BWS = pickle.load(open(C / "stage_bw.pkl", "rb"))
TE_ = df[(df.date >= "20260601") & (df.date <= "20261113")].rid.unique()  # 11/14〜23 は速報の5頭だけの結果が混ざっていたので除く
def summ(r, unit=100):
    r = np.array(r, float); s = np.sort(r)[::-1]; c = len(r) * unit
    return f"{len(r)}点 的中{int((r>0).sum())} 回収率{r.sum()/c:.1%} 上位3つ除く{(r.sum()-s[:3].sum())/c:.1%}" if len(r) else "なし"



for kind in ("A", "C"):
    BW = BWS[kind]; cur = []; alone = []
    for rid in TE_:
        a = arrays(rid, kind)
        if not a: continue
        out = {}
        for k, o, p, m in (("t", a["tri"], a["pt"], a["pmt"]), ("f", a["trio"], X.trio_from_tri(a["pt"], a["n"]), X.trio_from_tri(a["pmt"], a["n"]))):
            q, ok = X.market_prob(o)
            sc = np.where(ok, BW[k][0] * np.log(q + 1e-9) + BW[k][1] * np.log(p + 1e-12) + BW[k][2] * np.log(m + 1e-12), -1e9)
            e = np.exp(sc - sc.max()) * ok; out[k] = (e / e.sum(), ok)
        pk = prod.picks(a["n"], out, a["tri"], a["trio"])
        cur += [a["pay_t"] if i == a["wt"] else 0 for i in pk["tri"]]
        bt, okt = out["t"]; ev = bt * a["tri"]; c = np.where(okt & (ev >= 1.0) & (bt >= 0.01))[0]; c = c[np.argsort(-bt[c])][:5]
        alone += [a["pay_t"] if i == a["wt"] else 0 for i in c]
    print(kind, "採点 今の買い方の3連単:", summ(cur), "| 単独（期待値≧1・確率≧1%・5点まで）:", summ(alone), flush=True)
