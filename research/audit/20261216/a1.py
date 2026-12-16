import pickle, collections, numpy as np, pandas as pd
R = pickle.load(open("/tmp/ten/races.pkl","rb"))
print("races", len(R), "dates", min(r["date"] for r in R), max(r["date"] for r in R))
print("race keys", sorted(R[0].keys()))
print("runner keys", sorted(R[0]["runners"][0].keys()))
print("pay keys", collections.Counter(k for r in R for k in (r.get("pay") or {})))
c=collections.Counter()
for r in R:
    p=r.get("pay") or {}
    c[("n3t",len(p.get("3連単",[])))]+=1; c[("n3f",len(p.get("3連複",[])))]+=1
print(sorted(c.items()))
print("pay entry keys", collections.Counter(tuple(sorted(e.keys())) for r in R for e in (r.get("pay") or {}).get("3連複",[])))
# pos types
pc=collections.Counter()
for r in R:
    for x in r["runners"]:
        p=x.get("pos"); pc[type(p).__name__ if not isinstance(p,int) else "int"]+=1
print("pos types",pc)
sv=collections.Counter()
for r in R:
    for x in r["runners"]:
        p=x.get("pos")
        if not isinstance(p,int): sv[repr(p)]+=1
print("non-int pos values",sv.most_common(10))
# runner with pos None: do they have odds_final win? time? 
c2=collections.Counter()
for r in R:
    od=r.get("odds_final") or {}
    for x in r["runners"]:
        if x.get("pos") is None:
            o=od.get(str(x.get("no")),{}) if od else {}
            c2[(o.get("win") is not None, x.get("time") is not None, x.get("pop") is not None, x.get("no") is not None)]+=1
print("pos None: (has win odds, has time, has pop, has no)",c2)
print("races without odds_final", sum(1 for r in R if not r.get("odds_final")))
print("odds_final entry keys", collections.Counter(tuple(sorted(v.keys())) for r in R[:2000] for v in (r.get("odds_final") or {}).values()).most_common(5))
print("other race-level keys sample types", {k:type(v).__name__ for k,v in R[-1].items()})
EX = pickle.load(open("/tmp/ten/ex.pkl","rb"))
print("EX", len(EX), "keys", sorted(next(iter(EX.values())).keys()))
ids={r["id"] for r in R}
print("EX ids in races", sum(1 for k in EX if k in ids))
d={r["id"]:r["date"] for r in R}
ys=collections.Counter(d[k][:4] for k in EX if k in d); print("EX by year",sorted(ys.items()))
print("races by year",sorted(collections.Counter(r["date"][:4] for r in R).items()))
