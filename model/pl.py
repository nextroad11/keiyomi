"""Plackett-Luce（上位3頭の着順）で線形スコアを学習する。

スコア s = X·w。1着は softmax(s)、2着は残りの馬で softmax、3着も同様。
レースごとに頭数が違うので、最大頭数に詰めて mask で無効にする。
"""
from __future__ import annotations

import itertools

import numpy as np
from scipy.optimize import minimize


def orderings(pos, stages=3):
    """着順（同着あり）と矛盾しない「上位 stages 頭の並び」を全部返す（行位置の組の一覧、行位置の小さい順に整列）。
    同着が無ければ1通り。1着同着（1,1,3）なら2通り、3着同着（1,2,3,3）なら2通り、1着が3頭同着なら6通り。
    対象は着順が3以内の馬だけ（着順の無い馬・4着以下は入らない）。"""
    pos = np.asarray(pos, float)
    groups = [[i for i in range(len(pos)) if pos[i] == v] for v in sorted({v for v in pos if np.isfinite(v) and v <= 3})]
    out = set()
    for combo in itertools.product(*[itertools.permutations(g) for g in groups]):
        seq = tuple(itertools.chain.from_iterable(combo))[:stages]
        if seq:
            out.add(seq)
    return sorted(out)


def tie_ll(S, M, T, stages=3):
    """同着のあるレースの対数尤度：着順と矛盾しない並びすべての確率の合計の対数（周辺尤度）。
    同着馬をどちらの順に置くかを決めないので、表の並び順に依らない。
    S: 着順ごとのスコア [R,N] のリスト、M: 出走の有無 [R,N]、T: {レースの位置: 並びの一覧}。
    戻り値：(対数尤度の合計, {レースの位置: 着順ごとのスコアに対する勾配 [stages,N]})"""
    total = 0.0; G = {}
    for r, seqs in T.items():
        seqs = sorted({q[:stages] for q in seqs}); m = M[r]; n = int(m.sum())
        lps = []; grads = []
        for q in seqs:
            alive = m.copy(); lp = 0.0; g = np.zeros((stages, len(m)))
            for k, i in enumerate(q):
                sk = np.where(alive, S[k][r], -np.inf); mx = sk[alive].max(); e = np.exp(sk - mx) * alive; Z = e.sum()
                lp += S[k][r, i] - (np.log(Z) + mx)
                g[k] -= e / Z; g[k, i] += 1.0
                alive[i] = False
            lps.append(lp); grads.append(g)
        lps = np.array(lps); mx = lps.max(); w = np.exp(lps - mx); tot = w.sum()
        total += mx + np.log(tot)
        G[r] = sum(wi / tot * gi for wi, gi in zip(w, grads))
    return total, G


def pack(df, cols, order_col="pos"):
    """df（1行1頭、rid と pos を持つ）→ X[R,N,K], mask[R,N], order[R,3]（各着の行位置、無ければ -1）"""
    groups = list(df.groupby("rid", sort=False))
    R, N, K = len(groups), max(len(g) for _, g in groups), len(cols)
    X = np.zeros((R, N, K)); M = np.zeros((R, N), bool); O = -np.ones((R, 3), int)
    rids, idx = [], -np.ones((R, N), int); T = {}
    for r, (rid, g) in enumerate(groups):
        n = len(g)
        X[r, :n] = g[cols].to_numpy(float); M[r, :n] = True; idx[r, :n] = g.index.to_numpy(); rids.append(rid)
        pos = g[order_col].to_numpy(float)
        # 2026-12-17 再修正（第2回指示書 第5条）：同着馬の順番を表の並び順で決めるのをやめた。
        # 同着のあるレースは、着順と矛盾しない並びを全部 T に入れ、学習・評価ではその確率の合計（周辺尤度）を使う。
        # O には従来どおり1通りの並びを入れるが（同着のないレースはこれが唯一の並び）、同着のあるレースの学習・評価には使わない。
        seqs = orderings(pos)
        if seqs:
            for k, i in enumerate(seqs[0]):
                O[r, k] = i
            if len(seqs) > 1:
                T[r] = seqs
    return {"X": X, "M": M, "O": O, "rids": rids, "idx": idx, "T": T}


def _loglik(w, P, l2, stages):
    X, M, O = P["X"], P["M"], P["O"]
    s = X @ w
    s = np.where(M, s, -1e9)
    alive = M.copy()
    ll = 0.0; grad = np.zeros_like(w)
    R = np.arange(len(X))
    T = P.get("T") or {}
    tied = np.zeros(len(X), bool); tied[list(T)] = True
    for k in range(stages):
        o = O[:, k]; ok = (o >= 0) & ~tied          # 同着のあるレースは下でまとめて扱う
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
    if T:
        s0 = X @ w
        lt, G = tie_ll([s0] * stages, M, T, stages)
        ll += lt
        for r, g in G.items():
            grad += X[r].T @ g.sum(0)
    ll -= l2 * (w @ w); grad -= 2 * l2 * w
    return -ll, -grad


FITS = []   # 最適化の記録（外部監査 指摘7）：[{name, success, message, nit, finite, grad_max}]


def check_fit(name, r, x=None, n=None):
    """最適化の結果を記録する。係数が有限でなければ止める。収束しなかった場合は記録に残し、呼ぶ側のテストで不合格にする。
    成功フラグだけでなく、終了理由・関数値・反復回数・勾配の最大（全体と1レースあたり）・係数の最大を残す（第2回指示書 第9条）。"""
    x = r.x if x is None else x
    gm = float(np.abs(r.jac).max()) if getattr(r, "jac", None) is not None else None
    rec = {"name": name, "success": bool(r.success), "message": str(r.message)[:80], "nit": int(getattr(r, "nit", -1)), "nfev": int(getattr(r, "nfev", -1)),
           "finite": bool(np.isfinite(np.asarray(x, float)).all()), "fun_finite": bool(np.isfinite(r.fun)), "fun": float(r.fun),
           "grad_max": gm, "grad_max_per_race": (gm / n if gm is not None and n else None), "coef_abs_max": float(np.abs(np.asarray(x, float)).max()), "n_races": n}
    FITS.append(rec)
    if not (rec["finite"] and rec["fun_finite"]):
        raise FloatingPointError(f"最適化の結果が有限でない：{rec}")
    return rec


# 最適化の止める条件（第2回指示書 第9条）。既定（関数値の変化 2e-9）では勾配が 0.3〜0.9 残ったまま止まる例があったので、厳しくした。
OPT = {"maxiter": 5000, "maxfun": 20000, "ftol": 1e-13, "gtol": 1e-7}


def fit(P, l2=1.0, stages=3, name="pl.fit", x0=None):
    K = P["X"].shape[2]
    r = minimize(_loglik, np.zeros(K) if x0 is None else np.asarray(x0, float), args=(P, l2, stages), jac=True, method="L-BFGS-B", options=OPT)
    check_fit(name, r, n=len(P["X"]))
    return r.x


def win_prob(w, P):
    s = np.where(P["M"], P["X"] @ w, -1e9)
    s -= s.max(1, keepdims=True)
    e = np.exp(s) * P["M"]
    return e / e.sum(1, keepdims=True)


def winner_logloss(p, P):
    o = P["O"][:, 0]; ok = o >= 0
    return float(-np.log(np.clip(p[np.arange(len(p))[ok], o[ok]], 1e-9, 1)).mean())
