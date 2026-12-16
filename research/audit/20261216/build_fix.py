# audit: same as feats.build but keep horses that started (have final win odds) even if they did not finish
import sys, pickle, pathlib, time, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model")
import features as F
OUT = pathlib.Path("/tmp/audit/feat"); OUT.mkdir(exist_ok=True)
races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= "20261113"]
for a1, b1 in [("20190531","20200531"),("20200531","20210531"),("20210531","20220531"),("20220531","20230531"),("20230531","20240531"),("20240531","20250531"),("20250531","20260531"),("20250531","20261113")]:
    p = OUT / f"feat_{a1}_{b1}.pkl"
    if p.exists(): continue
    t = time.time()
    rs = [r for r in races if r["date"] <= b1]
    df = F.finalize(F.add_history(F.add_figures(F.runners_frame(rs), a1)))
    df = df[(df.surface != "障害") & df.odds.notna()].copy().reset_index(drop=True)
    inv = 1 / df.odds; df["p_mkt"] = inv / inv.groupby(df.rid).transform("sum"); df["logp_mkt"] = np.log(df.p_mkt)
    df.to_pickle(p); print(a1, b1, len(df), int(df.pos.isna().sum()), f"{time.time()-t:.0f}s", flush=True)
