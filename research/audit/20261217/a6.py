import pickle, collections as C, numpy as np, pandas as pd, sys
sys.path.insert(0,"/home/claude/rs/model"); import features as F
R=pickle.load(open("/tmp/ten/races.pkl","rb")); BY={r["id"]:r for r in R}
W=pd.read_pickle("/tmp/research/wf_races.pkl"); Wd=set(W[W.status=="データ不足"].rid)
sub=W[(W.date>="20190601")&(W.date<="20190831")]
print("2019-06..08 races:", len(sub), "データ不足:", len(Wd), "days in span:", sub.date.nunique(), "days with any データ不足:", sub[sub.rid.isin(Wd)].date.nunique(), "days where ALL races データ不足:", int(sub.groupby("date").apply(lambda x: x.rid.isin(Wd).all()).sum()))
print("last date with データ不足:", max(W[W.rid.isin(Wd)].date), "first:", min(W[W.rid.isin(Wd)].date))
def pay3(rid): 
    p=BY[rid]["pay"].get("3連複"); return p[0]["yen"] if p else np.nan
a=[pay3(r) for r in sub.rid if r in Wd]; b=[pay3(r) for r in sub.rid if r not in Wd]
print("median 3連複 payout: データ不足", np.median(a), "others same months", np.median(b), "; mean field size", np.mean([len(BY[r]["runners"]) for r in sub.rid if r in Wd]), np.mean([len(BY[r]["runners"]) for r in sub.rid if r not in Wd]))
print("by race number (データ不足):", sorted(C.Counter(BY[r].get("rno") for r in Wd).items()))
print("by venue:", C.Counter(BY[r].get("jcd") for r in Wd).most_common(), "all:", C.Counter(BY[r].get("jcd") for r in sub.rid).most_common())
# scratched horses appended to history as a "run"
n=sum(1 for r in R for x in r["runners"] if x.get("pos_text") in ("取消","除外") and x.get("hid") and F.surface_of(r)!="障害"); print("scratched entries that enter horse history as a past run:", n)
# 除外 vs 取消 in test span flat
fl=[r for r in R if F.surface_of(r)!="障害" and "20190601"<=r["date"]<="20261113"]
print("test-span flat races:", len(fl), "with 取消:", sum(any(x.get("pos_text")=="取消" for x in r["runners"]) for r in fl), "with 除外:", sum(any(x.get("pos_text")=="除外" for x in r["runners"]) for r in fl), "with 中止/失格:", sum(any(x.get("pos_text") in ("中止","失格") for x in r["runners"]) for r in fl))
B=pd.read_pickle("/tmp/audit2/B.pkl")
ex_r={r["id"] for r in fl if any(x.get("pos_text")=="除外" for x in r["runners"])}; to_r={r["id"] for r in fl if any(x.get("pos_text")=="取消" for x in r["runners"])}; dn={r["id"] for r in fl if any(x.get("pos_text") in ("中止","失格") for x in r["runners"])}
for nm,s in (("除外のいたレース",ex_r),("取消のいたレース",to_r),("中止・失格のいたレース",dn),("どれも無いレース",set(B.rid)-ex_r-to_r-dn)):
    b=B[B.rid.isin(s)]; print(nm, "bets", len(b), "races", b.rid.nunique(), "hits", int((b.ret2>0).sum()), "ROI", round(b.ret2.sum()/max(1,len(b))/100,3), "bets/race", round(len(b)/max(1,b.rid.nunique()),2))
