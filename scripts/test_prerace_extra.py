"""発走前データの保存の追加テスト（独立監査 第5回の指摘：開発者のテストは、わざと壊した版25個のうち20個を見逃した）。
test_prerace.py が「同じ版の設定あり と 設定なし」を比べるのに対し、こちらは壊し方そのものを直接見る（両方に効く壊し方も落とす）。
JRA にはアクセスしない。偽のサイトと仮想の時計（scripts/prerace_harness.py）。中身は架空で、実データとして扱わない。合言葉も試験用。
使い方：python3 scripts/test_prerace_extra.py
 15 予想は追加の時点（15分前）を使わない（条件A）
 16 発走予定時刻より後に受け取ったページには印が付く。印なしで発走後のページが保存されない。mins が0以下の時点は無い
 17 取れなかった時点を、後で取った値（確定オッズなど）で埋めない
 18 追加の時点の at・mins は、実際にページを取った時刻のもの
 19 追加の時点のページが遅い（待ち時間切れ）・失敗しても、これまでの時点（3連系を含む）は保存され、1回が60秒を超えない（M3・M9 相当）
 20 3連複・3連単へのリンクが無いレースは保存せず、同じ回のほかのレースは取る
 21 書き込みの途中で失敗しても、一時ファイルも壊れたファイルも残らない。連番は数字5桁のファイルだけ
 22 取得の記録・元データをためるのは設定ありの daily だけ（jra.Client の既定は何もためない）
 23 台帳のハッシュには時刻が入る（時刻だけの書き換えも検知）。追加の時点の打ち切りの秒数
 24 確認の道具：予定レースと保存件数の照合、保存された値と元のページの照合（15分前の値を10分前に写す・結果を1レース消す・確定オッズを消す）、最初の行が予定でない台帳
"""
import os, sys, json, shutil, tempfile, pathlib, io, contextlib, datetime as dt
os.environ["APP_PASS"] = "test-only-not-real"; os.environ["KEIYOMI_DEV"] = "0"
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import prerace_harness as harness  # noqa: E402

DATE = harness.DATE; JST = harness.JST; ok = []
FULL = {"prerace": True, "raw": True, "notify_anchor": False, "ex_marks": [30, 15, 10, 5, 3, 1]}


def src_with(cfg):
    t = pathlib.Path(tempfile.mkdtemp(prefix="prerace_src_"))
    for d in ("scraper", "model", "config", "keys", "scripts"):
        if (ROOT / d).is_dir(): shutil.copytree(ROOT / d, t / d, ignore=shutil.ignore_patterns("__pycache__", "experiments", "nar"))
    f = t / "config" / "collect.json"
    if cfg is None: f.unlink(missing_ok=True)
    else: f.write_text(json.dumps(cfg))
    return t


def load(cfg):
    H = harness.load(src_with(cfg))
    import notify
    notify.send = lambda *a, **k: True
    return H


def day(H, steps, tmp=None):
    tmp = tmp or H.newtmp(); logs = []; ends = []
    for hms, kw in steps:
        for k, v in kw.items(): setattr(H.site, k, v)
        o, e = H.run(hms, tmp); logs.append(o); ends.append(e)
        H.site.fail, H.site.boom, H.site.raise_on = set(), 0, None
    return tmp, logs, ends


def T(hm): return dt.datetime.strptime(DATE + hm, "%Y%m%d%H:%M").replace(tzinfo=JST)


# ---------- 15
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "scraper"))
import predict  # noqa: E402
s = {"30": {"mins": 30.0, "at": "a30"}, "15": {"mins": 14.8, "at": "a15"}, "10": None}
assert predict.latest(predict.legacy_ex(s))["at"] == "a30" and predict.legacy_ex({"前日": 0, "30": 1, "10": 2, "5": 3, "3": 4, "1": 5, "確定": 6, "15": 7, "20": 8}) == {"前日": 0, "30": 1, "10": 2, "5": 3, "3": 4, "1": 5, "確定": 6}
src = (ROOT / "model" / "predict.py").read_text()
assert src.count("latest(legacy_ex(ex_snaps))") == 2 and "latest(ex_snaps)" not in src
ok.append("15 予想は3連系の追加の時点（15分前）を使わない。これまでの時点だけなら何も変わらない")

