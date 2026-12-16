"""着順ごとの重み（第11回）：1着・2着・3着でスコアの重みを変える Plackett-Luce。
k着のスコア s_k = X·(w + d_k)（d_1 = 0、d_2・d_3 は小さく抑える）。人気だけの比べる相手は s_k = t_k · log(人気の確率)。
experiments/30_tri_stage.py で決めた形（l2=3、段の差 l2=30）。"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

import exotic as X


def _ll(theta, P, K, l2=3.0, l2d=30.0):
    Xa, M, O = P["X"], P["M"], P["O"]; R = np.arange(len(Xa))
    w = theta[:K]; D = theta[K:].reshape(2, K)
    S = [Xa @ w, Xa @ (w + D[0]), Xa @ (w + D[1])]
    alive = M.copy(); L = 0.0; g = np.zeros_like(theta)
    T = P.get("T") or {}; tied = np.zeros(len(Xa), bool); tied[list(T)] = True   # 同着のあるレースは周辺尤度で扱う（pl.tie_ll）
    for k in range(3):
        o = O[:, k]; ok = (o >= 0) & ~tied
        sk = np.where(alive, S[k], -1e9); mx = sk.max(1, keepdims=True); e = np.exp(sk - mx) * alive; Z = e.sum(1, keepdims=True); p = e / Z
        L += (S[k][R[ok], o[ok]] - (np.log(Z[ok, 0]) + mx[ok, 0])).sum()
        gx = (Xa[R[ok], o[ok]] - (p[ok][:, :, None] * Xa[ok]).sum(1)).sum(0)
        g[:K] += gx
        if k:
            g[K + (k - 1) * K: K + k * K] += gx
        alive[R[ok], o[ok]] = False
    if T:
        import pl as _pl
        lt, G = _pl.tie_ll(S, M, T, 3); L += lt
        for r, gr in G.items():
            gx = Xa[r].T @ gr.T                     # [K, 3]：着順ごとのスコアの勾配を係数の勾配に
            g[:K] += gx.sum(1); g[K:2 * K] += gx[:, 1]; g[2 * K:3 * K] += gx[:, 2]
    L -= l2 * (w @ w) + l2d * (D ** 2).sum(); g[:K] -= 2 * l2 * w; g[K:] -= 2 * l2d * D.ravel()
    return -L, -g


def fit(P, x0=None) -> dict:
    K = P["X"].shape[2]; import pl as _pl
    r = minimize(_ll, np.zeros(3 * K) if x0 is None else np.asarray(x0, float), args=(P, K), jac=True, method="L-BFGS-B", options=_pl.OPT)
    _pl.check_fit("stage.fit", r, n=len(P["X"])); th = r.x
    return {"w": th[:K].tolist(), "D": th[K:].reshape(2, K).tolist()}


def fit_market(P, x0=None) -> list:
    """人気だけ：k着のスコア = t_k · log(人気の確率)。
    2026-12-17：勾配を使わない方法（Nelder-Mead）をやめ、着順別モデルと同じ尤度・勾配（正則化なし）で解く（第2回指示書 第9条）。
    係数は (t1, t2−t1, t3−t1) の形で解いて、t に戻す。同着は周辺尤度。"""
    import pl as _pl
    Q = {"X": P["X"][:, :, :1], "M": P["M"], "O": P["O"], "T": P.get("T") or {}}
    r = minimize(_ll, np.array([1.0, 0.0, 0.0]) if x0 is None else np.array([x0[0], x0[1] - x0[0], x0[2] - x0[0]], float), args=(Q, 1, 0.0, 0.0), jac=True, method="L-BFGS-B", options=_pl.OPT)
    _pl.check_fit("stage.fit_market", r, n=len(P["X"]))
    return [float(r.x[0]), float(r.x[0] + r.x[1]), float(r.x[0] + r.x[2])]


def tri_from_scores(S, n):
    P, _, _ = X.perms(n); i, j, l = P[:, 0], P[:, 1], P[:, 2]
    # スコアの差が極端でも 0 で割らないよう、差を −700 で止める（exp(−700) は 0 にならない。外部監査 指摘8）
    e = [np.exp(np.maximum(s - s.max(), -700.0)) for s in S]
    # 分母は「合計から引く」のではなく、残っている馬を直接足して作る（引き算だと、差が極端なとき桁落ちで 0 や負になる。外部監査 指摘8）
    off = 1.0 - np.eye(n)
    d2 = (off * e[1][None, :]).sum(1)                                   # d2[i] = i 以外の合計
    d3 = np.einsum("h,ih,jh->ij", e[2], off, off)                       # d3[i,j] = i・j 以外の合計
    return e[0][i] / e[0].sum() * e[1][j] / d2[i] * e[2][l] / d3[i, j]


def tri_probs(Xg, lm, ST):
    """Xg: [n, K]（馬番順、列は logp_mkt + Z）、lm: log(人気の確率)。→ (AIの3連単の確率, 人気だけの3連単の確率)"""
    n = len(Xg); w = np.asarray(ST["w"]); D = np.asarray(ST["D"])
    pt = tri_from_scores([Xg @ w, Xg @ (w + D[0]), Xg @ (w + D[1])], n)
    pmt = tri_from_scores([t * lm for t in ST["wm"]], n)
    return pt, pmt
