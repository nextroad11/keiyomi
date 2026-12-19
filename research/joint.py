"""着順の結合分布（第6回指示書 第6項、research/DESIGN_prob_consistency.md）。研究環境だけ。本番のモデルには入れない。

1つのレースに、順序つき3頭の結合分布 P(i,j,k)（全 n(n-1)(n-2) 通り）を1つだけ持ち、すべての券種の確率をこの P から和で出す。
- 3連単 = P、3連複 = 6通りの和、単勝 = 1着の周辺、馬単 = 1・2着の周辺、馬連 = 馬単の2通りの和、
  ワイド = その2頭がどちらも3着以内、複勝 = その馬が3着以内（出走が5〜7頭なら2着以内、4頭以下は発売なし）。
- 市場の P（3連単オッズ）が欠けた組は、同じ組の既知の並び・3連複オッズ・単勝オッズから補う（impute_market）。補った数と補い方の内訳を記録する。
- 混ぜ方は対数線形（log P* = Σ w_m log P_m − log Z）。重みは3連単と3連複の対数損失の和で1組だけ学ぶ（fit_weights）。
- 補正（温度）も P* に対して行い、和で出す。
確率の整合（どの券種も同じ P から出る）を直すものであって、予測の精度を上げるものではない。精度は別に測る。"""
from __future__ import annotations

import numpy as np

import sys
sys.path.insert(0, "/home/claude/rs/model")
import exotic as X  # noqa: E402

EPS = 1e-300


class Unimputable(Exception):
    """補完できない（3連単オッズも3連複オッズも単勝の確率も使えない）。事前に決めた扱い：そのレースは結合分布の評価から外し、理由を記録する"""


def check(P: np.ndarray, mask: np.ndarray | None = None, tol: float = 1e-9) -> None:
    """結合分布の検査：負・NaN・無限大なし、和＝1、居ない馬を含む組は0"""
    if not np.isfinite(P).all():
        raise ValueError("NaN または無限大がある")
    if (P < 0).any():
        raise ValueError("負の確率がある")
    if abs(P.sum() - 1) > tol:
        raise ValueError(f"和が1でない：{P.sum()!r}")
    if mask is not None and P[~mask].sum() != 0:
        raise ValueError("出走しない馬を含む組に確率がある")


def present_mask(n: int, present: np.ndarray) -> np.ndarray:
    P, _, _ = X.perms(n)
    return present[P[:, 0]] & present[P[:, 1]] & present[P[:, 2]]


def normalize(logp: np.ndarray, mask: np.ndarray) -> np.ndarray:
    s = np.where(mask, logp, -np.inf)
    if not mask.any():
        raise Unimputable("有効な組が無い")
    m = s[mask].max(); e = np.where(mask, np.exp(s - m), 0.0)
    return e / e.sum()


# ---------- 券種ごとの確率（どれも P の和） ----------
def trio(P: np.ndarray, n: int) -> np.ndarray:
    return X.trio_from_tri(P, n)


def win(P: np.ndarray, n: int) -> np.ndarray:
    Pm, _, _ = X.perms(n)
    return np.bincount(Pm[:, 0], weights=P, minlength=n)


def exacta(P: np.ndarray, n: int) -> np.ndarray:
    """馬単：n×n（対角は0）"""
    Pm, _, _ = X.perms(n); E = np.zeros((n, n))
    np.add.at(E, (Pm[:, 0], Pm[:, 1]), P)
    return E


def quinella(P: np.ndarray, n: int) -> np.ndarray:
    E = exacta(P, n); return np.triu(E + E.T, 1)


def top_k(P: np.ndarray, n: int, k: int) -> np.ndarray:
    """その馬が k 着以内（k=2 または 3）"""
    Pm, _, _ = X.perms(n); out = np.zeros(n)
    for j in range(k):
        out += np.bincount(Pm[:, j], weights=P, minlength=n)
    return out


def place(P: np.ndarray, n_starters: int, n: int) -> np.ndarray | None:
    """複勝：出走8頭以上は3着以内、5〜7頭は2着以内、4頭以下は発売なし（None）"""
    if n_starters <= 4:
        return None
    return top_k(P, n, 3 if n_starters >= 8 else 2)


def wide(P: np.ndarray, n: int) -> np.ndarray:
    """ワイド：2頭がどちらも3着以内（上三角）"""
    Pm, _, _ = X.perms(n); W = np.zeros((n, n))
    for a, b in ((0, 1), (0, 2), (1, 2)):
        i, j = np.minimum(Pm[:, a], Pm[:, b]), np.maximum(Pm[:, a], Pm[:, b])
        np.add.at(W, (i, j), P)
    return W


