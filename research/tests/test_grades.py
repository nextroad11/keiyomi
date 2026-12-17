"""レースの格（research/grades.py）のテスト（第3回指示書 第6項）。/tmp/ten/grades_table.json・grades.json・races.pkl を使う。
 1 公式の一覧（JRAの競馬場・データの期間内）の全行が、結果データのちょうど1レースに合う。年・格ごとの件数が公式と同じ
 2 1着馬は鍵に使っていない：結果データの1着馬の名前を全部消しても、格の割り当ては同じ
 3 確認用：合ったレースの1着馬が一覧の1着馬と食い違わない（名前の切れは前方一致で許す）
 4 障害（名前で判定。2026年4月から surface が芝・ダートになっている分も含む）、地方交流（Jpn）、2歳の不明が区別されている
 5 個別の確認：2018年 JBC 3競走は Jpn1、2024年 安田記念は G1、赤富士ステークスには格が付かない"""
import json, pickle, copy, sys, pathlib, tempfile, collections, io, contextlib
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "research"))
import grades
g = json.load(open("/tmp/ten/grades.json")); o, u = g["official_per_year"], g["ours_per_year"]
bad = [(y, k) for y in o for k in set(o[y]) | set(u.get(y, {})) if k not in ("障害", "2歳OP不明") and o[y].get(k, 0) != u.get(y, {}).get(k, 0)]
assert not bad and not g["unmatched_table"] and g["stats"].get("一覧の1行に2レース以上が合った", 0) == 0, (bad, g["unmatched_table"][:3])
races = pickle.load(open("/tmp/ten/races.pkl", "rb")); r2 = copy.deepcopy(races)
for r in r2:
    for x in r["runners"]: x["name"] = "消した"
tmp = pathlib.Path(tempfile.mkdtemp()); pickle.dump(r2, open(tmp / "r.pkl", "wb"))
src = (ROOT / "research" / "grades.py").read_text().replace('"/tmp/ten/races.pkl"', repr(str(tmp / "r.pkl")))
mod = {"__name__": "g2", "__file__": str(ROOT / "research" / "grades.py")}; exec(compile(src, "g2", "exec"), mod)
with contextlib.redirect_stdout(io.StringIO()): mod["match"]("/tmp/ten/grades_table.json", str(tmp / "g.json"))
g2 = json.load(open(tmp / "g.json"))
assert {k: v["grade"] for k, v in g2["grades"].items()} == {k: v["grade"] for k, v in g["grades"].items()}
assert not g["winner_mismatch"], g["winner_mismatch"][:3]
c = collections.Counter(v["grade"] for v in g["grades"].values())
assert c["障害"] == sum(1 for r in races if "障害" in (r.get("age") or "")) and c["Jpn1"] == 3 and c["2歳OP不明"] > 0
G = g["grades"]
assert all(G[r["id"]]["grade"] == "Jpn1" for r in races if r["date"] == "20181104" and "JBC" in (r.get("name") or ""))
assert [G[r["id"]]["grade"] for r in races if r["date"] == "20240602" and r.get("name") == "安田記念"] == ["G1"]
assert all(r["id"] not in G for r in races if r.get("name") == "赤富士ステークス")
print(f"合格：公式の一覧 {sum(sum(v.values()) for v in o.values())}行がすべて1対1で合い、年・格ごとの件数も同じ。1着馬を消しても割り当ては同じ。格ごと {dict(c)}")
