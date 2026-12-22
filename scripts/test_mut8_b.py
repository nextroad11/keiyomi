"""第8回 グループb：控えの読み取りと見張りの変異の回帰テスト（DEV:U6・A20:N8、DEV:R8・A18:R8・A19:R8、DEV:T11・A19:S15、
DEV:U9・A20:N6、A20:N4、A23:G6）。
偽のサイト・仮想の時計。JRA にはアクセスしない。中身は架空。合言葉は試験用。
確認の道具は rc だけでなく、対応する「食い違い」「判定できない」の行で確かめる。見張り（_AnchorGuard・emit_anchor）は出力の文字列で確かめる。
使い方：python3 scripts/test_mut8_b.py [項目の名前の頭 …]（無ければ全部）"""
import os, sys, io, re, shutil, pathlib, tempfile, contextlib, importlib.util, datetime as dt, functools
os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0")
SRC = pathlib.Path(__file__).resolve().parent.parent; WORK = pathlib.Path(tempfile.mkdtemp(prefix="mut8b_"))
sys.path.insert(0, str(SRC / "scripts"))
import prerace_harness as harness
DATE = harness.DATE; JST = harness.JST
ONLY = sys.argv[1:]
def want(name): return not ONLY or any(name.startswith(x) for x in ONLY)
def T(hms): return dt.datetime.strptime(DATE + hms, "%Y%m%d%H:%M:%S").replace(tzinfo=JST).timestamp()
def load():
    H = harness.load(SRC)
    import store, crypt
    if not hasattr(crypt.data_key, "cache_info"): ck = functools.lru_cache(None)(crypt.data_key); crypt.data_key = ck; store.data_key = ck
    import notify; notify.send = lambda *a, **k: True
    H.store = store
    return H
def vary(H):
    p0 = H.site.page
    def page(c):
        h = p0(c); k = int(H.clock.t // 60) % 50
        if c[:7] == "pw157ou": h = h.replace("45.6", f"{45.6 + k / 10:.1f}")
        if c[:7] == "pw151ou": h = h.replace(">7778.0<", f">{7778.0 + k:.1f}<")
        if c[:7] == "pw154ou": h = h.replace(">5.5<", f">{5.5 + k / 10:.1f}<")
        return h
    H.site.page = page
def new_day():
    H = load(); H.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H.site.latency = 0.3; vary(H); p0 = H.site.page
    def pg(c):
        H.site.results = H.clock.t >= T("10:12:00"); return p0(c)
    H.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="d_", dir=str(WORK))); (tx / "raw").mkdir()
    return H, tx
def run_at(H, ts, tmp):
    H.clock.t = ts
    sys.argv = ["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--done-flag", str(tmp / "done"), "--date", DATE, "--raw", str(tmp / "raw")]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try: H.daily.main()
        except BaseException: pass  # noqa: E701
    a = io.StringIO()
    with contextlib.redirect_stdout(a): H.prerace.print_anchors(str(tmp / "data"), DATE)
    return buf.getvalue(), a.getvalue()
def run_pre(o):   # 取得の回の実行ログの控え（ANCHOR-PRE src=run）
    return "".join(l + "\n" for l in o.splitlines() if l.startswith("ANCHOR-PRE"))
spec = importlib.util.spec_from_file_location("check_prerace", SRC / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)
def check(root, anc):
    lf = root / "log.txt"; lf.write_text(anc, encoding="utf-8"); lines = []
    with contextlib.redirect_stdout(io.StringIO()):
        rc = CK.main(["x", DATE, str(lf), str(root / "raw")], root=root, out=lines.append)
    return rc, lines
def bads(l): return [x for x in l if "食い違い:" in x]
def cants(l): return [x for x in l if "判定できない:" in x]
def show(rc, l): return (rc, [x for x in l if "食い違い" in x or "判定できない" in x or "強制終了" in x][:6])
def guard_out(H, writes, anchor=None):
    """見張りを StringIO の上に作り、writes（文字列の並び）をその順に書く。anchor があれば最後に write_anchor。出力の文字列を返す"""
    s = io.StringIO(); g = H.store._AnchorGuard(s)
    for w in writes: g.write(w)
    if anchor is not None: g.write_anchor(anchor)
    return s.getvalue()
