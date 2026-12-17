"""検出力の再計算（第3回指示書 第7項）。research/power_sens.py の改訂版。
入力：最新の実行の買い目（/tmp/research/wf_bets.pkl・tri_points_bets.pkl、実行 20261217T063442 と同じハッシュ）と、評価した開催日の一覧（wf_races.pkl）。

確認の条件：評価期間の回収率の信頼区間の下限が100%を超えること。超えなければ「判定不能」（収益性は証明されていない）であって、「優位性なし」の証明でもない。
計算するもの
 1 正規近似：期間（52・104・156日）×信頼区間（95%、98.3%＝最大3回見る、99.4%＝3回見る×3つの買い方の多重比較）× 真の回収率の上がり方（A 払戻が増える／B 的中の日が増える／C ばらつき据え置き）で、検出力80%に必要な真の回収率
 2 模擬実験：開催日を復元抽出して、設定した真の回収率での検出力
 3 模擬実験の検査：設定した真の回収率と、生成するデータの母集団の期待回収率が一致すること（一致しなければ止まる）。
   B は「的中のあった日」を引く重みを k 倍にする。母集団の回収率がちょうど θ になる k を式で解く（以前の版は k を近似で決めていて、θ=1.20 の母集団が 1.105 だった）。
   B では、的中のあった日だけの回収率を超える θ は作れない（そのときは「作れない」と出す）。
 4 依存性：同じ週末（土日）の開催日をまとめて引いた場合の、ばらつきの増え方（開催日単位の計算が楽観的でないかの確認）
 5 設定の選び方による不確実性：同じ検証で設定だけ違う実行（格なし、重みを6,000レースで当てはめ）の回収率の幅。信頼区間には入っていない
使い方：python3 research/power_sens2.py  → /tmp/research/power_sens2.json と標準出力
"""
import json, datetime as dt
import numpy as np, pandas as pd

SEED = 20261218
Z = {"95%": 1.960, "98.3%（3回見る）": 2.394, "99.4%（3回×3つの買い方）": 2.748}
ZP80 = 0.842
W = pd.read_pickle("/tmp/research/wf_bets.pkl"); T = pd.read_pickle("/tmp/research/tri_points_bets.pkl")
DAYS = sorted(pd.read_pickle("/tmp/research/wf_races.pkl").date.unique())
RULES = {"3連複 期待値1.0以上": W, "3連複 期待値1.1以上": W[W.ev >= 1.1], "3連単 本番ルール": T[T.v.str.startswith("本番")]}


def days(b):
    d = b.groupby("date").agg(c=("ret", "size"), r=("ret", "sum")); d["c"] = d["c"] * 100.0
    return d.reindex(DAYS, fill_value=0.0)


def weights(d, theta, mode):
    """模擬実験で各開催日を引く重み（合計1）と、各日の払戻の倍率。母集団の期待回収率が θ になるように決める"""
    c, r = d.c.to_numpy(float), d.r.to_numpy(float); roi = r.sum() / c.sum(); n = len(d)
    if mode == "A":
        return np.full(n, 1 / n), theta / roi
    hit = r > 0; Rh, Ch, Cm = r[hit].sum(), c[hit].sum(), c[~hit].sum()
    if Rh - theta * Ch <= 0:
        return None, None                                   # 的中の日だけの回収率を超えるので作れない
    k = theta * Cm / (Rh - theta * Ch)                      # (k·Rh) / (k·Ch + Cm) = θ を解く
    w = np.where(hit, k, 1.0); return w / w.sum(), 1.0


def pop_roi(d, w, mult):
    return float((w * d.r.to_numpy() * mult).sum() / (w * d.c.to_numpy()).sum())


def sim(d, n, z, theta, mode, rng, reps=4000):
    w, mult = weights(d, theta, mode)
    if w is None:
        return None
    c, r = d.c.to_numpy(float), d.r.to_numpy(float) * mult
    idx = rng.choice(len(d), (reps, n), p=w); cc, rr = c[idx], r[idx]
    ok = cc.sum(1) > 0; m = np.where(ok, rr.sum(1) / np.where(ok, cc.sum(1), 1), 0)
    se = (rr - m[:, None] * cc).std(1, ddof=1) / np.maximum(cc.mean(1), 1e-9) / np.sqrt(n)
    return float(((m - z * se) > 1)[ok].mean()), float(rr.sum() / cc.sum())


def need(roi, sig, n, z, mode):
    lo, hi = 1.0, 30.0
    sd = lambda t: {"A": sig * t / roi, "B": sig * np.sqrt(t / roi), "C": sig}[mode]
    if (hi - 1) * np.sqrt(n) / sd(hi) < z + ZP80:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if (mid - 1) * np.sqrt(n) / sd(mid) >= z + ZP80: hi = mid
        else: lo = mid
    return round(hi, 3)


