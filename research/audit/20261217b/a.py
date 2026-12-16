import sys, pickle, collections, glob, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model")
import features as F
R = pickle.load(open("/tmp/ten/races.pkl", "rb"))
c = collections.Counter(); tot = 0
for lim in ("20261113", "99999999"):
    c = collections.Counter()
    for r in R:
        if r["date"] > lim: continue
        surf = F.surface_of(r); od = r.get("odds_final") or {}
        for x in r["runners"]:
            pt = x.get("pos_text"); pos = x.get("pos"); o = (od.get(str(x["no"]), {}) or {}).get("win")
            has_o = o is not None and o == o
            sc = pt in ("取消", "除外")
            c["rows"] += 1
            c[("jump" if surf == "障害" else "flat", "scr" if sc else ("posNone:" + str(pt) if pos is None else "ran"), "odds" if has_o else "noodds")] += 1
            if sc and pos is not None: c["scr_with_pos"] += 1
            if has_o and o <= 1: c["odds<=1"] += 1
            if sc and not x.get("hid"): c["scr_nohid"] += 1
            if x.get("no") is None: c["no_None"] += 1
    print("LIMIT", lim)
    for k, v in sorted(c.items(), key=str): print("  ", k, v)
# 2c: within-race std in (0,1e-9]
for f in sorted(glob.glob("/tmp/research/feat3_*.pkl")):
    df = pd.read_pickle(f)
    df["runs_log"] = np.log1p(df["runs"]); df["female"] = (df["sex"] == "牝").astype(float)
    tiny_rows = 0; tiny_races = set(); zero = 0; dif = 0; nonconst = 0
    for col in F.FEATURES:
        g = df.groupby("rid")[col]; sd = g.transform("std"); mu = g.transform("mean")
        m = (sd > 0) & (sd <= 1e-9)
        tiny_rows += int(m.sum()); tiny_races |= set(df.rid[m])
        if m.any():
            old = ((df[col] - mu) / sd.replace(0, np.nan)).fillna(0).clip(-4, 4)
            dif += int((old[m] != df["z_" + col][m]).sum())
            # 旧ルールの値がレース内で一定か（一定なら確率に影響なし）
            nonconst += int((old[m].groupby(df.rid[m]).nunique() > 1).sum())
            # 値自体がレース内で全頭同じか（欠けを除く）
            nonconst += int((df[col][m].groupby(df.rid[m]).nunique() > 1).sum())
        # 現ファイルの z が新ルールと一致するか
        new = ((df[col] - mu) / sd.where(sd > 1e-9)).fillna(0).clip(-4, 4)
        zero += int((np.abs(new - df["z_" + col]) > 1e-12).sum())
    print(f.split("/")[-1], "rows", len(df), "races", df.rid.nunique(), "| (feature,row) with 0<sd<=1e-9:", tiny_rows, "races:", len(tiny_races),
          "| old-rule z differs:", dif, "| non-constant-in-race cases:", nonconst, "| file z != new rule:", zero,
          "| pos NaN rows:", int(df.pos.isna().sum()), "ptxt of posNaN:", df.ptxt[df.pos.isna()].value_counts(dropna=False).to_dict(),
          "| odds<=1:", int((df.odds <= 1).sum()))
    del df