# ---------- 16・17：発走10:00 のレース。通信3秒で、10:00 をまたいで取る回がある。09:59 は単複が取れない。10:12 に結果
H = load(FULL); H.site.races = {("06", 1): "10:00", ("06", 2): "10:14", ("05", 1): "10:00", ("07", 1): "10:00"}; H.site.latency = 3.0
_p16 = H.site.page
def _p16f(c):   # 06場1R の単複のページだけ、09:59:00〜10:00:30 は取れない（短い応答）。ほかのレースは通信3秒で発走をまたいで取る
    if c[:7] == "pw151ou" and H.site.key("06", 1) in c and T("09:59").timestamp() <= H.clock.t < T("10:00").timestamp() + 30: return "x"
    return _p16(c)
H.site.page = _p16f
tmp, logs, ends = day(H, [("09:00:00", {}), ("09:30:00", {}), ("09:55:00", {}), ("09:57:00", {}), ("09:59:20", {}), ("09:59:40", {}), ("10:00:10", {}), ("10:00:40", {}), ("10:12:00", {"results": True}), ("10:13:00", {})])   # 10:00:10・10:00:40 は発走直後の回
D, O, R = H.Store(tmp / "data"), H.Store(tmp / "odds"), H.Store(tmp / "raw")
lv = D.read(f"live/{DATE}.json"); exl = harness.with_extra(O, DATE); after = 0
for rid, r in lv["races"].items():
    post = T(r["post"])
    for m, v in r["tf"].items():
        if not v: continue
        assert v["mins"] > 0, (rid, m, v["mins"])
        a = dt.datetime.fromisoformat(v["at"])
        assert v.get("after_post") == (a >= post), (rid, m, v["at"], v.get("after_post"))
        after += bool(v["after_post"])
    for m, x in exl["races"].get(rid, {}).items():
        last = dt.datetime.fromisoformat(x["fetched"]["last"])
        assert x["mins"] > 0 and x.get("after_post") == (last >= post), (rid, m, x["fetched"], x.get("after_post"))
assert after > 0, "発走をまたいで取る場面を通っていない"
ok.append(f"16 発走予定時刻より後に受け取ったページは全部印つき（この場面で {after}時点）。印と受け取った時刻が全部合う。mins が0以下の時点は無い")
r1 = lv["races"][f"{DATE}-06-01"]
assert r1["result"] and all(r1["tf"].get(m) is None for m in [m for m, v in r1["tf"].items() if v is None]) and any(v is None for v in r1["tf"].values())
res = D.read(f"results/{DATE}.json")["races"][f"{DATE}-06-01"]
for m, v in r1["tf"].items():
    if v: assert v["odds"] != {str(k): x for k, x in (res.get("odds_final") or {}).items()} or v["at"] < res.get("date", "z"), m
ok.append("17 取れなかった時点は、結果・確定オッズを取った後も空のまま")

# ---------- 18：追加の時点の時刻
H = load(FULL); H.site.races = {("06", 2): "10:14", ("05", 1): "10:30"}; H.site.latency = 1.0
tmp, _, _ = day(H, [("09:00:00", {}), ("09:44:00", {}), ("09:59:00", {})])
e2 = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"].get(f"{DATE}-06-02", {}).get("15")
assert e2, "15分前が取れていない"
a = dt.datetime.fromisoformat(e2["at"]); first = dt.datetime.fromisoformat(e2["fetched"]["first"])
assert abs((T("10:14") - a).total_seconds() / 60 - e2["mins"]) < 0.06 and 0 <= (a - first).total_seconds() < 2.0, (e2["at"], e2["mins"], e2["fetched"])
ok.append(f"18 追加の時点の at は単複のページを受け取った直後の時刻（{e2['at'][11:19]}、最初の要求 {e2['fetched']['first'][11:19]}）、mins は取り始めの時刻から発走までの分（{e2['mins']}）。予想と保存の後の別の起動で取る")

