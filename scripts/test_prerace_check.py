"""確認の道具（scripts/check_prerace.py）の誤報の再発防止テスト。独立監査 第6回の場面（t02_check・t02b・t02c・t02d）を取り込んだ。
偽のサイト・仮想の時計。JRA にはアクセスしない。中身は架空。合言葉は試験用。
改変の無い日は、どの場面でも「食い違い」（終了1）を出さないこと、発走後の印が元のページの受け取り時刻と合うことを確かめる。
使い方：python3 scripts/test_prerace_check.py"""
import os, sys, io, json, shutil, pathlib, tempfile, contextlib, importlib.util, datetime as dt, copy
os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0")
SRC = pathlib.Path(__file__).resolve().parent.parent; WORK = pathlib.Path(tempfile.mkdtemp(prefix="prerace_check_"))
sys.path.insert(0, str(SRC / "scripts"))
import prerace_harness as harness
import functools
DATE = harness.DATE; JST = harness.JST
def T(hms): return dt.datetime.strptime(DATE + hms, "%Y%m%d%H:%M:%S").replace(tzinfo=JST).timestamp()
def load():
    H = harness.load(SRC)
    import store, crypt
    if not hasattr(crypt.data_key, "cache_info"): ck = functools.lru_cache(None)(crypt.data_key); crypt.data_key = ck; store.data_key = ck
    import notify; notify.send = lambda *a, **k: True
    return H
def vary(H):
    p0 = H.site.page
    def page(c):   # 値が時刻で変わる（別の時点の値を写したら分かるように）
        h = p0(c); k = int(H.clock.t // 60) % 50
        if c[:7] == "pw157ou": h = h.replace("45.6", f"{45.6 + k / 10:.1f}")
        if c[:7] == "pw151ou": h = h.replace(">7778.0<", f">{7778.0 + k:.1f}<")
        if c[:7] == "pw154ou": h = h.replace(">5.5<", f">{5.5 + k / 10:.1f}<")
        return h
    H.site.page = page
def run_at(H, ts, tmp, extra=()):
    H.clock.t = ts
    sys.argv = ["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--done-flag", str(tmp / "done"), "--date", DATE, "--raw", str(tmp / "raw"), *extra]
    buf = io.StringIO(); end = "ok"
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try: H.daily.main()
        except SystemExit as e: end = f"SystemExit({e.code})"
        except BaseException as e: end = f"{type(e).__name__}: {e}"
    if not extra:   # ワークフローと同じく、予想と保存の後の分の残り時間に追加の時点（15分前）の起動も行う
        H.extra_stage(tmp, 0.0)
    a = io.StringIO()
    with contextlib.redirect_stdout(a): H.prerace.print_anchors(str(tmp / "data"), DATE)
    x = "".join(l + "\n" for l in buf.getvalue().splitlines() if l.startswith("ANCHOR-PRE")) + "".join(H.xanc); H.xanc.clear()   # 取得の回の実行ログの控え（ANCHOR-PRE src=run）と、追加の起動の控え（ANCHOR-EXTRA）
    return buf.getvalue(), end, a.getvalue() + x
spec = importlib.util.spec_from_file_location("check_prerace", SRC / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)
def check(root, anc):
    lf = root / "log.txt"; lf.write_text(anc); lines = []
    rc = CK.main(["x", DATE, str(lf), str(root / "raw")], root=root, out=lines.append)
    return rc, lines
def day(H, tmp, start="09:00:00", end="10:40:00", preview=False, every=60, parse_delay=0.0, offs=0.0):
    anc = ""; ends = []
    if preview:   # 前日の夜（日付は前日）に --preview。本番の preview.yml と同じく daily.py --preview（設定ありでも台帳には載らない）
        o, e, a = run_at(H, T("20:00:00") - 86400, tmp, ["--preview"]); anc += a; ends.append(("preview", e))
    if parse_delay:
        f0 = H.daily.jra.parse_odds_tf
        def slow(html):
            H.clock.t += parse_delay; return f0(html)
        H.daily.jra.parse_odds_tf = slow
    t = T(start) + offs
    while t < T(end):
        o, e, a = run_at(H, t, tmp); anc += a; ends.append((dt.datetime.fromtimestamp(t, JST).strftime("%H:%M:%S.%f")[:10], e))
        if (tmp / "done").exists(): break
        t = (int(H.clock.t) // 60 + 1) * 60 + offs
    if parse_delay: H.daily.jra.parse_odds_tf = f0
    return anc, ends
def clone(tmp):
    t2 = pathlib.Path(tempfile.mkdtemp(prefix="a11chk_", dir=str(WORK)))
    for d in ("data", "odds", "raw"):
        if (tmp / d).exists(): shutil.copytree(tmp / d, t2 / d)
    return t2
def summary(rc, lines):
    keep = [l for l in lines if "食い違い" in l or "判定できない" in l or "結果:" in l or "照合" in l or "発走予定時刻より後" in l]
    return f"rc={rc}\n      " + "\n      ".join(keep[:12])
def base_day(preview=False, races=None, latency=0.3, **kw):
    H = load(); H.site.races = races or {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H.site.latency = latency; vary(H)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tmp / "raw").mkdir()
    # 結果は発走12分後から出る
    p0 = H.site.page
    def page(c):
        H.site.results = H.clock.t >= T("10:12:00"); return p0(c)
    H.site.page = page
    anc, ends = day(H, tmp, preview=preview, **kw)
    return H, tmp, anc, ends

ok = []


def no_false_alarm(label, rc, lines):
    bad = [l for l in lines if "食い違い" in l and "結果:" not in l]
    assert rc in (0, 2) and not bad, (label, rc, bad[:4])


# S0 ふつうの日
H, tmp, anc, ends = base_day(); rc, lines = check(tmp, anc); assert rc == 0, (rc, lines[-6:]); ok.append("S0 ふつうの日：問題なし（終了0）")
# S1 前日の夜の取得あり（本番の preview.yml と同じ流れ）
H, tmp, anc, ends = base_day(preview=True); lv = H.Store(tmp / "data").read(f"live/{DATE}.json")
assert any(r["tf"].get("前日") for r in lv["races"].values()), "前日の時点が無い（場面を通っていない）"
rc, lines = check(tmp, anc); assert rc == 0, (rc, [l for l in lines if "食い違い" in l][:4]); ok.append("S1 前日の取得がある日：問題なし。前日の時点は照合の対象外")
# S2 読み取りに0.4秒かかり、発走の直前に受け取る回がある（回の始めをずらして20通り）
codes = {}
for offs in [50 + i * 0.5 for i in range(20)]:
    H, tmp, anc, ends = base_day(races={("06", 1): "10:00", ("06", 2): "10:20"}, start="09:57:00", end="10:40:00", parse_delay=0.4, offs=offs, latency=0.3)
    rc, lines = check(tmp, anc); no_false_alarm(f"S2 offs={offs}", rc, lines); codes[rc] = codes.get(rc, 0) + 1; shutil.rmtree(tmp, ignore_errors=True)
ok.append(f"S2 発走の直前に受け取る回（20通り）：食い違いなし {codes}")
# S3 3連単へのリンクだけ無いレース
H = load(); H.site.races = {("06", 1): "10:00", ("05", 1): "10:00"}; vary(H)
p1 = H.site.page
def page3(c):
    H.site.results = H.clock.t >= T("10:12:00"); h = p1(c)
    import re
    return re.sub(r"pw158ou\S+", "", h) if c[:7] == "pw151ou" and H.site.key("05", 1) in c and H.clock.t < T("10:00:00") else h
H.site.page = page3
tmp = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tmp / "raw").mkdir()
anc, ends = day(H, tmp, end="10:20:00"); rc, lines = check(tmp, anc); no_false_alarm("S3", rc, lines); ok.append(f"S3 3連単へのリンクだけ無いレース：食い違いなし（終了{rc}）")
# S4 3場同時刻・通信3秒（発走をまたいで取る回）
H, tmp, anc, ends = base_day(races={("06", 1): "10:00", ("05", 1): "10:00", ("07", 1): "10:00", ("06", 2): "10:30"}, latency=3.0, offs=20)
rc, lines = check(tmp, anc); no_false_alarm("S4", rc, lines)
lv = H.Store(tmp / "data").read(f"live/{DATE}.json"); ex = H.Store(tmp / "odds").read(f"live/{DATE}.json")
nap = sum(1 for r in lv["races"].values() for v in r["tf"].values() if v and v.get("after_post")) + sum(1 for v in ex["races"].values() for x in v.values() if x.get("after_post"))
assert nap > 0, "発走をまたいで取る場面を通っていない"; ok.append(f"S4 発走をまたいで取る回：食い違いなし（終了{rc}）、印つきの時点 {nap}")
# S5 15分前を取り損ねて次の分に取り直す
H = load(); H.site.races = {("06", 1): "10:00", ("06", 2): "10:20"}; vary(H); p5 = H.site.page
H.site.latency = lambda c, t: 9.0 if (c[:7] == "pw158ou" and c[9:11] == "06" and T("09:45:00") <= t < T("09:46:00")) else 0.3
def page5(c):
    H.site.results = H.clock.t >= T("10:12:00"); return p5(c)
H.site.page = page5
tmp = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tmp / "raw").mkdir()
anc, ends = day(H, tmp, end="10:40:00"); rc, lines = check(tmp, anc); assert rc == 0, (rc, [l for l in lines if "食い違い" in l][:4]); ok.append("S5 15分前を取り直した日：問題なし")
# S6 3連系の印：要求は発走前、受け取りは発走後（通信3秒、回の始めを30〜58秒ずらす）
mism = 0; seen = 0
for offs in range(30, 60, 4):
    H, tmp, anc, ends = base_day(races={("06", 1): "10:00", ("06", 2): "10:30"}, start="09:57:00", end="10:16:00", offs=offs, latency=3.0)
    D = H.Store(tmp / "data"); ent = H.prerace.read_ledger(D, DATE, []); x = H.Store(tmp / "odds").read(f"live/{DATE}.json")["races"][f"{DATE}-06-01"].get("1")
    if x and x["fetched"]["first"]:
        pages = [e for e in ent if e.get("type") == "page" and e.get("rid") == f"{DATE}-06-01" and x["fetched"]["first"] <= e["t"] <= x["fetched"]["last"]]
        last_done = max(e["done"] for e in pages); seen += 1
        if (dt.datetime.fromisoformat(last_done).timestamp() >= T("10:00:00")) != x["after_post"]: mism += 1
    rc, lines = check(tmp, anc); no_false_alarm(f"S6 offs={offs}", rc, lines); shutil.rmtree(tmp, ignore_errors=True)
assert seen and mism == 0, (seen, mism); ok.append(f"S6 3連系の印は最後に受け取った時刻で判定（{seen}通りで食い違い0）")
# S7 開催中に設定を切った日（09:45 以後は設定なしの動き）
H = load(); H.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H.site.latency = 0.3; vary(H); p7 = H.site.page
def page7(c):
    H.site.results = H.clock.t >= T("10:12:00"); return p7(c)
H.site.page = page7
tmp = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tmp / "raw").mkdir()
anc, _ = day(H, tmp, end="09:45:00"); H.daily.CFG = {}; H.daily.EX_MARKS = list(H.daily.LEGACY_EX); t = T("09:45:00")
while t < T("10:45:00"):
    o, e, a = run_at(H, t, tmp); anc += a
    if (tmp / "done").exists(): break
    t = (int(H.clock.t) // 60 + 1) * 60
rc, lines = check(tmp, anc); no_false_alarm("S7", rc, lines); ok.append(f"S7 開催中に設定を切った日：食い違いなし（終了{rc}）。切った後の時点は照合の対象外")
# ---------- 第7回の監査を受けて：誤報（FA1）と、改変を出すこと（見逃しの再発防止） ----------
import re
R1, R5 = f"{DATE}-06-01", f"{DATE}-05-01"
# FA1 3連系・2連系へのリンクが単複のページに1つも無いレース
H = load(); H.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H.site.latency = 0.3; vary(H); pf = H.site.page
def pagef(c):
    H.site.results = H.clock.t >= T("10:12:00"); h = pf(c)
    return re.sub(r"pw15[345678]ou\S+", "", h) if c[:7] == "pw151ou" and H.site.key("05", 1) in c and H.clock.t < T("10:00:00") else h
H.site.page = pagef
tmp = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tmp / "raw").mkdir()
anc, _ = day(H, tmp, end="10:45:00"); rc, lines = check(tmp, anc); no_false_alarm("FA1", rc, lines)
assert any("リンクが無く空" in l and "リンクが無く空 0" not in l for l in lines), "リンクなしの場面を通っていない"
ok.append(f"FA1 3連系・2連系へのリンクが全部無いレース：食い違いなし（終了{rc}）")
# 改変した日：どれも終了1（食い違い）になること
H, tmp, anc, ends = base_day(end="10:45:00"); rc0, l0 = check(tmp, anc); assert rc0 == 0, l0[-5:]
L = f"live/{DATE}.json"
def ed(S, rel, f, gz=False):
    x = S.read(rel); f(x); S.write(rel, x, gz=gz)
def TM(name, fn, want=None):
    t2 = clone(tmp); fn(H.Store(t2 / "data"), H.Store(t2 / "odds")); rc, lines = check(t2, anc); shutil.rmtree(t2, ignore_errors=True)
    bad = [l for l in lines if "食い違い:" in l]
    assert rc == 1 and (want is None or any(want in l for l in bad)), (name, rc, bad[:3], lines[-4:])
    ok.append(f"{name}：食い違いとして検出（終了1）")
def v_out(at):
    def f(x):
        v = x["races"][R1]["tf"]["10"]; v["odds"]["2"]["pmin"] = 9.9; v["at"] = at
    return f
TM("TM1 単複の値を書き換え、取得時刻を台帳の範囲より後に", lambda D, O: ed(D, L, v_out("2099-12-31T12:00:00+09:00")), "合わない")
TM("TM2 単複の値を書き換え、取得時刻を前日の夜に", lambda D, O: ed(D, L, v_out("2099-12-30T21:00:00+09:00")), "合わない")
TM("TM3 単複の値を書き換え、取得時刻を範囲内のページの無い時刻に", lambda D, O: ed(D, L, v_out("2099-12-31T09:50:30+09:00")))
def ex_hide(x):
    v = x["races"][R1]["10"]; v.update({k: x["races"][R1]["30"][k] for k in ("trio", "tri")}); v.pop("fetched", None); v.pop("after_post", None)
TM("TM4 3連系の値を別の時点の値にし、取った時刻の記録を消す", lambda D, O: ed(O, L, ex_hide, True), "取った時刻の記録が無い")
def ex_out(x):
    v = x["races"][R1]["10"]; v.update({k: x["races"][R1]["30"][k] for k in ("trio", "tri")}); v["fetched"] = None; v["at"] = "2099-12-31T12:00:00+09:00"
