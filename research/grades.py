"""グレード情報（第2回指示書 第2条2・第7条）。JRA 公式サイト「重賞競走・オープン特別競走レーティング」の月ごとのページ（封をして research-out/grades に置いた元データ）を読み、
レースごとの格（G1・G2・G3・L＝リステッド・OP＝表記なしのオープン特別）の表を作り、結果データのレースと突き合わせる。
2026-12-18 改訂（第3回指示書 第6項）：
- 突き合わせの鍵を「開催日・競馬場・競走名」にした（以前は1着馬の名前。結果を鍵にしない。1着馬は確認にだけ使う）。
- 格はアイコンの文字で決める：GⅠ・GⅡ・GⅢ→G1〜G3、JpnⅠ〜Ⅲ→Jpn1〜Jpn3（地方交流。JRA で行われたのは 2018年の JBC 3競走）、L→L、
  「重賞」「新設重賞」→G-（格付けのない重賞）、アイコンなし→OP（オープン特別）。
- 障害レースは格の一覧の対象外。結果データの surface は 2026年4月から障害でも芝・ダートになっているので、名前で判定する（model/features.py の surface_of と同じ）。
  障害の格（J・GⅠ〜Ⅲ）はこの一覧では分からない。
- 2歳のオープン特別・リステッドは一覧に載らない年が多い。一覧に無い2歳オープンは「2歳OP不明」とし、埋めない。
合わないものは埋めずに「不明」とし、件数と一覧を出す。
使い方：python3 research/grades.py parse /tmp/grades_raw /tmp/ten/grades_table.json
        python3 research/grades.py match /tmp/ten/grades_table.json /tmp/ten/grades.json   （/tmp/ten/races.pkl と突き合わせ）"""
import sys, re, json, pathlib, collections, unicodedata
from bs4 import BeautifulSoup

ICON = {"GⅠ": "G1", "GⅡ": "G2", "GⅢ": "G3", "JpnⅠ": "Jpn1", "JpnⅡ": "Jpn2", "JpnⅢ": "Jpn3", "L": "L", "重賞": "G-", "新設重賞": "G-"}
JRA_VENUES = {"札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"}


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
            icon = race.find(class_="grade_icon")
            if icon is None: g = "OP"
            else:
                g = ICON.get(icon.get_text().strip())
                if g is None: unknown[icon.get_text().strip()] += 1
            if icon: icon.extract()
            p1 = tr.find("td", class_="p1"); winners = [norm(x.get_text()) for x in (p1.find_all(class_="horse") if p1 else [])]
            rows.append({"date": f"{y}{int(m[1]):02d}{int(m[2]):02d}", "venue": norm(rc.get_text()), "race": norm(race.get_text()), "grade": g, "winners": winners}); n += 1
        if n == 0:   # 古い形式のページ（2016年）：日付 "12/3"・競馬場・競走名・格（"GI" など半角。空ならオープン特別）・1着馬…の順の表
            OLD = {"GI": "G1", "GII": "G2", "GIII": "G3", "JpnI": "Jpn1", "JpnII": "Jpn2", "JpnIII": "Jpn3", "": "OP", "-": "OP", "重賞": "G-", "L": "L"}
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


ABBR = [("SH", "ステークスハンデキャップ"), ("S", "ステークス"), ("C", "カップ"), ("H", "ハンデキャップ"), ("T", "トロフィー")]


def rname(s):
    """競走名をそろえる：全角半角・空白をそろえ、括弧の中を外し、一覧の略記（末尾の S・C・H・T）を元の形に戻す"""
    s = re.sub(r"[（(].*?[）)]", "", norm(s).replace("\n", ""))
    s = re.sub(r"[-―‐−–—]", "", s)   # 「大阪-ハンブルク」と「大阪―ハンブルク」をそろえる
    s = s.replace("Fレビュー", "フィリーズレビュー").replace("ジュベナイルF", "ジュベナイルフィリーズ")
    for k, v in ABBR:
        if s.endswith(k) and not s.endswith(v):
            return s[: -len(k)] + v
    return s


def rnames(t):
    """一覧の競走名の候補：全体と、改行で分かれた各行（冠名と競走名が改行で分かれている）"""
    parts = [x for x in (t or "").split("\n") if norm(x)]
    return {rname(t)} | {rname(x) for x in parts}


