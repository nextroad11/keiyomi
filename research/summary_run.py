"""完全再現の実行結果のまとめ（買い目ファイルから集計）。"""
import sys, json; sys.path.insert(0, "/home/claude/rs/research")
import pandas as pd, numpy as np
from walkforward import day_boot
B = pd.read_pickle("/tmp/research/wf_bets.pkl"); W = pd.read_pickle("/tmp/research/wf_races.pkl"); m = json.load(open("/tmp/research/wf_meta.json"))
T = pd.read_pickle("/tmp/research/tri_points_bets.pkl"); T = T[T.v.str.startswith("本番")]
F6 = ["F1", "F2", "F3", "F4", "F5", "F6"]
def show(n, b):
    l, h = day_boot(b); fr = b.groupby("fold").apply(lambda x: x.ret.sum() / len(x) / 100)
    print(f"{n}: {len(b)}点 的中{int((b.ret>0).sum())} 回収率{b.ret.sum()/len(b)/100:.4f} 95%の幅[{l:.3f},{h:.3f}] 100%超え{int((fr>1).sum())}/{len(fr)} 期間別{fr.round(3).tolist()}")
print("検証対象レース", len(W), W.status.value_counts().to_dict())
show("3連複 期待値1.0以上", B); show("3連複 期待値1.1以上", B[B.ev >= 1.1]); show("3連複 期待値1.0以上 F1-F6", B[B.fold.isin(F6)])
show("3連単 本番ルール", T); show("3連単 本番ルール F1-F6", T[T.fold.isin(F6)])
for k, v in m.items():
    print(k, "3着以内の並び AI−単勝オッズ基準の差", round(v["nll_top3_mkt"] - v["nll_top3_ai"], 5), "1着", round(v["nll_win_mkt"] - v["nll_win_ai"], 5))
