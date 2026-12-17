# 実データ：着順から自前で作った「当たりの3連単・3連複」が、公式の払戻の組と一致するか（同着レース全部）。
import pickle, itertools, collections, numpy as np
RAW = pickle.load(open("/tmp/audit9/raw_pay.pkl", "rb"))
def win3(run):
    fin = [(no, pos) for no, pos, _ in run if pos is not None]; vals = sorted({p for _, p in fin}); use = []; c = 0
    for v in vals:
        g = [no for no, p in fin if p == v]; use.append(g); c += len(g)
        if c >= 3: break
    return {tuple(itertools.chain.from_iterable(cb))[:3] for cb in itertools.product(*[itertools.permutations(g) for g in use])}
st = collections.Counter(); bad = []
for rid, r in RAW.items():
    pos = [p for _, p, _ in r["run"] if p is not None and p <= 3]
    tied = len(pos) != len(set(pos)) or len(pos) > 3
    if not r["pay"].get("3連単"): continue
    off_t = {tuple(int(x) for x in c.replace(" ", "").split("-")) for c, _ in r["pay"]["3連単"]}; off_f = {tuple(sorted(int(x) for x in c.replace(" ", "").split("-"))) for c, _ in r["pay"].get("3連複", [])}
    mine = win3(r["run"]); mine = {q for q in mine if len(q) == 3}
    if tied or len(off_t) > 1:
        typ = "".join(str(p) for p in sorted(pos)); st[typ] += 1
        if mine != off_t or {tuple(sorted(q)) for q in mine} != off_f: bad.append((rid, typ, sorted(mine), sorted(off_t), sorted(off_f)))
    else:
        st["同着なし"] += 1
        if mine != off_t: bad.append((rid, "x", sorted(mine), sorted(off_t)))
print("着順の型ごとのレース数", dict(st)); print("公式の払戻の組と合わないレース", len(bad)); print(bad[:10])
