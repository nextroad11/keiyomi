import pickle, numpy as np, pandas as pd, base64, itertools, sys
SEED=20261208
def boot(b,pts=None,n=2000):
    d=b.groupby("date").agg(c=("ret","size") if pts is None else (pts,"sum"),r=("ret","sum")); rng=np.random.default_rng(SEED); c,r=d.c.values*100,d.r.values
    return np.round(np.percentile([r[i].sum()/c[i].sum() for i in (rng.integers(0,len(d),len(d)) for _ in range(n))],[2.5,97.5]),3)
T=pd.read_pickle("/tmp/audit/tri_bets_fix.pkl"); roi=lambda x:x.ret.sum()/(len(x)*100)
rr=T.groupby("rid").ret.sum(); fr=T.groupby("fold").apply(roi)
print("B FIXED: bets",len(T),"races",len(rr),"hit races",int((rr>0).sum()),"ROI",round(roi(T),4),"CI",boot(T),"folds",fr.round(2).to_dict(),"F1-6",round(roi(T[T.fold.isin(['F1','F2','F3','F4','F5','F6'])]),4))
Fm=pd.read_pickle("/tmp/audit/form_fix.pkl"); r2=lambda b:b.ret.sum()/b.pts.sum()/100
print("C FIXED: all races",len(Fm),"ROI",round(r2(Fm),4),boot(Fm,"pts"))
for th in (0.9,1.0,1.1):
    s=Fm[Fm.mev>=th]; fr=s.groupby("fold").apply(r2); print("  mev>=",th,"races",len(s),round(len(s)/len(Fm),3),"hit",round((s.ret>0).mean(),4),"ROI",round(r2(s),4),boot(s,"pts"),"folds>1",int((fr>1).sum()),fr.round(2).to_dict())
# sample verification of 200 trio bets (100 hits + 100 misses) using idx from the exact reproduction
R={r["id"]:r for r in pickle.load(open("/tmp/ten/races.pkl","rb"))}; EX=pickle.load(open("/tmp/ten/ex.pkl","rb"))
B=pd.read_pickle("/tmp/audit/wf_bets_orig.pkl"); rng=np.random.default_rng(7)
S=pd.concat([B[B.ret>0].sample(100,random_state=1),B[B.ret==0].sample(100,random_state=2)]); bad=0; oddbad=0
for _,b in S.iterrows():
    v=EX[b.rid]; nos=v["nos"]; C=list(itertools.combinations(range(len(nos)),3)); combo={nos[i] for i in C[b.idx]}
    trio=np.frombuffer(base64.b64decode(v["trio"]),dtype="<u4")/10
    if abs(trio[b.idx]-b.odds)>1e-9: oddbad+=1
    pays=R[b.rid]["pay"]["3連複"]; exp=0
    for e in pays:
        if {int(x) for x in e["combo"].split("-")}==combo: exp=e["yen"]
    # also check against finishing positions
    top3={x["no"] for x in R[b.rid]["runners"] if x.get("pos") in (1,2,3)}
    if exp!=b.ret or ((combo==top3)!=(b.ret>0)): bad+=1
print("sample 200 (100 hit/100 miss): mismatches",bad,"odds mismatches",oddbad)
# all bets: full check
bad=0
for rid,g in B.groupby("rid"):
    v=EX[rid]; nos=v["nos"]; C=list(itertools.combinations(range(len(nos)),3)); top3={x["no"] for x in R[rid]["runners"] if x.get("pos") in (1,2,3)}
    for i,ret in zip(g.idx,g.ret):
        if (({nos[k] for k in C[i]}==top3)!=(ret>0)): bad+=1
print("all 32876 bets: hit flag vs finishing order mismatches",bad)
# trio market overround by fold (data-source consistency) on a sample
import collections
W=pd.read_pickle("/tmp/research/wf_races.pkl"); ov=collections.defaultdict(list); zero=collections.defaultdict(list)
for f,rid in W.sample(4000,random_state=3)[["fold","rid"]].values:
    v=EX.get(rid)
    if v is None: continue
    t=np.frombuffer(base64.b64decode(v["trio"]),dtype="<u4")/10; ok=t>0
    if ok.any(): ov[f].append((1/t[ok]).sum()); zero[f].append(1-ok.mean())
print("trio sum(1/odds) by fold",{f:round(float(np.mean(x)),3) for f,x in sorted(ov.items())}); print("share zero-odds combos",{f:round(float(np.mean(x)),4) for f,x in sorted(zero.items())})
