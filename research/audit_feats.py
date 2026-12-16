"""監査：19項目の寄与度（1つずつ外して学習し直す）、人気なしモデル、確率の較正。年ごとの時系列検証。
指標は「3着以内の並びの当てはまり（1レースあたり、小さいほど良い）」と「1着の当てはまり」。"""
import sys, json, time, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, prod, feats  # noqa: E402
from walkforward import FOLDS, load

FULL = ["logp_mkt"] + prod.Z
USE = sys.argv[1].split(",") if len(sys.argv) > 1 else ["F2", "F4", "F6", "F7"]


def score(cols, tr, te):
    w = pl.fit(pl.pack(tr, cols), l2=3, stages=3); P = pl.pack(te, cols); R = te.rid.nunique()
    return w, pl._loglik(w, P, 0, 3)[0] / R, pl._loglik(w, P, 0, 1)[0] / R


def run():
    races, _ = load(); out = {"folds": {}, "cal": []}
    for name, a0, a1, b0, b1 in FOLDS:
        if name not in USE: continue
        t0 = time.time(); df = feats.cached(races, a1, b1)
        tr = df[(df.date >= a0) & (df.date <= a1)]; te = df[(df.date >= b0) & (df.date <= b1)]
        w, n3, n1 = score(FULL, tr, te); res = {"full": [n3, n1], "coef": dict(zip(FULL, np.round(np.asarray(w)[:len(FULL)], 4).tolist()))}
        res["market_only"] = list(score(["logp_mkt"], tr, te)[1:]); res["no_market"] = list(score(prod.Z, tr, te)[1:])
        res["uniform"] = [float(np.mean([np.log(n) + np.log(n - 1) + np.log(n - 2) for n in te.groupby("rid").size()])), float(np.mean(np.log(te.groupby("rid").size())))]
        res["drop"] = {}
        for z in prod.Z:
            _, a3, a1_ = score([c for c in FULL if c != z], tr, te); res["drop"][z] = [a3 - n3, a1_ - n1]
        # 較正：AIの1着の確率を10段階に分けて、実際の1着率と比べる
        P = pl.pack(te, FULL); p = pl.win_prob(w, P); M = P["M"]; win = np.zeros_like(p); o = P["O"][:, 0]; ok = o >= 0; win[np.arange(len(p))[ok], o[ok]] = 1
        pm = np.exp(P["X"][:, :, 0]) * M; pm = pm / pm.sum(1, keepdims=True)
        for pv, wv, mv in zip(p[M], win[M], pm[M]): out["cal"].append((name, float(pv), float(wv), float(mv)))
        out["folds"][name] = res; print(name, np.round(res["full"], 4), np.round(res["market_only"], 4), np.round(res["no_market"], 4), f"{time.time()-t0:.0f}秒", flush=True)
        json.dump(out["folds"], open("/tmp/research/audit_feats.json", "w"), ensure_ascii=False, indent=1)
    pd.DataFrame(out["cal"], columns=["fold", "p", "win", "pm"]).to_pickle("/tmp/research/audit_cal.pkl")


if __name__ == "__main__":
    run()