TM("TM5 3連系の値を書き換え、記録を消し取得時刻を範囲の外に", lambda D, O: ed(O, L, ex_out, True), "合わない")
def ren(x):
    tf = x["races"][R1]["tf"]; v = tf.pop("10"); v["odds"]["2"]["pmin"] = 9.9; tf["前日"] = v
TM("TM6 単複10分前を「前日」の名前に付け替え", lambda D, O: ed(D, L, ren), "前日")
def apf(x):
    for r in x["races"].values():
        for v in r["tf"].values():
            if v: v["after_post"] = True
TM("TM7 単複の発走後の印を全部付ける", lambda D, O: ed(D, L, apf), "発走後の印")
def apx(x):
    for v in x["races"].values():
        for y in v.values():
            if y and "after_post" in y: y["after_post"] = not y["after_post"]
TM("TM8 3連系の発走後の印を反対にする", lambda D, O: ed(O, L, apx, True), "発走後の印")
def tf_swap(x):
    tf = x["races"][R1]["tf"]; tf["10"]["odds"] = tf["30"]["odds"]
TM("TM9 単複10分前の値を30分前の値に（値の照合）", lambda D, O: ed(D, L, tf_swap), "元のページと合わない")
def drop_race(x): x["races"].pop(R5)
TM("TM10 予定のレースを live から消す", lambda D, O: ed(D, L, drop_race), "予定のレースが live に無い")
def add_res(x): x["races"][f"{DATE}-09-01"] = x["races"][R1]
TM("TM11 予定に無いレースの結果を足す", lambda D, O: ed(D, f"results/{DATE}.json", add_res), "予定に無いレース")
def drop_pr(x): x["races"].pop(R1)
TM("TM12 確定の枠連〜馬単オッズを1レース消す", lambda D, O: ed(O, f"pairs/{DATE}.json", drop_pr, True), "枠連〜馬単")
def ren2(x):
    tf = x["races"][R1]["tf"]; v = tf.pop("10"); v["odds"]["2"]["pmin"] = 9.9; v["at"] = "2099-12-30T21:00:00+09:00"; tf["参考"] = v
TM("TM13 単複10分前を知らない名前に付け替え（取得時刻は前日の夜）", lambda D, O: ed(D, L, ren2), "知らない時点の名前")
# ---------- 第8回の監査を受けて：すり抜けの再発防止（B1〜B7）と、見逃した変異の場面 ----------
P = dt.datetime.fromisoformat
ent = H.prerace.read_ledger(H.Store(tmp / "data"), DATE, []); pages = [e for e in ent if e["type"] == "page"]
post1 = dt.datetime.strptime(DATE + "10:00", "%Y%m%d%H:%M").replace(tzinfo=JST)
def b1(x): tf = x["races"][R1]["tf"]; tf["10"] = dict(tf["5"])
TM("B1 単複10分前を5分前の値・取得時刻・残り分数で置き換え（後の情報を前の時点へ）", lambda D, O: ed(D, L, b1))
def b1b(x): tf = x["races"][R1]["tf"]; tf["30"] = dict(tf["1"])
TM("B1b 単複30分前を1分前の値・取得時刻・残り分数で置き換え", lambda D, O: ed(D, L, b1b))
def b14(x):
    tf = x["races"][R1]["tf"]; v = dict(tf["30"]); v["at"] = tf["10"]["at"]; tf["10"] = v   # 30分前の値と残り分数を、10分前の時刻のまま
TM("TM14 単複10分前に30分前の値と残り分数を入れる（残り分数の上限）", lambda D, O: ed(D, L, b14), "残り分数")
fin = [e for e in pages if e.get("rid") == R1 and e["kind"] == "pw151ou" and P(e["done"]) >= post1]
assert fin, "結果の段の単複のページが無い（場面を通っていない）"
def b2(x, keep_ap=False):
    e = fin[0]; raw = H.prerace.read_raw(H.Store(tmp / "raw"), e["file"]).decode("cp932", errors="replace")
    v = x["races"][R1]["tf"]["1"]; at = P(e["done"]).replace(microsecond=0)
    v["odds"] = {str(k): y for k, y in H.jra.parse_odds_tf(raw).items()}; v["at"] = at.isoformat(timespec="seconds"); v["mins"] = round((post1 - at).total_seconds() / 60, 1)
    if keep_ap: v["after_post"] = True
    else: v.pop("after_post", None)
TM("B2 単複1分前を確定オッズのページに（残り分数は負、発走後の印の鍵を消す）", lambda D, O: ed(D, L, b2))
TM("B2b 同じく発走後の印は付けたまま", lambda D, O: ed(D, L, lambda x: b2(x, True)))
def b3(x): v = x["races"][R1]; v["10"].update({k: v["1"][k] for k in ("trio", "tri", "fetched", "after_post")})
TM("B3 3連系10分前を1分前の値と取った時刻の記録で置き換え（取得時刻・残り分数は元のまま）", lambda D, O: ed(O, L, b3, True))
fin7 = [e for e in pages if e.get("rid") == R1 and e["kind"] in ("pw157ou", "pw158ou") and P(e["done"]) >= post1]
def b3b(x):
    import odds_codec
    v = x["races"][R1]["1"]; S = H.Store(tmp / "raw")
    for kind, key, ordered, parse in (("pw157ou", "trio", False, H.jra.parse_odds_trio), ("pw158ou", "tri", True, H.jra.parse_odds_trifecta)):
        e = [q for q in fin7 if q["kind"] == kind][0]; raw = H.prerace.read_raw(S, e["file"]).decode("cp932", errors="replace")
        v[key] = odds_codec.pack(v["nos"], parse(raw), ordered)
    v["fetched"] = {"first": min(q["t"] for q in fin7), "last": max(q["t"] for q in fin7), "done": max(q["done"] for q in fin7), "pages": len(fin7)}
    v.pop("after_post", None)
if fin7: TM("B3b 3連系1分前を確定の3連系に（取った時刻の記録を結果の段のページに、印の鍵を消す）", lambda D, O: ed(O, L, b3b, True))
def b4(x):
    tf = x["races"][R1]["tf"]; v = tf.pop("10"); v["odds"]["2"]["pmin"] = 9.9; v["at"] = "2099-12-30T21:00:00+09:00"; tf["前日"] = v
TM("B4 単複10分前を「前日」に付け替え、取得時刻も前日の夜に", lambda D, O: ed(D, L, b4))
def b5(x):
    for r in x["races"].values():
        for v in r["tf"].values():
            if v: v.pop("after_post", None)
TM("B5 単複の発走後の印の鍵を全部消す", lambda D, O: ed(D, L, b5), "鍵が無い")
def b6(x): x["races"][R1]["tf"]["10"]["mins"] = -3.0
TM("B6 単複10分前の残り分数を負に", lambda D, O: ed(D, L, b6), "残り分数")
# 発走をまたいで取る日：live の発走予定時刻を書き換えて印を隠す（B7）
H2, tmp2, anc2, _ = base_day(races={("06", 1): "10:00", ("05", 1): "10:00", ("07", 1): "10:00", ("06", 2): "10:30"}, latency=3.0, offs=20, end="10:55:00")
lv2 = H2.Store(tmp2 / "data").read(L); ex2 = H2.Store(tmp2 / "odds").read(L)["races"]
marked = [(rid, m) for rid, r in lv2["races"].items() for m, v in r["tf"].items() if v and v.get("after_post")]
markedx = [(rid, m) for rid, v in ex2.items() for m, x in v.items() if x and x.get("after_post")]
assert marked or markedx, "発走をまたいで取る場面を通っていない"
def TM2(name, fn, want=None):
    t2 = clone(tmp2); fn(H2.Store(t2 / "data"), H2.Store(t2 / "odds")); rc, lines = check(t2, anc2); shutil.rmtree(t2, ignore_errors=True)
    bad = [l for l in lines if "食い違い:" in l]
    assert rc == 1 and (want is None or any(want in l for l in bad)), (name, rc, bad[:3])
    ok.append(f"{name}：食い違いとして検出（終了1）")
def b7(D, O):
    def f(x):
        for rid, m in marked: x["races"][rid]["tf"][m]["after_post"] = False
        for rid in {r for r, _ in marked} | {r for r, _ in markedx}: x["races"][rid]["post"] = "10:05"
    ed(D, L, f)
    def g(x):
        for rid, m in markedx: x["races"][rid][m]["after_post"] = False
    ed(O, L, g, True)
TM2("B7 live の発走予定時刻を後ろにずらし、発走後の印を全部外す", b7, "予定の一覧")
shutil.rmtree(tmp2, ignore_errors=True)

def day_with(hook=None, wr=None):
    Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c):
        Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
    Hx.site.page = pg
    if wr: wr(Hx)
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
    CFG0, EXM0 = dict(Hx.daily.CFG), list(Hx.daily.EX_MARKS)
    while t < T("10:45:00"):
        if hook: hook(Hx, t, CFG0, EXM0)
        o, e, x = run_at(Hx, t, tx); a += x
        if (tx / "done").exists(): break
        t = (int(Hx.clock.t) // 60 + 1) * 60
    return Hx, tx, a
# FA4 開催中（09:50）に反映した日：反映前の時点は照合できない（台帳の前）。誤報を出さない（変異 C3）
def h4(Hx, t, C0, E0):
    if t < T("09:50:00"): Hx.daily.CFG = {}; Hx.daily.EX_MARKS = list(Hx.daily.LEGACY_EX)
    else: Hx.daily.CFG = dict(C0); Hx.daily.EX_MARKS = list(E0)
Hx, tx, a = day_with(h4); rc, lines = check(tx, a); no_false_alarm("FA4", rc, lines)
ok.append(f"FA4 開催中に反映した日：食い違いなし（終了{rc}）")
# S7 を厳しく：設定を切った日は「判定できない」（終了2）と、その理由が出る（変異 K9）
def h7(Hx, t, C0, E0):
    if t >= T("09:45:00"): Hx.daily.CFG = {}; Hx.daily.EX_MARKS = list(Hx.daily.LEGACY_EX)
Hx, tx, a = day_with(h7); rc, lines = check(tx, a)
assert rc == 2 and any("台帳の記録が終わった後に保存された時点" in l for l in lines), (rc, lines[-6:])
ok.append("S7b 設定を切った日：判定できない（終了2）と理由が出る")
# 切った後の時点を、前の時点の値に書き換え、取得時刻を切った後へ動かす：残り分数との整合で検出（変異 K6：最大の秒数）
lv = Hx.Store(tx / "data").read(L); rid6 = f"{DATE}-06-02"
def k6(x):
    v = x["races"][rid6]["tf"]["30"]; v["odds"]["2"]["pmin"] = 9.9; v["at"] = (P(v["at"]) + dt.timedelta(seconds=420)).isoformat()
t2 = clone(tx); ed(Hx.Store(t2 / "data"), L, k6); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("合わない" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l][:3])
ok.append("TM15 切った後の範囲へ取得時刻を7分動かした改変：食い違い（終了1）")
# FA6・FP8 元データの書き込みが単複・3連複で失敗した回：判定できない（終了2）で、文言が原因を挙げる（変異 K10）
def w6(Hx):
    w0 = Hx.prerace.write_raw
    def wr(R, rel, raw):
        if ("pw151ou" in rel or "pw157ou" in rel) and T("09:50:00") <= Hx.clock.t < T("09:51:00"): raise OSError("試験用")
        return w0(R, rel, raw)
    Hx.prerace.write_raw = wr
Hx, tx, a = day_with(wr=w6); rc, lines = check(tx, a)
assert rc == 2 and any("元データの書き込みに失敗したページ" in l for l in lines) and any("3連系" in l and "書き込みに失敗" in l for l in lines), (rc, lines[-8:])
ok.append("FA6 元データの書き込みが単複・3連複で失敗した回：判定できない（終了2）、原因の文言あり")
# C13 台帳の最初の行が予定でない（連鎖ごと計算し直した改変）：控えが無くても食い違い
D3 = H.Store(tmp / "data"); ent3 = H.prerace.read_ledger(D3, DATE, [])
t3 = clone(tmp); S3 = H.Store(t3 / "data"); import hashlib
files = sorted((t3 / "data" / "enc" / "ledger" / DATE).glob("[0-9]*.json"))
for f in files: f.unlink()
new = []; prev = ""
for i, e in enumerate([x for x in ent3 if x["type"] != "schedule"]):
    e = {k: v for k, v in e.items() if k not in ("i", "prev", "h")}; e["i"] = i; e["prev"] = prev; e["h"] = H.prerace._link(prev, e); prev = e["h"]; new.append(e)
S3.write(f"ledger/{DATE}/00000.json", new)
rc3, l3 = check(t3, "")   # 控えも無い場合
assert rc3 == 1 and any("最初の行が予定レースの一覧でない" in l for l in l3), (rc3, l3[-6:])
shutil.rmtree(t3, ignore_errors=True)
ok.append("C13 台帳の最初の行（予定）を消して連鎖ごと計算し直した改変：控えが無くても食い違い")
# 残り分数の上下限だけが頼りになる改変（ほかの照合では見つからない形）：時点の名前だけを付け替える（値・時刻・残り分数・元のページはそのまま）
# 注：隣り合う時点（5分前→10分前）への付け替えは、残り分数がちょうど境目（5.0）のとき0.1分の丸めで区別できない（残るすき）。ここでは1つ飛ばしで確かめる
def r17(x): tf = x["races"][R1]["tf"]; tf["10"] = tf.pop("3")
TM("TM17 単複3分前を「10分前」の名前に付け替え（中身はそのまま）", lambda D, O: ed(D, L, r17), "残り分数")
def r18(x): tf = x["races"][R1]["tf"]; tf["3"] = tf.pop("10")
TM("TM18 単複10分前を「3分前」の名前に付け替え（中身はそのまま）", lambda D, O: ed(D, L, r18), "残り分数")
# ---------- 第9回の監査を受けて：レース名・場の付け替え（D3c）、結果の書き換え、時点の削除（V2〜V5）
RES = f"results/{DATE}.json"
def v19(x): x["races"][R1]["venue"] = "架空の場"
TM("TM19 結果の場名を別の場に付け替え", lambda D, O: ed(D, RES, v19), "venue")
def v19b(x):
    x["races"][R1]["jcd"] = "05"
TM("TM19b 結果の場コードを付け替え", lambda D, O: ed(D, RES, v19b))
def v20(x):
    rs = x["races"][R1]["runners"]; a0 = next(k for k in ("pos", "rank", "order", "chaku") if k in rs[0]) if rs and isinstance(rs[0], dict) else None
    if a0: rs[0][a0], rs[1][a0] = rs[1][a0], rs[0][a0]
    else: rs[0], rs[1] = rs[1], rs[0]
