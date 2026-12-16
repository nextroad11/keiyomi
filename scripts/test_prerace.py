"""発走前データの保存（scraper/prerace.py と daily.py の組み込み）のテスト。
JRA にはアクセスしない。試験用に作った偽のページを返す偽の通信を使う（中身は架空。実データとして扱わない）。合言葉も試験用。
使い方：python3 scripts/test_prerace.py
確かめること：
 1. 通信の成功・失敗・やり直しが1回ごとに記録される
 2. 30・15・10・5・3・1分前の時点が取れ、取れなかった時点は空のまま（埋めない）で記録に残る
 3. 取得したページの元データが、台帳のハッシュと一致して読み戻せる
 4. 途中の書き換え・元データの書き換えを台帳だけで検知する
 5. 末尾の削除・全部の削除・連鎖ごとの計算し直しを、外の控え（実行ログの ANCHOR 行）との照合で検知する
 6. 保存を切った設定（config/collect.json なし）では、これまでと同じ内容だけが保存され、台帳などは作られない
 7. 保存の処理が失敗しても、本体（取得）は止まらない
"""
import os, sys, json, copy, tempfile, pathlib, datetime as dt, io, contextlib, shutil
os.environ["APP_PASS"] = "test-only-not-real"; os.environ["KEIYOMI_DEV"] = "0"
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import jra, daily, prerace  # noqa: E402
from store import Store  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9)); DATE = "20991231"
jra.time.sleep = lambda s: None
PAD = "<!-- " + "x" * 2100 + " -->"


def key(rno): return f"0620990508{rno:02d}{DATE}"
def rid(rno): return f"{DATE}-06-{rno:02d}"
POSTS = {1: "10:05", 2: "10:35"}


def page(cname):
    k = cname[:7]
    if k == "pw01dli": return f"<a>pw01drl00062099050820991231/AA</a>{PAD}"
    if k == "pw01drl":
        rows = "".join(f'<tr><td class="syutsuba">pw01dde01{key(n)}/AB</td><td class="odds">pw151ou10{key(n)}Z/CD</td>'
                       f'<td class="time">{int(p[:2])}時{int(p[3:])}分</td></tr>' for n, p in POSTS.items())
        return f"<table><tr><th>R</th></tr>{rows}</table>{PAD}"
    rno = int(prerace.rid_of(cname)[-2:]); p = POSTS[rno]
    hdr = (f'<div class="race_header"><div class="date">2099年12月31日</div><div class="time">{int(p[:2])}時{int(p[3:])}分</div>'
           f'<div class="weather"><span class="txt">晴</span></div><div class="baba"><ul><li><span class="cap">芝</span><span class="txt">良</span></li></ul></div></div>')
    if k == "pw01dde":
        rows = "".join(f'<tr><td class="waku"><img alt="{i}"></td><td class="num">{i}</td><td class="horse"><div class="name"><a href="x">試験馬{i}</a></div></td>'
                       f'<td class="jockey">牡3/鹿 55.0kg 試験騎手</td></tr>' for i in range(1, 6))
        return f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>pw151ou10{key(rno)}Z/CD{PAD}'
    if k == "pw151ou":
        rows = "".join(f'<tr><td class="num">{i}</td><td class="odds_tan">{"取消" if i == 5 else 2.0 + i}</td>'
                       f'<td class="odds_fuku"><span class="min">{1.1 + i / 10:.1f}</span><span class="max">{1.5 + i / 10:.1f}</span></td>'
                       f'<td class="h_weight">{470 + i}(+2)</td></tr>' for i in range(1, 6))
        lk = " ".join(f"pw15{d}ou10{key(rno)}Z/E{d}" for d in "345678")
        return f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>{lk}{PAD}'
    if k == "pw157ou": return f'<table class="basic fuku3"><caption>1-2</caption><tr><th scope="row">3</th><td>12.3</td></tr><tr><th scope="row">4</th><td>45.6</td></tr></table>{PAD}'
    if k == "pw158ou": return f'<ul><li><div class="p_line"><div class="num">1</div><div class="num">2</div></div> tan3 <table><tr><th scope="row">3</th><td>78.9</td></tr></table></li></ul>{PAD}'
    if k in ("pw153ou", "pw154ou", "pw155ou", "pw156ou"):
        cls = {"pw153ou": "waku", "pw154ou": "umaren", "pw155ou": "wide", "pw156ou": "umatan"}[k]
        cell = '<span class="min">1.5</span><span class="max">2.5</span>' if cls == "wide" else "5.5"
        return f'<table class="basic narrow-xy {cls}"><caption>1</caption><tr><th scope="row">2</th><td>{cell}</td></tr></table>{PAD}'
    raise AssertionError(cname)