ok = []; HEX = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# ---------- 正常な日（改変なし）：控えの行を集める ----------
H0, t0 = new_day(); a0 = ""; t = T("09:00:00")
while t < T("10:45:00"):
    o, x_ = run_at(H0, t, t0); a0 += run_pre(o) + x_
    H0.extra_stage(t0, 0.0); a0 += "".join(H0.xanc); H0.xanc.clear()
    if (t0 / "done").exists(): break
    t = (int(H0.clock.t) // 60 + 1) * 60
ent0 = H0.prerace.read_ledger(H0.Store(t0 / "data"), DATE); N0 = len(ent0); HEAD0 = ent0[-1]["h"]
rc_b, l_b = check(t0, a0)
assert rc_b == 0 and not bads(l_b) and not cants(l_b), show(rc_b, l_b)
assert f"ANCHOR {DATE} n={N0} head={HEAD0}\n" in a0, "最後の保存の控えが集まっていない（試験の前提）"

# ---------- ANC：ANCHOR_RE の行の始め・行末の条件（DEV:U6・A20:N8） ----------
if want("ANC"):
    # ANC1 data から来た文字（改行と偽の控え）を含む出力を、見張りが「・」を付けて崩した行。読んではいけない
    forged_ok = f"{DATE}-06-01\nANCHOR {DATE} n={N0} head={HEAD0}"     # 本物と同じ値の偽の控え（判定不能を正常に上げる攻撃）
    g1 = guard_out(H0, [f"出馬表を取得できず {forged_ok}\n"])
    assert f"\n・ANCHOR {DATE} n={N0} head={HEAD0}\n" in g1, g1   # 前提：見張りが崩した
    # 最後の保存の控え（n=N0）が集まっていない日：判定不能（最後の控えは … 行目まで）。偽の行で正常に上がらないこと
    a_cut = "".join(l + "\n" for l in a0.splitlines() if not l.startswith(f"ANCHOR {DATE} n={N0} "))
    rc1, l1 = check(t0, a_cut)
    assert rc1 == 2 and any("最後の控えは" in x and f"台帳は {N0} 行" in x for x in cants(l1)), show(rc1, l1)
    rc2, l2 = check(t0, a_cut + g1)
    assert rc2 == 2 and any("最後の控えは" in x and f"台帳は {N0} 行" in x for x in cants(l2)) and not bads(l2), show(rc2, l2)
    ok.append(f"ANC1 最後の控えが欠けた日（判定不能、終了{rc1}）に、見張りが崩した偽の控え「・ANCHOR … n={N0} head=本物」が混じっても判定不能のまま（終了{rc2}）")
    # ANC2 崩した偽の控えの値が台帳と違う：正常な日の結果を変えない（誤報にしない）
    g2 = guard_out(H0, [f"出馬表を取得できず x\nANCHOR {DATE} n={N0} head={'0' * 64}\n", f"y\nANCHOR {DATE} n={N0 + 7} head={'1' * 64}\n"])
    assert g2.count("・ANCHOR") == 2, g2
    rc3, l3 = check(t0, a0 + g2)
    assert rc3 == 0 and not bads(l3) and not cants(l3), show(rc3, l3)
    # 行の途中（ほかの控えの行の後ろ）に入った台帳の控えも読まない
    rc3b, l3b = check(t0, a0 + f"ANCHOR-X {DATE} ANCHOR {DATE} n={N0 + 3} head={'2' * 64}\n")
    assert not any("末尾の削除" in x for x in bads(l3b)), show(rc3b, l3b)
    ok.append(f"ANC2 値の違う偽の控え（行の途中）が混じっても正常な日は正常（終了{rc3}）。ほかの控えの行の途中の ANCHOR も読まない")
    # ANC3 行末に余分な文字（head の後に16進の1文字・空白と文字）がある控えの行は、形の崩れた控えの行（異常）。読み取った控えにしない
    for tail in ("0", " x", "\x7fz"):
        bl = f"ANCHOR {DATE} n={N0} head={HEAD0}{tail}"
        rc4, l4 = check(t0, a0 + bl + "\n")
        assert rc4 == 1 and any("形の崩れた控えの行" in x and f"n={N0}" in x for x in bads(l4)), (repr(tail), show(rc4, l4))
        pa = H0.prerace.parse_anchors(bl + "\n", DATE)
        assert pa["anchors"] == [] and pa["malformed"] == [bl], (repr(tail), pa["anchors"], pa["malformed"])
    # 行末の空白・タブは許す（今までどおり）
    pa = H0.prerace.parse_anchors(f"ANCHOR {DATE} n={N0} head={HEAD0} \t\n", DATE); assert pa["anchors"] == [(N0, HEAD0)] and not pa["malformed"], pa
    ok.append("ANC3 行末に余分な文字のある台帳の控え（16進1文字・空白と文字・DEL）：形の崩れた控えの行として異常（終了1）。読み取った控えにはしない。行末の空白・タブは許す")

# ---------- EXT：ANCHOR-EXTRA の日付の絞り（DEV:R8・A18:R8・A19:R8） ----------
if want("EXT"):
    # その日の追加の起動を1回、odds/extra を書く前に止める（KIL1 と同じ形）。次の起動が extra_killed を記録する
    Hk, tk = new_day(); ak = ""; t = T("09:00:00"); w0 = Hk.prerace._write; hit = []
    class Kill(BaseException): pass
    def wk(S, rel, obj):
        if rel.startswith("extra/") and not hit: hit.append(rel); raise Kill()
        return w0(S, rel, obj)
    while t < T("10:45:00"):
        o, x_ = run_at(Hk, t, tk); ak += run_pre(o) + x_
        Hk.daily.prerace._write = wk if not hit else w0
        try: Hk.extra_stage(tk, 0.0)
        except Kill: pass  # noqa: E701
        Hk.daily.prerace._write = w0; ak += "".join(Hk.xanc); Hk.xanc.clear()
        if (tk / "done").exists(): break
        t = (int(Hk.clock.t) // 60 + 1) * 60
    nk = [n for n in Hk.prerace.read_fetchlog(Hk.Store(tk / "data"), DATE)["notes"] if n["type"] == "extra_killed"]
    assert hit and len(nk) == 1 and nk[0].get("start"), (hit, nk)
    S = nk[0]["start"]; line = f"ANCHOR-EXTRA {DATE} start={S}"
    assert ak.count(line + "\n") == 1 and f"ANCHOR-EXTRA-DONE {DATE} start={S}" not in ak, "止めた起動の始めの控えが1つ、終わりの控えが無い（試験の前提）"
    rck, lk = check(tk, ak)
    assert rck == 2 and any("強制終了" in x for x in cants(lk)) and not bads(lk), show(rck, lk)
    # 別の日付の控えに置き換える（その日の控えは無い）：記録（extra_killed）は使わない。強制終了の判定不能が消え、止めた起動のページは異常
    other = (dt.datetime.strptime(DATE, "%Y%m%d") - dt.timedelta(days=1)).strftime("%Y%m%d")
    for od in (other, "20000101"):
        ax = ak.replace(line + "\n", f"ANCHOR-EXTRA {od} start={S}\n")
        rcx, lx = check(tk, ax)
        assert rcx == 1 and not any("強制終了された追加の起動" in x for x in cants(lx)) and bads(lx) and any("強制終了の記録 1 件は、実行ログの控え" in x for x in lx), (od, show(rcx, lx))
        pa = Hk.prerace.parse_anchors(ax, DATE); assert S not in pa["extra"], pa["extra"]
    # その日の控えと別の日付の控えが両方ある：その日の控えで使う（今までどおり判定不能）
    rcy, ly = check(tk, ak + f"ANCHOR-EXTRA {other} start={S}\n")
    assert rcy == 2 and any("強制終了" in x for x in cants(ly)) and not bads(ly), show(rcy, ly)
    ok.append(f"EXT1 強制終了された追加の起動（判定不能、終了{rck}）の始めの控えが別の日付（{other}・20000101）だけ：記録を使わず異常（終了1）。両方あれば判定不能のまま（終了{rcy}）")

# ---------- PRE：保存の後の控え（ANCHOR-PRE）が2通り（DEV:T11・A19:S15） ----------
if want("PRE"):
    # 予定が読めない朝が 09:00〜09:10 の11分続く日。保存の後の控えは5回に1回（09:04・09:09）。09:04 に保存された朝の最後の記録 00004.json を
    # 09:05 の回の前に消す。09:05 の回が同じ番号 00004.json で書き（取得の回の控え src=run が出る）、09:09 の保存の後の控えにも出る。
    # 00004.json の保存の後の控えは2通り（どちらも取得の回の控えにあり、台帳は後の値に合う）。保存された記録の削除なので異常であること
    def pre_day(mut):
        Hp, tp = new_day(); ap = ""; t = T("09:00:00"); k = 0; fails = {f"09:{i:02d}" for i in range(11)}; got = {}
        while t < T("10:45:00"):
            tt = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M")
            if tt in fails: Hp.site.fail = {"pw01dli", "ALL"}
            if tt == "09:05" and mut:
                d_ = Hp.Store(tp / "data").data / "enc" / "fetchlog" / DATE; last = sorted(d_.glob("*.json"))[-1]; got["del"] = last.name; last.unlink()
            o, x_ = run_at(Hp, t, tp); k += 1
            ap += run_pre(o)
            if k % 5 == 0: ap += x_   # 保存の後の控え（台帳の前は ANCHOR-PRE も）
            Hp.extra_stage(tp, 0.0); ap += "".join(Hp.xanc); Hp.xanc.clear(); Hp.site.fail = set()
            if (tp / "done").exists(): break
            t = (int(Hp.clock.t) // 60 + 1) * 60
        ap += x_
        return Hp, tp, ap, got
    Hp, tp, ap, _ = pre_day(False); rcp0, lp0 = check(tp, ap)
    assert rcp0 == 0 and not bads(lp0) and not cants(lp0), show(rcp0, lp0)
    Hp, tp, ap, got = pre_day(True); f_ = got["del"]
    pa = Hp.prerace.parse_anchors(ap, DATE)
    P_, R_ = pa["pre_post"].get(f_, set()), pa["pre_run"].get(f_, set())
    led = {e["file"]: e["sha256"] for e in Hp.prerace.read_ledger(Hp.Store(tp / "data"), DATE) if e.get("type") == "fetchlog" and e.get("before_ledger")}
    assert f_ == "00004.json" and len(P_) == 2 and P_ <= R_ and led.get(f_) in P_, (f_, len(P_), len(R_), P_ <= R_, led.get(f_) in P_)   # 前提：ほかの照合では見つからない形
    rcp, lp = check(tp, ap)
    assert rcp == 1 and any(f_ in x and "保存の後の控え（ANCHOR-PRE）が 2 通りある" in x for x in bads(lp)), show(rcp, lp)
    ok.append(f"PRE1 保存された朝の記録 {f_} を台帳の前に消し、同じ番号で書き直された（保存の後の控えが2通り、どちらも取得の回の控えにあり、台帳は後の値）：異常（終了{rcp}、「2 通りある」）。消さない日は正常（終了{rcp0}）")

# ---------- CTL：emit_anchor の制御文字の置き換え（DEV:U9・A20:N6） ----------
if want("CTL"):
    H = H0; st = H.store
    bad_s = "ANCHOR-T a\x00b\x1b[2Kc\x07d\x0be\x0cf\x1eg\x7fh\ri\nj"
    exp = "ANCHOR-T a b [2Kc d e f g h i j\n"
    s = io.StringIO(); g = st._AnchorGuard(s)
    with contextlib.redirect_stdout(g): st.emit_anchor(bad_s)
    assert s.getvalue() == exp, repr(s.getvalue())
    s2 = io.StringIO()
    with contextlib.redirect_stdout(s2): st.emit_anchor(bad_s)   # 見張りなし（print の道）
    assert s2.getvalue() == exp, repr(s2.getvalue())
    # print_anchors が台帳の予定の行（data から来たレースID・発走予定時刻）を出すとき、制御文字を出さない
    f0 = H.prerace.read_ledger
    H.prerace.read_ledger = lambda D, date, *a: [{"type": "schedule", "races": [[f"{DATE}-06-01\x00ANCHOR", "10:00\x1b[8m"], [f"{DATE}-06-02", "10:20\x0b"]], "sha256": "5" * 64, "h": "6" * 64}]
    try:
        s3 = io.StringIO(); g3 = st._AnchorGuard(s3); g3.write("前の出力")
        with contextlib.redirect_stdout(g3): H.prerace.print_anchors(str(t0 / "data"), DATE)
    finally:
        H.prerace.read_ledger = f0
    o3 = s3.getvalue()
    assert not HEX.search(o3) and f"\nANCHOR-SCHEDULE {DATE} races=2 sha={'5' * 64} {DATE}-06-01 ANCHOR@10:00 [8m {DATE}-06-02@10:20 \nANCHOR {DATE} n=1 head={'6' * 64}\n" in o3, repr(o3)
    ok.append("CTL1 emit_anchor（見張りあり・なし）と print_anchors の予定の行：NUL・ESC・BEL・VT・FF・RS・DEL・改行を空白に替え、制御文字を出さない")

# ---------- MRK：見張りの印 "##[" が2回の書き込みに分かれる（A20:N4） ----------
if want("MRK"):
    H = H0; st = H.store
    cases = [(["##", "[group]x\n"], "・##[group]x\n"), (["#", "#[error]y\n"], "・##[error]y\n"), (["  ##", "[endgroup]\n"], "・  ##[endgroup]\n"),
             (["ok\n", "##", "[group]z\n"], "ok\n・##[group]z\n"), (["##[group]w\n"], "##・[group]w\n")]
    for ws, exp in cases:
        out = guard_out(H, ws)
        assert out == exp and not re.search(r"(?m)^\s*##\[", out), (ws, repr(out))
    s = io.StringIO(); g = st._AnchorGuard(s)
    print("##", "[group]p", sep="", file=g); print("#", "#[warning]q", sep="", file=g)   # print の引数で分かれる形
    assert s.getvalue() == "・##[group]p\n・##[warning]q\n", repr(s.getvalue())
    # ふつうの「#」で始まる行（1回の書き込み）は変えない
    assert guard_out(H, ["# 見出し\n", "## 小見出し\n"]) == "# 見出し\n## 小見出し\n"
    ok.append("MRK1 「##」と「[」が別の書き込みに分かれても（直接・print の引数・前に空白・改行の後）、行の始めに「##」＋「[」の印を出さない。ふつうの # の行は変えない")

# ---------- DRT：改行の後の _dirty（A23:G6） ----------
if want("DRT"):
    H = H0
    for ws, exp in ((["x\n"], "x\nANCHOR-T 1\n"), (["x\r\n"], "x\r\nANCHOR-T 1\n"), (["x\r"], "x\rANCHOR-T 1\n"), (["a", "b\n", ""], "ab\nANCHOR-T 1\n"),
                    (["x\ny"], "x\ny\nANCHOR-T 1\n"), (["x\n", "  "], "x\n  \nANCHOR-T 1\n"), ([], "ANCHOR-T 1\n")):
        out = guard_out(H, ws, "ANCHOR-T 1")
        assert out == exp, (ws, repr(out))
    # 控えを続けて出す・控えの後に書く
    s = io.StringIO(); g = H.store._AnchorGuard(s); g.write("p\n"); g.write_anchor("ANCHOR-T 1"); g.write_anchor("ANCHOR-T 2"); g.write("q\n"); g.write_anchor("ANCHOR-T 3")
    assert s.getvalue() == "p\nANCHOR-T 1\nANCHOR-T 2\nq\nANCHOR-T 3\n", repr(s.getvalue())
    ok.append("DRT1 改行で終わった書き込み（\\n・\\r\\n・\\r）の後の控えは、空の行を足さずに出す（書きかけ・空白だけの行の後は改行してから）")

for x in ok: print("合格:", x)
print(f"結果：全項目合格（{len(ok)}項目）")
shutil.rmtree(WORK, ignore_errors=True)
