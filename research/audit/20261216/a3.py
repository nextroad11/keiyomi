import pickle, collections, numpy as np, pandas as pd, json, sys
pd.set_option("display.width",250)
sys.path.insert(0,"/home/claude/rs/model")
R = pickle.load(open("/tmp/ten/races.pkl","rb")); byid={r["id"]:r for r in R}
def boot(b, n=2000, seed=20261208, pts=None):
    if pts is None: d=b.groupby("date").agg(c=("ret","size"),r=("ret","sum"))
    else: d=b.groupby("date").agg(c=(pts,"sum"),r=("ret","sum"))
    rng=np.random.default_rng(seed); c,r=d.c.values*100,d.r.values
    s=[r[i].sum()/c[i].sum() for i in (rng.integers(0,len(d),len(d)) for _ in range(n))]
    return np.round(np.percentile(s,[2.5,97.5]),4), len(d)
def roi(b): return b.ret.sum()/(len(b)*100)
B=pd.read_pickle("/tmp/research/wf_bets.pkl")
six=B.fold.isin(["F1","F2","F3","F4","F5","F6"])
for lab,m in [("A ev>=1 all8",B.ev>=1),("A ev>=1.1 all8",B.ev>=1.1),("A 1.0-1.25 all8",B.ev<1.25),("A ev>=1 F1-6",six),("A ev>=1.1 F1-6",six&(B.ev>=1.1)),("A ev>=1.1 F1-5",B.fold.isin(["F1","F2","F3","F4","F5"])&(B.ev>=1.1)),("A ev 1.0-1.1 all8",B.ev<1.1),("A ev1.1-1.25 all8",(B.ev>=1.1)&(B.ev<1.25)), ("A ev>=1.25 F1-6", six&(B.ev>=1.25))]:
    b=B[m]; s=np.sort(b.ret.values)[::-1]
    print(lab,"n",len(b),"ROI",round(roi(b),4),"CI",*boot(b),"excl top3",round((b.ret.sum()-s[:3].sum())/(len(b)*100),4),"excl top10",round((b.ret.sum()-s[:10].sum())/(len(b)*100),4),"hits",(b.ret>0).sum(),"max pay",s[0])
# different seed sanity
print("seed check ev>=1.1", [boot(B[B.ev>=1.1],seed=s)[0].tolist() for s in (1,2,3)])
# calibration: sum p vs hits
for lab,m in [("ev>=1",B.ev>=1),("ev>=1.1",B.ev>=1.1),("ev>=1.25",B.ev>=1.25)]:
    b=B[m]; print(lab,"sum p (expected hits)",round(b.p.sum(),1),"actual hits",(b.ret>0).sum(),"mean ev claimed",round(b.ev.mean(),3),"realized",round(roi(b),3))
# B
T=pd.read_pickle("/tmp/research/tri_points_bets.pkl"); M=json.load(open("/tmp/research/tri_points_meta.json"))
print(T.dtypes.to_dict(), len(T)); N=sum(M["nraces"].values()); print("N",N)
for vn,b in T.groupby("v",sort=False):
    rr=b.groupby("rid").ret.sum(); fr=b.groupby("fold").apply(roi)
    print(vn,"| bets",len(b),"races",len(rr),round(len(rr)/N,3),"avg pts",round(len(b)/len(rr),2),"hit races",int((rr>0).sum()),"race hit rate",round((rr>0).mean(),4),"per-point hit",round((b.ret>0).mean(),4),"ROI",round(roi(b),4),"CI",boot(b)[0], "folds",fr.round(2).to_dict() if vn.startswith("本番") else "")
b=T[T.v.str.startswith("本番")]
bad=0;multi=0
for rid,g in b.groupby("rid"):
    pf=byid[rid]["pay"]["3連単"]
    if len(pf)!=1: multi+=1
    if g.ret.sum() not in (0,pf[0]["yen"]): bad+=1
    if (g.ret>0).sum()>1: bad+=1
h=b[b.ret>0]
print("B bad",bad,"multi",multi,"hit odds*100==ret share",((h.odds*100-h.ret).abs()<10.01).mean(), "min p",b.p.min(),"min ev",(b.p*b.odds).min(), "max per race",b.groupby("rid").size().max())
print("B F1-6 ROI",roi(b[b.fold.isin(["F1","F2","F3","F4","F5","F6"])]),"calib sum p",b.p.sum(),"hits",(b.ret>0).sum())
