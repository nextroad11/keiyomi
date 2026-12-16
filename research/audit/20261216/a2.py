import pickle, collections, numpy as np, pandas as pd, base64, itertools
pd.set_option("display.width",250)
R = pickle.load(open("/tmp/ten/races.pkl","rb")); byid={r["id"]:r for r in R}
pt=collections.Counter()
for r in R:
    od=r.get("odds_final") or {}
    for x in r["runners"]:
        if x.get("pos") is None:
            o=od.get(str(x.get("no")),{}) if od else {}
            pt[(x.get("pos_text"), o.get("win") is not None)]+=1
print("pos_text for pos None x has_win_odds:", pt.most_common(20))
# any pos_text among pos not None that are unusual (降着 etc.)
pt2=collections.Counter(x.get("pos_text") if not str(x.get("pos_text")).isdigit() else "digit" for r in R for x in r["runners"] if x.get("pos") is not None)
print("pos_text for pos notnull:", pt2.most_common(10))
B=pd.read_pickle("/tmp/research/wf_bets.pkl"); W=pd.read_pickle("/tmp/research/wf_races.pkl")
print(B.dtypes); print(len(B), B.rid.nunique()); print(W.status.value_counts()); print(W.groupby(["fold","status"]).size().unstack())
print("stake", len(B)*100, "ret", B.ret.sum(), "ROI", B.ret.sum()/(len(B)*100))
def roi(b): return b.ret.sum()/(len(b)*100) if len(b) else float('nan')
for lab,m in [("ev>=1",B.ev>=1),("ev>=1.1",B.ev>=1.1),("1.0-1.25",B.ev<1.25),("ev>=1.25",B.ev>=1.25),("ev>=1.5",B.ev>=1.5)]:
    b=B[m]; fr=b.groupby("fold").apply(roi)
    print(lab, "bets",len(b),"races",b.rid.nunique(), "share of all test races", round(b.rid.nunique()/len(W),3), "share of usable", round(b.rid.nunique()/(W.status!="データ不足").sum(),3),"ROI",round(roi(b),4),"hits",(b.ret>0).sum(),"folds>1:",int((fr>1).sum()), fr.round(3).to_dict())
print(B.groupby("fold").agg(n=("ret","size"),races=("rid","nunique"),hits=("ret",lambda x:(x>0).sum()),ret=("ret","sum")))
print("min ev,p,odds",B.ev.min(),B.p.min(),B.odds.min())
# date ranges per fold
print(B.groupby("fold").date.agg(["min","max"]))
# verify ret vs payouts
bad=0; multi=0; over=0
for rid,g in B.groupby("rid"):
    r=byid[rid]; pf=r["pay"]["3連複"]
    if len(pf)!=1: multi+=1
    s=g.ret.sum()
    if s not in (0,pf[0]["yen"]): bad+=1
    if (g.ret>0).sum()>1: over+=1
print("races w/ ret not in {0,payout}:",bad,"multi-payout races in bets:",multi,"races with >1 winning bet:",over)
# hit bet: odds*100 vs payout
h=B[B.ret>0]; d=(h.odds*100-h.ret)
print("hit bets odds*100 - ret: describe", d.describe().round(2).to_dict(), "exact match share", (d.abs()<10.01).mean())
# duplicates of (rid, odds, p)
print("dup bets", B.duplicated(["rid","odds","p"]).sum())
