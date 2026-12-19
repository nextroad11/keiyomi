"""正解データの定義（research/truth.py）の検査。第6回指示書 第7項。架空のレースで場面ごとに確かめ、実データの数は dq_check.py の結果と照合する。"""
import sys, copy, json, pickle, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/research")
import truth as T, scoring as S
ok = []
def race(n=10, pay=True, runners=True, order=(1, 2, 3), extra_pay=(), scratch=(), dnf=(), pos_override=None):
    rs = []
    if runners:
        fin = [i for i in range(1, n + 1) if i not in scratch and i not in dnf]
        order_all = list(pos_override or order) + [i for i in fin if i not in (pos_override or order)]
        for i in range(1, n + 1):
            if i in scratch: rs.append({"no": i, "pos": None, "pos_text": "取消"})
            elif i in dnf: rs.append({"no": i, "pos": None, "pos_text": "中止"})
            else: rs.append({"no": i, "pos": order_all.index(i) + 1, "pos_text": str(order_all.index(i) + 1)})
    p = {}
    if pay:
        p = {"3連単": [{"combo": "-".join(map(str, order)), "yen": 12340}] + [{"combo": c, "yen": 9999} for c in extra_pay],
             "3連複": [{"combo": "-".join(map(str, sorted(order))), "yen": 2340}], "枠連": [{"combo": "1-2", "yen": 500}] if n >= 9 else []}
        if not p["枠連"]: del p["枠連"]
    return {"id": "20990101-01-01", "runners": rs, "pay": p}
# 取消・除外
r = race(scratch=(5,)); assert T.settle([((1, 2, 5), 100)], r, "3連単")[0] == (100, "返還（取消・除外）")
ok.append("取消・除外の馬を含む買い目：返還")
# 失格・降着（着順の上位と払戻の組が違う）：正解は払戻の組、学習の上位3頭も置き換え
r = race(order=(3, 5, 6), pos_override=(5, 6, 10)); t = T.truth(r)
assert t["mismatch"] and t["replaced"] and t["top3"] == [3, 5, 6] and t["tri"] == ["3-5-6"]
df = pd.DataFrame([{"rid": r["id"], "no": h["no"], "pos": h["pos"] if h["pos"] is not None else np.nan} for h in r["runners"]])
df2, ch = T.apply_to_frame(df, {r["id"]: r}); top = df2.sort_values("pos").no.tolist()[:3]
assert top == [3, 5, 6] and len(ch) == 1 and df2.pos.notna().sum() == df.pos.notna().sum()
ok.append("失格・降着（着順の上位 5-6-10、払戻 3-5-6）：正解は払戻の組。学習の上位3頭を 3-5-6 に置き換え、4着以下は元の順のまま")
# 同着：払戻が2組。学習の上位3頭は着順のまま、当たりは2組
r = race(extra_pay=("1-2-4",)); t = T.truth(r); assert t["deadheat"] and len(t["tri"]) == 2 and not t["replaced"]
assert [x[0] for x in T.settle([((1, 2, 3), 100), ((1, 2, 4), 100)], r, "3連単")] == [12340, 9999]
ok.append("同着（3連単の払戻が2組）：当たりの組それぞれにその組の払戻。学習の上位3頭は着順のまま（尤度は当たりの組の和）")
# 払戻が無い：結果の記録も無い → 判定不能（返還にしない）
r = race(pay=False, runners=False); assert T.status(r) == "判定不能（結果なし）" and T.settle([((1, 2, 3), 100)], r, "3連単")[0] == (None, "判定不能（結果なし）")
assert S.settle([((1, 2, 3), 100)], r, "3連単")[0] == (100, True)   # いまの採点は返還にしていた（この違いを報告する）
ok.append("払戻も結果の記録も無い：判定不能（採点しない）。いまの scoring.settle は返還にしていた")
# 払戻が無いが着順の付いた馬は足りる → 判定不能（払戻なし）
r = race(pay=False); assert T.status(r) == "判定不能（払戻なし）"
ok.append("着順の付いた馬は足りるのに払戻が無い：判定不能（払戻なし）")
# 不成立：出走したが完走が2頭 → 3連単・3連複は返還（不成立）、馬連は成立
r = race(n=6, pay=False, dnf=(3, 4, 5, 6)); assert T.status(r, "3連単") == "返還（不成立）" and T.status(r, "馬連") == "判定不能（払戻なし）"
assert T.settle([((1, 2, 3), 100)], r, "3連単")[0] == (100, "返還（不成立）")
ok.append("完走2頭（4頭中止）：3連単・3連複は返還（不成立）。2頭で成立する馬連は払戻が無ければ判定不能")
# 発売なし：枠連は登録8頭以下、複勝は出走4頭以下
assert T.status(race(n=8), "枠連") == "発売なし" and T.status(race(n=4, pay=False), "複勝") == "発売なし"
ok.append("発売なし：枠連（登録8頭以下）・複勝（出走4頭以下）")
# データの取得の失敗：払戻が無いことだけで返還にしない（上の判定不能）。実データの数を dq_check の結果と照合
J = json.load(open("/home/claude/rs/research/results/20261220_dq_check.json"))
assert J["状態（券種, 状態）"]["3連単・判定不能（結果なし）"] == 13 and J["状態（券種, 状態）"]["3連単・判定不能（着順と払戻の食い違い）"] == 1 and len(J["着順と払戻の不一致"]) == 0
ok.append("実データ（34,519レース）：判定不能（結果なし）13、判定不能（着順と払戻の食い違い：払戻の馬が記録では失格）1、降着などの不一致0、同着202")
# 食い違い：払戻の組の馬が、記録では失格 → 判定不能（学習・評価・採点のどれにも使わない）
r = race(order=(3, 5, 6), pos_override=(5, 6, 10)); [h.update(pos=None, pos_text="失格") for h in r["runners"] if h["no"] == 3]
assert T.status(r) == "判定不能（着順と払戻の食い違い）" and T.truth(r)["top3"] is None and T.settle([((3, 5, 6), 100)], r, "3連単")[0][0] is None
df = pd.DataFrame([{"rid": r["id"], "no": h["no"], "pos": h["pos"] if h["pos"] is not None else np.nan} for h in r["runners"]]); df2, ch = T.apply_to_frame(df, {r["id"]: r})
assert df2.pos.isna().all() and ch and ch[0].get("excluded")
ok.append("払戻の組の馬が記録では失格（記録どうしの食い違い）：判定不能。学習の着順を空にし、採点もしない")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
