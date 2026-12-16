import pickle, collections as C, base64, numpy as np, pandas as pd, itertools, sys, math
sys.path.insert(0,"/home/claude/rs/model"); import features as F
R=pickle.load(open("/tmp/ten/races.pkl","rb")); BY={r["id"]:r for r in R}
EX=pickle.load(open("/tmp/ten/ex.pkl","rb"))
B=pd.read_pickle("/tmp/research/wf_bets.pkl"); W=pd.read_pickle("/tmp/research/wf_races.pkl")
def norm(s): return [int(x) for x in s.replace(" ","").replace("→","-").replace("－","-").split("-")]
def official(rid, kind):
    out={}
    for e in (BY[rid].get("pay") or {}).get(kind, []):
        c=norm(e["combo"]); k=tuple(sorted(c)) if kind=="3連複" else tuple(c); out[k]=out.get(k,0)+e["yen"]
    return out
def from_finish(rid):
    """着順から自分で当たりを作る（同着なし・3頭完走のときだけ）"""
    f=[(x["pos"],x["no"]) for x in BY[rid]["runners"] if x.get("pos") is not None]
    f.sort(); top=[p for p in f if p[0]<=3]
    if len(top)==3 and [p[0] for p in top]==[1,2,3]: return tuple(no for _,no in top)
    return None
def boot(b, n=10000, seed=1):
    d=b.groupby("date").agg(c=("ret","size"), r=("ret","sum")); rng=np.random.default_rng(seed); c=d.c.values*100.; r=d.r.values.astype(float)
    ix=rng.integers(0,len(d),(n,len(d))); s=r[ix].sum(1)/c[ix].sum(1); return np.percentile(s,[2.5,97.5]), len(d)
def odds_lookup(rid, combo, kind):
    v=EX[rid]; nos=v["nos"]; pos={no:i for i,no in enumerate(nos)}; n=len(nos)
    if kind=="3連複":
        arr=np.frombuffer(base64.b64decode(v["trio"]),dtype="<u4"); a,b,c=sorted(pos[h] for h in combo)
        # index of combination (a<b<c) in lexicographic order
        idx=sum(math.comb(n-1-i,2) for i in range(a)) + sum(n-1-j for j in range(a+1,b)) + (c-b-1)
    else:
        arr=np.frombuffer(base64.b64decode(v["tri"]),dtype="<u4"); a,b,c=(pos[h] for h in combo)
        b2=b-(b>a); rest=[x for x in range(n) if x not in (a,b)]; idx=a*(n-1)*(n-2)+b2*(n-2)+rest.index(c)
    return arr[idx]/10
print("=== A: 3連複 ===")
print("dup bets:", B.duplicated(["rid","combo"]).sum(), "rule viol:", int(((B.ev<1-1e-12)|(B.p<0.01)|(B.odds<10)).sum()), "ev!=p*odds:", int((abs(B.ev-B.p*B.odds)>1e-9).sum()))
print("bets dates", B.date.min(), B.date.max(), "bets/fold consistent with date:", )
bad=0; hit=0; badfin=0; oddsbad=0; ret2=[]; payvsodds=[]
for x in B.itertuples():
    c=tuple(sorted(norm(x.combo))); assert len(set(c))==3
    off=official(x.rid,"3連複"); want=off.get(c,0); ret2.append(want); bad+= want!=x.ret; hit+= want>0
    ff=from_finish(x.rid)
    if ff is not None and len(off)==1: badfin += (tuple(sorted(ff))==c) != (want>0)
    o=odds_lookup(x.rid,c,"3連複"); oddsbad += abs(o-x.odds)>1e-6
    if want>0: payvsodds.append(want/100/x.odds)
B["ret2"]=ret2
print("mismatch vs official:", bad, "mismatch vs finishing order:", badfin, "odds field != ex.pkl final odds:", oddsbad)
print("hit payout / (odds*100): min/median/max", np.min(payvsodds), np.median(payvsodds), np.max(payvsodds), "n not within 1%:", int((abs(np.array(payvsodds)-1)>0.01).sum()))
def rep(b, name):
    (lo,hi),nd=boot(b); fr=b.groupby("fold").apply(lambda x: x.ret2.sum()/(len(x)*100))
    s=np.sort(b.ret2.values)[::-1]
    print(f"{name}: bets {len(b)} hits {(b.ret2>0).sum()} races {b.rid.nunique()} days {nd} ROI {b.ret2.sum()/(len(b)*100):.4f} CI10000 [{lo:.4f},{hi:.4f}] folds>1: {(fr>1).sum()}/{len(fr)}  top3除く {(s.sum()-s[:3].sum())/(len(b)*100):.4f}")
    print("   fold ROI:", fr.round(3).to_dict(), "bets/fold:", b.groupby("fold").size().to_dict())
B["ret_orig"]=B.ret; 
for seed in (1,2,3):
    d=B.groupby("date").agg(c=("ret","size"), r=("ret","sum")); rng=np.random.default_rng(seed); c=d.c.values*100.; r=d.r.values.astype(float)
    ix=rng.integers(0,len(d),(10000,len(d))); s=r[ix].sum(1)/c[ix].sum(1); print(" seed",seed, np.percentile(s,[2.5,97.5]).round(4), "P(ROI>1)=", (s>1).mean())