def temperature(P: np.ndarray, T: float, mask: np.ndarray) -> np.ndarray:
    """確率の補正（温度）。P*^(1/T) を正規化するので、補正の後も全券種が P から出る"""
    return normalize(np.log(np.maximum(P, EPS)) / T, mask)


# ---------- 同着・失格：公式の払戻の組を正解にする ----------
def hit_tri(P: np.ndarray, n: int, nos: list, combos: list[str]) -> float:
    """3連単の当たりの確率：公式の払戻の組（同着なら複数）の P の和。学習の尤度はこの和（周辺尤度）"""
    Pm, _, _ = X.perms(n); pos = {no: i for i, no in enumerate(nos)}; s = 0.0
    for c in combos:
        a, b, d = (pos[int(x)] for x in c.split("-"))
        s += float(P[np.where((Pm[:, 0] == a) & (Pm[:, 1] == b) & (Pm[:, 2] == d))[0][0]])
    return s


def hit_trio(P: np.ndarray, n: int, nos: list, combos: list[str]) -> float:
    _, C, _ = X.perms(n); pos = {no: i for i, no in enumerate(nos)}; t = trio(P, n); s = 0.0
    for c in combos:
        k = sorted(pos[int(x)] for x in c.split("-"))
        s += float(t[np.where((C == k).all(1))[0][0]])
    return s


# ---------- 市場の結合分布（欠けた3連単オッズの補完） ----------
def impute_market(tri_odds: np.ndarray, trio_odds: np.ndarray | None, win_p: np.ndarray | None, mask: np.ndarray) -> tuple[np.ndarray, dict]:
    """3連単オッズから市場の結合分布 Q を作る。欠けた組（オッズが無い・0）は補う。3連単オッズがある組の値（比）は変えない。
    補い方（閉じた式。反復しない）：欠けた並びの値 ＝ 単勝の確率の Plackett-Luce（PL）×（目盛り）。目盛りは、
      (a) 同じ3頭の組に3連単オッズのある並びがあれば、その並びの「市場の値 ÷ PL」の比、
      (b) 無ければ、3連複オッズからその組の取り分を出し、組の中は PL の比で分ける（3連複の取り分を、既知の組どうしで3連単の目盛りに合わせる）、
      (c) それも無ければ、既知の全部の並びの「市場の値 ÷ PL」の比。
    第5回の設計書の反復比例当てはめより誤差が小さかったので、これに替えた（実際の400レースで、隠した10%の組の対数の差の中央値：反復 0.59、この方法 0.25）。
    戻り値：(Q, 記録)。記録＝欠けた数・補った数・補完率・(a)(b)(c) の内訳・補えなかった理由。"""
    n = next((k for k in range(3, 40) if k * (k - 1) * (k - 2) == len(tri_odds)), None)
    if n is None: raise ValueError("組の数が n(n-1)(n-2) にならない")
    ok = np.isfinite(tri_odds) & (tri_odds > 0) & mask
    miss = mask & ~ok
    rec = {"n": n, "valid": int(mask.sum()), "missing": int(miss.sum()), "imputed": 0, "rate": 0.0, "by_combo": 0, "by_trio": 0, "by_global": 0, "reason": None}
    q = np.where(ok, 1.0 / np.where(ok, tri_odds, 1.0), 0.0)
    if not miss.any():
        if q.sum() <= 0: raise Unimputable("3連単オッズが無い")
        Q = q / q.sum(); check(Q, mask); return Q, rec
    have_win = win_p is not None and np.isfinite(win_p).all() and (win_p > 0).any()
    have_trio = trio_odds is not None and (np.isfinite(trio_odds) & (trio_odds > 0)).any()
    if not ok.any() and not have_trio:
        rec["reason"] = "3連単オッズも3連複オッズも無い"; raise Unimputable(rec["reason"])
    if not have_win:
        rec["reason"] = "単勝の確率が無い（並びの比を決められない）"; raise Unimputable(rec["reason"])
    _, C, M = X.perms(n)
    pl = np.where(mask, X.pl_tri(np.maximum(win_p, 1e-9)), 0.0)
    kn = np.bincount(M, weights=q, minlength=len(C)); plk = np.bincount(M, weights=np.where(ok, pl, 0.0), minlength=len(C))
    plc = np.bincount(M, weights=pl, minlength=len(C))
    glob = q.sum() / pl[ok].sum() if ok.any() else None
    r_combo = np.where(plk > 0, kn / np.maximum(plk, 1e-300), np.nan)
    r_trio = np.full(len(C), np.nan)
    if have_trio:
        qt, okt = X.market_prob(np.where(np.isfinite(trio_odds), trio_odds, 0))
        both = okt & (kn > 0)
        u = (kn[both].sum() / qt[both].sum()) if both.any() else (1.0 if not ok.any() else q.sum())
        r_trio = np.where(okt & (plc > 0), qt * u / np.maximum(plc, 1e-300), np.nan)
    r = np.where(np.isfinite(r_combo), r_combo, np.where(np.isfinite(r_trio), r_trio, glob if glob is not None else np.nan))
    if not np.isfinite(r[M][miss]).all():
        rec["reason"] = "欠けた組の目盛りを決められない"; raise Unimputable(rec["reason"])
    src = np.where(np.isfinite(r_combo), 0, np.where(np.isfinite(r_trio), 1, 2))[M][miss]
    rec["by_combo"], rec["by_trio"], rec["by_global"] = int((src == 0).sum()), int((src == 1).sum()), int((src == 2).sum())
    x = np.where(ok, q, np.where(miss, pl * r[M], 0.0))
    Q = x / x.sum(); check(Q, mask)
    rec["imputed"] = int(miss.sum()); rec["rate"] = rec["imputed"] / max(rec["valid"], 1)
    return Q, rec


