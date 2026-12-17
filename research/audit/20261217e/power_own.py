# 監査役：検出力の感度分析を自分の式・自分の模擬実験で計算し直す。入力は買い目ファイル（引数）。
import sys, numpy as np, pandas as pd
from scipy.stats import norm
from scipy.optimize import brentq
B = pd.read_pickle(sys.argv[1]); import hashlib; print(sys.argv[1], hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()[:16], len(B))
alld = sorted(B.date.unique())
for rule, b in (("1.0以上", B), ("1.1以上", B[B.ev >= 1.1])):
    d = b.groupby("date").ret.agg(["size", "sum"]).reindex(alld, fill_value=0); c = d["size"].to_numpy(float) * 100; r = d["sum"].to_numpy(float)
    roi = r.sum() / c.sum(); sig = np.std(r - roi * c, ddof=1) / c.mean()
    print("■", rule, "日数", len(d), "回収率", round(roi, 4), "ばらつき", round(sig, 3), "払戻のある日", round((r > 0).mean(), 3))
    for n in (52, 156):
        for cl, z in (("95%", norm.ppf(0.975)), ("98.3%", norm.ppf(1 - 0.017 / 2))):
            out = []
            for mode in "ABC":
                sd = lambda th: {"A": sig * th / roi, "B": sig * np.sqrt(th / roi), "C": sig}[mode]
                f = lambda th: (th - 1) * np.sqrt(n) / sd(th) - (z + norm.ppf(0.8))
                try: out.append(round(brentq(f, 1.0001, 50), 3))
                except ValueError: out.append(float("nan"))
            print(f"  {n}日 {cl} z={z:.3f} 必要な真の回収率（検出力80%）A/B/C", out)
    # 模擬実験（自分の作り方）
    rng = np.random.default_rng(99); N = len(d); reps = 20000
    def power(n, th, mode, z):
        k = th / roi
        if mode == "A": idx = rng.integers(0, N, (reps, n)); cc, rr = c[idx], r[idx] * k
        elif mode == "B":   # 開発者と同じ作り方（払戻のある日を k 倍の確率で引く）
            hit = r > 0; ph = hit.mean() * k; p = np.where(hit, ph / hit.sum(), (1 - ph) / (~hit).sum()); idx = rng.choice(N, (reps, n), p=p); cc, rr = c[idx], r[idx]
        m = rr.sum(1) / cc.sum(1); se = (rr - m[:, None] * cc).std(1, ddof=1) / cc.mean(1) / np.sqrt(n)
        return ((m - z * se) > 1).mean(), m.mean()
    for n in (52, 156):
        print(f"  模擬 {n}日:", " ".join(f"真{th:.2f}{mode}→{power(n, th, mode, 1.96)[0]:.3f}" for th in (1.0, 1.2, 1.5) for mode in "AB"))
    # B の作り方で、狙った真の回収率と実際の（母集団の）回収率のずれ
    hit = r > 0
    for th in (1.0, 1.2, 1.5):
        k = th / roi; ph = hit.mean() * k; p = np.where(hit, ph / hit.sum(), (1 - ph) / (~hit).sum()); print(f"  B：狙い {th:.2f} → 重みつき母集団の回収率 {(p * r).sum() / (p * c).sum():.4f}", end="")
    print()
    # 正規近似の当てはまり：真の回収率＝検証の回収率のとき、区間の下限が真値を上回る割合（名目 2.5%）と、上限が真値を下回る割合（名目 2.5%）
    idx = rng.integers(0, N, (reps, 156)); cc, rr = c[idx], r[idx]; m = rr.sum(1) / cc.sum(1); se = (rr - m[:, None] * cc).std(1, ddof=1) / cc.mean(1) / np.sqrt(156)
    print("  156日：下限>真値 の割合", round(((m - 1.96 * se) > roi).mean(), 4), " 上限<真値 の割合", round(((m + 1.96 * se) < roi).mean(), 4))
