import pickle, collections as C, base64, numpy as np, pandas as pd, sys, math, json
sys.path.insert(0,"/home/claude/rs/model"); import features as F
R=pickle.load(open("/tmp/ten/races.pkl","rb")); BY={r["id"]:r for r in R}
EX=pickle.load(open("/tmp/ten/ex.pkl","rb"))
T=pd.read_pickle("/tmp/research/tri_points_bets.pkl"); print(len(T), T.v.value_counts().to_dict())
W=pd.read_pickle("/tmp/research/wf_races.pkl")
def norm(s): return tuple(int(x) for x in s.replace(" ","").split("-"))
OFF={}
def official(rid):
    if rid not in OFF:
        o={}
        for e in (BY[rid].get("pay") or {}).get("3連単", []): o[norm(e["combo"])]=o.get(norm(e["combo"]),0)+e["yen"]
        OFF[rid]=o
    return OFF[rid]
def from_finish(rid):
    f=sorted((x["pos"],x["no"]) for x in BY[rid]["runners"] if x.get("pos") is not None); top=[p for p in f if p[0]<=3]
    return tuple(no for _,no in top) if len(top)==3 and [p[0] for p in top]==[1,2,3] else None
ARR={}
def odds_lookup(rid, c):
    if rid not in ARR:
        v=EX[rid]; ARR[rid]=(np.frombuffer(base64.b64decode(v["tri"]),dtype="<u4"), {no:i for i,no in enumerate(v["nos"])}, len(v["nos"]))
    arr,pos,n=ARR[rid]; a,b,cc=(pos[h] for h in c); b2=b-(b>a); c2=cc-(cc>a)-(cc>b); return arr[a*(n-1)*(n-2)+b2*(n-2)+c2]/10
# full check on all 1,015,881 bets
combos=[norm(c) for c in T.combo]; rids=T.rid.values
want=np.array([official(r).get(c,0) for r,c in zip(rids,combos)]); print("all variants: mismatch vs official", int((want!=T.ret.values).sum()), "hits", int((want>0).sum()))
T["ret2"]=want
P=T[T.v.str.startswith("本番")].copy(); print("=== B production ===", len(P))
pc=[norm(c) for c in P.combo]
ob=sum(abs(odds_lookup(r,c)-o)>1e-6 for r,c,o in zip(P.rid.values,pc,P.odds.values)); print("odds != ex.pkl:", ob)
fb=0; sc=0; dnf=0
for r,c,w in zip(P.rid.values,pc,P.ret2.values):
    ff=from_finish(r)
    if ff is not None and len(official(r))==1: fb+= (ff==c)!=(w>0)
    rr={y["no"]:y for y in BY[r]["runners"]}
    sc+=any(rr[h].get("pos_text") in ("取消","除外") for h in c); dnf+=any(rr[h].get("pos_text") in ("中止","失格") for h in c)
print("mismatch vs finishing order:", fb, "bets incl scratched:", sc, "incl DNF:", dnf)
P["ev"]=P.p*P.odds; print("dup:", P.duplicated(["rid","combo"]).sum(), "rule viol:", int(((P.ev<1-1e-12)|(P.p<0.01)).sum()), "max bets/race:", P.groupby("rid").size().max())
# cap check: production bets should be the top-5 by p of the uncapped variant
U=T[T.v=="同じ条件で上限なし"]; top5=U.sort_values(["rid","p"],ascending=[True,False]).groupby("rid").head(5)
print("prod == top5 of uncapped:", set(zip(P.rid,P.combo))==set(zip(top5.rid,top5.combo)), len(top5))
def boot(b, n=10000, seed=1, key="date"):
    d=b.groupby(key).agg(c=("ret2","size"), r=("ret2","sum")); rng=np.random.default_rng(seed); c=d.c.values*100.; r=d.r.values.astype(float)
    ix=rng.integers(0,len(d),(n,len(d))); s=r[ix].sum(1)/c[ix].sum(1); return np.percentile(s,[2.5,97.5]).round(4), len(d), (s>1).mean()
