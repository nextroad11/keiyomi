"""検出力の感度分析（第2回指示書 第10条）。入力：3連複の検証の買い目（wf_bets.pkl。実行 20261217T025950 と同じハッシュのもの）。
「評価期間の回収率の信頼区間の下限が100%を超える」ことを確認の条件としたとき、それが起きる確率（検出力）を、
複数の仮定で計算する。数字は将来の成績の予測ではなく、「真の回収率がこの値だったら、何日でどのくらいの確率で確認できるか」の目安。

変える仮定
 - 買い方：期待値1.0以上／1.1以上（1日の点数とばらつきが違う）
 - 期間：52日（半年）・104日（1年）・156日（1年半＝事前に決めた最長）
 - 信頼区間：95%（1回だけ見る）・98.3%（最大3回見る前提の補正）
 - 真の回収率が上がるときの上がり方：A 的中の払戻が一律に増える（ばらつきも比例して増える）／B 的中の回数が増える（ばらつきは平方根で増える）／C ばらつきは今のまま（楽観的。以前の計算の仮定）
 - 計算の方法：正規近似／開催日を入れ替える模擬実験（払戻の偏りが大きいので、正規近似が当てになるかの確認）
使い方：python3 research/power_sens.py [買い目ファイル]
"""
import sys, json
import numpy as np, pandas as pd

SEED = 20261217
PATH = sys.argv[1] if len(sys.argv) > 1 else "/tmp/research/wf_bets.pkl"
B = pd.read_pickle(PATH)
Z = {"95%": 1.960, "98.3%": 2.394}; ZP = {"50%": 0.0, "80%": 0.842, "90%": 1.282}
out = {"input": PATH, "rules": {}}


def days(b):
    d = b.groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); d["c"] *= 100
    return d.reindex(sorted(B.date.unique()), fill_value=0)   # 買い目の無かった開催日も1日として数える（0円）


def sd_for(theta, roi, sig, mode):
    return {"A": sig * theta / roi, "B": sig * np.sqrt(theta / roi), "C": sig}[mode]


def need_true_roi(n, z, zp, roi, sig, mode):
    """n日で、検出力（zp）で「下限>100%」になるために必要な真の回収率（正規近似。二分法）"""
    lo, hi = 1.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if (mid - 1) * np.sqrt(n) / sd_for(mid, roi, sig, mode) >= z + zp: hi = mid
        else: lo = mid
    return hi if hi < 19.9 else float("nan")   # nan：真の回収率をいくら上げても届かない（ばらつきも一緒に増えるため）


def sim_power(d, n, z, theta, roi, mode, rng, reps=4000):
    """開催日を n 日ぶん復元抽出し、真の回収率が theta になるよう払戻を変えて、「下限>100%」になる割合。
    A：払戻を theta/roi 倍。B：的中した日を theta/roi の割合で増やす近似として、払戻のある日を重みつきで多く引く（買った額は同じ分布のまま）。"""
    c, r = d.c.to_numpy(float), d.r.to_numpy(float); k = theta / roi; N = len(d)
    if mode == "A":
        idx = rng.integers(0, N, (reps, n)); cc, rr = c[idx], r[idx] * k
    else:
        # B：各日について、的中（払戻>0）の日は確率を k 倍に、外れの日は残りに（期待の回収率が theta になるよう正規化）
        hit = r > 0; ph = hit.mean() * k
        if ph >= 1: return float("nan")
        p = np.where(hit, ph / hit.sum(), (1 - ph) / (~hit).sum()); idx = rng.choice(N, (reps, n), p=p); cc, rr = c[idx], r[idx]
    m = rr.sum(1) / cc.sum(1); resid = rr - m[:, None] * cc; se = resid.std(1, ddof=1) / cc.mean(1) / np.sqrt(n)
    return float(((m - z * se) > 1).mean())


rng = np.random.default_rng(SEED)
for rule, b in (("3連複・期待値1.0以上", B), ("3連複・期待値1.1以上", B[B.ev >= 1.1])):
    d = days(b); roi = d.r.sum() / d.c.sum(); sig = (d.r - roi * d.c).std(ddof=1) / d.c.mean()
    all_days = B.date.nunique()
    info = {"買い目": int(len(b)), "買った開催日": int((d.c > 0).sum()), "検証の開催日（買い目が1点でもある日）": int(all_days), "1日の平均点数（買わない日も含む）": round(len(b) / len(d), 1),
            "検証での回収率": round(roi, 4), "1日単位のばらつき": round(sig, 3), "払戻のあった日の割合": round(float((d.r > 0).mean()), 3),
            "上位1%の買い目が払戻に占める割合": round(float(np.sort(b.ret.values)[::-1][:max(1, len(b) // 100)].sum() / b.ret.sum()), 3)}
    tab = []
    for n in (52, 104, 156):
        for cl, z in Z.items():
            row = {"日数": n, "信頼区間": cl, "区間の半分の幅（今のばらつき）": round(z * sig / np.sqrt(n), 3)}
            for mode in "ABC":
                for pw, zp in ZP.items():
                    row[f"必要な真の回収率 {mode} 検出力{pw}"] = round(need_true_roi(n, z, zp, roi, sig, mode), 3)
            tab.append(row)
    sim = []
    for n in (52, 156):
        for theta in (1.0, 1.05, 1.10, 1.20, 1.50):
            for mode in "AB":
                sim.append({"日数": n, "真の回収率": theta, "上がり方": mode, "検出力 95%": round(sim_power(d, n, Z["95%"], theta, roi, mode, rng), 3),
                            "検出力 98.3%": round(sim_power(d, n, Z["98.3%"], theta, roi, mode, rng), 3)})
    out["rules"][rule] = {"前提": info, "正規近似": tab, "模擬実験": sim}
json.dump(out, open("/tmp/research/power_sens.json" if len(sys.argv) < 3 else sys.argv[2], "w"), ensure_ascii=False, indent=1)
for rule, v in out["rules"].items():
    print("■", rule, json.dumps(v["前提"], ensure_ascii=False))
    print("  日数 区間  半幅 | 必要な真の回収率（検出力80%） A:払戻が増える B:的中が増える C:ばらつき据え置き | 検出力50%のA")
    for r in v["正規近似"]:
        print(f"  {r['日数']:>3} {r['信頼区間']:>5} ±{r['区間の半分の幅（今のばらつき）']:.3f} | {r['必要な真の回収率 A 検出力80%']:.3f}  {r['必要な真の回収率 B 検出力80%']:.3f}  {r['必要な真の回収率 C 検出力80%']:.3f} | {r['必要な真の回収率 A 検出力50%']:.3f}")
    print("  模擬実験（開催日の入れ替え）：日数・真の回収率・上がり方 → 検出力 95% / 98.3%")
    for r in v["模擬実験"]:
        print(f"   {r['日数']:>3}日 真 {r['真の回収率']:.2f} {r['上がり方']} → {r['検出力 95%']:.3f} / {r['検出力 98.3%']:.3f}")
