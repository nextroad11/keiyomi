import pickle, numpy as np, pandas as pd, json
pd.set_option("display.width",250)
SEED=20261208
def bt(b,n=2000):
    d=b.groupby("date").agg(c=("pts","sum"),r=("ret","sum")); rng=np.random.default_rng(SEED); c,r=d.c.values*100,d.r.values
    return np.round(np.percentile([r[i].sum()/c[i].sum() for i in (rng.integers(0,len(d),len(d)) for _ in range(n))],[2.5,97.5]),3)
roi=lambda b: b.ret.sum()/b.pts.sum()/100
B=pd.read_pickle("/tmp/research/tri_form.pkl"); N=21821
print(B.groupby("c").agg(n=("rid","size"),races=("rid","nunique"),pts=("pts","mean"),minpts=("pts","min")).assign(share=lambda x:x.n/N))
for cn,b in B.groupby("c",sort=False):
    print(cn,"all",round(roi(b),3),bt(b))
    for th in (0.9,1.0,1.1):
        s=b[b.mev>=th]; fr=s.groupby("fold").apply(roi); t=np.sort(s.ret.values)[::-1]
        print("   mev>=",th,"races",len(s),f"{len(s)/N:.3f}","hit",round((s.ret>0).mean(),4),"ROI",round(roi(s),4),bt(s),"folds>1",int((fr>1).sum()),fr.round(2).to_dict(),"excl top3",round((s.ret.sum()-t[:3].sum())/s.pts.sum()/100,3),"F1-6",round(roi(s[s.fold.isin(['F1','F2','F3','F4','F5','F6'])]),3))
b=B[B.c=="割に合う馬でフォーメーション24点"]
print("mev describe",b.mev.describe().round(3).to_dict())
# calibration of mev: bins
b=b.assign(bin=pd.cut(b.mev,[0,.8,.9,1.0,1.1,1.2,9]))
print(b.groupby("bin").apply(lambda x: pd.Series(dict(n=len(x),mev=x.mev.mean(),roi=roi(x)))).round(3))
# form2
B2=pd.read_pickle("/tmp/research/tri_form2.pkl"); NR=json.load(open("/tmp/research/tri_form2_n.json"))
DEV=["F1","F2","F3","F4","F5"]; nd=sum(NR[f] for f in DEV); nt=sum(NR[f] for f in ["F6","F7","F8"])
for cn,b in B2.groupby("c",sort=False):
    dev,te=b[b.fold.isin(DEV)],b[~b.fold.isin(DEV)]
    print(cn,"n",len(b),"races share",round(len(b)/sum(NR.values()),3))
    for th in (0.9,0.95,1.0,1.05,1.1,1.15,1.2):
        print("    th",th,"dev n",(dev.mev>=th).sum(),"elig",(dev.mev>=th).sum()>=0.05*nd,"dev ROI",round(roi(dev[dev.mev>=th]),3),"| test n",(te.mev>=th).sum(),"test ROI",round(roi(te[te.mev>=th]),3))
