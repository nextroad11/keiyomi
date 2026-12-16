import pickle, collections, numpy as np, pandas as pd, json, sys
pd.set_option("display.width",250)
R = pickle.load(open("/tmp/ten/races.pkl","rb")); byid={r["id"]:r for r in R}
EX = pickle.load(open("/tmp/ten/ex.pkl","rb"))
def dnf(r):
    od=r.get("odds_final") or {}
    return sum(1 for x in r["runners"] if x.get("pos") is None and (od.get(str(x.get("no")),{}) or {}).get("win") is not None)
D={r["id"]:dnf(r) for r in R}
# max market win prob of a DNF horse
def dnfp(r):
    od=r.get("odds_final") or {}
    inv={str(x["no"]):1/od[str(x["no"])]["win"] for x in r["runners"] if (od.get(str(x.get("no")),{}) or {}).get("win")}
    s=sum(inv.values())
    return sum(inv[str(x["no"])]/s for x in r["runners"] if x.get("pos") is None and str(x["no"]) in inv)
B=pd.read_pickle("/tmp/research/wf_bets.pkl"); W=pd.read_pickle("/tmp/research/wf_races.pkl")
B["dnf"]=B.rid.map(D)>0; W["dnf"]=W.rid.map(D)>0
print("test races with DNF horse:",W.dnf.sum(),"of",len(W), round(W.dnf.mean(),4)); print(W.groupby(["dnf","status"]).size().unstack())
def roi(b): return b.ret.sum()/(len(b)*100) if len(b) else np.nan
for lab,m in [("ev>=1",B.ev>=1),("ev>=1.1",B.ev>=1.1),("1.0-1.25",B.ev<1.25),("ev>=1.25",B.ev>=1.25),("ev>=1.5",B.ev>=1.5)]:
    b=B[m]
    print(lab,"| all: n",len(b),"ROI",round(roi(b),4),"| DNF races: n",int(b.dnf.sum()),"races",b[b.dnf].rid.nunique(),"hits",int((b[b.dnf].ret>0).sum()),"ROI",round(roi(b[b.dnf]),3),"| non-DNF: n",int((~b.dnf).sum()),"races",b[~b.dnf].rid.nunique(),"hits",int((b[~b.dnf].ret>0).sum()),"ROI",round(roi(b[~b.dnf]),4))
# bets per race in dnf vs not
print("bets/race dnf",B[B.dnf].groupby("rid").size().mean(),"non",B[~B.dnf].groupby("rid").size().mean())
# does any bet in DNF races include the DNF horse? need combos - not stored. 
W["dnfp"]=[dnfp(byid[r]) if d else 0 for r,d in zip(W.rid,W.dnf)]
print("DNF races: market win prob of DNF horses describe",W[W.dnf].dnfp.describe().round(3).to_dict())
# EX nos vs runners
c=collections.Counter()
for rid in W.rid:
    r=byid[rid]; v=EX.get(rid)
    if v is None: c["noEX"]+=1; continue
    od=r.get("odds_final") or {}
    withodds={x["no"] for x in r["runners"] if (od.get(str(x["no"]),{}) or {}).get("win") is not None}
    fin={x["no"] for x in r["runners"] if x.get("pos") is not None}
    nos=set(v["nos"]); allno={x["no"] for x in r["runners"]}
    c[("nos==withodds",nos==withodds)]+=1; c[("nos==finishers",nos==fin)]+=1; c[("nos==allrunners",nos==allno)]+=1
print(c)
# why データ不足
c=collections.Counter()
for rid in W[W.status=="データ不足"].rid:
    r=byid[rid]; v=EX.get(rid)
    if v is None: c["no EX odds"]+=1
    elif "3連単" not in r["pay"]: c["no payout"]+=1
    elif len(r["pay"]["3連単"])>1 or len(r["pay"].get("3連複",[]))>1: c["dead heat/multi payout"]+=1
    else: c["other"]+=1
print("データ不足 reasons",c)
# races in test window in races.pkl but not in feature frame (W)
FO=[("F1","20190601","20200531"),("F2","20200601","20210531"),("F3","20210601","20220531"),("F4","20220601","20230531"),("F5","20230601","20240531"),("F6","20240601","20250531"),("F7","20250601","20260531"),("F8","20260601","20261113")]
ws=set(W.rid); c=collections.Counter()
for r in R:
    if "20190601"<=r["date"]<="20261113" and r["id"] not in ws:
        nm=(r.get("name") or "")+(r.get("course_detail") or "")
        c["jump" if "障害" in nm or "ジャンプ" in nm else ("no odds_final" if not r.get("odds_final") else "other")]+=1
print("test-window races absent from W:",c, "in W:",len(ws))
