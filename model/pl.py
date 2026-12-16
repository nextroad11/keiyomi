"""Plackett-Luce（上位3頭の着順）で線形スコアを学習する。

スコア s = X·w。1着は softmax(s)、2着は残りの馬で softmax、3着も同様。
レースごとに頭数が違うので、最大頭数に詰めて mask で無効にする。
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize


def pack(df, cols, order_col="pos"):
    """df（1行1頭、rid と pos を持つ）→ X[R,N,K], mask[R,N], order[R,3]（各着の行位置、無ければ -1）"""
    groups = list(df.groupby("rid", sort=False))
    R, N, K = len(groups), max(len(g) for _, g in groups), len(cols)
    X = np.zeros((R, N, K)); M = np.zeros((R, N), bool); O = -np.ones((R, 3), int)
    rids, idx = [], -np.ones((R, N), int)
    for r, (rid, g) in enumerate(groups):
        n = len(g)
        X[r, :n] = g[cols].to_numpy(float); M[r, :n] = True; idx[r, :n] = g.index.to_numpy(); rids.append(rid)
        pos = g[order_col].to_numpy(float)
        # 2026-12-17 修正（外部監査 指摘4）：同着を含めて、着順の小さい順に上位3頭を1〜3着の段に入れる。
        # 以前は「着順がちょうど k の馬」を探していたので、1着同着（着順 1,1,3）だと2着の段が抜け、同着の2頭目は負けた馬として扱われていた。
        # 同着どうしの順番は表の並び順（決め方に意味は無い。両方の順を平均する処理はしていない）。
        fin = [i for i in np.argsort(np.where(np.isfinite(pos), pos, np.inf), kind="stable") if np.isfinite(pos[i])][:3]
        for k, i in enumerate(fin):
            if pos[i] <= 3:
                O[r, k] = i
    return {"X": X, "M": M, "O": O, "rids": rids, "idx": idx}


def _loglik(w, P, l2, stages):
    X, M, O = P["X"], P["M"], P["O"]
    s = X @ w
    s = np.where(M, s, -1e9)
    alive = M.copy()
    ll = 0.0; grad = np.zeros_like(w)
    R = np.arange(len(X))
    for k in range(stages):
        o = O[:, k]; ok = o >= 0
        if not ok.any():
            break
        sk = np.where(alive, s, -1e9)
        mx = sk.max(1, keepdims=True)
        e = np.exp(sk - mx) * alive
        Z = e.sum(1, keepdims=True)
        p = e / Z
        ll += (s[R[ok], o[ok]] - (np.log(Z[ok, 0]) + mx[ok, 0])).sum()
        grad += (X[R[ok], o[ok]] - (p[ok][:, :, None] * X[ok]).sum(1)).sum(0)
        alive[R[ok], o[ok]] = False
    ll -= l2 * (w @ w); grad -= 2 * l2 * w
    return -ll, -grad


FITS = []   # 最適化の記録（外部監査 指摘7）：[{name, success, message, nit, finite, grad_max}]


def check_fit(name, r, x=None):
    """最適化の結果を記録する。係数が有限でなければ止める。収束しなかった場合は記録に残し、呼ぶ側のテストで不合格にする。"""
    x = r.x if x is None else x
    rec = {"name": name, "success": bool(r.success), "message": str(r.message)[:80], "nit": int(getattr(r, "nit", -1)),
           "finite": bool(np.isfinite(np.asarray(x, float)).all()), "fun_finite": bool(np.isfinite(r.fun)),
           "grad_max": float(np.abs(r.jac).max()) if getattr(r, "jac", None) is not None else None}
    FITS.append(rec)
    if not (rec["finite"] and rec["fun_finite"]):
        raise FloatingPointError(f"最適化の結果が有限でない：{rec}")
    return rec


def fit(P, l2=1.0, stages=3, name="pl.fit"):
    K = P["X"].shape[2]
    r = minimize(_loglik, np.zeros(K), args=(P, l2, stages), jac=True, method="L-BFGS-B")
    check_fit(name, r)
    return r.x


def win_prob(w, P):
    s = np.where(P["M"], P["X"] @ w, -1e9)
    s -= s.max(1, keepdims=True)
    e = np.exp(s) * P["M"]
    return e / e.sum(1, keepdims=True)


def winner_logloss(p, P):
    o = P["O"][:, 0]; ok = o >= 0
    return float(-np.log(np.clip(p[np.arange(len(p))[ok], o[ok]], 1e-9, 1)).mean())
