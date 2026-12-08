import pandas as pd, numpy as np
b = pd.read_pickle("bets.pkl"); r = pd.read_pickle("races.pkl")
b = b.sort_values(["date", "rid"])
def stats(x):
    if not len(x): return {}
    cost = len(x) * 100; ret = x.ret.sum(); s = np.sort(x.ret.values)[::-1]
    per = x.groupby("rid").agg(c=("ret", "size"), r=("ret", "sum"), d=("date", "first")).sort_values("d")
    pnl = (per.r - per.c * 100).cumsum().values; dd = float((np.maximum.accumulate(np.r_[0, pnl]) - np.r_[0, pnl]).max())
    lose = (per.r == 0).values; m = c = 0
    for v in lose:
        c = c + 1 if v else 0; m = max(m, c)
    rng = np.random.default_rng(1); rr = per.r.values; cc = per.c.values * 100
    bs = [rr[i].sum() / cc[i].sum() for i in (rng.integers(0, len(rr), len(rr)) for _ in range(2000))]
    return dict(races=len(per), pts=len(x), hits=int((x.ret > 0).sum()), roi=ret / cost, roi_ex3=(ret - s[:3].sum()) / cost,
                lo=np.percentile(bs, 2.5), hi=np.percentile(bs, 97.5), dd=dd, streak=m, profit=ret - cost)
rows = {f: stats(b[b.fold == f]) for f in sorted(b.fold.unique())}
rows["F1-F6計"] = stats(b[b.fold <= "F6"])
t = pd.DataFrame(rows).T; pd.set_option("display.width", 250); print(t.round(3))
# skip reasons
print(r.groupby("fold").status.value_counts(normalize=True).unstack().round(3))
print(r.groupby("fold").size())
U = b[b.fold <= "F6"]
for k, f in (("surface", None), ("venue", None)):
    print(pd.DataFrame({v: stats(g) for v, g in U.groupby(k)}).T[["races", "hits", "roi", "roi_ex3", "lo", "hi"]].round(3))
U = U.assign(dist=pd.cut(U.distance, [0, 1400, 1800, 2200, 4000], labels=["〜1400", "1401〜1800", "1801〜2200", "2201〜"]),
             ob=pd.cut(U.odds, [10, 30, 100, 300, 1e6], labels=["10〜30倍", "30〜100倍", "100〜300倍", "300倍〜"]),
             yr=U.date.str[:4], cl=U.cls.map(lambda c: "新馬・未勝利" if ("新馬" in c or "未勝利" in c) else ("1〜3勝" if any(k in c for k in ("1勝", "2勝", "3勝")) else "オープン・重賞")))
for k in ("dist", "ob", "yr", "cl"):
    print(pd.DataFrame({v: stats(g) for v, g in U.groupby(k)}).T[["races", "pts", "hits", "roi", "roi_ex3", "lo", "hi"]].round(3))
