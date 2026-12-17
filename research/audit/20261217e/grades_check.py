# 格の突き合わせの監査。開発者の grades.json（1着馬を鍵にした結果）を、1着馬を使わない突き合わせ（開催日・競馬場・レース名）と比べる。
import pickle, json, collections, unicodedata, re, sys
norm = lambda s: unicodedata.normalize("NFKC", s or "").replace(" ", "").replace("　", "")
R = pickle.load(open("/tmp/ten/races.pkl", "rb")); G = json.load(open("/tmp/ten/grades.json")); T = json.load(open("/tmp/ten/grades_table.json"))
gr = G["grades"]; byid = {r["id"]: r for r in R}
print("レース", len(R), "格のついたレース", len(gr), "stats", G["stats"])
# 年ごとの格の数（結果データ側）
by = collections.defaultdict(collections.Counter)
for rid, v in gr.items(): by[byid[rid]["date"][:4]][v["grade"]] += 1
for y in sorted(by): print(y, dict(sorted(by[y].items(), key=lambda kv: str(kv[0]))))
tot = collections.Counter(v["grade"] for v in gr.values()); print("合計", dict(tot))
# 表の年ごとの数（JRAの競馬場だけ）
JRA = {"札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"}
tb = collections.defaultdict(collections.Counter)
for t in T: tb[t["date"][:4]][(t["grade"] or "不明") + ("" if t["venue"] in JRA else "@地方")] += 1
for y in sorted(tb): print("表", y, dict(sorted(tb[y].items())))
# G1 の一覧（2018 と 2026 と 2016）
for y in ("2016", "2018", "2026"):
    print(y, "G1:", sorted((byid[rid]["date"], byid[rid].get("venue"), v["race"]) for rid, v in gr.items() if v["grade"] == "G1" and byid[rid]["date"][:4] == y))
# 障害が格付きになっていないか、クラス名
print("格つきレースの surface", collections.Counter(byid[rid].get("surface") for rid in gr), "cls", collections.Counter(byid[rid].get("cls") for rid in gr))
print("grade None", sum(1 for v in gr.values() if not v["grade"]))
# 1) 1着馬を使わない突き合わせ：開催日・競馬場・レース名（正規化、部分一致）
def nm(s):
    s = norm(s); s = re.sub(r"\(.*?\)", "", s); s = re.sub(r"第\d+回", "", s)
    return s.replace("ステークス", "S").replace("カップ", "C").replace("トロフィー", "T").replace("ハンデキャップ", "H")
tkey = collections.defaultdict(list)
for t in T: tkey[(t["date"], t["venue"])].append(t)
agree = dis = 0; dis_ex = []; onlyname = []; nowin_table = 0
unm = []
for r in R:
    cands = tkey.get((r["date"], norm(r.get("venue"))), [])
    name = nm(r.get("name"))
    byname = [t for t in cands if name and (nm(t["race"]) == name or nm(t["race"]) in name or name in nm(t["race"]))]
    if r["id"] in gr:
        if byname and any(t["race"] == gr[r["id"]]["race"] for t in byname): agree += 1
        else: dis += 1; dis_ex.append((r["date"], r.get("venue"), r.get("name"), gr[r["id"]]["race"], gr[r["id"]]["grade"], r.get("cls"), r.get("surface")))
    elif byname:
        onlyname.append((r["date"], r.get("venue"), r.get("name"), [(t["race"], t["grade"], t["winners"]) for t in byname], [x.get("name") for x in r["runners"] if x.get("pos") == 1], r.get("cls"), r.get("surface")))
print("1着馬で合ったレースのうち、レース名でも同じ行に合う", agree, "合わない", dis)
for x in dis_ex[:60]: print("  名前が合わない", x)
print("1着馬では合わなかったが、レース名では表にある（＝鍵に1着馬を使ったための取りこぼし）", len(onlyname))
for x in onlyname[:40]: print("  ", x)
# 2) 平地オープンで不明の90：全部の一覧と性質
uo = G["unmatched_open"]; print("平地オープンで不明", len(uo))
age = collections.Counter(); yy = collections.Counter()
for d, v, n in uo:
    r = next(x for x in R if x["date"] == d and x.get("venue") == v and x.get("name") == n)
    cond = " ".join(str(r.get(k)) for k in ("cond", "age", "cls", "class", "title") if r.get(k)); ages = collections.Counter((x.get("sexage") or "")[1:] for x in r["runners"])
    a = "2歳" if set(ages) == {"2"} else "3歳" if set(ages) == {"3"} else "古馬混合"
    age[a] += 1; yy[d[:4]] += 1
    cands = tkey.get((d, norm(v)), [])
    print("  ", d, v, n, a, "同じ日・場の表の行:", [(t["race"], t["grade"]) for t in cands], "1着", [x.get("name") for x in r["runners"] if x.get("pos") == 1])
print("年齢の内訳", dict(age), "年", dict(sorted(yy.items())))
# 3) 表にあって結果データに無い行
left = G["unmatched_table"]; print("表にあるが結果と合わない行", len(left), "競馬場", collections.Counter(k[1] for k in left))
print("  JRA の競馬場のもの", [k for k in left if k[1] in JRA])
# 4) 表の中で 1着馬の名前が無い行
print("1着馬なしの行", [(t["date"], t["venue"], t["race"], t["grade"]) for t in T if not t["winners"]])
# 5) 同じ（日・場・1着馬）に複数行
kc = collections.Counter((t["date"], t["venue"], w) for t in T for w in t["winners"]); print("同じ鍵に複数行", sum(1 for v in kc.values() if v > 1))
# 6) レース名に格の表記・クラスの語が入って class_level に効く例（格なしのとき）
print("レースの鍵の例", {k: (str(v)[:60]) for k, v in R[20000].items() if k != "runners"})