class Resp:
    def __init__(self, code, body): self.status_code, self.content = code, body


class FakeSession:
    fail = set()       # このページの種類は 503 を返す
    boom = 0           # 次の何回かは通信の例外
    def __init__(self): self.headers = {}
    def post(self, url, data=None, timeout=None):
        c = data["cname"]
        if FakeSession.boom > 0:
            FakeSession.boom -= 1; raise jra.requests.ConnectionError("試験用の通信障害")
        if c[:7] in FakeSession.fail: return Resp(503, b"busy")
        return Resp(200, page(c).encode("cp932"))


jra.requests.Session = FakeSession


def run_day(cfg, timeline, raw=True):
    """偽のサイトで daily.main を時刻ごとに呼ぶ。保存先と、実行ログの文字を返す"""
    tmp = pathlib.Path(tempfile.mkdtemp()); (tmp / "raw").mkdir()
    daily.CFG = cfg; daily.EX_MARKS = [int(m) for m in cfg.get("ex_marks") or [30, 10, 5, 3, 1]]
    buf = io.StringIO()
    for hm, setup in timeline:
        now = dt.datetime.strptime(DATE + hm, "%Y%m%d%H:%M:%S").replace(tzinfo=JST)
        daily.now_jst = lambda now=now: now
        FakeSession.fail, FakeSession.boom = set(setup.get("fail", [])), setup.get("boom", 0)
        sys.argv = ["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--date", DATE, "--done-flag", str(tmp / "done")] + (["--raw", str(tmp / "raw")] if raw else [])
        with contextlib.redirect_stdout(buf):
            try: daily.main()
            except SystemExit: pass
    return tmp, buf.getvalue()


TL = [("09:00:00", {}), ("09:36:00", {}), ("09:51:00", {}), ("09:56:00", {"fail": ["pw151ou"]}), ("10:01:00", {"boom": 1}),
      ("10:03:00", {}), ("10:04:30", {})]
FULL = {"prerace": True, "raw": True, "notify_anchor": False, "ex_marks": [30, 15, 10, 5, 3, 1]}
ok = []

# --- 1〜3：全部入りの設定
tmp, log = run_day(FULL, TL)
D, O, R = Store(tmp / "data"), Store(tmp / "odds"), Store(tmp / "raw")
live = D.read(f"live/{DATE}.json"); exl = O.read(f"live/{DATE}.json"); fl = D.read(f"fetchlog/{DATE}.json"); led = D.read(f"ledger/{DATE}.json")
r1 = live["races"][rid(1)]
ev = fl["events"]
bad503 = [e for e in ev if e["status"] == 503]; exc = [e for e in ev if e["err"] == "ConnectionError"]
assert len(bad503) == 3 and [e["try"] for e in bad503] == [1, 2, 3] and all(not e["ok"] for e in bad503), bad503
assert len(exc) == 1 and exc[0]["try"] == 1 and exc[0]["status"] is None
nxt = ev[ev.index(exc[0]) + 1]; assert nxt["ok"] and nxt["try"] == 2 and nxt["cname"] == exc[0]["cname"]      # やり直しで取れた
assert all(set(e) >= {"t", "path", "cname", "try", "status", "bytes", "ok", "err", "ms"} for e in ev)
ok.append(f"1 通信の記録：アクセス {len(ev)}回（成功 {sum(e['ok'] for e in ev)}、503 が3回、通信の例外1回→やり直しで成功）")