rep(B,"EV>=1"); rep(B[B.ev>=1.1],"EV>=1.1"); rep(B[B.fold.isin(["F1","F2","F3","F4","F5","F6"])],"EV>=1 F1-F6"); rep(B[B.ev>=1.25],"EV>=1.25")
# race-cluster & week-cluster bootstrap
def boot_key(b,key,n=5000,seed=5):
    d=b.groupby(key).agg(c=("ret2","size"), r=("ret2","sum")); rng=np.random.default_rng(seed); c=d.c.values*100.; r=d.r.values.astype(float)
    ix=rng.integers(0,len(d),(n,len(d))); s=r[ix].sum(1)/c[ix].sum(1); return np.percentile(s,[2.5,97.5]).round(4), len(d)
B["week"]=pd.to_datetime(B.date).dt.strftime("%G%V"); B["month"]=B.date.str[:6]
print("cluster by race:", boot_key(B,"rid"), "week:", boot_key(B,"week"), "month:", boot_key(B,"month"))
# dead heat, DNF
dh=W[W.deadheat==True]; print("deadheat races in W:", len(dh), "bets in them:", B.rid.isin(dh.rid).sum(), "hits:", int((B[B.rid.isin(dh.rid)].ret2>0).sum()))
print("W: races", len(W), "status", W.status.value_counts().to_dict(), "days with bets", B.date.nunique(), "mean daily stake", len(B)*100/B.date.nunique())
# D
d=B.groupby("date").agg(c=("ret2","size"), r=("ret2","sum")); d["stake"]=d.c*100; d["roi"]=d.r/d.stake
print("=== D ===  days", len(d), "span years", (pd.to_datetime(B.date.max())-pd.to_datetime(B.date.min())).days/365.25, "days/yr", len(d)/((pd.to_datetime("20261113")-pd.to_datetime("20190601")).days/365.25))
print("sd of daily ROI (unweighted):", d.roi.std(), "mean daily ROI:", d.roi.mean(), "median", d.roi.median(), "skew", d.roi.skew(), "kurt", d.roi.kurt())
mst=d.stake.mean(); z=(d.r-d.stake)/mst; print("sd of daily profit / mean stake:", z.std(), " sd of (r - ROI*stake)/mean stake:", ((d.r-(d.r.sum()/d.stake.sum())*d.stake)/mst).std())
for name,sd in (("unweighted roi sd",d.roi.std()),("ratio-estimator sd",((d.r-(d.r.sum()/d.stake.sum())*d.stake)/mst).std()),("1.27",1.27)):
    print(name, "half-width 52/104/208:", [round(1.96*sd/math.sqrt(k),3) for k in (52,104,208)], "days for 80% power two-sided at 105/110/120:", [round(((1.96+0.8416)*sd/e)**2) for e in (.05,.10,.20)], "one-sided:", [round(((1.645+0.8416)*sd/e)**2) for e in (.05,.10,.20)])
print("1.96*1.27/sqrt(52)=",1.96*1.27/math.sqrt(52), " true ROI for 80% power at 52d:", 1+(1.96+0.8416)*1.27/math.sqrt(52))
s=np.sort(B.ret2.values)[::-1]; k=int(round(len(B)*0.01)); print("top1% bets:", k, "share of returns:", s[:k].sum()/s.sum(), " (k=235:", s[:235].sum()/s.sum(), ") top3:", s[:3].sum()/s.sum())
dd=np.sort(d.r.values)[::-1]; print("top 1% days (8) share:", dd[:8].sum()/dd.sum(), "days with zero return:", (d.r==0).mean())
# autocorrelation of daily profit, and empirical 52-day block distribution
pr=(d.r-d.stake).values; print("lag1 autocorr daily profit:", np.corrcoef(pr[:-1],pr[1:])[0,1], "lag1 autocorr roi:", np.corrcoef(d.roi.values[:-1],d.roi.values[1:])[0,1])
rng=np.random.default_rng(7); ix=rng.integers(0,len(d),(20000,52)); rs=d.r.values[ix].sum(1)/d.stake.values[ix].sum(1); tot=d.r.sum()/d.stake.sum()
print("bootstrap 52-day ROI: 2.5/50/97.5 pct:", np.percentile(rs,[2.5,50,97.5]).round(3), "sd", rs.std(), "overall", tot)
# simulated coverage of normal CI (mean of daily ROI +-1.96 sd/sqrt(n)) & ratio CI for n=52 when truth = overall
for n in (52,104,208,787):
    ix=rng.integers(0,len(d),(20000,n)); rr=d.r.values[ix]; ss=d.stake.values[ix]; est=rr.sum(1)/ss.sum(1)
    resid=(rr-est[:,None]*ss)/ss.mean(1,keepdims=True); se=resid.std(1,ddof=1)/math.sqrt(n)
    lo=est-1.96*se; hi=est+1.96*se; print(f" n={n}: normal-CI coverage of true {tot:.3f}: {((lo<=tot)&(hi>=tot)).mean():.3f}; miss below(true>hi) {(hi<tot).mean():.3f} miss above(true<lo) {(lo>tot).mean():.3f}; mean half-width {1.96*se.mean():.3f}")
# power sim: scale returns so true ROI = 1.05,1.10,1.20 ; test: lower bound of normal CI > 1
for target,n in ((1.05,5076),(1.10,1269),(1.20,317),(1.49,52)):
    sc=target/tot; ix=rng.integers(0,len(d),(4000,n)); rr=d.r.values[ix]*sc; ss=d.stake.values[ix]; est=rr.sum(1)/ss.sum(1)
    resid=(rr-est[:,None]*ss)/ss.mean(1,keepdims=True); se=resid.std(1,ddof=1)/math.sqrt(n); print(f" power sim true {target} n={n}: P(lower>1)={(est-1.96*se>1).mean():.3f}  sd used implied {np.sqrt(n)*est.std():.3f}")
B.to_pickle("/tmp/audit2/B.pkl")
