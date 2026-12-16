import pickle, collections as C, base64, numpy as np, pandas as pd, sys
sys.path.insert(0,"/home/claude/rs/model"); import features as F
EX=pickle.load(open("/tmp/ten/ex.pkl","rb"))
print(type(EX), len(EX)); k0=next(iter(EX)); print(type(k0), {k:(type(v).__name__, (len(v) if hasattr(v,'__len__') else v)) for k,v in EX[k0].items()})
R=pickle.load(open("/tmp/ten/races.pkl","rb")); BY={r["id"]:r for r in R}
W=pd.read_pickle("/tmp/research/wf_races.pkl"); B=pd.read_pickle("/tmp/research/wf_bets.pkl")
print(W.columns.tolist(), len(W), W.status.value_counts().to_dict()); print(B.columns.tolist(), len(B))
print(W.groupby("fold").status.value_counts().unstack().fillna(0).astype(int))
DF=pd.read_pickle("/tmp/research/feat2_20250531_20261113.pkl")[["rid","no","date","pos","odds","surface"]]
G={rid:set(int(x) for x in g.no) for rid,g in DF.groupby("rid",sort=False)}
# relation of EX nos with runners
st=C.Counter(); miss_types=C.Counter(); extra=C.Counter(); zero_stats=C.Counter()
cause=C.Counter()
flat=[r for r in R if F.surface_of(r)!="障害" and "20190601"<=r["date"]<="20261113"]
print("flat races in test span", len(flat), "in W", len(W), "in feature frame", sum(1 for r in flat if r["id"] in G))
notinW=[r for r in flat if r["id"] not in set(W.rid)]
print("flat test-span races not in W:", len(notinW), C.Counter((bool(r.get("odds_final")), bool(r.get("pay")), r["id"] in EX) for r in notinW))
print(" by year", sorted(C.Counter(r["date"][:4] for r in notinW).items()))
Wd=W[W.status=="データ不足"]
for rid in Wd.rid:
    r=BY[rid]; v=EX.get(rid); g=G.get(rid)
    if v is None: cause["3連単/3連複オッズ(ex.pkl)が無い"]+=1; continue
    if "3連単" not in (r.get("pay") or {}) or not r["pay"].get("3連複"): cause["払戻なし"]+=1; continue
    nos=v["nos"]; n=len(nos); tri=np.frombuffer(base64.b64decode(v["tri"]),dtype="<u4")
    if len(tri)!=n*(n-1)*(n-2): cause["3連単オッズの長さ不一致"]+=1; continue
    if g-set(nos): cause["特徴量にいる馬がオッズ表にいない"]+=1; continue
    trio=np.frombuffer(base64.b64decode(v["trio"]),dtype="<u4")
    if (trio>0).sum()==0: cause["3連複オッズが全部0"]+=1; continue
    if len(trio)!=n*(n-1)*(n-2)//6: cause["3連複長さ不一致"]+=1; continue
    cause["その他"]+=1
print("データ不足 cause:", dict(cause), "計", len(Wd))
print("データ不足 by fold/year:", Wd.groupby("fold").size().to_dict(), C.Counter(d[:6] for d in Wd.date).most_common(12))
# among データ不足: field sizes, scratches
print("データ不足: has scratch", C.Counter(bool([x for x in BY[rid]["runners"] if x.get("pos_text") in ("取消","除外")]) for rid in Wd.rid))
# 1e-6 horses: in nos but not in g, for scored races
Wo=W[W.status!="データ不足"]
who=C.Counter(); nrace=0; zero_trio=C.Counter(); nz=C.Counter()
for rid in Wo.rid:
    r=BY[rid]; v=EX[rid]; g=G[rid]; nos=v["nos"]; m=[no for no in nos if no not in g]
    if not m: continue
    nrace+=1; rr={x["no"]:x for x in r["runners"]}
    trio=np.frombuffer(base64.b64decode(v["trio"]),dtype="<u4"); 
    import itertools
    Cc=list(itertools.combinations(range(len(nos)),3)); pos={no:i for i,no in enumerate(nos)}
    for no in m:
        x=rr.get(no); who[(x.get("pos_text") if x else "出走表に無い", (x.get("pos") is None) if x else None)]+=1
        i=pos[no]; idx=[j for j,c in enumerate(Cc) if i in c]; nzc=(trio[idx]>0).sum()
        nz["オッズ>0の組あり" if nzc else "全組オッズ0"]+=1
print("scored races with 1e-6 horses:", nrace, "of", len(Wo)); print("who:", dict(who)); print("their trio odds:", dict(nz))
# nos vs runners in general
c=C.Counter()
for rid in Wo.rid:
    r=BY[rid]; v=EX[rid]; c[(len(v["nos"])==len(r["runners"]), set(v["nos"])==set(x["no"] for x in r["runners"]))]+=1
print("nos == all runners incl scratched?", dict(c))
# bets containing 1e-6 horse or scratched / DNF
sc=0; dnf=0; dnfret=0
for x in B.itertuples():
    r=BY[x.rid]; rr={y["no"]:y for y in r["runners"]}; hs=[int(h) for h in x.combo.split("-")]
    if any(rr[h].get("pos_text") in ("取消","除外") for h in hs): sc+=1
    if any(rr[h].get("pos_text") in ("中止","失格") for h in hs): dnf+=1; dnfret+=x.ret
print("bets with scratched:", sc, "with DNF:", dnf, "ret", dnfret)
# race-level: scored races with scratch / DNF
print("scored races with 取消:", sum(any(x.get("pos_text")=="取消" for x in BY[rid]["runners"]) for rid in Wo.rid),
      "除外:", sum(any(x.get("pos_text")=="除外" for x in BY[rid]["runners"]) for rid in Wo.rid),
      "中止/失格:", sum(any(x.get("pos_text") in("中止","失格") for x in BY[rid]["runners"]) for rid in Wo.rid))
