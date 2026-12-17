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
    a = io.StringIO()
    with contextlib.redirect_stdout(a): H.prerace.print_anchors(str(tmp / "data"), DATE)
    return buf.getvalue(), end, a.getvalue()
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
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