assert [m for m in ("30", "15", "5", "3", "1") if r1["tf"].get(m)] == ["30", "15", "5", "3", "1"]
assert r1["tf"]["20"] is None and r1["tf"]["10"] is None                                                       # 取れなかった時点は空のまま
assert set(exl["races"][rid(1)]) == {"30", "15", "5", "3", "1"} and "10" not in exl["races"][rid(1)]
t30 = r1["tf"]["30"]; assert t30["mins"] == 29.0 and t30["at"].startswith("2099-12-31T09:36")
assert t30["hdr"] == {"post": "10:05", "weather": "晴", "surface": "芝", "going": "良"} and t30["status"] == {"5": "取消"}
assert t30["odds"]["5"]["win"] is None and t30["odds"]["1"]["body"] == 471
notes = fl["notes"]
assert any(n["type"] == "failed" and n["what"] == "オッズ" and n["rid"] == rid(1) and 10 in n["due_tf"] for n in notes)
assert any(n["type"] == "missed" and n["what"] == "単複" and n["marks"] == [20] for n in notes)
assert any(n["type"] == "missed" and n["marks"] == [10] for n in notes)
ok.append("2 時点：30・15・5・3・1分前を取得。20分前（遅れ）と10分前（通信障害）は空のままで、理由が記録に残る。取消の表示・天候・馬場・発走時刻もその時点の分を保存")

ent = led["entries"]; pages = [e for e in ent if e["type"] == "page"]
assert ent[0]["type"] == "schedule" and ent[0]["races"] == [[rid(1), "10:05"], [rid(2), "10:35"]]
assert len(pages) == sum(e["ok"] for e in ev)
for e in pages:
    raw = prerace.read_raw(R, e["file"]); assert raw is not None and prerace.hashlib.sha256(raw).hexdigest() == e["sha256"] and len(raw) == e["bytes"]
    assert raw.decode("cp932") == page(e["cname"])
assert not list((tmp / "raw").rglob("*.html")) and "試験馬" not in "".join(f.read_text() for f in (tmp / "raw").rglob("*.json"))   # 暗号化されている
anch = prerace.parse_anchors(log, DATE)
assert anch["schedule"] and anch["schedule"][0] == 2 and anch["anchors"][-1] == (len(ent), ent[-1]["h"])
assert prerace.verify(D, R, DATE, anch) == []
ok.append(f"3 元データ：{len(pages)}ページすべて台帳のハッシュと一致して読み戻せる。台帳 {len(ent)}行、控え {len(anch['anchors'])}個。検査は問題なし")


def clone():
    t2 = pathlib.Path(tempfile.mkdtemp()); shutil.copytree(tmp / "data", t2 / "data"); shutil.copytree(tmp / "raw", t2 / "raw")
    return Store(t2 / "data"), Store(t2 / "raw")


def relink(led):
    prev = ""
    for i, e in enumerate(led["entries"]):
        e["i"] = i; e["prev"] = prev; e["h"] = prerace._link(prev, e); prev = e["h"]


# --- 4：台帳だけで分かる改変
D2, R2 = clone(); l2 = D2.read(f"ledger/{DATE}.json"); l2["entries"][5]["bytes"] += 1; D2.write(f"ledger/{DATE}.json", l2, gz=True)
assert any("連鎖が切れている" in b for b in prerace.verify(D2, R2, DATE))
D2, R2 = clone(); l2 = D2.read(f"ledger/{DATE}.json"); del l2["entries"][4]; D2.write(f"ledger/{DATE}.json", l2, gz=True)
assert any("連鎖が切れている" in b for b in prerace.verify(D2, R2, DATE))
D2, R2 = clone(); f = pages[3]["file"]; prerace.write_raw(R2, f, prerace.read_raw(R2, f).replace(b"12.3", b"99.9") + b" ")
assert any("元データが書き換えられている" in b for b in prerace.verify(D2, R2, DATE))
D2, R2 = clone(); (R2.data / "enc" / pages[2]["file"]).unlink()
assert any("元データのファイルが無い" in b for b in prerace.verify(D2, R2, DATE))
ok.append("4 台帳だけで検知：行の書き換え、途中の行の削除、元データの書き換え、元データの削除")

