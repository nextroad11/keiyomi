"""検出力の計算（SPEC_evaluation.md の数字の出どころ）。入力：/tmp/research/wf_bets.pkl（修正後の3連複の買い目）。
1日単位。ばらつき＝（1日の払戻 − 全体の回収率×1日の購入額）の標準偏差 ÷ 1日の平均購入額。
注意（独立監査 第2回）：真の回収率が上がってもばらつきは同じと仮定しており、必要日数は少なめに出る。"""
import pandas as pd, numpy as np
B = pd.read_pickle("/tmp/research/wf_bets.pkl"); d = B.groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); d["c"] *= 100
roi = d.r.sum() / d.c.sum(); sig = (d.r - roi * d.c).std() / d.c.mean(); D = len(d); per_year = D / 7.45
print(f"開催日 {D}（年 {per_year:.1f}）  1日平均 {d.c.mean():.0f}円  回収率 {roi:.4f}  ばらつき {sig:.3f}")
for z, lab in ((1.96, "95%"), (2.39, "98.3%")):
    print(lab, "幅:", {n: round(z * sig / np.sqrt(n), 3) for n in (52, 104, 208)},
          "必要日数(検出力80%):", {t: int(((z + 0.84) * sig / (t - 1)) ** 2) for t in (1.05, 1.10, 1.20)},
          "半年で必要な観測値/真の値:", round(1 + z * sig / np.sqrt(52), 3), round(1 + (z + 0.84) * sig / np.sqrt(52), 3))
s = np.sort(B.ret.values)[::-1]; print("買い目の上位1%の払戻の割合", round(s[:len(s) // 100].sum() / s.sum(), 3))
