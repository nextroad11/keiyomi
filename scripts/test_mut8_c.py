"""変異テストの見逃し（グループc：台帳・取得の記録・読めない期間・件数）を検出するテスト。
偽のサイト・仮想の時計（scripts/prerace_harness.py）。JRA にはアクセスしない。中身は架空。合言葉は試験用。
各項目の頭に、その項目で検出する変異の ID を書く（変異の定義は開発の作業場所の dev_t22_mut.py・a18〜a23 の変異の道具）。
使い方：python3 scripts/test_mut8_c.py"""
import os, sys, io, json, shutil, pathlib, tempfile, contextlib, importlib.util, functools, types, hashlib, re, datetime as dt
os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0")
for _k in ("UNREAD_RUNS", "UNREAD_SPANS", "RUNS"): os.environ.pop(_k, None)
SRC = pathlib.Path(__file__).resolve().parent.parent; WORK = pathlib.Path(tempfile.mkdtemp(prefix="mut8c_"))
sys.path.insert(0, str(SRC / "scripts"))
import prerace_harness as harness
DATE = harness.DATE; JST = harness.JST
L = f"live/{DATE}.json"; XF = f"extra/{DATE}.json"; R1 = f"{DATE}-06-01"
ok = []


def T(hms): return dt.datetime.strptime(DATE + hms, "%Y%m%d%H:%M:%S").replace(tzinfo=JST).timestamp()
def iso(ts): return dt.datetime.fromtimestamp(ts, JST).isoformat(timespec="seconds")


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


def run_at(H, ts, tmp):
    """本体の回を1回（追加の起動は呼ぶ側で）。戻り値：(標準出力, 終わり方, 控えの文字)"""
    H.clock.t = ts
    sys.argv = ["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--done-flag", str(tmp / "done"), "--date", DATE, "--raw", str(tmp / "raw")]
    buf = io.StringIO(); end = "ok"
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try: H.daily.main()
        except SystemExit as e: end = f"SystemExit({e.code})"
        except BaseException as e: end = f"{type(e).__name__}: {e}"
    a = io.StringIO()
    with contextlib.redirect_stdout(a): H.prerace.print_anchors(str(tmp / "data"), DATE)
    x = "".join(l + "\n" for l in buf.getvalue().splitlines() if l.startswith("ANCHOR-PRE"))
    return buf.getvalue(), end, a.getvalue() + x


class Kill(BaseException):
    """強制終了（SIGKILL）のまね：except Exception では捕まらない"""