def match(table, out):
    import pickle
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "model"))
    import features as F
    rows = json.load(open(table)); races = pickle.load(open("/tmp/ten/races.pkl", "rb"))
    d0, d1 = min(r["date"] for r in races), max(r["date"] for r in races)
    tab = [t for t in rows if t["venue"] in JRA_VENUES and d0 <= t["date"] <= d1]
    by = collections.defaultdict(list)
    for t in tab: by[(t["date"], t["venue"])].append(t)
    exact_names = collections.defaultdict(set)   # 完全に名前が合った一覧の行（先に全部数えておく）
    for r in races:
        if r.get("name") and r.get("runners"):
            for t in by.get((r["date"], norm(r.get("venue"))), []):
                if rname(r["name"]) in rnames(t["race"]): exact_names[(r["date"], norm(r.get("venue")))].add(t["race"])
    res = {}; st = collections.Counter(); used = set(); cls_ct = collections.defaultdict(collections.Counter); unk = []; winner_ng = []
    for r in races:
        jump = F.surface_of(r) == "障害"; is_open = "オープン" in (r.get("cls") or "")
        if jump:
            res[r["id"]] = {"grade": "障害", "race": r.get("name")}; st["障害（格は一覧の対象外）"] += 1; continue
        if not r.get("name") or not r.get("runners"):
            st["空の記録（出走馬なし・競走名なし。取得の欠落）"] += 1; continue
        nm = rname(r.get("name")); pool = by.get((r["date"], norm(r.get("venue"))), [])
        exact = [t for t in pool if nm in rnames(t["race"])]
        # 名前が完全に合わないときだけ、部分一致を使う。ただしクラス名がオープンのレースに限り、ほかのレースと完全に合った行は使わない
        # （「赤富士ステークス」（3勝クラス）が「富士ステークス」に合ってしまうのを防ぐ）
        cand = exact or ([t for t in pool if t["race"] not in exact_names.get((r["date"], norm(r.get("venue"))), set())
                          and any(len(x) >= 3 and (x in nm or nm in x) for x in rnames(t["race"]))] if is_open else [])
        if len(cand) == 1:
            t = cand[0]; key = (t["date"], t["venue"], t["race"]); used.add(key)
            res[r["id"]] = {"grade": t["grade"], "race": t["race"]}; st["突き合わせできた"] += 1; cls_ct[r.get("cls") or "(空)"][t["grade"] or "不明"] += 1
            if not is_open: st["一覧にあるがクラス名がオープンでない"] += 1
            win = [norm(x.get("name")) for x in r["runners"] if x.get("pos") == 1]
            if t["winners"] and not any(w and any(tw.startswith(w) or w.startswith(tw) for tw in t["winners"]) for w in win):
                winner_ng.append((r["id"], r.get("name"), win, t["winners"]))   # 確認用：1着馬が一覧と合わない
        elif len(cand) > 1:
            st["候補が複数（不明のまま）"] += 1; unk.append((r["id"], r.get("name"), "候補が複数"))
        elif is_open:
            if "2歳" in (r.get("age") or ""):
                res[r["id"]] = {"grade": "2歳OP不明", "race": r.get("name")}; st["2歳オープンで一覧に無い（L か OP 特別か不明）"] += 1
            else:
                st["平地オープンで一覧に無い（不明のまま）"] += 1; unk.append((r["id"], r.get("name"), "一覧に無い"))
    dup = collections.Counter(v["race"] for v in res.values() if v["grade"] not in ("障害", "2歳OP不明"))
    st["一覧の1行に2レース以上が合った"] = 0
    tabkey = collections.Counter()
    for rid, v in res.items():
        if v["grade"] not in ("障害", "2歳OP不明"): tabkey[(rid[:8], rid[9:11], v["race"])] += 1
    st["一覧の1行に2レース以上が合った"] = sum(1 for c in tabkey.values() if c > 1)
    left = sorted((t["date"], t["venue"], t["race"], t["grade"]) for t in tab if (t["date"], t["venue"], t["race"]) not in used)
    per_year = {}
    for t in tab:
        y = t["date"][:4]; k = t["grade"] or "不明"; per_year.setdefault(y, collections.Counter())[k] += 1
    got_year = {}
    for rid, v in res.items():
        got_year.setdefault(rid[:4], collections.Counter())[v["grade"] or "不明"] += 1
    json.dump({"grades": res, "stats": dict(st), "unmatched_table": left, "unknown_races": unk, "winner_mismatch": winner_ng,
               "official_per_year": {y: dict(c) for y, c in per_year.items()}, "ours_per_year": {y: dict(c) for y, c in got_year.items()}}, open(out, "w"), ensure_ascii=False)
    print(dict(st)); print("一覧（JRAの競馬場・データの期間内）にあるのに結果データと合わない行", len(left), left[:10])
    print("1着馬が一覧と合わない（確認用）", len(winner_ng), winner_ng[:5]); print("不明のレース", len(unk), unk[:10])
    print("格ごとのレース数", dict(collections.Counter(v["grade"] or "不明" for v in res.values())))
    for y in sorted(per_year):
        o = per_year[y]; g = got_year.get(y, collections.Counter())
        print(y, "公式の一覧", {k: o[k] for k in sorted(o)}, "結果データ側", {k: g[k] for k in sorted(g) if k not in ("障害",)})


if __name__ == "__main__":
    {"parse": parse, "match": match}[sys.argv[1]](sys.argv[2], sys.argv[3])