# ---------- 19：A（05-1 10:10）の10分前と、B（06-1 10:15）の15分前が 10:00 の同じ回。B の3連単だけ遅い
def slow(sec):
    def f(c, t): return sec if (c[:7] == "pw158ou" and c[9:11] == "06" and T("09:59").timestamp() <= t < T("10:04").timestamp()) else 0.3
    return f
def boom(Hx):   # B の3連単のページで、想定外の例外（通信の例外ではない）
    p0 = Hx.site.page
    def page(c):
        if c[:7] == "pw158ou" and c[9:11] == "06" and T("09:59").timestamp() <= Hx.clock.t < T("10:04").timestamp(): raise ValueError("試験用の想定外の例外")
        return p0(c)
    Hx.site.page = page
for sec in (9.0, 40.0, "例外"):
    out = {}
    for name, cfg in (("なし", None), ("あり", FULL)):
        Hx = load(cfg); Hx.site.races = {("05", 1): "10:10", ("06", 1): "10:15"}; tx = Hx.newtmp()
        if sec == "例外": Hx.site.latency = 0.3; boom(Hx)
        else: Hx.site.latency = slow(sec)
        recs = harness.simulate(Hx, "09:20:00", "10:30:00", tx)
        out[name] = (harness.legacy_view(Hx, tx), recs, Hx, tx)
    (va, ra, _, _), (vb, rb, Hb, tb) = out["なし"], out["あり"]
    assert [r["start"] for r in ra] == [r["start"] for r in rb] and [r["end"] for r in ra] == [r["end"] for r in rb], (sec, "実行の時刻・終わり方が変わった")
    assert va == vb, (sec, "これまでの保存内容が変わった")
    assert max(r["dur"] for r in rb) <= 60, (sec, max(r["dur"] for r in rb))
    exA = Hb.Store(tb / "odds").read(f"live/{DATE}.json")["races"][f"{DATE}-05-01"]; assert "10" in exA, sorted(exA)
    fl = Hb.prerace.read_fetchlog(Hb.Store(tb / "data"), DATE)
    if sec == "例外": assert any(n.get("what") == "追加の時点（想定外）" for n in fl["notes"]), "想定外の例外の道を通っていない"
    else: assert any(e["err"] == "Timeout" for e in fl["events"]), (sec, "遅いページで時間切れになる道を通っていない")
ok.append("19 追加の時点のページが遅い（9秒・40秒）・想定外の例外の場面で、これまでの保存内容・実行の時刻・終わり方は設定なしと同じ。別のレースの10分前の3連系は保存され、1回は60秒以内")

