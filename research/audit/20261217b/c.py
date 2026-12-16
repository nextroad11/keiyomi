import sys, pickle, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model"); import features as F
df = pd.read_pickle("/tmp/research/feat3_20250531_20261113.pkl")
df["runs_log"] = np.log1p(df["runs"]); df["female"] = (df["sex"] == "牝").astype(float)
# 本番の計算（1レースずつ Series.std）で 0<sd<=1e-9 になる件数
sd = df.groupby("rid", sort=False)[F.FEATURES].agg(lambda s: s.std())
tiny = (sd > 0) & (sd <= 1e-9)
print("prod-path Series.std: (race,feature) with 0<sd<=1e-9:", int(tiny.values.sum()), "races:", int(tiny.any(axis=1).sum()), "of", len(sd), "by feature:", tiny.sum()[tiny.sum() > 0].to_dict())
te = df[df.date >= "20190601"].rid.unique(); print("  in test period races:", int(tiny.loc[tiny.index.isin(te)].any(axis=1).sum()))
# 一部の馬だけ確定オッズが無いレース
R = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= "20261113"]
part = 0; full = 0; pd_dates = []; fd = []
for r in R:
    if F.surface_of(r) == "障害": continue
    od = r.get("odds_final") or {}
    run = [x for x in r["runners"] if x.get("pos_text") not in ("取消", "除外")]
    miss = [x for x in run if (od.get(str(x["no"]), {}) or {}).get("win") is None]
    if miss and len(miss) < len(run): part += 1; pd_dates.append(r["date"])
    elif miss: full += 1; fd.append(r["date"])
print("flat races: all odds missing", full, (min(fd), max(fd)) if fd else None, "in test period(>=20190601):", sum(d >= "20190601" for d in fd), "| partially missing", part, (min(pd_dates), max(pd_dates)) if pd_dates else None, "in test:", sum(d >= "20190601" for d in pd_dates))
# 履歴から外れる件数（平地＋障害、取消・除外）と、騎手名が空の件数
n = sum(1 for r in R for x in r["runners"] if x.get("pos_text") in ("取消", "除外")); print("rows skipped by add_history (<=20261113):", n)
# 取消・除外の馬がいる検証対象レース数
W = pd.read_pickle("/tmp/research/wf_races.pkl"); BY = {r["id"]: r for r in R}
print("test races with a scratched horse:", sum(any(x.get("pos_text") in ("取消", "除外") for x in BY[i]["runners"]) for i in W.rid), "of", len(W))
# n（頭数）に取消・除外が入っているか
g = df.groupby("rid").agg(n=("n", "first"), k=("no", "size")); print("races where n != runners kept:", int((g.n != g.k).sum()))
