"""結果の混入テスト：採点するレースの結果（着順・タイム・通過順・上がり・人気）を消しても、
そのレースの出走表（頭数）と特徴量が変わらないことを確かめる。複数の年・季節の開催日で行う（その日の全競馬場）。"""
import sys, pickle, copy, numpy as np
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import feats, prod

ALL = pickle.load(open("/tmp/ten/races.pkl", "rb")); COLS = prod.Z
# 期間ごとに、最後の開催日だけ結果を消す（前の開催日の結果を消すと、過去走として正しく使われる分まで変わってしまうため）
# 基準タイムは時点ごと（四半期の初日より前のデータ）なので、走破タイム系の特徴量に値が入るよう、各窓は15か月以上取る
WINDOWS = [("20180601", "20190929"), ("20191001", "20210328"), ("20220301", "20230625"), ("20230901", "20241228"), ("20250601", "20261025")]
tot = 0; dnf_tot = 0; venues = set(); days = []; figs = []
for a, b in WINDOWS:
    races = [r for r in ALL if a <= r["date"] <= b]
    dates = sorted({r["date"] for r in races})[-1:]
    base = feats.build(races, a)
    masked = copy.deepcopy(races)
    for r in masked:
        if r["date"] in dates:
            for x in r["runners"]:
                if x.get("pos_text") in ("取消", "除外"): continue   # 出走しない馬は発走前に分かる（除外の時期の問題は別に管理）
                for k in ("pos", "pos_text", "time", "margin", "corner", "f3", "pop"):
                    x[k] = None
    m = feats.build(masked, a)
    for d in dates:
        bb = base[base.date == d].set_index(["rid", "no"]); mm = m[m.date == d].set_index(["rid", "no"])
        assert len(bb) == len(mm), f"{d}: 結果を消すと出走表の頭数が変わる（{len(bb)} → {len(mm)}）＝結果の混入"
        assert (bb.index.sort_values() == mm.index.sort_values()).all()
        diff = np.nanmax(np.abs(bb.loc[mm.index, COLS + ["logp_mkt"]].to_numpy(float) - mm[COLS + ["logp_mkt"]].to_numpy(float)))
        assert diff < 1e-9, f"{d}: 結果を消すと特徴量が変わる（最大差 {diff}）"
        figshare = float(bb[["fig_last", "fig_mean", "f3_last"]].notna().mean().min())
        assert figshare > 0.5, f"{d}: 走破タイム系の特徴量に値がほとんど入っていない（{figshare:.0%}）ので、混入のテストになっていない"
        figs.append(figshare)
        tot += len(bb); days.append(d); venues |= set(bb.jcd.unique())
        dnf_tot += sum(1 for r in races if r["date"] == d for x in r["runners"] if x.get("pos") is None and x.get("pos_text") in ("中止", "失格"))
assert dnf_tot > 0, "競走中止の馬が1頭も含まれていない（テストとして弱い）"
print(f"合格：{len(days)}開催日（{days[0]}〜{days[-1]}、{len(venues)}競馬場）の {tot}頭（うち競走中止・失格 {dnf_tot}頭）で、結果を消しても出走表と特徴量は同じ。走破タイム系の特徴量に値がある馬の割合 {min(figs):.0%}〜{max(figs):.0%}")
