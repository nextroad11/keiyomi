import sys, numpy as np, pandas as pd
sys.path.insert(0,"/home/claude/keiyomi/model"); sys.path.insert(0,"/home/claude/keiyomi/research")
import pl, prod
from walkforward import FOLDS, SEED
from trackbias import race_ll
B=pd.read_pickle("/tmp/research/tb3_priors.pkl")
base=["logp_mkt"]+prod.Z; add=base+["tb2_front","tb2_inner"]; out=[]
for name,a0,a1,b0,b1 in FOLDS[:6]:
    df=pd.read_pickle(f"/tmp/research/feat_{a1}_{b1}.pkl"); d=df.merge(B,on="rid",how="left"); d.index=df.index
    fr=d["front"].fillna(0.5).clip(0,1)-0.5; nor=(d["no"]-1)/(d["n"]-1).clip(lower=1)-0.5
    df["tb2_front"]=(fr*d.bF.fillna(0)*10).fillna(0); df["tb2_inner"]=(nor*d.bI.fillna(0)*10).fillna(0)
    tr=df[(df.date>=a0)&(df.date<=a1)]; te=df[(df.date>=b0)&(df.date<=b1)]
    Wb=pl.fit(pl.pack(tr,base),l2=3,stages=3); Wa=pl.fit(pl.pack(tr,add),l2=3,stages=3)
    Pb,Pa=pl.pack(te,base),pl.pack(te,add); dl=race_ll(Wa,Pa)-race_ll(Wb,Pb)
    g=te.groupby("rid",sort=False).agg(date=("date","first"),surface=("surface","first")).reindex(Pb["rids"])
    out.append(pd.DataFrame({"d":dl,"date":g.date.values,"surface":g.surface.values,"rid":Pb["rids"]}))
X=pd.concat(out); X["rno"]=X.rid.str[-2:].astype(int)
def ci(x):
    dd=x.groupby("date").d.agg(["sum","size"]); rng=np.random.default_rng(SEED); s,c=dd["sum"].values,dd["size"].values
    bs=[s[i].sum()/c[i].sum() for i in (rng.integers(0,len(dd),len(dd)) for _ in range(2000))]; return np.percentile(bs,[2.5,97.5])
print("全体 6年", round(X.d.mean(),5), ci(X).round(5), len(X))
for lab,m in (("1〜4R",X.rno<=4),("5〜8R",(X.rno>=5)&(X.rno<=8)),("9〜12R",X.rno>=9)): print(lab, round(X[m].d.mean(),5), ci(X[m]).round(5))
for s,g in X.groupby("surface"): print(s, round(g.d.mean(),5), ci(g).round(5))
X.to_pickle("/tmp/research/tb3_perrace.pkl")