# --- 5：外の控えと照合して分かる改変（控えなしでは検知できないことも確かめる）
D2, R2 = clone(); l2 = D2.read(f"ledger/{DATE}.json"); l2["entries"] = l2["entries"][:-6]; D2.write(f"ledger/{DATE}.json", l2, gz=True)
assert not any("末尾" in b for b in prerace.verify(D2, R2, DATE, check_raw=False)) and any("末尾の削除" in b for b in prerace.verify(D2, R2, DATE, anch))
D2, R2 = clone(); (D2.data / "enc" / "ledger" / f"{DATE}.json").unlink()
assert prerace.verify(D2, R2, DATE) == [] and any("全部の削除" in b for b in prerace.verify(D2, R2, DATE, anch))
D2, R2 = clone(); l2 = D2.read(f"ledger/{DATE}.json"); k = next(i for i, e in enumerate(l2["entries"]) if e.get("kind") == "pw151ou"); f = l2["entries"][k]["file"]
new = prerace.read_raw(R2, f).replace(b"3.0", b"9.0"); assert new != prerace.read_raw(R2, f)
prerace.write_raw(R2, f, new); l2["entries"][k]["sha256"] = prerace.hashlib.sha256(new).hexdigest(); l2["entries"][k]["bytes"] = len(new); relink(l2)
D2.write(f"ledger/{DATE}.json", l2, gz=True)
assert prerace.verify(D2, R2, DATE) == [] and any("計算し直した" in b for b in prerace.verify(D2, R2, DATE, anch))
D2, R2 = clone(); l2 = D2.read(f"ledger/{DATE}.json"); l2["entries"][0]["races"] = l2["entries"][0]["races"][:1]
l2["entries"][0]["sha256"] = prerace.hashlib.sha256(prerace._canon(l2["entries"][0]["races"])).hexdigest(); relink(l2); D2.write(f"ledger/{DATE}.json", l2, gz=True)
assert any("予定レースの一覧が外の控えと合わない" in b for b in prerace.verify(D2, R2, DATE, anch))
ok.append("5 外の控えとの照合で検知：末尾の削除、全部の削除、連鎖ごとの計算し直し、予定レース一覧の差し替え（控えが無いと検知できないことも確認）")

# --- 6：保存を切った設定＝これまでどおり
tmpA, logA = run_day({}, TL)
DA, OA = Store(tmpA / "data"), Store(tmpA / "odds")
assert not (tmpA / "data" / "enc" / "ledger").exists() and not (tmpA / "data" / "enc" / "fetchlog").exists() and not list((tmpA / "raw").rglob("*.json")) and "ANCHOR" not in logA
tmpB, _ = run_day({"prerace": True, "raw": True}, TL)   # 保存は入れるが、3連系の時点はこれまでと同じ
liveA, liveB = DA.read(f"live/{DATE}.json"), Store(tmpB / "data").read(f"live/{DATE}.json")
for r in liveB["races"].values():
    for v in r["tf"].values():
        if v: v.pop("hdr", None); v.pop("status", None)
assert liveA == liveB and OA.read(f"live/{DATE}.json") == Store(tmpB / "odds").read(f"live/{DATE}.json")
assert set(OA.read(f"live/{DATE}.json")["races"][rid(1)]) == {"30", "5", "3", "1"}
ok.append("6 保存を切ると台帳・記録・元データ・控えは作られない。保存を入れても、これまでの保存内容（live・3連系オッズ）は追加の項目を除いて同じ")

# --- 7：保存の処理が失敗しても本体は止まらない
orig = prerace.flush
def broken(*a, **k): raise OSError("試験用の保存失敗")
prerace.flush = broken
tmpC, logC = run_day(FULL, TL[:3])
prerace.flush = orig
assert Store(tmpC / "data").read(f"live/{DATE}.json")["races"][rid(1)]["tf"]["30"] and "発走前データの保存に失敗（本体は続ける）" in logC
tmpD, _ = run_day(FULL, TL[:3], raw=False)   # 元データの置き場が無い：ハッシュだけ台帳に残る
ledD = Store(tmpD / "data").read(f"ledger/{DATE}.json"); assert all(e["file"] is None and e["sha256"] for e in ledD["entries"] if e["type"] == "page")
assert prerace.verify(Store(tmpD / "data"), None, DATE) == []
ok.append("7 保存の処理が例外で失敗しても取得は続く。元データの置き場が無いときはハッシュだけ台帳に残る")

cov = prerace.coverage(live, exl, daily.TF_MARKS, FULL["ex_marks"])
print("\n".join("合格 " + x for x in ok)); print("取れた時点の数（2レース中）:", json.dumps(cov, ensure_ascii=False)); print("結果：全項目合格")