def sim(races=None, start="09:00:00", end="10:45:00", post=0.0, before_main=None, before_extra=None, after_extra=None, plant=None):
    """ワークフローの毎分のループ：本体の回 → 控え（保存の後）→ 追加の起動（--extra-only）。戻り値 (H, tmp, 控えの文字)"""
    H = load(); H.site.races = races or {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H.site.latency = 0.3; vary(H); px = H.site.page
    def pg(c):
        H.site.results = H.clock.t >= T("10:12:00"); return px(c)
    H.site.page = pg
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="day_", dir=str(WORK))); (tmp / "raw").mkdir(); anc = ""
    if plant: plant(H, tmp)
    t = T(start)
    while t < T(end):
        if before_main: before_main(H, tmp, t)
        o, e, a = run_at(H, t, tmp); anc += a
        armed = before_extra(H, tmp, t) if before_extra else None
        try:
            H.extra_stage(tmp, post)
        except Kill:
            pass
        finally:
            if armed: armed()   # 差し替えを戻す
        xs = list(H.xanc); anc += "".join(xs); H.xanc.clear()
        if after_extra: after_extra(H, tmp, t, xs)
        if (tmp / "done").exists(): break
        t = (int(H.clock.t) // 60 + 1) * 60
    return H, tmp, anc


spec = importlib.util.spec_from_file_location("check_prerace", SRC / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)


def check(root, anc, env=None, raw=True):
    lf = root / "log.txt"; lf.write_text(anc); lines = []
    old = {k: os.environ.get(k) for k in (env or {})}; os.environ.update(env or {})
    try:
        rc = CK.main(["x", DATE, str(lf)] + ([str(root / "raw")] if raw else []), root=root, out=lines.append)
    finally:
        for k, v in old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    return rc, lines


def bads(lines): return [l for l in lines if "食い違い:" in l]
def cants(lines): return [l for l in lines if "判定できない:" in l]
def show(rc, lines): return (rc, bads(lines)[:4], cants(lines)[:4])


def clone(tmp):
    t2 = pathlib.Path(tempfile.mkdtemp(prefix="c_", dir=str(WORK)))
    for d in ("data", "odds", "raw"):
        if (tmp / d).exists(): shutil.copytree(tmp / d, t2 / d)
    return t2


def notes_of(H, tx): return H.prerace.read_fetchlog(H.Store(tx / "data"), DATE)["notes"]


def chain(P, entries):
    """台帳の行に i・prev・h を付け直す（改変のまね：連鎖ごと計算し直す）"""
    prev = ""; out = []
    for i, e in enumerate(entries):
        e = {k: v for k, v in e.items() if k not in ("i", "prev", "h")}; e["i"] = i; e["prev"] = prev; e["h"] = P._link(prev, e); prev = e["h"]; out.append(e)
    return out


# ---------------------------------------------------------------- ふつうの日（いくつかの項目で写して使う）
H0, t0, a0 = sim()
rc, lines = check(t0, a0); assert rc == 0, show(rc, lines)
D0 = H0.Store(t0 / "data"); P = H0.prerace
ts_ = lambda x: dt.datetime.fromisoformat(x).timestamp()
ok.append("基準 ふつうの日：正常（終了0）")

# ---------------------------------------------------------------- A23:X1  判定不能の文に、読めない実行の時間を出す
def t_A23_X1():
    sp = "2099-12-31T01:30:00Z/2099-12-31T01:50:00Z"
    rc1, l1 = check(t0, a0, {"UNREAD_RUNS": "1", "UNREAD_SPANS": sp}); rc2, l2 = check(t0, a0, {"UNREAD_RUNS": "1"})
    w1 = f"判定できない: 実行ログを読めなかった実行が 1 回ある：その分の控えが欠けている（その時間：{sp}）"
    w2 = "判定できない: 実行ログを読めなかった実行が 1 回ある：その分の控えが欠けている（その時間：渡されていない）"
    assert rc1 == 2 and rc2 == 2 and any(l.strip() == w1 for l in l1) and any(l.strip() == w2 for l in l2), (show(rc1, l1), show(rc2, l2))
    ok.append("X1 読めない実行がある日：判定不能（終了2）の文に、その時間（UNREAD_SPANS の値／渡されていない）が出る")

# ---------------------------------------------------------------- A23:K12q  3連複のページが使われていない（3連系の時点を消す）：「時点の削除」の文
def t_A23_K12q():
    t2 = clone(t0); O2 = H0.Store(t2 / "odds"); ex = O2.read(L); m3 = next(m for m, v in ex["races"][R1].items() if v and str(m).isdigit()); ex["races"][R1].pop(m3); O2.write(L, ex)
    rc, lines = check(t2, a0); shutil.rmtree(t2, ignore_errors=True)
    k3 = [l for l in bads(lines) if f"{R1} 3連複：台帳にある発走前のページ" in l]
    assert rc == 1 and k3 and all("どの時点にも使われていない（時点の削除。ただし、その分の実行ログに「追加の時点を打ち切り」" in l for l in k3), show(rc, lines)
    ok.append(f"K12q 3連系の時点（{R1} {m3}分前）を消す：異常（終了1）。3連複のページの行も「時点の削除」と書く（{len(k3)}行）")

# ---------------------------------------------------------------- DEV:P14  台帳にある取得の記録のファイルが読めない：ハッシュの食い違いとしても出す（読めない、だけにしない）
def t_DEV_P14():
    t2 = clone(t0); D2 = H0.Store(t2 / "data"); ch = H0.prerace._chunks(D2, "fetchlog", DATE); listed = {e["file"] for e in H0.prerace.read_ledger(D2, DATE) if e.get("type") == "fetchlog"}
    f2 = next(f for f in ch[1:] if f.name in listed); f2.write_text("壊れた")
    bad = H0.prerace.verify(D2, H0.Store(t2 / "raw"), DATE)
    m_h = f"取得の記録 {f2.name} が台帳のハッシュと合わない（記録の書き換え）"; m_u = f"取得の記録のファイルが読めない：{f2.name}"
    assert m_h in bad and m_u in bad, bad[:5]
    rc, lines = check(t2, a0); shutil.rmtree(t2, ignore_errors=True)
    assert rc == 1 and any(m_h in l for l in bads(lines)) and any(m_u in l for l in bads(lines)), show(rc, lines)
    ok.append(f"P14 台帳にある取得の記録 {f2.name} を壊す：「台帳のハッシュと合わない」と「読めない」の両方が食い違い（終了1）")

# ---------------------------------------------------------------- DEV:P14b (1) 台帳の前の記録の中身が dict でない（[]）：台帳のハッシュとは合うが、読めないことを食い違いにする
def t_DEV_P14b_1():
    def plant_list(H, tmp):   # 朝の最初の回の前に、取得の記録のファイルを「中身が []」で置いておく（台帳を作るとき、そのハッシュが台帳に入る）
        H.prerace._write(H.Store(tmp / "data"), f"fetchlog/{DATE}/00000.json", [])
    Hb, tb, ab = sim(plant=plant_list)
    Db = Hb.Store(tb / "data"); eb = Hb.prerace.read_ledger(Db, DATE)
    assert any(e.get("type") == "fetchlog" and e.get("before_ledger") and e.get("file") == "00000.json" and e.get("sha256") == hashlib.sha256(b"[]").hexdigest() for e in eb), "試験の前提：中身 [] の記録のハッシュが台帳に入っている"
    bad = Hb.prerace.verify(Db, Hb.Store(tb / "raw"), DATE, Hb.prerace.parse_anchors(ab, DATE))
    assert "取得の記録のファイルが読めない：00000.json" in bad and not [b for b in bad if "00000.json" in b and "合わない" in b], bad[:5]
    rc, lines = check(tb, ab)
    assert rc == 1 and any("取得の記録のファイルが読めない：00000.json" in l for l in bads(lines)), show(rc, lines)
    shutil.rmtree(tb, ignore_errors=True)
    ok.append("P14b(1) 台帳の前の記録の中身が []（台帳のハッシュとは合う）：照合が「読めない」を食い違いに出す（終了1）")

# ---------------------------------------------------------------- DEV:P14b (2) 台帳のファイルが空の並び（0行）で、取得の記録が読めない日：異常（判定不能にしない）
def t_DEV_P14b_2():
    t3 = pathlib.Path(tempfile.mkdtemp(prefix="p14b_", dir=str(WORK))); D3 = H0.Store(t3 / "data")
    D3.write(L, D0.read(L)); H0.prerace._write(D3, f"ledger/{DATE}/00000.json", [])
    (D3.data / "enc" / "fetchlog" / DATE).mkdir(parents=True); (D3.data / "enc" / "fetchlog" / DATE / "00000.json").write_text("壊れた")
    assert H0.prerace.verify(D3, None, DATE) == ["取得の記録のファイルが読めない：00000.json"], H0.prerace.verify(D3, None, DATE)
    rc, lines = check(t3, "", raw=False); shutil.rmtree(t3, ignore_errors=True)
    assert rc == 1 and any("取得の記録のファイルが読めない" in l for l in bads(lines)), show(rc, lines)
    ok.append("P14b(2) 台帳が0行（空の並び）で取得の記録が読めない日（控えなし）：異常（終了1）。判定不能に下げない")

# ---------------------------------------------------------------- DEV:P8r  台帳に載った最小の番号より前の番号の、台帳に無い記録ファイル：追加として食い違い
def t_DEV_P8r():
    t4 = pathlib.Path(tempfile.mkdtemp(prefix="p8r_", dir=str(WORK))); D4 = H0.Store(t4 / "data")
    lv4 = {"date": DATE, "races": {R1: {"post": "10:00", "tf": {}, "ex": []}}, "loaded_at": "2099-12-31T09:00:00+09:00"}; D4.write(L, lv4)
    sched = P.schedule_of(lv4); fl1 = {"schema": P.SCHEMA, "events": [], "notes": []}
    P._write(D4, f"fetchlog/{DATE}/00000.json", {"schema": P.SCHEMA, "events": [], "notes": [{"t": "2099-12-31T09:58:00+09:00", "type": "failed", "rid": R1, "what": "オッズ"}]})   # 台帳に無い（足された）記録
    P._write(D4, f"fetchlog/{DATE}/00001.json", fl1)
    ent4 = chain(P, [{"type": "schedule", "t": "2099-12-31T09:01:00+09:00", "loaded_at": lv4["loaded_at"], "races": sched, "sha256": hashlib.sha256(P._canon(sched)).hexdigest()},
                     {"type": "fetchlog", "file": "00001.json", "sha256": hashlib.sha256(P._canon(fl1)).hexdigest(), "saved": "2099-12-31T09:01:00.000+09:00"}])
    P._write(D4, f"ledger/{DATE}/00000.json", ent4)
    bad = P.verify(D4, None, DATE)
    assert bad == ["取得の記録 00000.json が台帳に無い（記録の追加。または書き込みの途中で強制終了された回）"], bad
    rc, lines = check(t4, "", raw=False); shutil.rmtree(t4, ignore_errors=True)
    assert rc == 1 and any("取得の記録 00000.json が台帳に無い" in l for l in bads(lines)), show(rc, lines)
    ok.append("P8r 台帳の最小の番号（00001）より前の番号の、台帳に無い記録ファイル 00000 を足す：記録の追加として異常（終了1）")

# ---------------------------------------------------------------- DEV:W5  台帳を作る回（台帳がまだ0行）でも、元データを書く前に取得の記録を先に書く
def t_DEV_W5():
    t5 = pathlib.Path(tempfile.mkdtemp(prefix="w5_", dir=str(WORK))); (t5 / "raw").mkdir(); D5 = H0.Store(t5 / "data"); R5_ = H0.Store(t5 / "raw")
    lv5 = {"date": DATE, "races": {R1: {"post": "10:00"}}, "loaded_at": "2099-12-31T09:00:00+09:00"}
    pgs = [{"raw": f"page-{i}".encode() * 40, "cname": f"pw151ou10{'0' * 20}Z/C{i}", "t": f"2099-12-31T09:00:0{i}+09:00", "done": f"2099-12-31T09:00:0{i}.500000+09:00", "path": "/JRADB/accessO.html"} for i in range(3)]
    evs = [{"t": p["t"], "path": p["path"], "cname": p["cname"], "ok": True, "status": 200, "bytes": len(p["raw"])} for p in pgs]
    cl5 = types.SimpleNamespace(events=evs, pages=pgs); wr0 = P.write_raw; nw = []
    def wr5(R, rel, raw):
        nw.append(rel)
        if len(nw) == 2: raise Kill()   # 2つ目の元データを書いている途中で止まる
        return wr0(R, rel, raw)
    P.write_raw = wr5
    try:
        try:
            P.flush(D5, R5_, DATE, cl5, lv5, [], now=dt.datetime.fromtimestamp(T("09:00:05"), JST)); stopped = False
        except Kill:
            stopped = True
    finally:
        P.write_raw = wr0
    fl5 = P.read_fetchlog(D5, DATE)
    assert stopped and not P._chunks(D5, "ledger", DATE) and sum(1 for e in fl5["events"] if e.get("ok")) == 3, (stopped, fl5)
    shutil.rmtree(t5, ignore_errors=True)
    ok.append("W5 台帳を作る回（0行）が元データの2つ目で止まる：取得の記録（成功3回＝書きかけの上限）は先に書かれて残る")

# ---------------------------------------------------------------- DEV:Q6・DEV:R2・A18:R2・A19:R2  印から記録（extra_killed）へ移す始めの選び方
def extra_once(H, tmp, t):
    o, e, a = run_at(H, t, tmp); H.extra_stage(tmp, 0.0); xs = list(H.xanc); H.xanc.clear(); return xs
def t_DEV_Q6():
    # Q6：記録を台帳に書けた追加の起動がまだ無い日に、印に始めを70個置く：記録に移すのは新しい方から60個まで
    H6 = load(); H6.site.races = {("06", 1): "10:00"}; H6.site.latency = 0.3; t6 = pathlib.Path(tempfile.mkdtemp(prefix="q6_", dir=str(WORK))); (t6 / "raw").mkdir()
    run_at(H6, T("09:40:00"), t6)
    st70 = [iso(T("08:00:00") + 60 * i) for i in range(70)]
    H6.prerace._write(H6.Store(t6 / "data"), f"extra_running/{DATE}.json", {"starts": st70}); H6.extra_stage(t6, 0.0); H6.xanc.clear()
    k6 = [n["start"] for n in notes_of(H6, t6) if n["type"] == "extra_killed"]
    assert k6 == st70[-60:], (len(k6), k6[:2], k6[-2:])
    shutil.rmtree(t6, ignore_errors=True)
    ok.append("Q6 印に始めを70個置く：記録（extra_killed）に移すのは新しい方から60個")

# ---------------------------------------------------------------- DEV:R2・A18:R2・A19:R2  時差の書き方を変えた始め・形の崩れた始めは、文字列ではなく時刻で比べる
def t_DEV_R2():
    H7 = load(); H7.site.races = {("06", 1): "10:00"}; H7.site.latency = 0.3; t7 = pathlib.Path(tempfile.mkdtemp(prefix="r2_", dir=str(WORK))); (t7 / "raw").mkdir()
    extra_once(H7, t7, T("09:45:00"))
    last = max(e["run_start"] for e in H7.prerace.read_ledger(H7.Store(t7 / "data"), DATE) if e.get("type") == "fetchlog" and e.get("extra_only"))
    run_at(H7, T("09:46:00"), t7)
    lo = dt.datetime.fromisoformat(last)
    xa = (lo + dt.timedelta(seconds=20)).replace(tzinfo=None).isoformat(timespec="seconds") + "+10:00"   # 文字では最後の起動と今の起動の間、時刻では最後の起動より前（1時間前）
    xb = (lo + dt.timedelta(seconds=20)).replace(tzinfo=None).isoformat(timespec="seconds") + "+08:00"   # 文字では間、時刻では今の起動より後（1時間後）
    xc = (lo + dt.timedelta(seconds=20)).isoformat(timespec="seconds") + "x"                               # 文字では間、時刻として読めない
    xd = (lo + dt.timedelta(seconds=20)).isoformat(timespec="seconds")                                     # 時刻でも間（移す）
    assert last < xa < iso(T("09:46:30")) and last < xb < iso(T("09:46:30")) and last < xc < iso(T("09:46:30")) and ts_(xa) < ts_(last) and ts_(xb) > T("09:46:30"), (last, xa, xb)   # 試験の前提
    H7.prerace._write(H7.Store(t7 / "data"), f"extra_running/{DATE}.json", {"starts": [xa, xb, xc, xd]})
    H7.clock.t = T("09:46:30"); H7.extra_stage(t7, 0.0); H7.xanc.clear()
    k7 = [n["start"] for n in notes_of(H7, t7) if n["type"] == "extra_killed"]
    assert k7 == [xd], (k7, last)
    shutil.rmtree(t7, ignore_errors=True)
    ok.append(f"R2 印に、文字では最後の起動（{last[11:19]}）と今の起動の間でも時刻では外の始め（+10:00・+08:00）・読めない始めを置く：記録に移すのは時刻で間の始めだけ")

# ---------------------------------------------------------------- DEV:U2・A20:N10  読めない実行の時間の中でも、終わりの控え（ANCHOR-EXTRA-DONE）のある始めは強制終了に使わない
def t_DEV_U2_A20_N10():
    # ログに控えの隠された試行（add-mask）は、控えを集めたうえで、その試行の時間も UNREAD_SPANS に入る（scripts/collect_anchors.py）。
    # その時間の中で正常に終わった追加の起動の始めを、毎分「実行中」の印に置く（偽の印）→ 次の起動が extra_killed として台帳に入れる
    st_u = {"last": []}
    def mark_last(H, tmp, t):
        if st_u["last"]: H.prerace._write(H.Store(tmp / "data"), f"extra_running/{DATE}.json", {"starts": [st_u["last"][-1]]})
    def keep_done(H, tmp, t, xs): st_u["last"] += [l.split("start=")[1].strip() for l in xs if l.startswith("ANCHOR-EXTRA-DONE")]
    Hu, tu, au = sim(post=5.0, before_extra=lambda H, tmp, t: mark_last(H, tmp, t), after_extra=keep_done)
    an = Hu.prerace.parse_anchors(au, DATE); ku = {n["start"] for n in notes_of(Hu, tu) if n["type"] == "extra_killed"}
    assert len(ku) >= 5 and ku <= an["extra_done"], (len(ku), sorted(ku - an["extra_done"])[:3])   # 試験の前提：記録の始めはどれも終わりの控えのある始め
    envu = {"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-30T23:00:00Z/2099-12-31T03:00:00Z"}   # 日本時間 08:00〜12:00（その日の全部）
    rc, lines = check(tu, au, envu)
    assert rc == 2 and not bads(lines) and not [l for l in cants(lines) if "強制終了" in l], show(rc, lines)
    xx = Hu.Store(tu / "odds").read(XF, {"races": {}}); kts = sorted(ts_(x) for x in ku); tgt = []
    for rid_, r in xx["races"].items():
        for m_, v in r.items():
            if v and str(m_).isdigit() and any(k <= ts_(v["at"]) < (int(k) // 60 + 1) * 60 for k in kts): tgt.append((rid_, m_))
    assert tgt, "試験の前提：記録に入った始めの起動が取った追加の時点がある"
    nd = 0
    for rid_, m_ in tgt:
        t2 = clone(tu); O2 = Hu.Store(t2 / "odds"); x2 = O2.read(XF); x2["races"][rid_].pop(m_); Hu.prerace._write(O2, XF, x2)
        rc, lines = check(t2, au, envu); shutil.rmtree(t2, ignore_errors=True)
        assert rc == 1 and any("時点の削除" in l for l in bads(lines)), (rid_, m_, show(rc, lines)); nd += 1
    shutil.rmtree(tu, ignore_errors=True)
    ok.append(f"U2 読めない実行の時間がその日全部で、正常に終わった起動の始めが extra_killed に {len(ku)} 件入った日：その起動の追加の時点 {nd} 個を1つずつ消すと、どれも異常（終了1）")

# ---------------------------------------------------------------- A23:U8c  外の控えで確かめられない台帳の前の記録の notes は、「追加の時点（想定外）」の failed でも使わない
def t_A23_U8c():
    def plant_fail(H, tmp):
        rids = [f"{DATE}-{j}-{n:02d}" for j, n in H.site.races]
        nts = [{"t": f"2099-12-31T{h:02d}:{m:02d}:30+09:00", "type": "failed", "rid": r, "what": "追加の時点（想定外）", "err": "ValueError"} for r in rids for h in range(8, 12) for m in range(60)]
        H.prerace._write(H.Store(tmp / "data"), f"fetchlog/{DATE}/00000.json", {"schema": H.prerace.SCHEMA, "events": [], "notes": nts})
    Hf, tf_, af = sim(plant=plant_fail)
    assert any(e.get("before_ledger") and e.get("file") == "00000.json" for e in Hf.prerace.read_ledger(Hf.Store(tf_ / "data"), DATE)), "試験の前提：偽の記録が台帳の前の記録として入る"
    envf = {"UNREAD_RUNS": "1", "UNREAD_SPANS": "2099-12-30T23:00:00Z/2099-12-31T03:00:00Z"}
    Df = Hf.Store(tf_ / "data"); lvf = Df.read(L); n_ = 0
    for r in lvf["races"].values():
        for m_ in [m for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]: r["tf"].pop(m_); n_ += 1
    Df.write(L, lvf)
    rc, lines = check(tf_, af, envf); shutil.rmtree(tf_, ignore_errors=True)
    assert n_ and rc == 1 and any("時点の削除" in l for l in bads(lines)) and any("外の控え（ANCHOR-PRE）が無い" in l for l in cants(lines)), show(rc, lines)
    ok.append(f"U8c 朝の前に置いた偽の記録（各レース・毎分の「追加の時点（想定外）」の failed）。記録は判定不能でも notes は使わず、単複の時点 {n_} 個を全部消すと異常（終了1）")

# ---------------------------------------------------------------- DEV:A2m・DEV:V3  強制終了の書きかけがある日：件数の食い違いを判定不能に回すのは、書きかけの成功の数までの差だけ
def t_DEV_A2m_DEV_V3():
    st_k = {"hit": [], "n": []}
    def arm_kill(H, tmp, t):
        if st_k["hit"] or t < T("09:44:00"): return None
        w0 = H.daily.prerace.write_raw; st_k["n"].clear()
        def wr(R, rel, raw):
            st_k["n"].append(rel)
            if len(st_k["n"]) == 2 and not st_k["hit"]: st_k["hit"].append(rel); raise Kill()
            return w0(R, rel, raw)
        H.daily.prerace.write_raw = wr
        def undo(): H.daily.prerace.write_raw = w0
        return undo
    Hk, tk, ak = sim(before_extra=arm_kill)
    assert st_k["hit"] and [n for n in notes_of(Hk, tk) if n["type"] == "extra_killed"], st_k   # 試験の前提：追加の起動が元データの途中で止まり、次の起動が記録した
    rc, lines = check(tk, ak)
    assert rc == 2 and not bads(lines) and any("取得の記録の成功" in l for l in cants(lines)), show(rc, lines)   # 書きかけの分だけの差は判定不能（基準）
    # 改変：最後の控えより後ろ（控えが集まっていない行）で、単複の時点を1つ消し、そのページの行を台帳から消して連鎖を計算し直す（元データも消す）
    t2 = clone(tk); D2 = Hk.Store(t2 / "data"); P = Hk.prerace   # noqa: F841（この項目の中だけ）
    files = P._chunks(D2, "ledger", DATE); chunks = [D2.read(f"ledger/{DATE}/{f.name}") for f in files]; flat = [(ci, e) for ci, c in enumerate(chunks) for e in c]
    lv2 = D2.read(L); cands = []
    for rid_, r in lv2["races"].items():
        for m_, v in (r.get("tf") or {}).items():
            if not (v and str(m_).isdigit()): continue
            at = dt.datetime.fromisoformat(v["at"])
            pi = [i for i, (_, e) in enumerate(flat) if e.get("type") == "page" and e.get("rid") == rid_ and e.get("kind") == "pw151ou" and e.get("done") and at - dt.timedelta(seconds=5) <= dt.datetime.fromisoformat(e["done"]) <= at + dt.timedelta(seconds=1)]
            if len(pi) == 1: cands.append((pi[0], rid_, m_))
    i_, rid_, m_ = max(cands)
    assert ts_(lv2["races"][rid_]["tf"][m_]["at"]) > ts_(min(n["start"] for n in notes_of(Hk, tk) if n["type"] == "extra_killed")) + 70, (rid_, m_)   # 試験の前提：消す時点は強制終了の幅の外
    ef = flat[i_][1]["file"]; del flat[i_]
    if not any(e.get("file") == ef for _, e in flat if e.get("type") == "page"): (t2 / "raw" / "enc" / ef).unlink()
    new = chain(P, [e for _, e in flat]); ci_ = [ci for ci, _ in flat]
    for k_, f in enumerate(files): P._write(D2, f"ledger/{DATE}/{f.name}", [e for e, ci in zip(new, ci_) if ci == k_])
    lv2["races"][rid_]["tf"].pop(m_); D2.write(L, lv2)
    ak2 = "".join(l + "\n" for l in ak.splitlines() if not ((g := re.match(r"ANCHOR \d{8} n=(\d+) ", l)) and int(g[1]) > i_))   # 消した行より後ろの控えは集まっていない
    rc, lines = check(t2, ak2); shutil.rmtree(t2, ignore_errors=True)
    cnt = [l for l in bads(lines) if "取得の記録の成功" in l and "台帳のページ" in l]
    assert rc == 1 and cnt and len(bads(lines)) == 1, show(rc, lines)   # 時点の削除の跡は件数の食い違いだけ。それを判定不能に回さない
    shutil.rmtree(tk, ignore_errors=True)
    ok.append(f"A2m・V3 強制終了の書きかけがある日に、控えより後ろで単複の時点（{rid_} {m_}分前）とそのページの行を消して計算し直す：件数の差が書きかけの成功の数を超えるので異常（終了1）")

ITEMS = [("A23:X1", t_A23_X1), ("A23:K12q", t_A23_K12q), ("DEV:P14", t_DEV_P14), ("DEV:P14b(1)", t_DEV_P14b_1), ("DEV:P14b(2)", t_DEV_P14b_2), ("DEV:P8r", t_DEV_P8r), ("DEV:W5", t_DEV_W5),
         ("DEV:Q6", t_DEV_Q6), ("DEV:R2・A18:R2・A19:R2", t_DEV_R2), ("DEV:U2・A20:N10", t_DEV_U2_A20_N10), ("A23:U8c", t_A23_U8c), ("DEV:A2m・DEV:V3", t_DEV_A2m_DEV_V3)]
fails = []
for nm_, fn_ in ITEMS:
    try:
        fn_()
    except Exception as e_:   # noqa: BLE001  確かめの失敗（AssertionError）も、途中で止まった例外も不合格
        fails.append(nm_); print(f"不合格 {nm_}: {type(e_).__name__}: {str(e_)[:1500]}")
shutil.rmtree(WORK, ignore_errors=True)
print("\n".join("合格 " + x for x in ok))
if fails:
    print("結果：不合格 " + " ".join(fails)); sys.exit(1)
print("結果：全項目合格")
