"""正解データの点検（第6回指示書 第7項）：全レースを状態ごとに数え、いまの採点（scoring.settle）と新しい定義（truth.py）の違いを出す。"""
import sys, pickle, json, collections
sys.path.insert(0, "/home/claude/rs/research")
import truth as T, scoring as S
races = pickle.load(open("/tmp/ten/races.pkl", "rb"))
c = collections.Counter(); diff = collections.Counter(); mism = []; dh = collections.Counter(); scr = collections.Counter(); dq = []
for r in races:
    for kind in ("3連単", "3連複", "単勝", "複勝", "馬連", "ワイド", "馬単", "枠連"):
        c[(kind, T.status(r, kind))] += 1
    t = T.truth(r)
    if t["mismatch"]: mism.append({"rid": r["id"], "pay": t["tri"], "pos_top3": [h["no"] for h in T.finishers(r)[:3]]})
    if t["deadheat"]: dh["同着（3連系の払戻が複数）"] += 1
    for h in r.get("runners") or []:
        if h.get("pos") is None: scr[h.get("pos_text")] += 1
        if h.get("pos_text") == "失格": dq.append(r["id"])
    # いまの採点との違い：払戻が無いレースで、いまは返還、新しい定義では判定不能
    for kind in ("3連単", "3連複"):
        old = S.settle([((1, 2, 3), 100)], r, kind)[0]; new = T.settle([((1, 2, 3), 100)], r, kind)[0]
        if (old[1] is True) != (new[1].startswith("返還")) or (new[0] is None):
            diff[(kind, "いま：返還" if old[1] else "いま：払戻で採点", "新：" + new[1])] += 1
out = {"レース数": len(races), "状態（券種, 状態）": {f"{k[0]}・{k[1]}": v for k, v in sorted(c.items())},
       "着順と払戻の不一致": mism, "同着": dict(dh), "着順なしの理由": dict(scr), "失格の印があるレース": sorted(set(dq)),
       "いまの採点と新しい定義の違い（1-2-3 を100円で買った場合）": {" / ".join(k): v for k, v in diff.items()}}
print(json.dumps(out, ensure_ascii=False, indent=1))
json.dump(out, open("/home/claude/rs/research/results/20261220_dq_check.json", "w"), ensure_ascii=False, indent=1)