TM("TM20 結果の着順を入れ替え（元の結果のページと照合）", lambda D, O: ed(D, RES, v20), "結果：保存された値が元のページと合わない")
def v3(x): x["races"][R1]["tf"].pop("5")
TM("V3 単複5分前を消す", lambda D, O: ed(D, L, v3), "時点の削除")
def v4(x): x["races"][R1]["tf"]["5"] = None
TM("V4 単複5分前を「取れなかった」（None）に書き換える", lambda D, O: ed(D, L, v4), "時点の削除")
def v5(x): x["races"][R1].pop("10")
TM("V5 3連系10分前を消す", lambda D, O: ed(O, L, v5, True), "時点の削除")
def v2(x):
    v = x["races"][R1]; v["10"].update({k: v["1"][k] for k in ("trio", "tri", "fetched", "after_post")}); v.pop("1")
TM("V2 3連系1分前の値と取った時刻の記録を10分前に移し、1分前を消す", lambda D, O: ed(O, L, v2, True))
# 追加の時点（odds/extra）の改変
XF = f"extra/{DATE}.json"
assert H.Store(tmp / "odds").read(XF, {"races": {}})["races"], "追加の時点が1つも無い（場面を通っていない）"
def x21(D, O):
    xx = O.read(XF); lv_ = O.read(L)
    for rid, v in xx["races"].items(): lv_["races"].setdefault(rid, {}).update(v)
    O.write(L, lv_, gz=True)
TM("TM21 追加の時点をこれまでの3連系のファイルにも書く（予想が使うファイルへの混入）", x21, "同じ時点がある")
def x22(D, O):
    xx = O.read(XF); rid = next(iter(xx["races"])); v = xx["races"][rid]["15"]; lv_ = O.read(L)
    v.update({k: lv_["races"][rid]["10"][k] for k in ("trio", "tri")}); H.prerace._write(O, XF, xx)
TM("TM22 追加の時点（15分前）の値を10分前の値に書き換え", x22, "合わない")
# 第10回の監査を受けて
def e3(D, O):
    xx = O.read(XF); lv_ = O.read(L)
    for rid, v in xx["races"].items(): lv_["races"].setdefault(rid, {}).update(v)
    O.write(L, lv_, gz=True); (t_ := O.data / "enc" / XF).unlink()
TM("E3 15分前を予想の読むファイル（odds/live）に移し、追加の時点のファイルを消す", e3, "odds/live")
def r3(x):
    of = x["races"][R1]["odds_final"]; of.pop(next(iter(of)))
TM("R3 確定の単複オッズを1頭ぶん消す", lambda D, O: ed(D, RES, r3), "確定の単複オッズ")
# 想定外の例外で終わった回がある日（本体・追加の起動とも）：誤報を出さない
for where, kind in (("本体", "pw153ou"), ("追加の起動", "pw155ou")):
    Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c, Hx=Hx, px=px):
        Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
    Hx.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
    while t < T("10:45:00"):
        tt = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M")
        if where == "本体" and tt == "09:50": Hx.site.raise_on = kind
        if where == "追加の起動" and tt in ("09:45", "09:47"):   # 追加の起動のときだけ例外
            o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_; Hx.site.raise_on = kind; Hx.extra_stage(tx, 0.0); Hx.site.raise_on = None
        else:
            o, e, x_ = run_at(Hx, t, tx); a += x_
        Hx.site.raise_on = None
        if (tx / "done").exists(): break
        t = (int(Hx.clock.t) // 60 + 1) * 60
    fl_ = Hx.prerace.read_fetchlog(Hx.Store(tx / "data"), DATE)
    assert any(n["type"] == "run_error" or (n["type"] == "failed" and "想定外" in str(n.get("what"))) for n in fl_["notes"]), (where, "例外の場面を通っていない")
    rc, lines = check(tx, a); no_false_alarm(f"ERR {where}", rc, lines); ok.append(f"ERR {where}で想定外の例外が出た回がある日：食い違いなし（終了{rc}）")
# ---------- 第12回の監査・第5回指示書 第3項・第4項：異常が「実際に起きた」ことを確かめてから、正常・異常・判定不能を見る
import signal as _sig
class SigtermTrigger(Exception):   # 通信の途中で自分に SIGTERM を送る（GitHub の取り消しと同じ信号）。設定ありの daily は Cancelled にして後始末する
    def __init__(self, *a):
        os.kill(os.getpid(), _sig.SIGTERM); super().__init__(*a)

def ab_day(events, races=None, end="10:45:00"):
    """events: {"HH:MM": (属性, 値) の並び}。その分だけ偽のサイトの属性を変える。戻り値 (H, 保存先, 控え, その分の終わり方)"""
    Hx = load(); Hx.site.races = races or {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c, Hx=Hx, px=px):
        Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
    Hx.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); ends = {}
    old = _sig.getsignal(_sig.SIGTERM)
    try:
        while t < T(end):
            tt = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M")
            for k, v in events.get(tt, ()): setattr(Hx.site, k, v)
            o, e, x_ = run_at(Hx, t, tx); a += x_; ends[tt] = e
            Hx.site.fail = set(); Hx.site.raise_on = None; Hx.site.raise_exc = None; Hx.site.raise_when = None
            if (tx / "done").exists(): break
            t = (int(Hx.clock.t) // 60 + 1) * 60
    finally:
        _sig.signal(_sig.SIGTERM, old)
    return Hx, tx, a, ends

def notes_of(Hx, tx): return Hx.prerace.read_fetchlog(Hx.Store(tx / "data"), DATE)["notes"]

def del_between(Hx, tx, a, label, lo, hi, rids=None):
    """lo〜hi（秒の時刻）に受け取った時点を1つ消し、異常（時点の削除）になることを確かめる。除外・判定不能の幅が広がっていないかを見る（第13回の監査 S14・S17・S18）"""
    D0 = Hx.Store(tx / "data"); lv = D0.read(L)
    fl = [n for n in notes_of(Hx, tx) if n.get("type") == "failed"]
    cand = [(rid, m, v["at"]) for rid, r in lv["races"].items() if rids is None or rid in rids for m, v in (r.get("tf") or {}).items()
            if v and str(m).isdigit() and lo < dt.datetime.fromisoformat(v["at"]).timestamp() <= hi
            and not any(n.get("rid") == rid and abs(dt.datetime.fromisoformat(n["t"]).timestamp() - dt.datetime.fromisoformat(v["at"]).timestamp()) <= 90 for n in fl)]
    assert cand, (label, "消す時点が無い")
    rid, m, at = cand[0]
    t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][rid]["tf"].pop(m); D2_.write(L, x2)
    rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
    assert rc == 1 and any("時点の削除" in l for l in lines if "食い違い:" in l), (label, rid, m, at, rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
    return f"{rid} {m}分前（{at[11:19]}）"


# ERR3 想定外の例外：06-01・05-01 の5分前の回（09:55）、3つ目のページ（枠連）で例外。ページを取った2レースとも記録に残り、誤報なし
Hx, tx, a, ends = ab_day({"09:55": (("raise_on", "pw153ou"),)})
re_ = [n for n in notes_of(Hx, tx) if n["type"] == "run_error"]
assert ends["09:55"].startswith("ValueError") and re_ and len(re_[0]["rids"]) >= 1 and re_[0].get("start"), (ends["09:55"], re_)
rc, lines = check(tx, a); no_false_alarm("ERR3", rc, lines)
ok.append(f"ERR3 回の途中の想定外の例外（実際に起きた：{ends['09:55'][:20]}、記録 {re_[0]['rids']}）：誤報なし（終了{rc}）")
# ERR3b 同じ日に、例外の無いほかのレース（06-02）の時点を消すと異常（除外がほかのレースに広がらない。変異 P1・P12）
other = next(r for r in (f"{DATE}-06-01", f"{DATE}-05-01", f"{DATE}-06-02") if r not in re_[0]["rids"])
victims = [m for m, v in Hx.Store(tx / "data").read(L)["races"][other]["tf"].items() if v and str(m).isdigit() and "09:5" in v["at"][11:15]] or [m for m, v in Hx.Store(tx / "data").read(L)["races"][other]["tf"].items() if v and str(m).isdigit()]
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][other]["tf"].pop(victims[0]); D2_.write(L, x2)
rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines), (rc, [l for l in lines if "食い違い" in l][:3])
# 例外のあったレースでも、その回より前（09:51 など）の時点を消すと異常（除外の幅が広がらない）
er_rid = re_[0]["rids"][0]   # 例外のあったレース
v0 = [m for m, v in Hx.Store(tx / "data").read(L)["races"][er_rid]["tf"].items() if v and str(m).isdigit() and v["at"][11:16] < "09:54"]
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][er_rid]["tf"].pop(v0[-1]); D2_.write(L, x2)
rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines), (rc, [l for l in lines if "食い違い" in l][:3])
ok.append("ERR3b 例外の記録があっても、ほかのレースの時点や、例外の回より前の時点を消すと異常（終了1）")
# ERR3d 例外の記録の後（10分以内）に受け取った、同じレースの時点を消すと異常（除外は記録の時刻までで、後ろに広がらない。第13回の監査 S18）
trec = dt.datetime.fromisoformat(re_[0]["t"]).timestamp()
w = del_between(Hx, tx, a, "ERR3d", trec + 1, trec + 600, set(re_[0]["rids"]))
ok.append(f"ERR3d 例外の記録の後10分以内に受け取った、同じレースの時点（{w}）を消すと異常（終了1）")
# FA7 取得の失敗の記録の後、90秒を超えて受け取った同じレースの時点を消すと異常（失敗の除外は±90秒だけ。第13回の監査 S17）
Hf, tf_, af, _ = ab_day({"09:50": (("fail", {"pw151ou"}),)})
ff = [n for n in notes_of(Hf, tf_) if n["type"] == "failed" and n.get("rid")]
assert ff, "失敗の記録が無い"
rc, lines = check(tf_, af); no_false_alarm("FA7 基準", rc, lines)
tf0 = dt.datetime.fromisoformat(ff[0]["t"]).timestamp()
w = del_between(Hf, tf_, af, "FA7", tf0 + 91, tf0 + 900, {n["rid"] for n in ff})
ok.append(f"FA7 取得の失敗の記録の後、90秒を超え15分以内に受け取った同じレースの時点（{w}）を消すと異常（終了1）")
# ERR3c 同じ回で、1つ目のレースのページを取り終えた後、2つ目のレースの途中で例外：その回でページを取った2レースとも記録に入る（変異 Q5）。誤報なし
seen = []
def rw(c):
    if c[:7] == "pw153ou":
        seen.append(c)
        return len(seen) == 2
    return False
Hx, tx, a3c, ends = ab_day({"09:55": (("raise_when", rw),)})
re_c = [n for n in notes_of(Hx, tx) if n["type"] == "run_error"]
assert ends["09:55"].startswith("ValueError") and re_c and len(re_c[0]["rids"]) == 2, (ends["09:55"], re_c)
rc, lines = check(tx, a3c); no_false_alarm("ERR3c", rc, lines)
ok.append(f"ERR3c 2つ目のレースの途中の例外（実際に起きた）：その回でページを取った2レース {re_c[0]['rids']} が記録に入り、誤報なし（終了{rc}）")
# ERR4 JRA に届かない回（09:55 に全部 503）：終了3。run_error は書かない（変異 P3）。誤報なし
Hx, tx, a, ends = ab_day({"09:55": (("fail", {"ALL"}),)})
assert ends["09:55"] == "SystemExit(3)" and not [n for n in notes_of(Hx, tx) if n["type"] == "run_error"], (ends["09:55"], [n for n in notes_of(Hx, tx) if n["type"] == "run_error"])
rc, lines = check(tx, a); no_false_alarm("ERR4", rc, lines)
ok.append(f"ERR4 JRA に届かない回（実際に終了3）：run_error を書かない。誤報なし（終了{rc}）")
# CRP2 成功したアクセスの無い取得の記録（この日の終了3の回のファイル）を壊す：件数の照合では見つからないので、ハッシュと「読めない」で異常（変異 P14）
Dq = Hx.Store(tx / "data"); cands = [f for f in Hx.prerace._chunks(Dq, "fetchlog", DATE) if not any(e.get("ok") for e in (Dq.read(f"fetchlog/{DATE}/{f.name}") or {}).get("events", []))]
assert cands, "成功の無い記録ファイルが無い"
t2 = clone(tx); (t2 / "data" / "enc" / "fetchlog" / DATE / cands[0].name).write_text("壊れた"); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("取得の記録" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l][:3])
ok.append("CRP2 成功の無い取得の記録のファイル（終了3の回）を壊す：件数の照合では見つからないが、異常（終了1）")
# CAN1 中断（Ctrl-C）と CAN2 取り消し（SIGTERM）：回の途中で起きても、記録（run_error に err と rids）が残り、誤報なし
for nm, exc, want in (("CAN1 中断（KeyboardInterrupt）", KeyboardInterrupt, "KeyboardInterrupt"), ("CAN2 取り消し（SIGTERM）", SigtermTrigger, "Cancelled")):
    Hx, tx, a, ends = ab_day({"09:55": (("raise_on", "pw153ou"), ("raise_exc", exc))})
    re_ = [n for n in notes_of(Hx, tx) if n["type"] == "run_error"]
    assert ends["09:55"].startswith(want) and re_ and re_[0]["err"] == want and re_[0]["rids"], (nm, ends["09:55"], re_)
    rc, lines = check(tx, a); no_false_alarm(nm, rc, lines)
    ok.append(f"{nm}：実際に起き（{ends['09:55'][:24]}）、記録に残る（{re_[0]['rids']}）。誤報なし（終了{rc}）")