# ---------- 20：リンクの無いレース
import re as _re
H = load(FULL); H.site.races = {("05", 1): "10:00", ("06", 1): "10:00", ("07", 1): "10:00"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:31:00", {})])
p0 = H.site.page
def nolink(c):
    h = p0(c)
    return _re.sub(r"pw15[3-8]ou\S+", "", h) if c[:7] == "pw151ou" and H.site.key("05", 1) in c else h
H.site.page = nolink; _, l2, e2_ = day(H, [("09:45:00", {}), ("09:46:00", {})], tmp); H.site.page = p0
exn = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"]
assert "15" not in exn.get(f"{DATE}-05-01", {}) and "15" in exn[f"{DATE}-06-01"] and "15" in exn[f"{DATE}-07-01"] and e2_ == ["ok", "ok"], ({k: sorted(v) for k, v in exn.items()}, e2_)
fl = H.prerace.read_fetchlog(H.Store(tmp / "data"), DATE)
assert any(n.get("err") == "リンクなし" and n.get("rid") == f"{DATE}-05-01" for n in fl["notes"])
ok.append("20 リンクの無いレースの15分前は保存せず「リンクなし」と記録。同じ回のほかの2レースは取れる")

# ---------- 21：書き込みの途中の失敗、連番
H = load(FULL); P = H.prerace; d = pathlib.Path(tempfile.mkdtemp(prefix="prerace_")); (d / "raw").mkdir(); S, Rw = H.Store(d / "data"), H.Store(d / "raw")
orig = pathlib.Path.write_text
def half(self, text, *a, **k):
    orig(self, text[: len(text) // 2], *a, **k); raise OSError("試験：途中で書けない")
pathlib.Path.write_text = half
for fn, args in ((P._write, (S, f"ledger/{DATE}/00000.json", [{"x": 1}])), (P.write_raw, (Rw, f"raw/{DATE}/abc_pw151ou.json", b"x" * 5000))):
    try: fn(*args); raise AssertionError("例外が出ない")
    except OSError: pass
pathlib.Path.write_text = orig
o_rep = P.os.replace; P.os.replace = lambda a, b: (_ for _ in ()).throw(OSError("試験：付け替えできない"))
try: P._write(S, f"ledger/{DATE}/00001.json", [{"x": 1}]); raise AssertionError("例外が出ない")
except OSError: pass
P.os.replace = o_rep
assert not [p for p in d.rglob("*") if p.is_file()], [str(p) for p in d.rglob("*") if p.is_file()]
dd = d / "data" / "enc" / "ledger" / DATE; dd.mkdir(parents=True, exist_ok=True)
for n in ("00000", "００００１", "100000", "0001", "00002.json"): (dd / f"{n}.json").write_text("{}")
assert [p.name for p in P._chunks(S, "ledger", DATE)] == ["00000.json"] and P._next_no(P._chunks(S, "ledger", DATE)) == 1
ok.append("21 書き込みの途中・名前の付け替えで失敗しても、一時ファイルも壊れたファイルも残らない。連番は数字5桁のファイルだけ")

# ---------- 22：ためる・ためない
H0 = load(None); c = H0.jra.Client(); assert c.record is False
c.get("/x", "pw01dli00/F3"); assert c.events == [] and c.pages == []
made = []


def spy(Hx, tag):
    base = Hx.jra.Client
    class Spy(base):
        def __init__(self, *a, **k):
            super().__init__(*a, **k); made.append((tag, self))
    Hx.daily.jra.Client = Spy
for tag, cfg in (("なし", None), ("あり", FULL)):
    Hx = load(cfg); spy(Hx, tag); Hx.site.races = {("06", 1): "10:00"}; day(Hx, [("09:00:00", {}), ("09:31:00", {})])
Hp = load(FULL); spy(Hp, "前日"); Hp.run("20:00:00", Hp.newtmp(), ["--preview"])
rec = {t: [x.record for tt, x in made if tt == t] for t in ("なし", "あり", "前日")}
assert rec == {"なし": [False, False], "あり": [True] * 4, "前日": [False]}, rec   # 設定ありは1回ごとに本体と追加の時点の2つの起動
assert all(not x.events and not x.pages for t, x in made if t != "あり")
ok.append("22 jra.Client の既定は何もためない。設定なしと前日の取得（--preview）の daily は record=False、設定ありの開催日だけ record=True")

# ---------- 23：台帳のハッシュと時刻、打ち切りの秒数
H = load(FULL); H.site.races = {("06", 1): "10:05"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:36:00", {})])
D2 = H.Store(tmp / "data"); f = H.prerace._chunks(D2, "ledger", DATE)[1]; cc = D2.read(f"ledger/{DATE}/{f.name}"); cc[0]["t"] = cc[0]["t"].replace(":", ";", 1)
H.prerace._write(D2, f"ledger/{DATE}/{f.name}", cc); assert any("連鎖が切れている" in b for b in H.prerace.verify(D2, None, DATE, check_raw=False))
# 保存時刻（saved）：台帳の全ページにあり、要求 ≤ 受信 ≤ 保存 の順（第4回指示書 第2項：時刻の区別。第9回の監査 D2d）
H = load(FULL); H.site.races = {("06", 1): "10:05"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:36:00", {}), ("09:49:00", {})])   # 改変していない1日（15分前の起動も含む）
pg = [e for e in H.prerace.read_ledger(H.Store(tmp / "data"), DATE) if e["type"] == "page"]
P_ = dt.datetime.fromisoformat
assert pg and all(e.get("saved") and P_(e["t"]) <= P_(e["done"]) <= P_(e["saved"]) for e in pg), [(e["t"], e.get("done"), e.get("saved")) for e in pg if not (e.get("saved") and P_(e["t"]) <= P_(e["done"]) <= P_(e["saved"]))][:3]
ok.append("23 台帳の時刻だけの書き換えも連鎖の切れとして検知。台帳の全ページに要求・受信・保存の時刻があり、その順")

# ---------- 24：確認の道具
import importlib.util
spec = importlib.util.spec_from_file_location("check_prerace", ROOT / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)
H = load(FULL); H.site.races = {("06", 1): "10:05", ("06", 2): "10:20"}; tmp = H.newtmp(); anc = ""
_p0 = H.site.page
def _vary(c):   # オッズの値が時刻で変わるようにする（変わらないと、別の時点の値を写しても見分けられない）
    if c[:7] in ("pw01sli", "pw01srl") and not H.site.results: return harness.PAD   # 結果の一覧がまだ無い（偽のサイトの不足で例外にしない）
    h = _p0(c)
    return h.replace("45.6", f"{45.6 + int(H.clock.t // 60) % 50 / 10:.1f}") if c[:7] == "pw157ou" else h
H.site.page = _vary
for hms, kw in [("09:00:00", {}), ("09:36:00", {}), ("09:51:00", {}), ("09:56:00", {}), ("10:01:00", {}), ("10:04:00", {}), ("10:06:00", {}), ("10:11:00", {}), ("10:16:00", {}), ("10:18:00", {}), ("10:19:00", {}), ("10:32:00", {"results": True}), ("10:33:00", {})]:
    for k, v in kw.items(): setattr(H.site, k, v)
    H.run(hms, tmp); buf = io.StringIO()
    with contextlib.redirect_stdout(buf): H.prerace.print_anchors(str(tmp / "data"), DATE)
    anc += buf.getvalue() + "".join(H.xanc); H.xanc.clear()


def check(root, text=None):
    lf = root / "log.txt"; lf.write_text(anc if text is None else text); lines = []
    return CK.main(["x", DATE, str(lf), str(root / "raw")], root=root, out=lines.append), "\n".join(lines)


rc, txt = check(tmp); assert rc == 0 and "不一致 0、元のページが見つからない 0" in txt, txt[-600:]


def clone():
    t2 = pathlib.Path(tempfile.mkdtemp(prefix="prerace_")); [shutil.copytree(tmp / d, t2 / d) for d in ("data", "odds", "raw")]; return t2
t2 = clone(); Ox = H.Store(t2 / "odds"); ex = Ox.read(f"live/{DATE}.json"); r2 = ex["races"][f"{DATE}-06-02"]; r15 = Ox.read(f"extra/{DATE}.json")["races"][f"{DATE}-06-02"]; assert "15" in r15 and "10" in r2
r2["10"] = {**r15["15"], "at": r2["10"]["at"], "mins": r2["10"]["mins"], "fetched": r2["10"]["fetched"]}; Ox.write(f"live/{DATE}.json", ex, gz=True)
rc, txt = check(t2); assert rc == 1 and "保存された値が元のページと合わない" in txt, txt[-400:]
t2 = clone(); Dx = H.Store(t2 / "data"); res = Dx.read(f"results/{DATE}.json"); res["races"].pop(f"{DATE}-06-01"); Dx.write(f"results/{DATE}.json", res)
rc, txt = check(t2); assert rc == 1 and "結果のファイルに無い" in txt
t2 = clone(); Ox = H.Store(t2 / "odds"); e = Ox.read(f"exotic/{DATE}.json"); e["races"].pop(f"{DATE}-06-02"); Ox.write(f"exotic/{DATE}.json", e, gz=True)
rc, txt = check(t2); assert rc == 1 and "確定の3連系オッズ" in txt
t2 = clone(); Dx = H.Store(t2 / "data"); lv = Dx.read(f"live/{DATE}.json"); m = next(k for k, v in lv["races"][f"{DATE}-06-01"]["tf"].items() if v)
lv["races"][f"{DATE}-06-01"]["tf"][m]["odds"]["1"]["win"] = 99.9; Dx.write(f"live/{DATE}.json", lv)
rc, txt = check(t2); assert rc == 1 and "単複" in txt and "合わない" in txt
t2 = clone(); Dx = H.Store(t2 / "data"); f0 = H.prerace._chunks(Dx, "ledger", DATE)[0]; c0 = Dx.read(f"ledger/{DATE}/{f0.name}"); c0[0]["type"] = "page"; H.prerace._write(Dx, f"ledger/{DATE}/{f0.name}", c0)
rc, txt = check(t2); assert rc in (1, 2) and rc != 0
ok.append("24 確認の道具：15分前の値を10分前に写す・単複の値を変える・結果を1レース消す・確定オッズを1レース消す、はどれも食い違い（終了1）。最初の行が予定でない台帳は問題なしにならない")

# ---------- 25：追加の時点が途中で失敗したら、その時点は保存しない（取れた分だけで埋めない。第9回の監査 D8d）
for bad_kind in ("pw158ou", "pw157ou", "pw155ou"):
    H = load(FULL); H.site.races = {("06", 1): "10:00"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:31:00", {})])
    _, lg, en = day(H, [("09:45:00", {"fail": {bad_kind}})], tmp)
    xx = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"].get(f"{DATE}-06-01", {})
    fl = H.prerace.read_fetchlog(H.Store(tmp / "data"), DATE)
    assert "15" not in xx and any(n.get("what") == "オッズ（追加の時点）" and n.get("type") == "failed" for n in fl["notes"]), (bad_kind, sorted(xx), [n for n in fl["notes"] if n.get("type") == "failed"][:3])
    _, lg, en = day(H, [("09:46:00", {})], tmp)   # 次の分に、まだ期限内なら取り直す
    xx = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"].get(f"{DATE}-06-01", {})
    assert "15" in xx and xx["15"]["at"].startswith("2099-12-31T09:46"), (bad_kind, sorted(xx))
ok.append("25 追加の時点で3連単・3連複・枠連〜馬単のどれかのページが取れなければ、その時点は保存せず失敗を記録し、次の分に取り直す")
# ---------- 26：取れた15分前を「取れなかった」と記録しない（第10回の監査 問題2）
H = load(FULL); H.site.races = {("06", 1): "10:00"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:31:00", {}), ("09:45:00", {}), ("09:50:00", {}), ("09:55:00", {})])
xx = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"][f"{DATE}-06-01"]; fl = H.prerace.read_fetchlog(H.Store(tmp / "data"), DATE)
assert "15" in xx and not [n for n in fl["notes"] if n["type"] == "missed" and 15 in (n.get("marks") or [])], [n for n in fl["notes"] if n["type"] == "missed"]
ok.append("26 15分前を取れた日は、取得の記録に「15分前を取れなかった（missed）」を書かない")
# ---------- 27：追加の時点を取れずに、これまでの時点（10分前）の期限に入ったら、取れなかったこと（missed）を記録する（変異 D8f）
H = load(FULL); H.site.races = {("06", 1): "10:00"}
tmp, _, _ = day(H, [("09:00:00", {}), ("09:31:00", {}), ("09:45:00", {"fail": {"pw157ou"}}), ("09:50:00", {})])   # 09:45 は取れず、次は 09:50（10分前の期限）
xx = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"].get(f"{DATE}-06-01", {}); fl = H.prerace.read_fetchlog(H.Store(tmp / "data"), DATE)
mx = [n for n in fl["notes"] if n["type"] == "missed" and "追加の時点" in str(n.get("what"))]
assert "15" not in xx and mx and 15 in mx[0]["marks"], (sorted(xx), mx)
ok.append("27 追加の時点を取れないまま、これまでの時点の期限に入ったら、取れなかったこと（missed、15分前）を記録し、後から埋めない")
# ---------- 28：台帳の取得の記録の行にも保存時刻がある（変異 P13）
ent = H.prerace.read_ledger(H.Store(tmp / "data"), DATE); fe = [e for e in ent if e.get("type") == "fetchlog"]
assert fe and all(e.get("saved") and e.get("sha256") for e in fe), fe[:2]
ok.append("28 台帳の取得の記録の行（ハッシュ）にも保存時刻がある")
# ---------- 29：設定なしでは SIGTERM の扱いを変えない（本番と同じく、その場で終わる）。設定ありでは後始末をして記録を残す（第13回の監査 S5）
import subprocess, textwrap
def sig_run(cfg):
    src = src_with(cfg); tmp = pathlib.Path(tempfile.mkdtemp(prefix="sig_")); (tmp / "raw").mkdir()
    code = textwrap.dedent(f"""
        import sys, os, signal
        sys.path.insert(0, {str(ROOT / 'scripts')!r}); import prerace_harness as harness
        H = harness.load({str(src)!r}); H.site.races = {{("06", 1): "10:00"}}
        class T(Exception):
            def __init__(self, *a): os.kill(os.getpid(), signal.SIGTERM); super().__init__(*a)
        H.run("09:00:00", __import__("pathlib").Path({str(tmp)!r})); H.site.raise_on = "pw151ou"; H.site.raise_exc = T
        import contextlib, io
        H.clock.set("09:31:00"); sys.argv = ["daily.py", "--data", {str(tmp / 'data')!r}, "--odds", {str(tmp / 'odds')!r}, "--done-flag", {str(tmp / 'done')!r}, "--date", harness.DATE, "--raw", {str(tmp / 'raw')!r}]
        H.daily.main()
        """)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, "APP_PASS": "test-only-not-real", "KEIYOMI_DEV": "0"}, timeout=600)
    return p.returncode, tmp
rc0, _ = sig_run(None); rc1, t1 = sig_run(FULL)
H1 = load(FULL); n1 = [n for n in H1.prerace.read_fetchlog(H1.Store(t1 / "data"), DATE)["notes"] if n["type"] == "run_error"]
assert rc0 == -15 and rc1 != -15 and n1 and n1[0]["err"] == "Cancelled", (rc0, rc1, n1)
ok.append(f"29 SIGTERM：設定なしは本番と同じくその場で終わる（終了コード {rc0}）。設定ありは後始末をして記録（run_error、Cancelled）を残す（終了コード {rc1}）")
# ---------- 29b：取り消し（SIGTERM・SIGINT）が後始末（保存と記録）の途中に届いても、後始末を終えてから終わる（第6回指示書 第3項「後始末途中のキャンセル」）
def sig_run2(cfg):
    src = src_with(cfg); tmp = pathlib.Path(tempfile.mkdtemp(prefix="sig2_")); (tmp / "raw").mkdir()
    code = textwrap.dedent(f"""
        import sys, os, signal
        sys.path.insert(0, {str(ROOT / 'scripts')!r}); import prerace_harness as harness
        H = harness.load({str(src)!r}); H.site.races = {{("06", 1): "10:00"}}
        class T(Exception):
            def __init__(self, *a): os.kill(os.getpid(), signal.SIGTERM); super().__init__(*a)
        H.run("09:00:00", __import__("pathlib").Path({str(tmp)!r})); H.site.raise_on = "pw153ou"; H.site.raise_exc = T
        w0 = H.daily.prerace.write_raw; hit = []
        def w(R, rel, raw):
            if not hit:
                hit.append(1); os.kill(os.getpid(), signal.SIGTERM); os.kill(os.getpid(), signal.SIGINT)   # 後始末の途中に2回目の取り消し
            return w0(R, rel, raw)
        H.daily.prerace.write_raw = w
        H.clock.set("09:31:00"); sys.argv = ["daily.py", "--data", {str(tmp / 'data')!r}, "--odds", {str(tmp / 'odds')!r}, "--done-flag", {str(tmp / 'done')!r}, "--date", harness.DATE, "--raw", {str(tmp / 'raw')!r}]
        try:
            H.daily.main()
        finally:
            print("HIT", len(hit))
        """)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, "APP_PASS": "test-only-not-real", "KEIYOMI_DEV": "0"}, timeout=600)
    return p.returncode, tmp, p.stdout
rc2, t2_, out2 = sig_run2(FULL)
H2 = load(FULL); D2 = H2.Store(t2_ / "data"); ent2 = H2.prerace.read_ledger(D2, DATE); listed2 = {e["file"] for e in ent2 if e.get("type") == "fetchlog"}
ch2 = [f.name for f in H2.prerace._chunks(D2, "fetchlog", DATE)]
bad2 = H2.prerace.verify(D2, H2.Store(t2_ / "raw"), DATE)
assert "HIT 1" in out2 and rc2 != 0 and ch2 and set(ch2) <= listed2 and not bad2, (rc2, out2[-300:], ch2, listed2, bad2[:3])
rc2c, txt2 = check(t2_, ""); lines2 = txt2.splitlines()
assert rc2c in (0, 2) and not [l for l in lines2 if "食い違い:" in l], (rc2c, [l for l in lines2 if "食い違い" in l][:4])
ok.append(f"29b 後始末の途中に SIGTERM と SIGINT が届いても、保存と記録を終えてから終わる（終了コード {rc2}）。台帳・記録・元データは食い違いなし（確認の道具 終了{rc2c}）")
# ---------- 30：追加の時点を受け取ったのが発走予定時刻より後なら、発走後の印（after_post）を付ける（第13回の監査 D6f）
# 通常は待ち時間（8秒）と分の締め切りがあるので起きないが、時計の飛び（休止からの復帰・時刻合わせ）で起きうる。そのときに印が無いと、発走後の値が研究データに混ざる
H = load(FULL); H.site.races = {("06", 1): "10:00"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:31:00", {})])
H.auto_extra = False; post_t = T("10:00").timestamp()
def _jump(c, t):
    if c[:7] == "pw157ou" and t < post_t: H.clock.t = post_t + 5   # 3連複のページを待つ間に時計が発走後へ飛ぶ
    return 0.3
H.site.latency = _jump
H.run("09:45:10", tmp, extra=["--extra-only", "--until", str(int(post_t) + 600)])
xx = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"].get(f"{DATE}-06-01", {})
assert "15" in xx and xx["15"]["after_post"] is True, xx.get("15", {}).get("after_post")
H.site.latency = 0.3; H.auto_extra = True
H2 = load(FULL); H2.site.races = {("06", 1): "10:00"}; tmpb, _, _ = day(H2, [("09:00:00", {}), ("09:31:00", {}), ("09:45:00", {})])
yy = harness.with_extra(H2.Store(tmpb / "odds"), DATE)["races"][f"{DATE}-06-01"]; assert yy["15"]["after_post"] is False
ok.append("30 追加の時点の途中で時計が発走後へ飛んだら、その時点に発走後の印（after_post=True）を付ける。ふだんの15分前は False")
# 30b 本番と同じ締め切り（分の中、境目の8秒前）で、最後のページ（馬単）を待つ間に時計が発走後へ飛ぶ：時点は保存され、発走後の印が付く（第14回の監査 V6b）
H = load(FULL); H.site.races = {("06", 1): "10:00"}; tmp, _, _ = day(H, [("09:00:00", {}), ("09:31:00", {})])
H.auto_extra = False
def _jump2(c, t):
    if c[:7] == "pw156ou" and t < post_t: H.clock.t = post_t + 5
    return 0.3
H.site.latency = _jump2; H.clock.set("09:45:00")
until_ = int(H.clock.t) + 60 - 8   # ワークフローと同じ形の締め切り
H.run("09:45:10", tmp, extra=["--extra-only", "--until", str(until_)])
xx = harness.with_extra(H.Store(tmp / "odds"), DATE)["races"].get(f"{DATE}-06-01", {})
assert "15" in xx and xx["15"]["after_post"] is True, xx.get("15", {}).get("after_post")
H.site.latency = 0.3; H.auto_extra = True
ok.append("30b 本番と同じ締め切りで、最後のページ（馬単）を待つ間に時計が発走後へ飛んでも、その時点に発走後の印が付く")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
