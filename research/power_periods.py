"""評価期間の比較（第5回指示書 第7項）：6・12・18・24カ月で、想定サンプル数・信頼区間・検出力・必要な評価期間。
予測性能の評価（対数損失の差）と収益性の評価（回収率）を分けて出す。研究環境だけ。数字の根拠は過去の検証（確定オッズ。発走前オッズではない）。

入力（読むだけ）：/tmp/research/wf_bets.pkl・tri_points_bets.pkl（買い目と払戻）、wf_races.pkl（評価した開催日）、
market_baselines_races.pkl（レースごとの対数損失。G_E 等の市場基準との差に使う）。
期間の開催日数：JRA は年に約288日（2024年）の開催日だが、ここでは「1日」＝評価の単位にした過去の開催日（土日・祝日、各場まとめて1日）。
  過去の検証の開催日の数を年数で割って、1年あたりの開催日数を出す（下の DAYS_PER_YEAR）。
収益性：開催日を単位に、回収率の信頼区間（正規近似と日のブロックの復元抽出の模擬）。真の回収率 θ を「払戻が θ/今 倍になる」（A）と「的中の日が増える」（B）で作る。
  信頼区間：95%、98.3%（中間で最大3回見る）、99.4%（3回×3つの買い方）。下限が100%を超えなければ「判定不能」。
予測性能：レースを単位に、最終確率の対数損失と市場基準（E1＝3連複オッズ、G_E）との差。差の平均と標準偏差から、95%の信頼区間の幅と、
  差 δ を検出力80%で見つけるのに要るレース数。
使い方：python3 research/power_periods.py → 標準出力と /tmp/research/power_periods.json
"""
import json, math
import numpy as np, pandas as pd

SEED = 20261219
Z = {"95%": 1.960, "98.3%（3回見る）": 2.394, "99.4%（3回×3つの買い方）": 2.748}
ZP80 = 0.842
W = pd.read_pickle("/tmp/research/wf_bets.pkl"); T = pd.read_pickle("/tmp/research/tri_points_bets.pkl")
WR = pd.read_pickle("/tmp/research/wf_races.pkl")
DAYS = sorted(WR.date.unique())
d0, d1 = pd.to_datetime(min(DAYS)), pd.to_datetime(max(DAYS))
YEARS = (d1 - d0).days / 365.25
DAYS_PER_YEAR = len(DAYS) / YEARS
RACES_PER_DAY = WR.groupby("date").size().mean() if "rid" in WR.columns or len(WR) else float("nan")
RULES = {"3連複 期待値1.0以上": W, "3連複 期待値1.1以上": W[W.ev >= 1.1], "3連単 本番ルール": T[T.v.str.startswith("本番")]}
PERIODS = {"6カ月": 0.5, "12カ月": 1.0, "18カ月": 1.5, "24カ月": 2.0}


def per_day(b):
    d = b.groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); d["c"] = d["c"] * 100.0
    return d.reindex(DAYS, fill_value=0.0)


def ratio_se(d, n):
    """開催日を単位にした回収率の標準誤差（比の推定量のデルタ法）、n 日の場合"""
    c, r = d.c.to_numpy(float), d.r.to_numpy(float); roi = r.sum() / c.sum()
    resid = r - roi * c
    return roi, math.sqrt(np.var(resid, ddof=1) / n) / c.mean()


def need_theta(roi, se_n, z, mode_sd_scale=1.0):
    """検出力80%で下限が1を超えるのに要る真の回収率（ばらつきは今の値のまま＝C の近似）"""
    return 1.0 + (z + ZP80) * se_n * mode_sd_scale


def sim_power(d, n, z, theta, mode, rng, reps=2000):
    c, r = d.c.to_numpy(float), d.r.to_numpy(float); roi = r.sum() / c.sum(); N = len(d)
    if mode == "A":
        w = np.full(N, 1 / N); scale = theta / roi
    else:
        hit = r > 0; Rh, Ch, Cm = r[hit].sum(), c[hit].sum(), c[~hit].sum()
        if Rh - theta * Ch <= 0:
            return None
        k = theta * Cm / (Rh - theta * Ch); w = np.where(hit, k, 1.0); w = w / w.sum(); scale = 1.0
    pop = (w * r * scale).sum() / (w * c).sum()
    assert abs(pop - theta) < 1e-9, (pop, theta)
    ok = 0
    for _ in range(reps):
        i = rng.choice(N, n, p=w); cc, rr = c[i], r[i] * scale
        if cc.sum() == 0: continue
        est = rr.sum() / cc.sum(); se = math.sqrt(np.var(rr - est * cc, ddof=1) / n) / cc.mean()
        ok += est - z * se > 1.0
    return ok / reps


rng = np.random.default_rng(SEED)
out = {"過去の検証": {"開催日": len(DAYS), "期間": f"{d0.date()}〜{d1.date()}", "1年あたりの開催日（この検証の単位）": round(DAYS_PER_YEAR, 1)},
       "収益性": {}, "予測性能": {}}