def rep(b,name):
    fr=b.groupby("fold").apply(lambda x: x.ret2.sum()/(len(x)*100)); s=np.sort(b.ret2.values)[::-1]; rr=b.groupby("rid").ret2.sum()
    print(f"{name}: bets {len(b)} hits {(b.ret2>0).sum()} races {b.rid.nunique()} hit races {(rr>0).sum()} ROI {b.ret2.sum()/(len(b)*100):.4f} CI {boot(b)} folds>1 {(fr>1).sum()}/{len(fr)} top3除く {(s.sum()-s[:3].sum())/(len(b)*100):.4f} top1 pay {s[0]} top1%share {s[:max(1,len(b)//100)].sum()/s.sum():.3f}")
    print("   fold:", fr.round(3).to_dict(), b.groupby("fold").size().to_dict(), "hits/fold", b[b.ret2>0].groupby("fold").size().to_dict())
rep(P,"本番"); rep(P[P.fold.isin(["F1","F2","F3","F4","F5","F6"])],"本番 F1-F6"); rep(P[P.fold.isin(["F1","F2","F3","F4","F5","F6","F7"])],"本番 F1-F7")
for v in ("同じ条件で上限なし","確率0.5%以上に下げて20点まで","期待値を見ずに確率の高い順5点"): rep(T[T.v==v], v)
# scope count: independent
import itertools
flat=[r for r in R if F.surface_of(r)!="障害" and "20190601"<=r["date"]<="20261113"]
n_scope=0; why=C.Counter()
for r in flat:
    v=EX.get(r["id"])
    if v is None: why["ex無し"]+=1; continue
    if not (r.get("pay") or {}).get("3連単"): why["払戻無し"]+=1; continue
    n_scope+=1
print("flat races", len(flat), "scope (ex & pay):", n_scope, dict(why), "races with any variant bet:", T.rid.nunique(), "races in 期待値を見ずに5点:", T[T.v=="期待値を見ずに確率の高い順5点"].rid.nunique())
# the 181 trio-zero races: are tri odds valid?
Wd=W[W.status=="データ不足"]; z=C.Counter(); ratio=[]
for rid in Wd.rid:
    v=EX.get(rid)
    if v is None: continue
    tri=np.frombuffer(base64.b64decode(v["tri"]),dtype="<u4"); z[("tri>0 frac>0.9", (tri>0).mean()>0.9)]+=1
    for c,y in official(rid).items(): ratio.append(y/100/odds_lookup(rid,c) if odds_lookup(rid,c)>0 else np.nan)
print("データ不足 races tri odds:", dict(z), "winner pay/odds ratio median", np.nanmedian(ratio), "n off >1%", int((abs(np.array(ratio)-1)>0.01).sum()), "nan", int(np.isnan(ratio).sum()), "; prod bets in these races:", P.rid.isin(Wd.rid).sum())
# payout/odds on prod hits
h=P[P.ret2>0]; rt=np.array([w/100/o for w,o in zip(h.ret2,h.odds)]); print("prod hits pay/odds: n off>1%:", int((abs(rt-1)>0.01).sum()), "min", rt.min(), "max", rt.max())
# no-pay races
np_=[r for r in R if not r.get("pay")]; print("no-pay races:", len(np_), C.Counter((F.surface_of(r), r["date"][:4]) for r in np_))
print("flat test-span with <3 finishers:", sum(1 for r in flat if sum(x.get("pos") is not None for x in r["runners"])<3))
print("no odds_final races:", C.Counter((F.surface_of(r)!="障害", r["date"][:6]) for r in R if not r.get("odds_final")).most_common(8))
print("flat races in train span 20170301-20190531 without odds_final:", sum(1 for r in R if F.surface_of(r)!="障害" and "20170301"<=r["date"]<="20190531" and not r.get("odds_final")), "of", sum(1 for r in R if F.surface_of(r)!="障害" and "20170301"<=r["date"]<="20190531"))
print("ex coverage by year (flat):", sorted(C.Counter(r["date"][:4] for r in R if F.surface_of(r)!="障害" and r["id"] in EX).items()), "total flat by year", sorted(C.Counter(r["date"][:4] for r in R if F.surface_of(r)!="障害").items()))