rng = np.random.default_rng(SEED); out = {"入力の開催日": len(DAYS), "rules": {}}
for name, b in RULES.items():
    d = days(b); roi = d.r.sum() / d.c.sum(); act = d[d.c > 0]
    sig = float((d.r - roi * d.c).std(ddof=1) / d.c.mean())
    # 4 依存性：同じ週末（土曜を起点に2日）でまとめたときのばらつき（1日あたりに直す）
    wk = pd.Series([(dt.date(int(x[:4]), int(x[4:6]), int(x[6:])) - dt.timedelta(days=(dt.date(int(x[:4]), int(x[4:6]), int(x[6:])).weekday() - 5) % 7)).isoformat() for x in d.index], index=d.index)
    g = d.groupby(wk.values).sum(); per = len(d) / len(g)
    sig_wk = float((g.r - roi * g.c).std(ddof=1) / g.c.mean() * np.sqrt(per))
    # 3 模擬実験の検査
    checks = []
    for mode in "AB":
        for theta in (1.0, 1.1, 1.2, 1.5):
            w, mult = weights(d, theta, mode)
            if w is None:
                checks.append({"上がり方": mode, "設定": theta, "母集団": None}); continue
            p = pop_roi(d, w, mult); assert abs(p - theta) < 1e-9, (name, mode, theta, p)
            _, mc = sim(d, 156, 1.96, theta, mode, rng, reps=3000)
            assert abs(mc - theta) / theta < 0.03, (name, mode, theta, mc)
            checks.append({"上がり方": mode, "設定": theta, "母集団": round(p, 6), "模擬の平均": round(mc, 4)})
    tab = [{"日数": n, "信頼区間": cl, "半幅": round(z * sig / np.sqrt(n), 3),
            **{f"必要な真の回収率 {m}": need(roi, sig, n, z, m) for m in "ABC"}} for n in (52, 104, 156) for cl, z in Z.items()]
    simt = []
    for n in (52, 156):
        for theta in (1.1, 1.2, 1.5):
            for mode in "AB":
                r95 = sim(d, n, Z["95%"], theta, mode, rng); r98 = sim(d, n, Z["98.3%（3回見る）"], theta, mode, rng)
                simt.append({"日数": n, "真の回収率": theta, "上がり方": mode, "検出力95%": None if r95 is None else round(r95[0], 3), "検出力98.3%": None if r98 is None else round(r98[0], 3)})
    out["rules"][name] = {"前提": {"買い目": int(len(b)), "評価した開催日": len(d), "買った開催日": int((d.c > 0).sum()), "回収率": round(float(roi), 4),
                                 "1日のばらつき（開催日単位）": round(sig, 3), "1日のばらつき（週末単位から）": round(sig_wk, 3), "的中のあった日の割合": round(float((d.r > 0).mean()), 3),
                                 "的中の日だけの回収率（B で作れる上限）": round(float(d.r[d.r > 0].sum() / d.c[d.r > 0].sum()), 3)},
                         "模擬実験の検査": checks, "正規近似（検出力80%）": tab, "模擬実験": simt}
# 5 設定の選び方
alt = {}
for f, lab in (("abl_nogrades.json", "格を使わない"), ("abl_sample6000.json", "重みを6,000レースで当てはめ")):
    try: alt[lab] = json.load(open(f"/tmp/research/{f}"))
    except Exception: pass
out["設定の違いによる回収率（3連複）"] = {"最新（既定）": {k: round(float(days(v).r.sum() / days(v).c.sum()), 4) for k, v in list(RULES.items())[:2]}, **{k: {kk: vv["回収率"] for kk, vv in v.items()} for k, v in alt.items()}}
json.dump(out, open("/tmp/research/power_sens2.json", "w"), ensure_ascii=False, indent=1)
for name, v in out["rules"].items():
    print("■", name, json.dumps(v["前提"], ensure_ascii=False))
    print("  模擬実験の検査（設定＝母集団）:", " ".join(f"{c['上がり方']}{c['設定']}→{c['母集団'] if c['母集団'] is not None else '作れない'}/{c.get('模擬の平均', '')}" for c in v["模擬実験の検査"]))
    for r in v["正規近似（検出力80%）"]:
        print(f"  {r['日数']:>3}日 {r['信頼区間']:<18} ±{r['半幅']:.3f}  必要 A {r['必要な真の回収率 A']}  B {r['必要な真の回収率 B']}  C {r['必要な真の回収率 C']}")
    print("  模擬実験:", " ".join(f"{r['日数']}日/{r['真の回収率']}/{r['上がり方']}→{r['検出力95%']}・{r['検出力98.3%']}" for r in v["模擬実験"]))
print("設定の違い:", json.dumps(out["設定の違いによる回収率（3連複）"], ensure_ascii=False))