# ERR5 追加の起動で想定外の例外（06-01 の15分前、09:45）。同じ分に本体が取った別のレース（05-01 の30分前）の時点を消すと異常（除外がほかのレースに広がらない。変異 P1）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("05", 1): "10:15"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pg5(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pg5
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a5 = ""; t = T("09:00:00")
while t < T("10:40:00"):
    tt = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M")
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a5 += x_
    if tt == "09:45": Hx.site.raise_on = "pw157ou"
    Hx.extra_stage(tx, 0.0); Hx.site.raise_on = None
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
fx = [n for n in notes_of(Hx, tx) if n["type"] == "failed" and "想定外" in str(n.get("what"))]
v30 = (Hx.Store(tx / "data").read(L)["races"][f"{DATE}-05-01"]["tf"].get("30") or {}).get("at", "")
assert fx and fx[0]["rid"] == f"{DATE}-06-01" and v30[11:16] == "09:45", (fx, v30)
rc, lines = check(tx, a5); no_false_alarm("ERR5 基準", rc, lines)
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][f"{DATE}-05-01"]["tf"].pop("30"); D2_.write(L, x2)
rc, lines = check(t2, a5); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines), (rc, [l for l in lines if "食い違い" in l][:3])
ok.append("ERR5 追加の起動の例外（実際に起きた）と同じ分に取った、ほかのレースの時点を消すと異常（終了1）")
# KIL1 追加の起動が台帳を書いた後・odds/extra を書く前に強制終了された（_write で止めて後始末を打ち切る）：
#   印が残り、次の起動が extra_killed を記録する。確認の道具は異常ではなく判定不能（終了2）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgk(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgk
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); w0 = Hx.prerace._write; hit = []
class Kill(BaseException): pass
def wk(S, rel, obj):
    if rel.startswith("extra/") and not hit: hit.append(rel); raise Kill()
    return w0(S, rel, obj)
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    Hx.daily.prerace._write = wk if not hit else w0
    try:
        Hx.extra_stage(tx, 0.0)
    except Kill:
        pass
    Hx.daily.prerace._write = w0
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
nk = [n for n in notes_of(Hx, tx) if n["type"] == "extra_killed"]
assert hit and nk and nk[0].get("start"), (hit, nk)
rc, lines = check(tx, a)
assert rc == 2 and any("強制終了" in l for l in lines) and not [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:5])
ok.append(f"KIL1 追加の起動が書き込みの途中で止まった日（実際に止めた：{hit[0]}）：次の起動が記録し、確認の道具は判定不能（終了2）。異常にしない")
# KIL2 同じ日に、強制終了の起動の70秒より後（2時間以内）に受け取った時点を消すと異常（判定不能の幅が広がらない。第13回の監査 S14）
k0 = dt.datetime.fromisoformat(nk[0]["start"]).timestamp()
w = del_between(Hx, tx, a, "KIL2", k0 + 75, k0 + 7200)
ok.append(f"KIL2 強制終了のあった日でも、その起動の70秒より後の時点（{w}）を消すと異常（終了1）")
# KIL3 強制終了のあった日でも、書きかけとみなすのは「中の時刻がすべてその起動の70秒に入る記録ファイル」と「その成功の数までの台帳に無い元データ」だけ（第13回の監査 A の修正の幅）
def forge_chunk(t2, secs, n_ok):
    D2_ = Hx.Store(t2 / "data"); n = len(Hx.prerace._chunks(D2_, "fetchlog", DATE))
    e0 = next(e for f in Hx.prerace._chunks(D2_, "fetchlog", DATE) for e in (D2_.read(f"fetchlog/{DATE}/{f.name}") or {}).get("events", []) if e.get("ok"))   # 本物の行の形を写す
    ev = [{**e0, "t": dt.datetime.fromtimestamp(k0 + s_, JST).isoformat(timespec="seconds")} for s_ in secs[:n_ok]]
    Hx.prerace._write(D2_, f"fetchlog/{DATE}/{n:05d}.json", {"schema": 1, "events": ev, "notes": []}); return f"{n:05d}.json"
def orphan_raw(t2, k):
    rd = next(p_ for p_ in (t2 / "raw").rglob(DATE) if p_.is_dir() and list(p_.glob("*.json")))
    src = sorted(rd.glob("*.json"))[0]
    for i in range(k): shutil.copy(src, rd / f"zz{i:03d}.json")
t2 = clone(tx); nm = forge_chunk(t2, [300], 1); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("記録の追加" in l and nm in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
t2 = clone(tx); nm = forge_chunk(t2, [10], 1); rc0, lines0 = check(t2, a); orphan_raw(t2, 3); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc0 == 2 and not [l for l in lines0 if "食い違い:" in l], (rc0, [l for l in lines0 if "食い違い" in l][:4])   # 70秒の中・1回成功の書きかけだけ：判定不能（異常にしない）
assert rc == 1 and any("台帳に無い元データ" in l for l in lines if "食い違い:" in l), (rc0, rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"KIL3 強制終了のあった日でも、その起動の70秒の外の時刻を含む記録ファイルの追加、成功の数を超える台帳に無い元データは異常（終了1）（70秒の中・1回成功のファイルだけなら終了{rc0}）")
# KIL5 書きかけの判定の幅（第14回の監査 V2・V4・V7）：本物の書きかけ（70秒の中・1回成功）があっても、
#   中の時刻の一部が70秒の外のファイル、時刻の無いファイルの追加は異常。書きかけのファイル名以外の「記録の追加」は判定不能に回さない
for nm_, secs_, strip in (("V4 一部が70秒の外", [10, 300], False), ("V7 時刻なし", [10], True), ("W8 notes の時刻が70秒の外", [10], "note")):
    t2 = clone(tx); forge_chunk(t2, [10], 1)
    D2_ = Hx.Store(t2 / "data"); n = len(Hx.prerace._chunks(D2_, "fetchlog", DATE))
    e0 = next(e for f in Hx.prerace._chunks(D2_, "fetchlog", DATE) for e in (D2_.read(f"fetchlog/{DATE}/{f.name}") or {}).get("events", []) if e.get("ok"))
    ev = [{**e0, "t": dt.datetime.fromtimestamp(k0 + s_, JST).isoformat(timespec="seconds")} for s_ in secs_]
    if strip is True: ev = [{k: v for k, v in e.items() if k != "t"} for e in ev]
    nts = [{"t": dt.datetime.fromtimestamp(k0 + 600, JST).isoformat(timespec="seconds"), "type": "failed", "rid": R1, "what": "試験"}] if strip == "note" else []
    Hx.prerace._write(D2_, f"fetchlog/{DATE}/{n:05d}.json", {"schema": 1, "events": ev, "notes": nts}); bad_nm = f"{n:05d}.json"
    rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
    assert rc == 1 and any("記録の追加" in l and bad_nm in l for l in lines if "食い違い:" in l), (nm_, rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:5])
ok.append("KIL5 本物の書きかけと並べても、中の時刻の一部が70秒の外の記録ファイル・時刻の無い記録ファイル・notes の時刻が70秒の外の記録ファイルの追加は異常（終了1）")
# KIL8 書きかけの上限の偽装（第15回の監査 問題3）：本物の強制終了の日に、70秒の中の偽の記録ファイル（成功50回と偽る）と、名前のハッシュが中身と合う偽の元データ3つを足す。
#   元データが記録の成功（種類・バイト数）に対応しないので、異常（終了1）のまま
import hashlib as _hl
t2 = clone(tx); forge_chunk(t2, [10] * 50, 50)
R2 = Hx.Store(t2 / "raw")
for i_ in range(3):
    raw_ = f"forged-{i_}".encode() * 50; rel_ = f"raw/{DATE}/{_hl.sha256(raw_).hexdigest()[:16]}_pw151ou.json"; Hx.prerace.write_raw(R2, rel_, raw_)
rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("台帳に無い元データ" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:5])
ok.append("KIL8 本物の強制終了の日に、成功50回と偽る記録ファイルと、中身に合う名前の偽の元データを足す：元データが記録の成功に対応しないので異常（終了1）")
# KIL8b 名前のハッシュが中身と合わない元データ（種類・バイト数は書きかけの記録の成功に合わせる）：異常のまま（変異 X12）
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); R2 = Hx.Store(t2 / "raw")
raw_ = b"z" * 1234; forge_chunk(t2, [10], 1)
nmx = sorted(Hx.prerace._chunks(D2_, "fetchlog", DATE))[-1].name; obj = D2_.read(f"fetchlog/{DATE}/{nmx}"); obj["events"][0].update(cname="pw151ou10" + "0" * 20 + "Z/CD", bytes=len(raw_))
Hx.prerace._write(D2_, f"fetchlog/{DATE}/{nmx}", obj)
Hx.prerace.write_raw(R2, f"raw/{DATE}/{'0' * 16}_pw151ou.json", raw_)
rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("台帳に無い元データ" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:5])
ok.append("KIL8b 本物の強制終了の日に、記録の成功（種類・バイト数）に合うが名前のハッシュが中身と合わない元データを足す：異常（終了1）")
# KIL4 その日の最後の追加の起動が強制終了された（後に追加の起動が無いので extra_killed は書かれず、「実行中」の印だけが残る）：判定不能（終了2）。異常にしない（第13回の監査 S19）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgk4(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgk4
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); w0 = Hx.prerace._write; hit = []
def wk4(S, rel, obj):
    if rel.startswith("extra/") and not hit: hit.append(rel); raise Kill()
    return w0(S, rel, obj)
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    if not hit:   # 止めた後は追加の起動をしない（その日の最後の追加の起動だった場合）
        Hx.daily.prerace._write = wk4
        try:
            Hx.extra_stage(tx, 0.0)
        except Kill:
            pass
        Hx.daily.prerace._write = w0
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
mk4 = Hx.Store(tx / "data").read(f"extra_running/{DATE}.json", None)
assert hit and mk4 and mk4.get("starts") and not [n for n in notes_of(Hx, tx) if n["type"] == "extra_killed"], (hit, mk4)
rc, lines = check(tx, a)
assert rc == 2 and any("強制終了" in l for l in lines) and not [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:5])
ok.append(f"KIL4 その日の最後の追加の起動が書き込みの途中で止まった（実際に止めた：{hit[0]}、印だけが残る）：判定不能（終了2）。異常にしない")
# KIL6 追加の起動が元データを書いている途中で強制終了された（取得の記録は先に書かれ、台帳はまだ）：次の起動が記録し、判定不能（終了2）。異常にしない（第14回の監査 問題1）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgk6(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgk6
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); wr0 = Hx.prerace.write_raw; hit = []; cnt = []
def wr6(R, rel, raw):
    cnt.append(rel)
    if len(cnt) == 2 and not hit: hit.append(rel); raise Kill()
    return wr0(R, rel, raw)
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    if not hit:
        cnt.clear(); Hx.daily.prerace.write_raw = wr6
    try:
        Hx.extra_stage(tx, 0.0)
    except Kill:
        pass
    Hx.daily.prerace.write_raw = wr0
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
nk = [n for n in notes_of(Hx, tx) if n["type"] == "extra_killed"]
assert hit and nk, (hit, nk)
rc, lines = check(tx, a)
assert rc == 2 and not [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:6])
ok.append(f"KIL6 追加の起動が元データを書いている途中で止まった日（実際に止めた：2つ目の元データ）：判定不能（終了2）。異常にしない")
# KIL7 追加の起動が3回続けて元データ・記録・台帳の書き込みの途中で強制終了された（第6回指示書 第3項 連続した強制終了）：
#   印に3つの始めが残り、次の起動が3つとも記録する。判定不能（終了2）。同じ日に、止まった起動の70秒の外の時点を消すと異常（終了1）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgk7(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgk7
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
wr0 = Hx.prerace.write_raw; w0 = Hx.prerace._write; plan = ["raw", "fetchlog", "ledger"]; hit = []; cnt = []
def wr7(R, rel, raw):
    cnt.append(rel)
    if plan and plan[0] == "raw" and len(cnt) == 2: hit.append(("raw", rel)); plan.pop(0); raise Kill()
    return wr0(R, rel, raw)
def w7(S, rel, obj):
    if plan and plan[0] != "raw" and rel.startswith(plan[0] + "/"): hit.append((plan[0], rel)); plan.pop(0); raise Kill()
    return w0(S, rel, obj)
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    armed = bool(plan) and t >= T("09:44:00")
    if armed:
        cnt.clear(); Hx.daily.prerace.write_raw = wr7; Hx.daily.prerace._write = w7
    try:
        Hx.extra_stage(tx, 0.0)
    except Kill:
        pass
    Hx.daily.prerace.write_raw = wr0; Hx.daily.prerace._write = w0
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
nk = sorted({n.get("start") for n in notes_of(Hx, tx) if n["type"] == "extra_killed"})
assert len(hit) == 3 and len(nk) >= 3, (hit, nk)
rc, lines = check(tx, a)
assert rc == 2 and not [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l][:5])
k_last = max(dt.datetime.fromisoformat(x).timestamp() for x in nk)
w = del_between(Hx, tx, a, "KIL7", k_last + 75, k_last + 7200)
ok.append(f"KIL7 追加の起動が3回続けて（元データ・記録・台帳の書き込みの途中で）止まった日：extra_killed {len(nk)}件、判定不能（終了2）。止まった起動の70秒の外の時点（{w}）を消すと異常（終了1）")
# KIL9 追加の起動の保存（台帳の書き込み）が例外で失敗した（強制終了ではない）：印を消さず、次の起動が記録する。判定不能（終了2）。異常にしない（第6回指示書 第3項。変異 X2）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgk9(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgk9
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); w0 = Hx.prerace._write; hit = []
def w9(S, rel, obj):
    if rel.startswith("ledger/") and not hit: hit.append(rel); raise OSError("台帳の書き込みの失敗（試験）")
    return w0(S, rel, obj)
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    if not hit and t >= T("09:44:00"): Hx.daily.prerace._write = w9
    Hx.extra_stage(tx, 0.0)
    Hx.daily.prerace._write = w0
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
nk = [n for n in notes_of(Hx, tx) if n["type"] == "extra_killed"]
assert hit and nk, (hit, nk)
rc, lines = check(tx, a)
assert rc == 2 and not [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l][:5])
ok.append(f"KIL9 追加の起動の台帳の書き込みが失敗（例外）：印が残り、次の起動が記録（extra_killed {len(nk)}件）。判定不能（終了2）。異常にしない")
# RWF 取得の記録の書き直しだけ失敗した回（元データの書き込みも1つ失敗）：先の記録を台帳に入れ、原因（raw_write_failed）は台帳の行に残る。異常にしない（第6回指示書 第3項）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("05", 1): "10:20"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgr(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:32:00"); return px(c)
Hx.site.page = pgr
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
w0 = Hx.prerace._write; wr0 = Hx.prerace.write_raw; arm = []; hitw = []; hitr = []
def wrw(S, rel, obj):
    if arm and rel.startswith("fetchlog/") and (S.data / "enc" / rel).exists() and not hitw: hitw.append(rel); raise OSError("書き直しの失敗（試験）")
    return w0(S, rel, obj)
def wrr(R, rel, raw):
    if arm and not hitr: hitr.append(rel); raise OSError("元データの書き込みの失敗（試験）")
    return wr0(R, rel, raw)