def impute_error(tri_odds: np.ndarray, trio_odds: np.ndarray | None, win_p: np.ndarray | None, mask: np.ndarray, frac: float, rng) -> dict:
    """補完の誤差：既知の3連単オッズのうち frac を隠して補い、隠した組の市場の確率（隠す前）との差を測る"""
    ok = np.isfinite(tri_odds) & (tri_odds > 0) & mask
    Q0, _ = impute_market(tri_odds, trio_odds, win_p, mask)
    idx = np.where(ok)[0]; k = max(1, int(len(idx) * frac)); hide = rng.choice(idx, k, replace=False)
    t2 = tri_odds.copy(); t2[hide] = 0
    Q1, rec = impute_market(t2, trio_odds, win_p, mask)
    # 隠した組の、全体に占める取り分の比べ方（取り分の対数の差と、取り分の合計の差）
    a, b = Q0[hide] / Q0[hide].sum(), Q1[hide] / Q1[hide].sum()
    return {"hidden": int(k), "med_abs_log": float(np.median(np.abs(np.log(a + 1e-15) - np.log(b + 1e-15)))),
            "share_true": float(Q0[hide].sum()), "share_imp": float(Q1[hide].sum()), "by_combo": rec["by_combo"], "by_trio": rec["by_trio"], "by_global": rec["by_global"]}


# ---------- 混ぜ方と重みの学習 ----------
def mix(logs: list[np.ndarray], w: np.ndarray, mask: np.ndarray) -> np.ndarray:
    s = sum(wi * li for wi, li in zip(w, logs)); return normalize(s, mask)


def fit_weights(items: list[dict], w0: np.ndarray, tri_weight: float = 1.0, trio_weight: float = 1.0):
    """items：{"X": (組の数, 部品の数) の対数確率, "mask", "n", "tri": 当たりの並びの番号の並び, "trio": 当たりの3連複の組の番号の並び}
    損失 = Σ（3連単の負の対数尤度 × tri_weight ＋ 3連複の負の対数尤度 × trio_weight）。同着は当たりの組の和（周辺尤度）"""
    from scipy.optimize import minimize
    def nll(w):
        L = 0.0; G = np.zeros(len(w))
        for it in items:
            Xm, mask, n = it["X"], it["mask"], it["n"]; _, C, M = X.perms(n)
            s = np.where(mask, Xm @ w, -np.inf); mx = s[mask].max(); e = np.where(mask, np.exp(s - mx), 0.0); Z = e.sum(); p = e / Z
            Ex = (p[:, None] * Xm).sum(0)
            if it["tri"]:
                ps = p[it["tri"]].sum(); L -= tri_weight * np.log(ps + EPS)
                G -= tri_weight * ((p[it["tri"], None] * Xm[it["tri"]]).sum(0) / max(ps, EPS) - Ex)
            if it["trio"]:
                sel = np.isin(M, it["trio"]) & mask; ps = p[sel].sum(); L -= trio_weight * np.log(ps + EPS)
                G -= trio_weight * ((p[sel, None] * Xm[sel]).sum(0) / max(ps, EPS) - Ex)
        return L, G
    r = minimize(nll, np.asarray(w0, float), jac=True, method="L-BFGS-B", options={"maxiter": 500})
    return r.x, {"success": bool(r.success), "nit": int(r.nit), "fun": float(r.fun), "message": str(r.message), "n": len(items)}
