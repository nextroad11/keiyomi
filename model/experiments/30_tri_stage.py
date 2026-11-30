"""第11回①：2着・3着を1着と別の重みで学習する（着順ごとの重み）。
A 今の形：全段で同じスコア s = X·w
B 温度：2着は γ2·s、3着は γ3·s（Henery 型。人気薄が2・3着に来やすいかを γ で表す）
C 段ごとの重み：k着のスコア s_k = X·(w + d_k)、d_k は小さく抑える（l2）
学習 2022-03〜2025-05、基準決め 2025-06〜2026-05 の「上位3頭の着順」の当てはまり（NLL）で比べる。"""
import sys, pickle, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/keiyomi/model")
import pl, prod
from scipy.optimize import minimize

df = pd.read_pickle("/tmp/ten/df.pkl")
COLS = ["logp_mkt"] + prod.Z
tr = df[(df.date >= "20220301") & (df.date <= "20250531")]; va = df[(df.date >= "20250601") & (df.date <= "20260531")]
Ptr, Pva = pl.pack(tr, COLS), pl.pack(va, COLS)
K = len(COLS)


def stage_ll(theta, P, kind, l2=3.0, l2d=30.0, per=False):
    X, M, O = P["X"], P["M"], P["O"]; R = np.arange(len(X))
    w = theta[:K]
    if kind == "B":
        gam = np.r_[1.0, theta[K:K + 2]]; S = [gam[k] * (X @ w) for k in range(3)]; D = None
    elif kind == "C":
        D = theta[K:].reshape(2, K); S = [X @ w, X @ (w + D[0]), X @ (w + D[1])]
    else:
        S = [X @ w] * 3; D = None
    alive = M.copy(); ll = np.zeros(len(X)); g = np.zeros_like(theta)
    for k in range(3):
        o = O[:, k]; ok = o >= 0
        sk = np.where(alive, S[k], -1e9); mx = sk.max(1, keepdims=True); e = np.exp(sk - mx) * alive; Z = e.sum(1, keepdims=True); p = e / Z
        ll[ok] += S[k][R[ok], o[ok]] - (np.log(Z[ok, 0]) + mx[ok, 0])
        gx = X[R[ok], o[ok]] - (p[ok][:, :, None] * X[ok]).sum(1)       # d/d(score weights)
        if kind == "B":
            gm = 1.0 if k == 0 else theta[K + k - 1]
            g[:K] += gm * gx.sum(0)
            if k > 0:
                s0 = X @ w; g[K + k - 1] += (s0[R[ok], o[ok]] - (p[ok] * s0[ok]).sum(1)).sum()
        elif kind == "C":
            g[:K] += gx.sum(0)
            if k > 0: g[K + (k - 1) * K: K + k * K] += gx.sum(0)
        else:
            g[:K] += gx.sum(0)
        alive[R[ok], o[ok]] = False
    if per:
        return ll
    L = ll.sum() - l2 * (w @ w); g[:K] -= 2 * l2 * w
    if kind == "C":
        L -= l2d * (D ** 2).sum(); g[K:] -= 2 * l2d * D.ravel()
    return -L, -g


res = {}
for kind, x0 in (("A", np.zeros(K)), ("B", np.r_[np.zeros(K), 1.0, 1.0]), ("C", np.zeros(3 * K))):
    th = minimize(stage_ll, x0, args=(Ptr, kind), jac=True, method="L-BFGS-B").x
    v = -stage_ll(th, Pva, kind, per=True).mean()
    res[kind] = th
    extra = f"γ2={th[K]:.3f} γ3={th[K+1]:.3f}" if kind == "B" else (f"2着の差の大きい項目 {[(COLS[i], round(th[K+i],3)) for i in np.argsort(-np.abs(th[K:2*K]))[:4]]} 3着 {[(COLS[i], round(th[2*K+i],3)) for i in np.argsort(-np.abs(th[2*K:]))[:4]]}" if kind == "C" else "")
    print(kind, "基準決め 上位3頭の着順 NLL", round(v, 4), extra, flush=True)
pickle.dump(res, open("/tmp/ten/stage.pkl", "wb"))
