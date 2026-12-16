"""切り分けの結果のまとめ（自分の集計。開発者の summary_run は使わない）"""
import sys, json, pandas as pd, numpy as np, pathlib
def roi(b): return f"{len(b)}点 的中{int((b.ret>0).sum())} {b.ret.sum()/len(b)/100:.4f}" if len(b) else "0点"
for d in sys.argv[1:]:
    p = pathlib.Path(d); out = [p.name]
    if (p / "wf_bets.pkl").exists():
        B = pd.read_pickle(p / "wf_bets.pkl"); m = json.load(open(p / "wf_meta.json"))
        out += ["3連複1.0: " + roi(B), "1.1: " + roi(B[B.ev >= 1.1]), "F1-6: " + roi(B[B.fold <= "F6"]), "期間別 " + str([round(x.ret.sum() / len(x) / 100, 3) for _, x in B.groupby("fold")]),
                "top3差 " + str([round(v["nll_top3_mkt"] - v["nll_top3_ai"], 4) for v in m.values()]), "1着差 " + str([round(v["nll_win_mkt"] - v["nll_win_ai"], 4) for v in m.values()])]
    if (p / "tri_points_bets.pkl").exists():
        T = pd.read_pickle(p / "tri_points_bets.pkl"); T = T[T.v.str.startswith("本番")]
        out += ["3連単本番: " + roi(T), "F1-6: " + roi(T[T.fold <= "F6"]), "期間別 " + str([round(x.ret.sum() / len(x) / 100, 3) for _, x in T.groupby("fold")])]
    print("\n  ".join(out))