print(f"過去の検証：開催日 {len(DAYS)}（{d0.date()}〜{d1.date()}）、1年あたり {DAYS_PER_YEAR:.1f} 日（確定オッズ。発走前オッズではない）")
for name, b in RULES.items():
    d = per_day(b); roi_all = d.r.sum() / d.c.sum(); bets_day = b.groupby("date").size().reindex(DAYS, fill_value=0).mean()
    rows = []
    for pn, yrs in PERIODS.items():
        n = int(round(DAYS_PER_YEAR * yrs))
        roi, se = ratio_se(d, n)
        row = {"期間": pn, "開催日": n, "想定の買い目数": int(round(bets_day * n)), "今の回収率": round(roi, 4)}
        for cl, z in Z.items():
            row[f"{cl} 信頼区間の幅（±）"] = round(z * se, 4)
            row[f"{cl} 検出力80%に要る真の回収率"] = round(need_theta(roi, se, z), 4)
        for th in (1.1, 1.2):
            for m in "AB":
                p = sim_power(d, n, 1.96, th, m, rng, reps=1500)
                row[f"真の回収率{th:.0%}・{m}・95% の検出力"] = None if p is None else round(p, 3)
        rows.append(row)
    # 必要な評価期間：真の回収率 θ を95%（・98.3%）で80%の検出力にするのに要る開催日（正規近似）
    _, se1 = ratio_se(d, 1); need = {}
    for th in (1.05, 1.1, 1.2):
        for cl in ("95%", "98.3%（3回見る）"):
            z = Z[cl]; nd = ((z + ZP80) * se1 / (th - 1.0)) ** 2
            need[f"θ={th:.0%} {cl}"] = {"開催日": int(math.ceil(nd)), "年": round(nd / DAYS_PER_YEAR, 1)}
    out["収益性"][name] = {"全体の回収率": round(roi_all, 4), "1日あたりの買い目": round(bets_day, 2), "期間ごと": rows, "必要な評価期間": need}
    print(f"\n[{name}] 過去の回収率 {roi_all:.2%}、1日あたり {bets_day:.1f} 点")
    for r in rows:
        print(f"  {r['期間']}（{r['開催日']}日・{r['想定の買い目数']}点）: 95%の幅 ±{r['95% 信頼区間の幅（±）']:.1%}、"
              f"検出力80%に要る真の回収率 95% {r['95% 検出力80%に要る真の回収率']:.0%}／98.3% {r['98.3%（3回見る） 検出力80%に要る真の回収率']:.0%}、"
              f"真120%の検出力 A {r['真の回収率120%・A・95% の検出力']}／B {r['真の回収率120%・B・95% の検出力']}")
    print("  必要な評価期間（検出力80%）:", {k: f"{v['開催日']}日（{v['年']}年）" for k, v in need.items()})

# 予測性能：レースごとの対数損失の差（市場基準との差）。最終確率は wf_races の p_final があればそれ、無ければ G_E を最良の比較対象として示す
M = pd.read_pickle("/tmp/research/market_baselines_races.pkl")
M = M.drop_duplicates("rid")   # 同じレースが評価の集合ごとに重複している
races_per_year = M.groupby("date").size().mean() * DAYS_PER_YEAR
for a, b_ in (("G_E", "E2"), ("G_B", "B"), ("G_E", "B")):
    for kind in ("trio", "tri"):
        ca, cb = f"nll_{kind}:{a}", f"nll_{kind}:{b_}"
        if ca not in M or cb not in M: continue
        x = (M[ca] - M[cb]).dropna().to_numpy()
        mu, sd = x.mean(), x.std(ddof=1)
        rows = []
        for pn, yrs in PERIODS.items():
            n = int(round(races_per_year * yrs)); half = 1.96 * sd / math.sqrt(n)
            rows.append({"期間": pn, "レース": n, "差の95%の幅（±）": round(half, 4), "今の差": round(mu, 4), "差を見つける検出力（今の差が真なら）": round(float(0.5 * math.erfc(-(abs(mu) / (sd / math.sqrt(n)) - 1.96) / math.sqrt(2))), 3)})
        need = {f"δ={dlt}": int(math.ceil(((1.96 + ZP80) * sd / dlt) ** 2)) for dlt in (0.002, 0.005, 0.01)}
        out["予測性能"][f"{kind} {a}−{b_}"] = {"レースごとの差の平均": round(mu, 5), "標準偏差": round(sd, 4), "1年あたりのレース": round(races_per_year), "期間ごと": rows, "差δを検出力80%で見つけるのに要るレース": need}
        print(f"\n[予測性能 {kind}：{a}−{b_}] 差の平均 {mu:+.4f}、標準偏差 {sd:.3f}（{len(x)}レース）、1年あたり {races_per_year:.0f}レース")
        for r in rows: print(f"  {r['期間']}（{r['レース']}レース）: 95%の幅 ±{r['差の95%の幅（±）']:.4f}、検出力 {r['差を見つける検出力（今の差が真なら）']}")
        print("  要るレース数（検出力80%）:", need)
json.dump(out, open("/tmp/research/power_periods.json", "w"), ensure_ascii=False, indent=1)