Hx.prerace._write = wrw; Hx.prerace.write_raw = wrr
while t < T("10:50:00"):
    if t >= T("09:50:00") and not hitw: arm[:] = [1]
    else: arm[:] = []
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
Hx.prerace._write = w0; Hx.prerace.write_raw = wr0
ent = Hx.prerace.read_ledger(Hx.Store(tx / "data"), DATE); rf = [e for e in ent if e.get("type") == "fetchlog" and e.get("rewrite_failed")]
assert hitw and hitr and rf and any(n.get("type") == "raw_write_failed" for n in rf[0]["notes_not_written"]), (hitw, hitr, rf)
rc, lines = check(tx, a)
assert rc in (0, 2) and not [l for l in lines if "食い違い:" in l] and any("元データの書き込みの失敗 1 回" in l for l in lines), (rc, [l for l in lines if "食い違い" in l or "元データの書き込み" in l][:5])
ok.append(f"RWF 取得の記録の書き直しだけ失敗した回（元データの書き込みも1つ失敗）：原因（raw_write_failed）は台帳の行に残り、確認の道具は終了{rc}。異常にしない")
# RWN 元データの書き込みだけ失敗した回：失敗（raw_write_failed）が、台帳にある取得の記録に残る（第15回の監査 W3b・W9）
# PREF 取得の記録の「先の書き込み」だけ失敗した回：元データ・台帳・記録は書かれる（第15回の監査 W6）
def fail_day(fail_raw, fail_pre):
    Hx = load(); Hx.site.races = {("06", 1): "10:00", ("05", 1): "10:20"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c, Hx=Hx, px=px):
        Hx.site.results = Hx.clock.t >= T("10:32:00"); return px(c)
    Hx.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
    w0 = Hx.prerace._write; wr0 = Hx.prerace.write_raw; arm = []; hw = []; hr = []
    def ww(S, rel, obj):
        if arm and fail_pre and rel.startswith("fetchlog/") and not (S.data / "enc" / rel).exists() and not hw: hw.append(rel); raise OSError("先の書き込みの失敗（試験）")
        return w0(S, rel, obj)
    def wr(R, rel, raw):
        if arm and fail_raw and not hr: hr.append(rel); raise OSError("元データの書き込みの失敗（試験）")
        return wr0(R, rel, raw)
    Hx.prerace._write = ww; Hx.prerace.write_raw = wr
    while t < T("10:50:00"):
        arm[:] = [1] if (t >= T("09:50:00") and not (hw or hr)) else []
        o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
        if (tx / "done").exists(): break
        t = (int(Hx.clock.t) // 60 + 1) * 60
    Hx.prerace._write = w0; Hx.prerace.write_raw = wr0
    return Hx, tx, a, hw, hr
Hn, tn, an, _, hr = fail_day(True, False)
Dn = Hn.Store(tn / "data"); entn = Hn.prerace.read_ledger(Dn, DATE); ln = {e["file"] for e in entn if e.get("type") == "fetchlog"}
rw = [n for f in Hn.prerace._chunks(Dn, "fetchlog", DATE) if f.name in ln for n in Dn.read(f"fetchlog/{DATE}/{f.name}")["notes"] if n.get("type") == "raw_write_failed"]
assert hr and rw, (hr, rw)
rc, lines = check(tn, an); no_false_alarm("RWN", rc, lines); assert any("元データの書き込みの失敗 1 回" in l for l in lines), lines[-8:]
Hp_, tp_, ap_, hw, _ = fail_day(False, True)
Dp = Hp_.Store(tp_ / "data"); entp = Hp_.prerace.read_ledger(Dp, DATE)
assert hw and hw[0].rsplit("/", 1)[-1] in {e["file"] for e in entp if e.get("type") == "fetchlog"}, (hw, [e.get("file") for e in entp if e.get("type") == "fetchlog"])
rc2, lines2 = check(tp_, ap_); no_false_alarm("PREF", rc2, lines2)
ok.append(f"RWN 元データの書き込みだけ失敗：raw_write_failed が台帳にある記録に残る（確認の道具 終了{rc}）。PREF 記録の先の書き込みだけ失敗：同じファイル名で書き直され台帳に入る（終了{rc2}）")
# ATM 本体の回が live（予定と時点）を書いている途中で強制終了された（書きかけ）：設定ありでは一時ファイルを経て書くので、live は壊れず、次の回が一時ファイルを片づける（第6回指示書 第3項「非アトミックな書き込み」）
import pathlib as _pl
Ha = load(); Ha.site.races = {("06", 1): "10:00", ("05", 1): "10:20"}; Ha.site.latency = 0.3; vary(Ha); pxa = Ha.site.page
def pga(c, Ha=Ha, px=pxa):
    Ha.site.results = Ha.clock.t >= T("10:32:00"); return px(c)
Ha.site.page = pga
ta = _pl.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (ta / "raw").mkdir(); aa = ""; t = T("09:00:00")
wt0 = _pl.Path.write_text; armA = []; hitA = []; tmpsA = []
def wtk(self, data, *a_, **k_):
    if armA and not hitA and "live" in self.parts and DATE in self.name:
        wt0(self, data[: len(data) // 2], *a_, **k_); hitA.append(str(self)); raise Kill()   # 半分だけ書いて止まる
    return wt0(self, data, *a_, **k_)
_pl.Path.write_text = wtk
try:
    while t < T("10:50:00"):
        armA[:] = [1] if (t >= T("09:50:00") and not hitA) else []
        o, e, x_ = run_at(Ha, t, ta, extra=("--date", DATE)); aa += x_
        if hitA and not tmpsA:   # 本物の SIGKILL では一時ファイルが残る（Python の後始末が走らない）。その残りを置いて、次の回が片づけることを見る
            stray = _pl.Path(hitA[0]); wt0(stray, "書きかけ")   # 同じ名前の書き込みで上書きされない一時ファイルも置く（片づけを確かめる。変異 X11）
            stray2 = ta / "data" / "enc" / "results" / "19991231.json.tmp"; stray2.parent.mkdir(parents=True, exist_ok=True); wt0(stray2, "書きかけ")
            tmpsA[:] = [str(f) for f in ta.rglob("*.tmp")]
        if (ta / "done").exists(): break
        t = (int(Ha.clock.t) // 60 + 1) * 60
finally:
    _pl.Path.write_text = wt0
lv = Ha.Store(ta / "data").read(f"live/{DATE}.json")   # 読めること（壊れていない）
tmps = tmpsA
assert hitA and hitA[0].endswith(".tmp") and tmps and not list(ta.rglob("*.tmp")) and lv and lv.get("races"), (hitA, tmps, list(ta.rglob("*.tmp"))[:3])
rc, lines = check(ta, aa); no_false_alarm("ATM", rc, lines)
ok.append(f"ATM 本体の回が live を書いている途中で止まった：書きかけは一時ファイル側（{len(tmps)}個）で live は壊れず、次の回が片づけた（確認の道具 終了{rc}）")
# MK3 日中に毎分、偽の印（09:30 に始まったとする）を置き、次の追加の起動に extra_killed として台帳へ入れさせる：控えが無いので使わない。09:30 の時点を消すと異常（第17回の監査 問題2）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgm3(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgm3
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    if t >= T("09:40:00"): Hx.prerace._write(Hx.Store(tx / "data"), f"extra_running/{DATE}.json", {"starts": [dt.datetime.fromtimestamp(T("09:30:00"), JST).isoformat(timespec="seconds")]})
    Hx.extra_stage(tx, 0.0)
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
a += "".join(Hx.xanc); Hx.xanc.clear()
nk = [n for n in notes_of(Hx, tx) if n["type"] == "extra_killed" and n.get("start") and dt.datetime.fromisoformat(n["start"]).timestamp() == T("09:30:00")]
assert nk, "偽の印が記録に移っていない（試験の前提）"
rc0, l0 = check(tx, a); no_false_alarm("MK3 基準", rc0, l0)
w = del_between(Hx, tx, a, "MK3", T("09:29:59"), T("09:31:10"))
ok.append(f"MK3 偽の印を毎分置いて extra_killed を台帳に{len(nk)}件入れさせても、控えの無い始めは使わない：{w} を消すと異常（終了1）")
# MK4 本物の追加の起動の始め（控えあり）でも、記録を台帳に書けた最後の追加の起動より前の始めを印に置く：使わない。その起動の追加の時点を消すと異常のまま（第17回の監査 Q9）
xs = sorted({x for x in Hx.prerace.parse_anchors(a, DATE)["extra"]}, key=lambda x: dt.datetime.fromisoformat(x).timestamp())
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); O2_ = Hx.Store(t2 / "odds"); xx = O2_.read(XF, {"races": {}}); cand = []; early = xs[0]
for early in xs[:-1]:   # 最後の追加の起動より前で、70秒の間に追加の時点のある始め
    ea = dt.datetime.fromisoformat(early).timestamp()
    cand = [(rid, m) for rid, r in xx["races"].items() for m, v in r.items() if v and str(m).isdigit() and ea <= dt.datetime.fromisoformat(v["at"]).timestamp() <= ea + 70]
    if cand: break
assert cand, ("MK4 消す追加の時点が無い", xs)
Hx.prerace._write(D2_, f"extra_running/{DATE}.json", {"starts": [early]})
rid, m = cand[0]; xx["races"][rid].pop(m); Hx.prerace._write(O2_, XF, xx); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"MK4 控えのある古い始め（{early[11:19]}）を印に置いて、その起動の追加の時点（{rid} {m}分前）を消す：最後の追加の起動より前なので使わず、異常（終了1）")
# MK6 MK4 と同じ古い始めを、時差の書き方を変えて（+14:00）印に置く：文字列では最後の起動より後に見えるが使わない。異常（第17回の監査 問題1。今は終わりの控えでも外れるので、変異 R1 を単独では試さない：第19回の監査）
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); O2_ = Hx.Store(t2 / "odds"); xx = O2_.read(XF, {"races": {}})
e14 = dt.datetime.fromisoformat(early).astimezone(dt.timezone(dt.timedelta(hours=14))).isoformat(timespec="seconds")
rs_l = max((e["run_start"] for e in Hx.prerace.read_ledger(D2_, DATE, []) if e.get("type") == "fetchlog" and e.get("extra_only")), key=lambda x: dt.datetime.fromisoformat(x).timestamp())
assert e14 > rs_l and dt.datetime.fromisoformat(e14).timestamp() < dt.datetime.fromisoformat(rs_l).timestamp(), (e14, rs_l)   # 試験の前提：文字列では後、時刻では前
Hx.prerace._write(D2_, f"extra_running/{DATE}.json", {"starts": [e14]}); xx["races"][rid].pop(m); Hx.prerace._write(O2_, XF, xx); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"MK6 控えのある古い始めを +14:00 で書いて印に置き（文字列では最後の起動 {rs_l[11:19]} より後）、その起動の追加の時点を消す：異常（終了1）")
# MK7 最後の追加の起動より後の時刻の、控えの無い始めを印に置き、その70秒の時点を消す：控えが無いので使わない。異常（変異 R3）
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); lv = D2_.read(L); lr = dt.datetime.fromisoformat(rs_l).timestamp(); anc_ts = {dt.datetime.fromisoformat(x).timestamp() for x in xs}
cand = sorted((dt.datetime.fromisoformat(v["at"]).timestamp(), rid_, m_) for rid_, r in lv["races"].items() for m_, v in (r.get("tf") or {}).items() if v and str(m_).isdigit() and dt.datetime.fromisoformat(v["at"]).timestamp() > lr + 80)
assert cand, ("MK7 最後の追加の起動より後の時点が無い", rs_l)
at_, rid_, m_ = cand[0]; fs = dt.datetime.fromtimestamp(int(at_), JST).isoformat(timespec="seconds"); assert int(at_) not in anc_ts   # 消す時点と同じ秒の始め（強制終了の幅＝始めからその分の境目まで に入る）
Hx.prerace._write(D2_, f"extra_running/{DATE}.json", {"starts": [fs]}); lv["races"][rid_]["tf"].pop(m_); D2_.write(L, lv); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"MK7 最後の追加の起動より後の控えの無い始め（{fs[11:19]}）を印に置き、{rid_} {m_}分前を消す：異常（終了1）")
# MK5 次の追加の起動が印から記録（extra_killed）へ移す始めは、最後の追加の起動以後・今の起動以前だけ（第17回の監査 Q5・Q11）
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx)
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
while t < T("09:50:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_; Hx.extra_stage(tx, 0.0)
    t = (int(Hx.clock.t) // 60 + 1) * 60
a += "".join(Hx.xanc); Hx.xanc.clear()
xs = sorted(Hx.prerace.parse_anchors(a, DATE)["extra"], key=lambda x: dt.datetime.fromisoformat(x).timestamp())
old_, fut_ = xs[0], dt.datetime.fromtimestamp(T("23:00:00"), JST).isoformat(timespec="seconds")
o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE))
Hx.prerace._write(Hx.Store(tx / "data"), f"extra_running/{DATE}.json", {"starts": [old_, fut_]}); Hx.extra_stage(tx, 0.0); Hx.xanc.clear()
ks = {dt.datetime.fromisoformat(n["start"]).timestamp() for n in notes_of(Hx, tx) if n["type"] == "extra_killed" and n.get("start")}
assert dt.datetime.fromisoformat(old_).timestamp() not in ks and T("23:00:00") not in ks, (old_, fut_, ks)
shutil.rmtree(tx, ignore_errors=True)
ok.append(f"MK5 印に古い始め（{old_[11:19]}、最後の追加の起動より前）と未来の始め（23:00）を置く：次の追加の起動はどちらも記録に移さない")
# ATM2 予想（predict）など取得以外の起動でも、設定ありなら Store が起動のときに設定を読み、一時ファイルを経て書く（第17回の監査 Q8）
import subprocess
def atomic_in_fresh(cfg):
    w = pathlib.Path(tempfile.mkdtemp(prefix="atm2_", dir=str(WORK))); shutil.copytree(SRC / "scraper", w / "scraper"); (w / "config").mkdir()
    if cfg is not None: (w / "config" / "collect.json").write_text(json.dumps(cfg), encoding="utf-8")
    code = "import sys; sys.path.insert(0, sys.argv[1]); import store; print(store.Store.ATOMIC)"
    r = subprocess.run([sys.executable, "-I", "-c", code, str(w / "scraper")], capture_output=True, text=True, timeout=60); shutil.rmtree(w, ignore_errors=True)
    return r.stdout.strip()
