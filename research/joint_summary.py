"""joint_eval.py の結果のまとめ（第6回指示書 第6項）。差の95%の幅は開催日ごとにまとめて入れ替え（種は固定）。"""
import sys, json, numpy as np, pandas as pd
tag = sys.argv[1] if len(sys.argv) > 1 else "all"
d = pd.read_pickle(f"/tmp/research/joint_eval_{tag}.pkl"); sk = pd.read_pickle(f"/tmp/research/joint_eval_{tag}_skipped.pkl"); meta = json.load(open(f"/tmp/research/joint_eval_{tag}_meta.json"))
rng = np.random.default_rng(20261208)
def boot_diff(a, b, n=2000):
    x = d[["date", a, b]].dropna(); g = x.groupby("date")
    s = (g[a].sum() - g[b].sum()).to_numpy(); c = g.size().to_numpy()
    bs = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(s), len(s)) for _ in range(n))]
    return round(float(s.sum() / c.sum()), 5), round(float(np.percentile(bs, 2.5)), 5), round(float(np.percentile(bs, 97.5)), 5), int(len(x))
def roi(k, m):
    b = d[f"{k}_bets_{m}"].sum(); r = d[f"{k}_ret_{m}"].sum(); g = d.groupby("date")[[f"{k}_bets_{m}", f"{k}_ret_{m}"]].sum().to_numpy()
    bs = [g[i, 1].sum() / max(g[i, 0].sum() * 100, 1) for i in (rng.integers(0, len(g), len(g)) for _ in range(2000))]
    return {"買い目": int(b), "回収率": round(r / (b * 100), 4) if b else None, "95%の幅": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)]}
out = {"対象レース": int(len(d)), "外したレース": {k: int(v) for k, v in (sk.why.value_counts().to_dict().items() if len(sk) else {})},
       "注意": "確定オッズ。F8（2026-06〜11）は何度も見ている期間。収益性の根拠にしない。買い方の規則は変えていない（同じ規則で数え直しただけ）",
       "負の対数尤度（平均）": {k: {m: round(float(d[f"nll_{k}_{m}"].mean()), 5) for m in ("cur", "joint", "mkt")} for k in ("trio", "tri")},
       "差（結合分布 − いま）と95%の幅、レース数": {k: boot_diff(f"nll_{k}_joint", f"nll_{k}_cur") for k in ("trio", "tri")},
       "差（結合分布 − 市場だけ）と95%の幅、レース数": {k: boot_diff(f"nll_{k}_joint", f"nll_{k}_mkt") for k in ("trio", "tri")},
       "差（いま − 市場だけ）と95%の幅、レース数": {k: boot_diff(f"nll_{k}_cur", f"nll_{k}_mkt") for k in ("trio", "tri")},
       "いまの作り方の整合（6通りの和 ÷ 3連複、レースごとの中央値・10%・90% の、全レースでの中央値）": {"中央値": round(float(d.ratio_med.median()), 4), "10%": round(float(d.ratio_p10.median()), 4), "90%": round(float(d.ratio_p90.median()), 4)},
       "いまの作り方の和（3連単・3連複、平均）": {"3連単": round(float(d.sum_tri_cur.mean()), 9), "3連複": round(float(d.sum_trio_cur.mean()), 9)},
       "結合分布の整合（全レースで3連複＝6通りの和）": bool(d.joint_consistent.all()),
       "補完": {"欠けがあったレース": int((d.imp_missing > 0).sum()), "補った組の数": int(d.imp_missing.sum()), "補完率の平均": round(float(d.imp_rate.mean()), 6),
               "内訳（同じ組・3連複・全体）": [int(d.imp_by_combo.sum()), int(d.imp_by_trio.sum()), int(d.imp_by_global.sum())]},
       "同じ規則での買い目（3連複：期待値1以上・確率1%以上・10倍以上、3連単：期待値1以上・確率1%以上・5点まで）": {f"{k}・{m}": roi(k, m) for k in ("trio", "tri") for m in ("cur", "joint")},
       "矛盾（3連複は期待値1未満なのに、その3頭の3連単を買う）": {"いま": int(d.contra_cur.sum()), "結合分布": int(d.contra_joint.sum())},
       "同着のレース": {"3連単": int(d.deadheat_tri.sum()), "3連複": int(d.deadheat_trio.sum())},
       "期間ごと": {f: {"レース": int(len(g)), "3連複の差": round(float((g.nll_trio_joint - g.nll_trio_cur).mean()), 5), "3連単の差": round(float((g.nll_tri_joint - g.nll_tri_cur).mean()), 5)} for f, g in d.groupby("fold")},
       "重み（期間ごと）": {f: m["w_joint"] for f, m in meta.items()}, "重みの当てはめ": {f: m["fit"] for f, m in meta.items()}}
print(json.dumps(out, ensure_ascii=False, indent=1))
json.dump(out, open(f"/home/claude/rs/research/results/20261220_joint_eval_{tag}.json", "w"), ensure_ascii=False, indent=1)
