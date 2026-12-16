"""グレード情報（第2回指示書 第2条2・第7条）。JRA 公式サイト「重賞競走・オープン特別競走レーティング」の月ごとのページ（封をして research-out/grades に置いた元データ）を読み、
レースごとの格（G1・G2・G3・L＝リステッド・OP＝表記なしのオープン特別）の表を作り、結果データのレースと突き合わせる。
突き合わせの鍵は「開催日・競馬場・1着馬の名前」。合わないものは埋めずに「不明」とし、件数を出す。
使い方：python3 research/grades.py parse /tmp/grades_raw /tmp/ten/grades_table.json
        python3 research/grades.py match /tmp/ten/grades_table.json /tmp/ten/grades.json   （/tmp/ten/races.pkl と突き合わせ）"""
import sys, re, json, pathlib, collections, unicodedata
from bs4 import BeautifulSoup

GRADE = {"g1": "G1", "g2": "G2", "g3": "G3", "listed": "L", "jg1": "JG1", "jg2": "JG2", "jg3": "JG3"}


def norm(s): return unicodedata.normalize("NFKC", s or "").replace(" ", "").replace("　", "")


def parse(src, out):
    rows = []; st = collections.Counter(); unknown = collections.Counter()
    for f in sorted(pathlib.Path(src).glob("*_rating_*.html")):
        y, _, mm = f.stem.split("_"); t = f.read_bytes().decode("cp932", errors="replace"); s = BeautifulSoup(t, "html.parser"); n = 0
        for tr in s.find_all("tr"):
            d, rc, race = tr.find("td", class_="date"), tr.find("td", class_="rc"), tr.find("td", class_="race")
            if not (d and rc and race): continue
            m = re.search(r"(\d+)月(\d+)日", d.get_text())
            if not m: st["日付が読めない行"] += 1; continue
            icon = race.find(class_="grade_icon"); cls = [c for c in (icon.get("class") if icon else []) if c != "grade_icon"]
            if icon is None: g = "OP"
            elif cls and cls[0] in GRADE: g = GRADE[cls[0]]
            elif "重賞" in icon.get_text(): g = "G-"   # 格付けの無い重賞（新設重賞など）
            else: g = None; unknown[" ".join(cls) + "|" + icon.get_text()] += 1
            if icon: icon.extract()
            p1 = tr.find("td", class_="p1"); winners = [norm(x.get_text()) for x in (p1.find_all(class_="horse") if p1 else [])]
            rows.append({"date": f"{y}{int(m[1]):02d}{int(m[2]):02d}", "venue": norm(rc.get_text()), "race": norm(race.get_text()), "grade": g, "winners": winners}); n += 1
        if n == 0:   # 古い形式のページ（2016年）：日付 "12/3"・競馬場・競走名・格（"GI" など半角。空ならオープン特別）・1着馬…の順の表
            OLD = {"GI": "G1", "GII": "G2", "GIII": "G3", "": "OP", "-": "OP", "重賞": "G-"}   # JpnI〜III（地方の交流重賞）は結果データに無いので読まない
            for tr in s.find_all("tr"):
                td = [norm(x.get_text()) for x in tr.find_all("td")]
                m = re.fullmatch(r"(\d+)/(\d+)", td[0]) if len(td) >= 6 else None
                if not m: continue
                g = OLD.get(td[3])
                if g is None: unknown["旧形式|" + td[3]] += 1
                rows.append({"date": f"{y}{int(m[1]):02d}{int(m[2]):02d}", "venue": td[1], "race": td[2], "grade": g, "winners": [td[4]] if td[4] else []}); n += 1
            st["旧形式のページ"] += 1
        st[f"{y} 行数"] += n; st["ページ"] += 1
    json.dump(rows, open(out, "w"), ensure_ascii=False)
    print("ページ", st["ページ"], "（うち旧形式", st["旧形式のページ"], "）行", len(rows), "日付が読めない行", st["日付が読めない行"], "読めない格の表記", dict(unknown))
    by = collections.defaultdict(collections.Counter)
    for r in rows: by[r["date"][:4]][r["grade"] or "不明"] += 1
    for y in sorted(by): print(y, dict(sorted(by[y].items())))
    print("1着馬の名前が無い行", sum(1 for r in rows if not r["winners"]))


def match(table, out):
    import pickle
    rows = json.load(open(table)); races = pickle.load(open("/tmp/ten/races.pkl", "rb"))
    key = collections.defaultdict(list)
    for r in rows:
        for w in r["winners"]: key[(r["date"], r["venue"], w)].append(r)
    res = {}; st = collections.Counter(); used = set(); cls_ct = collections.defaultdict(collections.Counter); unmatched_open = []
    for r in races:
        win = [norm(x.get("name")) for x in r["runners"] if x.get("pos") == 1]
        hit = [t for w in win for t in key.get((r["date"], norm(r.get("venue")), w), [])]
        ids = {(t["date"], t["venue"], t["race"]) for t in hit}
        is_open = "オープン" in (r.get("cls") or "")
        if len(ids) == 1:
            t = hit[0]; res[r["id"]] = {"grade": t["grade"], "race": t["race"]}; used.add((t["date"], t["venue"], t["race"])); st["突き合わせできた"] += 1
            cls_ct[r.get("cls") or "(空)"][t["grade"] or "不明"] += 1
            if not is_open: st["格の表にあるがクラス名がオープンでない"] += 1
        elif len(ids) > 1: st["候補が複数（不明のまま）"] += 1
        elif is_open and r.get("surface") != "障害":
            st["平地のオープンなのに格の表に無い（不明のまま）"] += 1; unmatched_open.append((r["date"], r.get("venue"), r.get("name")))
        elif is_open: st["障害のオープン（格の表の対象外。不明のまま）"] += 1
    tab = {(t["date"], t["venue"], t["race"]) for t in rows}; d0, d1 = min(r["date"] for r in races), max(r["date"] for r in races)
    left = sorted(k for k in tab - used if d0 <= k[0] <= d1)
    json.dump({"grades": res, "stats": dict(st), "unmatched_table": left, "unmatched_open": unmatched_open}, open(out, "w"), ensure_ascii=False)
    print(dict(st)); print("格の表にあるのに結果データと合わない行（データの期間内）", len(left), left[:8])
    print("結果データのクラス名 → 格", {k: dict(v) for k, v in cls_ct.items()})
    print("平地オープンで表に無い例", unmatched_open[:8])
    print("格ごとのレース数", dict(collections.Counter(v["grade"] or "不明" for v in res.values())))


if __name__ == "__main__":
    {"parse": parse, "match": match}[sys.argv[1]](sys.argv[2], sys.argv[3])
