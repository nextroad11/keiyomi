import pickle, collections
R = pickle.load(open("/tmp/audit4/raw_races.pkl", "rb")); E = pickle.load(open("/tmp/audit4/raw_exo.pkl", "rb"))
rs = list(R.values()); c = collections.Counter()
nr = sum(len(r["runners"]) for r in rs); print("レース", len(rs), "出走", nr, "期間", min(r["date"] for r in rs), max(r["date"] for r in rs))
c["払戻なし"] = sum(1 for r in rs if not r.get("pay")); c["障害(surface)"] = sum(1 for r in rs if r.get("surface") == "障害")
c["障害(名前等を含む判定)"] = sum(1 for r in rs if r.get("surface") == "障害" or "障害" in (r.get("name") or "") or "ジャンプ" in (r.get("name") or "") or "障害" in (r.get("course_detail") or ""))
c["平地・払戻あり・3連系オッズなし"] = sum(1 for r in rs if r.get("pay") and r.get("surface") != "障害" and r["id"] not in E)
c["確定単勝なし"] = sum(1 for r in rs if not r.get("odds_final"))
c["exotic にあるが results に無い"] = sum(1 for k in E if k not in R)
for k in ("pos", "time", "f3", "corner", "body", "hid", "jockey", "trainer", "weight"):
    v = sum(1 for r in rs for x in r["runners"] if x.get(k) in (None, "")); c["欠け " + k] = f"{v} ({v/nr:.2%})"
print(dict(c)); print("着順なしの内訳", collections.Counter(x.get("pos_text") for r in rs for x in r["runners"] if x.get("pos") is None))
print("pos_text の全種類", collections.Counter(x.get("pos_text") for r in rs for x in r["runners"]).most_common(12))
print("surface", collections.Counter(r.get("surface") for r in rs)); print("cls", collections.Counter(r.get("cls") for r in rs).most_common(20))
import re
g = collections.Counter()
for r in rs:
    nm = (r.get("name") or "") + "|" + (r.get("cls") or "") + "|" + (r.get("rule") or "")
    if re.search(r"[GＧ][1-3ⅠⅡⅢI]|Jpn|重賞", nm): g["グレード表記らしきものあり"] += 1
print(g); print("レースのキー", sorted(rs[1000].keys())); print("例", {k: v for k, v in rs[20000].items() if k not in ("runners", "odds_final", "corners", "laps")}); print(rs[20000]["runners"][0]); print(list(rs[20000]["odds_final"].items())[:2])
print("pay の券種", collections.Counter(k for r in rs for k in (r.get("pay") or {})))
print("3連複の払戻が複数", sum(1 for r in rs if len((r.get("pay") or {}).get("3連複", [])) > 1), "3連単が複数", sum(1 for r in rs if len((r.get("pay") or {}).get("3連単", [])) > 1))
print("払戻あるが3連複なし", sum(1 for r in rs if r.get("pay") and not r["pay"].get("3連複")), "3連単なし", sum(1 for r in rs if r.get("pay") and not r["pay"].get("3連単")))
print("単勝オッズ 0以下", sum(1 for r in rs for o in (r.get("odds_final") or {}).values() if not o.get("win") or o["win"] <= 0))
# 取消・除外 と odds_final の対応
a = collections.Counter()
for r in rs:
    of = r.get("odds_final") or {}
    if not of: continue
    for x in r["runners"]:
        a[(x.get("pos_text") if x.get("pos") is None else "着順あり", str(x["no"]) in of)] += 1
print("（着順の状態, 確定単勝オッズの有無）", dict(a))
v = E[rs[20000]["id"]]; print("ex キー", {k: (v[k] if k in ("nos", "n_tri", "n_trio") else len(v[k])) for k in v})