got = {k: atomic_in_fresh(v) for k, v in (("あり", {"prerace": True}), ("なし", None), ("false", {"prerace": False}), ("壊れた", "x"))}
assert got == {"あり": "True", "なし": "False", "false": "False", "壊れた": "False"}, got
ok.append(f"ATM2 新しい起動で Store が設定を読む：設定あり True、なし・false・形が違う False（{got}）")
# KIL10 追加の起動が6回続けて（毎分）、どれも台帳を書く前（元データの途中）で止まる：6つとも1つの記録に入り、判定不能（終了2）（第17回の監査 問題3。第18回の監査で「続けて」を確かめるよう直した）
Hx = load(); Hx.site.races = {("06", i): f"10:0{i - 1}" for i in range(1, 8)}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pgk10(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pgk10
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); wr0 = Hx.prerace.write_raw; hits = []; cnt = []
def wr10(R, rel, raw):
    cnt.append(rel)
    if len(cnt) == 2: hits.append(rel); raise Kill()
    return wr0(R, rel, raw)
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    cnt.clear(); armed = len(hits) < 6 and t >= T("09:44:00")
    if armed: Hx.daily.prerace.write_raw = wr10
    try:
        Hx.extra_stage(tx, 0.0)
    except Kill:
        pass
    Hx.daily.prerace.write_raw = wr0
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
a += "".join(Hx.xanc); Hx.xanc.clear()
nk = sorted({n.get("start") for n in notes_of(Hx, tx) if n["type"] == "extra_killed"}, key=lambda x: dt.datetime.fromisoformat(x).timestamp())
D10 = Hx.Store(tx / "data"); per = [[n.get("start") for n in (D10.read(f"fetchlog/{DATE}/{f.name}") or {}).get("notes", []) if n["type"] == "extra_killed"] for f in Hx.prerace._chunks(D10, "fetchlog", DATE)]
mins = sorted(int(dt.datetime.fromisoformat(x).timestamp() // 60) for x in max(per, key=len))
assert len(hits) >= 6 and len(mins) >= 6 and all(b_ - a_ == 1 for a_, b_ in zip(mins, mins[1:])), (len(hits), nk, per)   # 試験の前提：1つの記録に、毎分続いた6つ以上の始め
rc, lines = check(tx, a)
assert rc == 2 and not [l for l in lines if "食い違い:" in l], (rc, [l for l in lines if "食い違い" in l][:5])
ok.append(f"KIL10 追加の起動が{len(mins)}回続けて（毎分）台帳を書く前に止まる：1つの記録に extra_killed {len(mins)}件、判定不能（終了2）。異常にしない")
# AN3 KIL10 の日で、実行ログが1つ欠けて ANCHOR-EXTRA の行が無い（第18回の監査 指摘3・第19回の監査 指摘1）：
#   動いたのにログを読めない実行の時間（UNREAD_SPANS）が強制終了の始めを含むなら判定不能（終了2）。時間を知らせない・時間の外なら異常（控えの無い始めは使わない）
a_nox = "".join(l + "\n" for l in a.splitlines() if not l.startswith("ANCHOR-EXTRA"))
kts = sorted(dt.datetime.fromisoformat(x).timestamp() for x in nk)
iso = lambda x: dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def chk_env(env):
    old = {k: os.environ.get(k) for k in env}; os.environ.update(env)
    try:
        return check(tx, a_nox)
    finally:
        for k, v in old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
rc_x, l_x = check(tx, a_nox)
rc_n, l_n = chk_env({"UNREAD_RUNS": "1"})
rc_o, l_o = chk_env({"UNREAD_RUNS": "1", "UNREAD_SPANS": f"{iso(kts[0] - 7200)}/{iso(kts[0] - 3600)}"})
rc_u, l_u = chk_env({"UNREAD_RUNS": "1", "UNREAD_SPANS": f"{iso(kts[0] - 60)}/{iso(kts[-1] + 60)}"})
rc_a, l_a = chk_env({"UNREAD_RUNS": "1", "UNREAD_SPANS": f"{iso(kts[-1] + 30)}/{iso(kts[-1] + 7200)}"})   # 始めより後に始まる時間（下の端。第20回の監査 変異 N1）
assert rc_x == 1 and rc_n == 1 and rc_o == 1 and rc_a == 1 and rc_u == 2 and not [l for l in l_u if "食い違い:" in l] and any("実行ログが欠けた日" in l for l in l_u), (rc_x, rc_n, rc_o, rc_u, [l for l in l_u if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"AN3 強制終了の日に ANCHOR-EXTRA の行が欠ける：読めない実行の時間が始めを含めば判定不能（終了{rc_u}）。時間を知らせない・時間の外（前・後）・欠けを知らせない日は異常（終了{rc_n}・{rc_o}・{rc_a}・{rc_x}）")
# KIL11 本当に止められた追加の起動（終わりの控えなし）の幅は、その分の境目まで：次の分の本体の回の単複の時点を消すと異常（第19回の監査 変異 S2）
D11 = Hx.Store(tx / "data"); lv11 = D11.read(L); done11 = {dt.datetime.fromisoformat(x).timestamp() for x in Hx.prerace.parse_anchors(a, DATE)["extra_done"]}
tgt = None
for k_ in kts:
    if k_ in done11: continue
    e0 = (int(k_) // 60 + 1) * 60
    c_ = [(rid_, m_) for rid_, r in lv11["races"].items() for m_, v in (r.get("tf") or {}).items() if v and str(m_).isdigit() and e0 <= dt.datetime.fromisoformat(v["at"]).timestamp() < min(e0 + 60, k_ + 70)]
    if c_: tgt = (k_, c_[0]); break
assert tgt, ("KIL11 止められた起動の次の分（70秒の中）に本体の回の時点が無い", kts)
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][tgt[1][0]]["tf"].pop(tgt[1][1]); D2_.write(L, x2); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"KIL11 止められた追加の起動（{dt.datetime.fromtimestamp(tgt[0], JST).strftime('%H:%M:%S')}）の次の分の本体の回の時点（{tgt[1][0]} {tgt[1][1]}分前、始めから70秒の中）を消す：異常（終了1）")
# KIL12 本物の強制終了がある日（KIL10 の日）に、正常に終わった追加の起動の時点を1つずつ消す：どれも異常（強制終了が1つあっても、ほかの追加の起動のページは判定不能にしない。第21回の監査 変異 T2）
xx12 = Hx.Store(tx / "odds").read(XF, {"races": {}}); n12 = 0
for rid_, r in xx12["races"].items():
    for m_ in [m for m, v in r.items() if v and str(m).isdigit()]:
        t2 = clone(tx); O2_ = Hx.Store(t2 / "odds"); x2 = O2_.read(XF); x2["races"][rid_].pop(m_); Hx.prerace._write(O2_, XF, x2); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
        assert rc == 1 and any("時点" in l and "削除" in l for l in lines if "食い違い:" in l), ("KIL12", rid_, m_, rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:3]); n12 += 1
assert n12 >= 3, n12
ok.append(f"KIL12 強制終了が6回ある日に、正常に終わった追加の起動の時点 {n12} 個を1つずつ消す：すべて異常（終了1）")
# KIL13 読めない実行の時間が一日全部の日に、毎分、その分の00秒の控えの無い始めを印に置く：本体の回の単複の時点を1つずつ消すとすべて異常（強制終了の起動自身の回のページだけを判定不能にする。第20回の監査 指摘3・第21回の監査 変異 T1）
H13 = load(); H13.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H13.site.latency = 0.3; vary(H13); p13 = H13.site.page
def pg13(c, H13=H13, p13=p13):
    H13.site.results = H13.clock.t >= T("10:12:00"); return p13(c)
H13.site.page = pg13
t13 = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (t13 / "raw").mkdir(); a13 = ""; t = T("09:00:00")
while t < T("10:45:00"):
    o, e, x_ = run_at(H13, t, t13, extra=("--date", DATE)); a13 += x_
    H13.prerace._write(H13.Store(t13 / "data"), f"extra_running/{DATE}.json", {"starts": [dt.datetime.fromtimestamp(int(t) // 60 * 60, JST).isoformat(timespec="seconds")]})
    H13.extra_stage(t13, 5.0); a13 += "".join(H13.xanc); H13.xanc.clear()
    if (t13 / "done").exists(): break
    t = (int(H13.clock.t) // 60 + 1) * 60
nk13 = [n for n in notes_of(H13, t13) if n["type"] == "extra_killed"]
assert len(nk13) >= 10, len(nk13)   # 試験の前提：偽の始めが毎分記録に入った
env13 = {"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-30T23:00:00Z/2099-12-31T03:00:00Z"}
old13 = {k: os.environ.get(k) for k in env13}; os.environ.update(env13)
try:
    rc13b, l13b = check(t13, a13)
    assert any("実行ログが欠けた日" in l for l in l13b if "判定できない" in l), [l for l in l13b if "判定できない" in l][:4]   # 試験の前提：偽の始めが強制終了として使われた
    lv13 = H13.Store(t13 / "data").read(L); n13 = 0
    for rid_, r in lv13["races"].items():
        for m_ in [m for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]:
            t2 = clone(t13); D2_ = H13.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][rid_]["tf"].pop(m_); D2_.write(L, x2); rc, lines = check(t2, a13); shutil.rmtree(t2, ignore_errors=True)
            assert rc == 1, ("KIL13", rid_, m_, rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:3]); n13 += 1
finally:
    for k, v in old13.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v
shutil.rmtree(t13, ignore_errors=True)
ok.append(f"KIL13 読めない実行の時間が一日全部の日に、毎分00秒の控えの無い始めを印に置き（extra_killed {len(nk13)}件）、本体の回の単複の時点 {n13} 個を1つずつ消す：すべて異常（終了1）")
# AN1 本物の控えのある始めの使い回し（第18回の監査 指摘1。予想と保存に5秒かかる本番に近い時間で。0秒だと本体の回と追加の起動のページが同じ秒に重なり、削除が見えない場合がある：第18回の監査 指摘7）：正常に終わった追加の起動（終わりの控え ANCHOR-EXTRA-DONE あり）の始めを印に置いても使わない
Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pga1(c, Hx=Hx, px=px):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pga1
tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); last_x = []
while t < T("10:45:00"):
    o, e, x_ = run_at(Hx, t, tx, extra=("--date", DATE)); a += x_
    if last_x: Hx.prerace._write(Hx.Store(tx / "data"), f"extra_running/{DATE}.json", {"starts": [last_x[-1]]})   # every：直前に正常に終わった追加の起動の始めを毎分置く
    Hx.extra_stage(tx, 5.0); xs_ = [l.split("start=")[1].strip() for l in Hx.xanc if l.startswith("ANCHOR-EXTRA-DONE")]; a += "".join(Hx.xanc); Hx.xanc.clear(); last_x += xs_
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
an = Hx.prerace.parse_anchors(a, DATE)
nk = [n for n in notes_of(Hx, tx) if n["type"] == "extra_killed"]
assert len(nk) >= 10 and an["extra"] and an["extra"] <= an["extra_done"], (len(nk), len(an["extra"]), len(an["extra_done"]))   # 試験の前提：偽の印が毎分記録に入り、どの起動も終わりの控えを出した
rc0, l0 = check(tx, a); no_false_alarm("AN1 基準", rc0, l0)
D1_ = Hx.Store(tx / "data"); O1_ = Hx.Store(tx / "odds"); lv = D1_.read(L); xx = O1_.read(XF, {"races": {}})
n_bad = n_all = 0; miss = []
for rid_, r in lv["races"].items():   # 単複の時点（本体の回）を1つずつ消す
    for m_ in [m for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]:
        t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); x2["races"][rid_]["tf"].pop(m_); D2_.write(L, x2); rc, _ = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
        n_all += 1; n_bad += rc == 1
        if rc != 1:
            t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); x2 = D2_.read(L); at_ = x2["races"][rid_]["tf"][m_]["at"]; x2["races"][rid_]["tf"].pop(m_); D2_.write(L, x2); _, ll = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
            miss.append(("tf", rid_, m_, rc, at_, [l for l in ll if "判定できない" in l or "食い違い" in l][:3]))
for rid_, r in xx["races"].items():   # 追加の時点を1つずつ消す
    for m_ in [m for m, v in r.items() if v and str(m).isdigit()]:
        t2 = clone(tx); O2_ = Hx.Store(t2 / "odds"); x2 = O2_.read(XF); x2["races"][rid_].pop(m_); Hx.prerace._write(O2_, XF, x2); rc, _ = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
        n_all += 1; n_bad += rc == 1
        if rc != 1: miss.append(("ex", rid_, m_, rc, x2["races"][rid_].get(m_, xx["races"][rid_][m_]).get("at")))
# end2：一日の終わりに、控えのある始めを全部印に置く
t2 = clone(tx); D2_ = Hx.Store(t2 / "data"); Hx.prerace._write(D2_, f"extra_running/{DATE}.json", {"starts": sorted(an["extra"])}); x2 = D2_.read(L)
rid_, m_ = next((rid_, m_) for rid_, r in x2["races"].items() for m_, v in sorted((r.get("tf") or {}).items(), key=lambda kv: -dt.datetime.fromisoformat(kv[1]["at"]).timestamp() if kv[1] else 0) if v and str(m_).isdigit())
x2["races"][rid_]["tf"].pop(m_); D2_.write(L, x2); rc_e, l_e = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert n_bad == n_all and rc_e == 1, (n_bad, n_all, miss, rc_e, [l for l in l_e if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"AN1 正常に終わった追加の起動の始めを毎分印に置き、記録 extra_killed {len(nk)}件を台帳に入れさせる：時点を1つずつ消す {n_all}通りすべて異常。一日の終わりに控えのある始めを全部置いて最後の時点を消す：異常（終了{rc_e}）")
# AN2 偽の控えの行（第18回の監査 指摘2）：行の途中の控えは読まない。設定ありの起動では、data から来た文字に改行と控えを入れても、行の始めの控えにならない
assert not Hx.prerace.parse_anchors(f"出馬表を取得できず ANCHOR-EXTRA {DATE} start=2099-12-31T09:49:58+09:00 z\n", DATE)["extra"]
assert not Hx.prerace.parse_anchors(f"ANCHOR-EXTRA {DATE} start=2099-12-31T09:49:58+09:00 z\n", DATE)["extra"]   # 行の終わりまでが控えの形でない
assert Hx.prerace.parse_anchors(f"ANCHOR-EXTRA {DATE} start=2099-12-31T09:49:58+09:00\r\n", DATE)["extra"]
def guard_out(cfg):
    w = pathlib.Path(tempfile.mkdtemp(prefix="an2_", dir=str(WORK))); shutil.copytree(SRC / "scraper", w / "scraper"); (w / "config").mkdir()
    if cfg is not None: (w / "config" / "collect.json").write_text(json.dumps(cfg), encoding="utf-8")
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import store; rid = 'X\\nANCHOR-EXTRA 20991231 start=2099-12-31T09:49:58+09:00'; "
            "print('出馬表を取得できず', rid); print(rid, file=sys.stderr); sys.stdout.write('a\\r  ANCHOR-PRE 20991231 file=00000.json sha=' + '0' * 64 + '\\n'); "
            "print('x\\n::add-mask::ANCHOR-EXTRA-DONE\\n  ##[group]y\\nz\\x00w'); store.emit_anchor('ANCHOR-EXTRA 20991231 start=2099-12-31T09:50:00+09:00'); "
            "store.emit_anchor('ANCHOR-EXTRA 20991231 start=2099-12-31T09:51:00+09:00\\nANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:50:00+09:00'); "
            "print('mid X ##[add-mask]ANCHOR-EXTRA-DONE'); sys.stdout.write('q\\nANC'); sys.stdout.write('HOR-EXTRA 20991231 start=2099-12-31T09:52:00+09:00\\n'); print('r', '', sep='\\n', end=''); print(' ', end=''); print('::warning::w'); sys.stdout.write('   '); store.emit_anchor('ANCHOR-EXTRA 20991231 start=2099-12-31T09:53:00+09:00')")
    r = subprocess.run([sys.executable, "-I", "-c", code, str(w / "scraper")], capture_output=True, text=True, timeout=60, env={**os.environ, "APP_PASS": "test-only-not-real"}); shutil.rmtree(w, ignore_errors=True)
    return r.stdout + r.stderr
g_on, g_off = guard_out({"prerace": True}), guard_out(None)
an_on = Hx.prerace.parse_anchors(g_on, DATE)
assert an_on["extra"] == {"2099-12-31T09:50:00+09:00", "2099-12-31T09:53:00+09:00"} and not an_on["extra_done"] and not an_on["pre"] and "・ANCHOR-EXTRA" in g_on and "出馬表を取得できず X" in g_on, g_on
ln = g_on.splitlines()
assert "・  ANCHOR-PRE 20991231" in g_on and "・::add-mask::ANCHOR-EXTRA-DONE" in ln and "  ##・[group]y" in ln and "z\\x00w" in ln and "\x00" not in g_on, g_on   # \r の後・前の空白・ワークフローのコマンド・ログの印・NUL（第19回の監査 指摘2・3、変異 S7・S8）
assert not any(l.startswith("ANCHOR-EXTRA-DONE") for l in ln), g_on   # emit_anchor に改行を渡しても1行（変異 S18）
assert "mid X ##・[add-mask]ANCHOR-EXTRA-DONE" in ln and "・ANCHOR-EXTRA 20991231 start=2099-12-31T09:52:00+09:00" in ln and " ・::warning::w" in ln, g_on   # 行の途中の ##[、分けて書かれた ANCHOR、空白だけの断片の後の ::（第20回の監査 指摘4）
assert "\nANCHOR-EXTRA 20991231 start=2099-12-31T09:49:58" in g_off, g_off   # 設定なしは従来どおり（出力を変えない）
ok.append("AN2 行の途中・形の崩れた控えは読まない。設定ありの起動では、data から来た文字の改行の後の控え・ワークフローのコマンド（::）・ログの印（##[）に「・」が付き（標準出力・標準エラー・\\r の後・前の空白）、NUL は見える形に替わる。本物の控え（emit_anchor）だけが1行で読まれる。設定なしは出力を変えない")
# PRE1 予定が読めない朝（09:00 に一覧のページが 503）に書かれた、台帳ができる前の取得の記録も守る：行を足すと異常
Hx, tx, a, ends = ab_day({"09:00": (("fail", {"pw01dli", "ALL"}),)})
fl0 = Hx.prerace._chunks(Hx.Store(tx / "data"), "fetchlog", DATE)
ent0 = Hx.prerace.read_ledger(Hx.Store(tx / "data"), DATE)
pre = [e for e in ent0 if e.get("type") == "fetchlog" and e.get("before_ledger")]
assert ends["09:00"] != "ok" and pre and fl0[0].name == pre[0]["file"], (ends["09:00"], [e.get("file") for e in pre], [f.name for f in fl0][:3])
rc, lines = check(tx, a); no_false_alarm("PRE1 基準", rc, lines)
def pre_add(D, O):
    obj = D.read(f"fetchlog/{DATE}/{pre[0]['file']}"); obj["notes"].append({"t": "2099-12-31T09:52:00+09:00", "type": "run_error", "rids": [R1], "start": "2099-12-31T09:51:00+09:00"})
    Hx.prerace._write(D, f"fetchlog/{DATE}/{pre[0]['file']}", obj)
t2 = clone(tx); pre_add(Hx.Store(t2 / "data"), None); rc, lines = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("台帳のハッシュと合わない" in l for l in lines), (rc, [l for l in lines if "食い違い" in l][:3])
ok.append("PRE1 台帳ができる前に書かれた取得の記録（予定が読めない朝）も台帳のハッシュで守る：行を足すと異常（終了1）")
# PRE2 予定が読めない朝が3分続いた（台帳の前の記録ファイルが複数）：2つ目以降のファイルも守る（第13回の監査 S7）
Hp, tp, ap, ends = ab_day({hm: (("fail", {"pw01dli", "ALL"}),) for hm in ("09:00", "09:01", "09:02")})
prp = [e["file"] for e in Hp.prerace.read_ledger(Hp.Store(tp / "data"), DATE) if e.get("type") == "fetchlog" and e.get("before_ledger")]
assert len(prp) >= 2, prp
rc, lines = check(tp, ap); no_false_alarm("PRE2 基準", rc, lines)
for f in prp[1:]:
    t2 = clone(tp); D2_ = Hp.Store(t2 / "data"); obj = D2_.read(f"fetchlog/{DATE}/{f}"); obj["notes"].append({"t": "2099-12-31T09:52:00+09:00", "type": "run_error", "rids": [R1], "start": "2099-12-31T09:51:00+09:00"})
    Hp.prerace._write(D2_, f"fetchlog/{DATE}/{f}", obj); rc, lines = check(t2, ap); shutil.rmtree(t2, ignore_errors=True)
    assert rc == 1 and any("台帳のハッシュと合わない" in l for l in lines), (f, rc, [l for l in lines if "食い違い" in l][:3])
ok.append(f"PRE2 台帳の前の記録ファイルが{len(prp)}個の日：2つ目以降に行を足しても異常（終了1）")
# PRE3 台帳ができる前に、取得の記録のファイルを書き換える（予定が読めない朝の間。第13回の監査 B・第6回指示書 第3項）：
#   書いたときの控え（ANCHOR-PRE）と、台帳ができたときの台帳の行のハッシュが合わないので異常（終了1）。控えが無ければ判定不能（終了2）で、正常にはしない
def pre_day(tamper, drop_pre=False, env=None):
    Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c, Hx=Hx, px=px):
        Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
    Hx.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
    while t < T("10:45:00"):
        tt = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M")
        if tt in ("09:00", "09:01"): Hx.site.fail = {"pw01dli", "ALL"}
        if tt == "09:02" and tamper:   # 予定が読める直前に、朝の記録のファイルに失敗の行を足す
            D_ = Hx.Store(tx / "data"); obj = D_.read(f"fetchlog/{DATE}/00000.json")
            obj["notes"].append({"t": "2099-12-31T09:55:00+09:00", "type": "run_error", "rids": [R1], "start": "2099-12-31T09:54:00+09:00", "err": "X"})
            Hx.prerace._write(D_, f"fetchlog/{DATE}/00000.json", obj)
        o, e, x_ = run_at(Hx, t, tx); a += x_
        Hx.site.fail = set()
        if (tx / "done").exists(): break
        t = (int(Hx.clock.t) // 60 + 1) * 60
    if drop_pre: a = "\n".join(l for l in a.splitlines() if "ANCHOR-PRE" not in l)
    old = {k: os.environ.get(k) for k in (env or {})}; os.environ.update(env or {})
    try:
        return check(tx, a)
    finally:
        for k, v in old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
rc0, l0 = pre_day(False); no_false_alarm("PRE3 基準", rc0, l0)
rc1, l1 = pre_day(True)
assert rc1 == 1 and any("ANCHOR-PRE" in l and "合わない" in l for l in l1 if "食い違い:" in l), (rc1, [l for l in l1 if "食い違い" in l or "判定できない" in l][:4])
# 控えが無い：ログがそろった日は、書いた回のログに控えが無い記録なので異常（第20回の監査 指摘1）。朝の記録の時刻を含む、ログを読めない実行の時間がある日だけ判定不能
rc2, l2 = pre_day(True, drop_pre=True)
assert rc2 == 1 and any("ANCHOR-PRE" in l for l in l2 if "食い違い:" in l), (rc2, [l for l in l2 if "食い違い" in l or "判定できない" in l][:4])
rc2s, l2s = pre_day(True, drop_pre=True, env={"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-30T23:55:00Z/2099-12-31T01:00:00Z"})   # 日本時間 08:55〜10:00（朝の記録と、足した行の時刻 09:55 を含む）
rc2o, l2o = pre_day(True, drop_pre=True, env={"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-31T01:30:00Z/2099-12-31T01:50:00Z"})   # 10:30〜10:50（朝と無関係）
assert rc2s == 2 and any("ANCHOR-PRE" in l for l in l2s if "判定できない" in l) and rc2o == 1, (rc2s, rc2o, [l for l in l2s + l2o if "食い違い" in l or "判定できない" in l][:6])
ok.append(f"PRE3 台帳ができる前に朝の記録を書き換える：控え（ANCHOR-PRE）と合わず異常（終了{rc1}）。控えが無い：ログがそろった日は異常（終了{rc2}）、朝を含む読めない実行がある日だけ判定不能（終了{rc2s}）、朝と無関係の読めない実行では異常（終了{rc2o}）（基準は終了{rc0}）")
# PRE8 朝の最初の clone の前に、その日の取得の記録（偽の run_error：全レース・09:00〜18:00）を data に置いておく（第20回の監査 指摘1）：
#   台帳を作るとき台帳の前の記録として入るが、書いた回のログに控えが無いので異常。その notes は時点が無い理由に使わない（時点を消すと削除も出る）
def pre_fake(delete, env=None, note_t="2099-12-31T18:00:00+09:00", fails=(), notes=None, events=None):
    Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c, Hx=Hx, px=px):
        Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
    Hx.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00")
    rids = [f"{DATE}-{j}-{n:02d}" for j, n in Hx.site.races]
    Hx.prerace._write(Hx.Store(tx / "data"), f"fetchlog/{DATE}/00000.json", {"schema": Hx.prerace.SCHEMA, "events": events or [], "notes": notes(rids) if notes else [{"t": note_t, "type": "run_error", "rids": rids, "start": "2099-12-31T09:00:00+09:00", "err": "X"}]})
    while t < T("10:45:00"):
        Hx.site.fail = {"pw01dli", "ALL"} if dt.datetime.fromtimestamp(t, JST).strftime("%H:%M") in fails else set()
        o, e, x_ = run_at(Hx, t, tx); a += x_; Hx.site.fail = set()
        if (tx / "done").exists(): break
        t = (int(Hx.clock.t) // 60 + 1) * 60
    ent_ = Hx.prerace.read_ledger(Hx.Store(tx / "data"), DATE)
    assert any(e_.get("type") == "fetchlog" and e_.get("before_ledger") and e_.get("file") == "00000.json" for e_ in ent_), "偽の記録が台帳の前の記録として入っていない（試験の前提）"
    if delete:
        D_ = Hx.Store(tx / "data"); lv_ = D_.read(L); n_ = 0
        for r in lv_["races"].values():
            for m_ in [m for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]: r["tf"].pop(m_); n_ += 1
        D_.write(L, lv_)
    old = {k: os.environ.get(k) for k in (env or {})}; os.environ.update(env or {})
    try:
        return check(tx, a)
    finally:
        for k, v in old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
rcf0, lf0 = pre_fake(False); rcf1, lf1 = pre_fake(True); rcf2, lf2 = pre_fake(True, {"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-31T01:30:00Z/2099-12-31T01:50:00Z"})
assert rcf0 == 1 and any("外の控え（ANCHOR-PRE）が無い" in l for l in lf0 if "食い違い:" in l), (rcf0, [l for l in lf0 if "食い違い" in l or "判定できない" in l][:4])
assert rcf1 == 1 and any("時点の削除" in l for l in lf1 if "食い違い:" in l) and rcf2 == 1 and any("時点の削除" in l for l in lf2 if "食い違い:" in l), (rcf1, rcf2, [l for l in lf1 + lf2 if "食い違い" in l][:4])
ok.append(f"PRE8 朝の clone の前に偽の台帳の前の記録（全レースの run_error）を置く：その記録だけで異常（終了{rcf0}）。時点を全部消すと削除も出る（終了{rcf1}）。朝と無関係の読めない実行がある日も同じ（終了{rcf2}）")
# PRE9 偽の記録の時刻を、ログを読めない実行の時間（10:30〜10:50）の中に置く（判定不能の側）：記録は判定不能でも、その notes は使わない。時点を全部消すと異常（第21回の監査 変異 U1）
sp9 = {"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-31T01:30:00Z/2099-12-31T01:50:00Z"}
rc9a, l9a = pre_fake(False, sp9, "2099-12-31T10:40:00+09:00"); rc9, l9 = pre_fake(True, sp9, "2099-12-31T10:40:00+09:00")
assert rc9a == 2 and any("外の控え（ANCHOR-PRE）が無い" in l for l in l9a if "判定できない" in l), (rc9a, [l for l in l9a if "食い違い" in l or "判定できない" in l][:4])
assert rc9 == 1 and any("時点の削除" in l for l in l9 if "食い違い:" in l), (rc9, [l for l in l9 if "食い違い" in l][:4])
# PRE9b 朝 09:00〜09:01 に失敗があり、偽の記録に保存の後の控えだけが出る（取得の回の控えは無い）。記録の時刻は読めない実行の時間の中：同じく notes は使わず、時点を全部消すと異常（変異 U5）
rc9b, l9b = pre_fake(True, sp9, "2099-12-31T10:40:00+09:00", ("09:00", "09:01"))
assert rc9b == 1 and any("時点の削除" in l for l in l9b if "食い違い:" in l) and any("保存の後の控え" in l for l in l9b if "判定できない" in l), (rc9b, [l for l in l9b if "食い違い" in l or "判定できない" in l][:5])
ok.append(f"PRE9 偽の台帳の前の記録の時刻を読めない実行の時間の中に置く：記録は判定不能（終了{rc9a}）だが notes は使わず、時点を全部消すと異常（終了{rc9}）。保存の後の控えだけがある形も同じ（終了{rc9b}）")
# PRE9c 偽の記録の notes を failed（各レース・毎分 08:00〜11:59）にし、読めない実行の時間を 08:00〜12:00 にする：記録は判定不能でも failed は使わず、時点を全部消すと異常（第22回の監査 変異 U8）
sp9c = {"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-30T23:00:00Z/2099-12-31T03:00:00Z"}
fl9c = lambda rids: [{"t": f"2099-12-31T{h:02d}:{m:02d}:30+09:00", "type": "failed", "rid": r, "what": "オッズ"} for r in rids for h in range(8, 12) for m in range(60)]
rc9c, l9c = pre_fake(True, sp9c, notes=fl9c)
assert rc9c == 1 and any("時点の削除" in l for l in l9c if "食い違い:" in l) and any("外の控え（ANCHOR-PRE）が無い" in l for l in l9c if "判定できない" in l), (rc9c, [l for l in l9c if "食い違い" in l or "判定できない" in l][:4])
# PRE9d 偽の記録の時刻の1つだけを時間の外（13:00）に置く：「全部が時間の中」でないので異常（変異 U3）。events の時刻だけが時間の外でも同じ（変異 U6）
fl9d = lambda rids: [{"t": "2099-12-31T10:40:00+09:00", "type": "run_error", "rids": rids, "start": "2099-12-31T09:00:00+09:00", "err": "X"}, {"t": "2099-12-31T13:00:00+09:00", "type": "failed", "rid": rids[0], "what": "オッズ"}]
rc9d, l9d = pre_fake(False, sp9, notes=fl9d)
assert rc9d == 1 and any("外の控え（ANCHOR-PRE）が無い" in l for l in l9d if "食い違い:" in l), (rc9d, [l for l in l9d if "食い違い" in l or "判定できない" in l][:4])
ev9e = [{"t": "2099-12-31T13:00:00+09:00", "path": "/JRADB/accessO.html", "cname": "pw151ou0000", "ok": False, "status": 503}]
rc9e, l9e = pre_fake(False, sp9, "2099-12-31T10:40:00+09:00", events=ev9e)   # notes の時刻は時間の中、events の時刻だけ時間の外（変異 U6）
assert rc9e == 1 and any("外の控え（ANCHOR-PRE）が無い" in l for l in l9e if "食い違い:" in l), (rc9e, [l for l in l9e if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"PRE9c 偽の記録の notes を failed（各レース・毎分）にしても使わず、時点を全部消すと異常（終了{rc9c}）。PRE9d・PRE9e 記録の時刻（notes・events）の1つが時間の外なら異常（終了{rc9d}・{rc9e}）")
# PRE10 形の崩れた控えの行（その日の ANCHOR… で始まり、どの形にも合わない）が1行あると異常（第21回の監査 変異 W1・W2）
H10, t10, a10, _e10 = ab_day({})
rc_b, l_b = check(t10, a10); no_false_alarm("PRE10 基準", rc_b, l_b)
for bl in (f"ANCHOR-SCHEDULE {DATE} races=1 sha=zz", f"ANCHOR-EXTRA {DATE} start=2099-12-31T09:00:00+09:00 x", f"ANCHOR {DATE} n=1"):
    rcm, lm = check(t10, a10 + bl + "\n")
    assert rcm == 1 and any("形の崩れた控えの行" in l for l in lm if "食い違い:" in l), (bl, rcm, [l for l in lm if "食い違い" in l][:3])
ok.append(f"PRE10 形の崩れた控えの行（予定・追加の起動・台帳の3通り）が1行あると異常（基準は終了{rc_b}）")
# PRE4 本番と同じ控えの出し方（保存の後の控えは5回に1回、ANCHOR-PRE は取得の回ごとに取得のログに出る。第16回の監査 問題2・3・Y6）
def pre_day2(mut=None, fails=("09:00", "09:01", "09:02"), post_pre=False, mut_at="09:03"):
    Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
    def pg(c, Hx=Hx, px=px):
        Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
    Hx.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="a11day_", dir=str(WORK))); (tx / "raw").mkdir(); a = ""; t = T("09:00:00"); k = 0
    while t < T("10:45:00"):
        tt = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M")
        if tt in fails: Hx.site.fail = {"pw01dli", "ALL"}
        if tt == mut_at and mut: mut(Hx, tx)
        o, e, x_ = run_at(Hx, t, tx); k += 1
        a += "".join(l + "\n" for l in o.splitlines() if l.startswith("ANCHOR-PRE")) + "".join(l + "\n" for l in x_.splitlines() if l.startswith("ANCHOR-EXTRA"))   # 取得の回のログ（追加の起動の控えも毎回。第18回の監査）
        if k % 5 == 0: a += "".join(l + "\n" for l in x_.splitlines() if not l.startswith("ANCHOR-EXTRA") and (post_pre or not l.startswith("ANCHOR-PRE")))   # 保存の後の控え（5回に1回。post_pre では台帳の前の ANCHOR-PRE も）
        Hx.site.fail = set()
        if (tx / "done").exists(): break
        t = (int(Hx.clock.t) // 60 + 1) * 60
    a += "".join(l + "\n" for l in x_.splitlines() if not l.startswith("ANCHOR-PRE") and not l.startswith("ANCHOR-EXTRA"))   # 最後の保存
    return check(tx, a)
def m_del(Hx, tx): (Hx.Store(tx / "data").data / "enc" / "fetchlog" / DATE / "00001.json").unlink()
def m_add(Hx, tx):
    D_ = Hx.Store(tx / "data"); obj = D_.read(f"fetchlog/{DATE}/00000.json")
    obj["notes"].append({"t": "2099-12-31T09:55:00+09:00", "type": "run_error", "rids": [R1], "start": "2099-12-31T09:00:00+09:00", "err": "X"}); Hx.prerace._write(D_, f"fetchlog/{DATE}/00000.json", obj)
rc0, l0 = pre_day2(); no_false_alarm("PRE4 基準", rc0, l0); assert rc0 == 0, [l for l in l0 if "判定できない" in l][:3]
rc1, l1 = pre_day2(m_del); assert rc1 == 1 and any("台帳に無い（台帳ができる前の削除）" in l for l in l1 if "食い違い:" in l), (rc1, [l for l in l1 if "食い違い" in l or "判定できない" in l][:4])
rc2, l2 = pre_day2(m_add); assert rc2 == 1 and any("ANCHOR-PRE" in l for l in l2 if "食い違い:" in l), (rc2, [l for l in l2 if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"PRE4 本番と同じ控えの出し方：朝の失敗が3分の日も正常（終了{rc0}）。控えの出た朝の記録を台帳の前に消す・書き換える：異常（終了{rc1}・{rc2}）")
# PRE6 朝の失敗が7分続き、台帳の前に保存の後の控えが出る日：控えの出た記録を書き換えると、書き換えた後の値の控えももう一度出る（2つ）。台帳はその後の値に合うが、異常（第17回の監査 Y6）
f7 = tuple(f"09:0{i}" for i in range(7))
rc0, l0 = pre_day2(None, f7, True); no_false_alarm("PRE6 基準", rc0, l0); assert rc0 == 0, [l for l in l0 if "判定できない" in l][:3]
rc6, l6 = pre_day2(m_add, f7, True); assert rc6 == 1 and any("ANCHOR-PRE" in l for l in l6 if "食い違い:" in l), (rc6, [l for l in l6 if "食い違い" in l or "判定できない" in l][:4])
ok.append(f"PRE6 台帳の前に保存の後の控えも出る日：基準は正常（終了{rc0}）。朝の記録を書き換えて控えが2つになる：異常（終了{rc6}）")
# PRE5 保存された朝の最後の記録（保存の後の控えあり）を、台帳ができる直前に消す：次の回が同じ番号で書くが、保存の後の控えのハッシュと台帳の行が合わないので異常（第17回の監査 問題4）
#   本番と同じく、消せるのは保存された記録だけ（09:00〜09:04 に失敗、09:04 の保存の後の控えに ANCHOR-PRE、09:05 に消す）
def m_del_last(Hx, tx):
    d_ = Hx.Store(tx / "data").data / "enc" / "fetchlog" / DATE; last = sorted(d_.glob("*.json"))[-1]; last.unlink()
f5 = tuple(f"09:0{i}" for i in range(5))
rc3, l3 = pre_day2(m_del_last, f5, True, "09:05"); assert rc3 == 1 and any("ANCHOR-PRE" in l for l in l3 if "食い違い:" in l), (rc3, [l for l in l3 if "食い違い" in l or "判定できない" in l][:4])
rc3b, l3b = pre_day2(None, f5, True, "09:05"); no_false_alarm("PRE5 基準", rc3b, l3b); assert rc3b == 0, [l for l in l3b if "判定できない" in l][:3]
ok.append(f"PRE5 保存された朝の最後の記録を台帳の直前に消す（番号が次の回で使い回される）：異常（終了{rc3}）。消さない日は正常（終了{rc3b}）")
# PRE7 朝の失敗の間にランナーが落ちて、保存されないまま記録が失われる（09:02 の回の記録を 09:03 の前に消す。控えは取得の回のものだけ）：次の回が同じ番号で書いても誤報にしない（第18回の監査 指摘4）
rc7, l7 = pre_day2(m_del_last); no_false_alarm("PRE7", rc7, l7); assert rc7 == 0, [l for l in l7 if "判定できない" in l][:3]
f8 = tuple(f"09:0{i}" for i in range(8))
rc7b, l7b = pre_day2(m_del_last, f8, True, "09:08"); no_false_alarm("PRE7b", rc7b, l7b)
ok.append(f"PRE7 ランナーが落ちて保存前の朝の記録が失われる（保存の後の控えの無い分。3分の失敗の日・8分の失敗の日）：誤報なし（終了{rc7}・{rc7b}）")
# CRP 取得の記録のファイルを読めなくする（壊す）と異常（変異 P14）
def fl_bad(D, O): H.prerace._chunks(D, "fetchlog", DATE)[2].write_text("壊れた")
TM("CRP 取得の記録のファイルを壊す", fl_bad, "取得の記録")
# R3b 確定の単複オッズの値だけを書き換える（頭数は同じ。変異 N14）
def r3b(x):
    of = x["races"][R1]["odds_final"]; k = next(k for k, v in of.items() if v and v.get("win")); of[k]["win"] = of[k]["win"] + 9.9
TM("R3b 確定の単複オッズの値を1頭だけ書き換える（頭数は同じ）", lambda D, O: ed(D, RES, r3b), "確定の単複オッズ")
# 取得の記録（fetchlog）の行の追加・削除：台帳のハッシュで見つける（第11回の監査）
def fl_add(D, O):
    f = H.prerace._chunks(D, "fetchlog", DATE)[5]; obj = D.read(f"fetchlog/{DATE}/{f.name}")
    obj["notes"].append({"t": "2099-12-31T09:52:00+09:00", "type": "run_error", "rid": R1, "err": "ValueError"}); H.prerace._write(D, f"fetchlog/{DATE}/{f.name}", obj)
TM("TM23 取得の記録に例外の行を足す（削除を隠すため）", fl_add, "台帳のハッシュと合わない")
def fl_new(D, O):
    n = len(H.prerace._chunks(D, "fetchlog", DATE)); H.prerace._write(D, f"fetchlog/{DATE}/{n:05d}.json", {"schema": 1, "events": [], "notes": [{"t": "2099-12-31T09:52:00+09:00", "type": "run_error", "rid": R1}]})
TM("TM24 取得の記録のファイルを1つ足す", fl_new, "台帳に無い")
def fl_del(D, O): H.prerace._chunks(D, "fetchlog", DATE)[3].unlink()
TM("TM25 取得の記録のファイルを1つ消す", fl_del, "が無い（記録の削除）")
# ---------- 第13回の監査 A：台帳で守られない「実行中」の印・台帳に無い記録の行では、時点の削除を判定不能に下げられない
victim = next(m for m, v in H.Store(tmp / "data").read(L)["races"][R1]["tf"].items() if v and str(m).isdigit())
def del_v(D): x = D.read(L); x["races"][R1]["tf"].pop(victim); D.write(L, x)
def forge_mark(D, O):
    del_v(D); H.prerace._write(D, f"extra_running/{DATE}.json", {"start": "2099-12-31T09:58:00+09:00"})
TM("A1 時点を消し、「実行中」の印を偽って置く（その日すべてを判定不能に下げる狙い）", forge_mark, "時点の削除")
v_at = H.Store(tmp / "data").read(L)["races"][R1]["tf"][victim]["at"]
v_start = (dt.datetime.fromisoformat(v_at) - dt.timedelta(seconds=10)).isoformat(timespec="seconds")
def forge_notes(D, O):
    del_v(D); n = len(H.prerace._chunks(D, "fetchlog", DATE))
    H.prerace._write(D, f"fetchlog/{DATE}/{n:05d}.json", {"schema": 1, "events": [], "notes": [
        {"t": "2099-12-31T10:30:00+09:00", "type": "extra_killed", "start": v_start},   # 消した時点の10秒前に始まった強制終了を偽る（第14回の監査 V10）
        {"t": "2099-12-31T10:30:00+09:00", "type": "run_error", "rids": [R1, f"{DATE}-06-02", f"{DATE}-05-01"], "start": "2099-12-31T09:00:00+09:00", "err": "ValueError"}]})
t2 = clone(tmp); forge_notes(H.Store(t2 / "data"), None); rc, lines = check(t2, anc); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines if "食い違い:" in l) and any("記録の追加" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l][:4])
ok.append("A2 時点を消し、台帳に無い記録ファイルに extra_killed・run_error（全レース・全日）を偽って足す：記録は使われず、削除も追加も異常（終了1）")
# MK1 「実行中」の印に始めを600個（毎分）並べる偽造：使うのは最後の追加の起動以後・5つまでなので、時点の削除は異常のまま（第16回の監査 問題1）
def forge_many(D, O):
    del_v(D); H.prerace._write(D, f"extra_running/{DATE}.json", {"starts": [f"2099-12-31T{h:02d}:{m:02d}:00+09:00" for h in range(8, 18) for m in range(60)]})
