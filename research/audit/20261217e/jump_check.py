import pickle, collections, sys
sys.path.insert(0, "/home/claude/rs/model")
import features as F
R = pickle.load(open("/tmp/ten/races.pkl", "rb"))
isj = lambda r: "障害" in (r.get("name") or "") or "ジャンプ" in (r.get("name") or "") or "障害" in (r.get("cls") or "") or "障" in (r.get("course_detail") or "")
c = collections.defaultdict(collections.Counter)
for r in R:
    c[r["date"][:4]][(r.get("surface"), F.surface_of(r), isj(r))] += 1
for y in sorted(c): print(y, dict(c[y]))
ex = [r for r in R if isj(r) and F.surface_of(r) != "障害"]
print("障害らしいのに surface_of が障害でない", len(ex))
for r in ex[:40]: print(r["id"], r.get("name"), r.get("surface"), r.get("course_detail"), r.get("distance"), r.get("cls"), r.get("age"), len(r["runners"]), bool(r.get("odds_final")))
pickle.dump([r["id"] for r in ex], open("/tmp/audit9/jump_as_flat.pkl", "wb"))
import inspect; print(inspect.getsource(F.surface_of))
# 距離の大きい「芝」レース
big = [r for r in R if F.surface_of(r) != "障害" and str(r.get("distance") or "0").isdigit() and int(r["distance"]) >= 2750]
print("平地扱いで距離2750m以上", collections.Counter((r.get("name"), r.get("distance")) for r in big).most_common(40))
