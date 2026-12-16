import pickle, collections as C
R=pickle.load(open("/tmp/ten/races.pkl","rb"))
print(len(R), type(R[0]), sorted(R[0].keys()))
print("runner keys", sorted(R[0]["runners"][0].keys()))
print("pay keys", C.Counter(k for r in R for k in (r.get("pay") or {})).most_common())
print("dates", min(r["date"] for r in R), max(r["date"] for r in R))
pt=C.Counter(); ptodds=C.Counter(); surf=C.Counter()
import sys
sys.path.insert(0,"/home/claude/rs/model"); import features as F
for r in R:
    s=F.surface_of(r); surf[s]+=1
    od=r.get("odds_final") or {}
    for x in r["runners"]:
        o=(od.get(str(x["no"]),{}) or {}).get("win") if x.get("no") is not None else None
        pt[(x.get("pos") is None, x.get("pos_text"))]+=1
        ptodds[(x.get("pos") is None, x.get("pos_text"), o is None, s=="障害")]+=1
print("surface",surf)
print("pos None/pos_text",pt)
for k,v in sorted(ptodds.items(), key=lambda z:-z[1]): print(k,v)
print("no odds_final races", sum(1 for r in R if not r.get("odds_final")), "no None", sum(1 for r in R for x in r["runners"] if x.get("no") is None))
print("pay structure sample types", {k:type(v).__name__ for k,v in R[0]["pay"].items()})
print("len3連複", C.Counter(len(r["pay"].get("3連複",[])) if r.get("pay") else -1 for r in R))
print("len3連単", C.Counter(len(r["pay"].get("3連単",[])) if r.get("pay") else -1 for r in R))
print("odds_final entry keys", C.Counter(k for r in R[:2000] for v in (r.get("odds_final") or {}).values() for k in v))
print("pop None by pos_text", C.Counter((x.get("pos_text"), x.get("pop") is None) for r in R for x in r["runners"] if x.get("pos") is None))
print("body None by pos_text", C.Counter((x.get("pos_text"), x.get("body") is None, x.get("body_diff") is None) for r in R for x in r["runners"] if x.get("pos") is None))
print("body None finishers", C.Counter((x.get("body") is None, x.get("body_diff") is None) for r in R for x in r["runners"] if x.get("pos") is not None))
print("pos_text for pos notna", C.Counter(x.get("pos_text") for r in R for x in r["runners"] if x.get("pos") is not None).most_common(10))