t2 = clone(tmp); forge_many(H.Store(t2 / "data"), None); rc, lines = check(t2, anc); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append("MK1 印に始めを600個並べて時点を消す：異常（終了1）")
# MK2 時差の書き方を変えた始め（14:29:55+14:00＝日本時間 09:29:55）の偽の印：控え（ANCHOR-EXTRA）が無いので使わない。異常のまま（第17回の監査 問題1）
def forge_tz(D, O):
    del_v(D); H.prerace._write(D, f"extra_running/{DATE}.json", {"starts": [(dt.datetime.fromisoformat(v_at) - dt.timedelta(seconds=5)).astimezone(dt.timezone(dt.timedelta(hours=14))).isoformat(timespec="seconds")]})
t2 = clone(tmp); forge_tz(H.Store(t2 / "data"), None); rc, lines = check(t2, anc); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and any("時点の削除" in l for l in lines if "食い違い:" in l), (rc, [l for l in lines if "食い違い" in l or "判定できない" in l][:4])
ok.append("MK2 時差の書き方を変えた始めの偽の印で時点を消す：異常（終了1）")
# CLI 本番のワークフローと同じ呼び方（python scripts/check_prerace.py 日付 控え raw）：確認の道具が途中で止まったら異常（終了1）。正常・判定不能にしない（第14回の監査 問題2・V1）
import subprocess
def cli(root, text):
    lf = root / "log.txt"; lf.write_text(text)
    (root / "scripts").mkdir(exist_ok=True); shutil.copy(SRC / "scripts" / "check_prerace.py", root / "scripts" / "check_prerace.py")   # ワークフローと同じ形：リポジトリの根に data・odds がある
    for d_ in ("scraper", "model", "config"):
        if not (root / d_).exists(): (root / d_).symlink_to(SRC / d_)
    pr_ = subprocess.run([sys.executable, str(root / "scripts" / "check_prerace.py"), DATE, str(lf), str(root / "raw")], cwd=str(root), capture_output=True, text=True,
                         env={**os.environ, "APP_PASS": "test-only-not-real", "KEIYOMI_DEV": "0"}, timeout=600)
    return pr_.returncode, pr_.stdout
rc, out_ = cli(tmp, anc); assert rc == 0, (rc, out_[-400:])
t2 = clone(tmp); D2_ = H.Store(t2 / "data"); n = len(H.prerace._chunks(D2_, "fetchlog", DATE))
H.prerace._write(D2_, f"fetchlog/{DATE}/{n:05d}.json", {"schema": 1, "events": "壊れた", "notes": []})   # 形の崩れた記録（道具を止める狙い。events が並びでない）
x2 = D2_.read(L); x2["races"][R1]["tf"].pop(victim); D2_.write(L, x2)
rc, out_ = cli(t2, anc); shutil.rmtree(t2, ignore_errors=True)
assert rc == 1 and "異常" in out_.splitlines()[-1] and "途中で止まった" in out_.splitlines()[-1], (rc, out_[-500:])   # 実際に止まったことも確かめる（第15回の監査 W11）
ok.append(f"CLI 本番と同じ呼び方で、形の崩れた記録を足し時点を消す：異常（終了{rc}）。止まっても正常・判定不能にならない")
shutil.rmtree(WORK, ignore_errors=True)   # 作業フォルダを片づける（第22回の監査 参考）
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
