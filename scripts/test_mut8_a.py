"""第8回 グループa：「実行中」の印・強制終了の幅・印の受け入れ の見逃し変異を検出するテスト。
担当の変異：DEV:Q1・A18:R9（印の last_run の絞り）、DEV:R3・A18:R3・A19:R3・A20:R3（印に控えを求める）、
DEV:R1・A18:R1・A19:R1・A20:R1（印の始めを時刻で比べる）、DEV:T4・A20:S2・DEV:U5（強制終了の幅＝始めからその分の境目まで）、
DEV:V8（ページと回の結びつけは extra_only の行だけ）。
どの項目も、改変（時点の削除・記録の追加）の前後で check_prerace を流し、もとの rc だけでなく、
改変に対応する「改変前には無い新しい食い違いの行」が出ることを確かめる（test_prerace_t5.py の形）。
偽のサイト・仮想の時計。JRA にはアクセスしない。中身は架空。合言葉は試験用。
使い方：python3 scripts/test_mut8_a.py"""
import os, sys, io, re, shutil, pathlib, tempfile, contextlib, importlib.util, datetime as dt, functools
os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0")
for k_ in ("UNREAD_RUNS", "UNREAD_SPANS", "RUNS"): os.environ.pop(k_, None)
SRC = pathlib.Path(__file__).resolve().parent.parent; WORK = pathlib.Path(tempfile.mkdtemp(prefix="mut8a_"))
sys.path.insert(0, str(SRC / "scripts"))
import prerace_harness as harness
DATE = harness.DATE; JST = harness.JST
L = f"live/{DATE}.json"; XF = f"extra/{DATE}.json"; MK = f"extra_running/{DATE}.json"
def T(hms): return dt.datetime.strptime(DATE + hms, "%Y%m%d%H:%M:%S").replace(tzinfo=JST).timestamp()
def iso(ts, tz=JST): return dt.datetime.fromtimestamp(ts, tz).isoformat(timespec="seconds")
def ts_(s): return dt.datetime.fromisoformat(s).timestamp()
def edge(k): return (int(k) // 60 + 1) * 60   # その分の境目（エポック秒）
def load():
    H = harness.load(SRC)
    import store, crypt
    if not hasattr(crypt.data_key, "cache_info"): ck = functools.lru_cache(None)(crypt.data_key); crypt.data_key = ck; store.data_key = ck
    import notify; notify.send = lambda *a, **k: True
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
def run_at(H, ts, tmp):
    H.clock.t = ts
    sys.argv = ["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--done-flag", str(tmp / "done"), "--date", DATE, "--raw", str(tmp / "raw")]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try: H.daily.main()
        except BaseException: pass  # noqa: E701
    return "".join(l + "\n" for l in buf.getvalue().splitlines() if l.startswith("ANCHOR-PRE"))
def anchors_now(H, tmp):
    a = io.StringIO()
    with contextlib.redirect_stdout(a): H.prerace.print_anchors(str(tmp / "data"), DATE)
    x = "".join(H.xanc); H.xanc.clear(); return a.getvalue() + x
spec = importlib.util.spec_from_file_location("check_prerace", SRC / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)
def check(root, anc):
    lf = root / "log.txt"; lf.write_text(anc); lines = []
    with contextlib.redirect_stdout(io.StringIO()):
        rc = CK.main(["x", DATE, str(lf), str(root / "raw")], root=root, out=lines.append)
    return rc, lines
def bads(lines): return [x for x in lines if "食い違い:" in x]
def clone(tmp):
    t2 = pathlib.Path(tempfile.mkdtemp(prefix="c_", dir=str(WORK)))
    for d in ("data", "odds", "raw"):
        if (tmp / d).exists(): shutil.copytree(tmp / d, t2 / d)
    return t2
def all_points(H, tmp):
    D = H.Store(tmp / "data"); O = H.Store(tmp / "odds"); lv = D.read(L); xx = O.read(XF, {"races": {}}); out = []
    for rid, r in lv["races"].items():
        for m, v in (r.get("tf") or {}).items():
            if v and str(m).isdigit(): out.append(("tf", rid, m, v["at"]))
    for rid, r in xx["races"].items():
        for m, v in r.items():
            if v and str(m).isdigit(): out.append(("ex", rid, m, v["at"]))
    return out
def delete_point(H, t2, p):
    D = H.Store(t2 / "data"); O = H.Store(t2 / "odds"); k, rid, m, _ = p
    if k == "tf":
        lv = D.read(L); lv["races"][rid]["tf"].pop(m); D.write(L, lv)
    else:
        xx = O.read(XF); xx["races"][rid].pop(m); H.prerace._write(O, XF, xx)
def ledger(H, tmp): return H.prerace.read_ledger(H.Store(tmp / "data"), DATE) or []
def forge_chunk(H, t2, when):
    """台帳に無い取得の記録のファイルを1つ足す（記録の追加）。中の時刻は when（エポック秒）だけ。本物の成功の行の形を写す"""
    D2 = H.Store(t2 / "data"); fs = H.prerace._chunks(D2, "fetchlog", DATE)
    e0 = next(e for f in fs for e in (D2.read(f"fetchlog/{DATE}/{f.name}") or {}).get("events", []) if e.get("ok"))
    nm = f"{len(fs):05d}.json"
    H.prerace._write(D2, f"fetchlog/{DATE}/{nm}", {"schema": 1, "events": [{**e0, "t": iso(when)}], "notes": []}); return nm
class Kill(BaseException): pass

def build_day(kill=None, extra_until=None):
    """09:00〜10:45 の毎分：本体の回、予想と保存（5秒）、追加の起動。kill(H) は追加の起動の前に呼ばれ、止める仕掛けを入れる（戻り値：後で外す関数）"""
    H = load(); H.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H.site.latency = 0.3; vary(H); p0 = H.site.page
    def pg(c):
        H.site.results = H.clock.t >= T("10:12:00"); return p0(c)
    H.site.page = pg
    tx = pathlib.Path(tempfile.mkdtemp(prefix="d_", dir=str(WORK))); (tx / "raw").mkdir()
    a = ""; t = T("09:00:00")
    while t < T("10:45:00"):
        a += run_at(H, t, tx)
        if extra_until is None or t < extra_until:
            undo = kill(H) if kill else None
            try:
                H.extra_stage(tx, 5.0)
            except Kill:
                pass
            if undo: undo()
        a += anchors_now(H, tx)
        if (tx / "done").exists(): break
        t = (int(H.clock.t) // 60 + 1) * 60
    return H, tx, a

fails = []; ok = []
def expect(label, cond, info):
    (ok if cond else fails).append(label if cond else f"{label}: {info}")
    print(("  合格 " if cond else "  失敗 ") + label + ("" if cond else f"  {info}"), flush=True)

def deletion_case(label, H, tx, anc, prep, pts):
    """prep(t2) を当てた写し（改変なし）の食い違いを基準にし、時点を1つずつ消して、そのレースの新しい食い違いと終了1を求める"""
    t2 = clone(tx); prep(t2); rc_k, l_k = check(t2, anc); base = set(bads(l_k)); shutil.rmtree(t2, ignore_errors=True)
    miss = []
    for p in pts:
        t2 = clone(tx); prep(t2); delete_point(H, t2, p); rc, l = check(t2, anc); shutil.rmtree(t2, ignore_errors=True)
        new = [x for x in bads(l) if x not in base and p[1] in x]
        if rc != 1 or not new: miss.append((p[0], p[1], p[2], p[3][11:19], rc_k, rc))
    expect(f"{label}（{len(pts) - len(miss)}/{len(pts)} 通りで、消した時点に対応する新しい食い違い・終了1。改変前の終了{rc_k}）", not miss, miss[:4])

# =====================================================================================================
# 1. DEV:Q1・A18:R9（last_run の絞り）、DEV:R1・A18:R1・A19:R1・A20:R1（時刻で比べる）
# 場面：09:45 台の追加の起動 S（06-01・05-01 の15分前） が、後始末（記録・台帳・追加の時点のファイル・印の片づけ）を終えた後、終わりの控え
#   （ANCHOR-EXTRA-DONE）を出す直前に強制終了された（実際に止める）。印はもう消えているので、次の起動は S を記録しない。
#   S は「控えあり・終わりの控えなし」の始めだが、強制終了の記録（extra_killed）にも印にも無い。S の後にも追加の起動が台帳を書いている。
# 改変：一日の後で、印（台帳で守られない）に S を書き、S の起動が取った時点を消す。S は「台帳を書けた最後の追加の起動」より前なので、
#   印の始めとして使ってはいけない（第16回の監査 問題1）。使うと、S の起動のページが「強制終了された起動のページ」になり、削除が判定不能に下がる。
#   (a) 印の S を本物と同じ書き方（+09:00）で書く：DEV:Q1・A18:R9 を検出
#   (b) 印の S を同じ時刻の別の書き方（+14:00）で書く：文字列では最後の起動の始めより「後」になる。DEV:R1 などの文字列の比較を検出（Q1 も）
print("1. 終わりの控えの前に止まった起動の始めを、後から印に置く", flush=True)
hit1 = []
def kill_done(H):
    e0 = H.daily.emit_anchor
    def em(line):
        if line.startswith("ANCHOR-EXTRA-DONE") and not hit1 and T("09:45:00") <= H.clock.t < T("09:46:00"):
            hit1.append(line.split("start=")[1]); raise Kill()
        return e0(line)
    H.daily.emit_anchor = em
    def undo(): H.daily.emit_anchor = e0
    return undo
H1, t1, a1 = build_day(kill=kill_done)
assert hit1, "09:45 の追加の起動を止められていない（場面の作り方を見直す）"
S = hit1[0]; Sts = ts_(S)
ent1 = ledger(H1, t1); rs1 = [e["run_start"] for e in ent1 if e.get("type") == "fetchlog" and e.get("extra_only") and e.get("run_start")]
kn1 = [n for n in H1.prerace.read_fetchlog(H1.Store(t1 / "data"), DATE)["notes"] if n.get("type") == "extra_killed"]
assert S in rs1 and max(ts_(x) for x in rs1) > Sts, ("前提：S の起動の行が台帳にあり、S の後にも追加の起動が台帳を書いている", S, rs1[-3:])
assert f"ANCHOR-EXTRA {DATE} start={S}" in a1 and f"ANCHOR-EXTRA-DONE {DATE} start={S}" not in a1 and not kn1, "前提：S は控えあり・終わりの控えなし・強制終了の記録なし"
assert H1.Store(t1 / "data").read(MK, None) is None, "前提：印は残っていない（一日の終わりに正常に片づいている）"
rc1, l1 = check(t1, a1)
expect(f"1-0 改変なし・偽の印なしの日は食い違いなし（終了{rc1}）", not bads(l1), bads(l1)[:3])
pts1 = [p for p in all_points(H1, t1) if Sts <= ts_(p[3]) < edge(Sts)]
assert pts1, ("前提：S の起動が取った時点がある", S)
def put_marker(H, x):
    return lambda t2: H.prerace._write(H.Store(t2 / "data"), MK, {"starts": [x]})
deletion_case("1a 印に S（+09:00）：S の起動の時点の削除", H1, t1, a1, put_marker(H1, S), pts1)
S14 = iso(Sts, dt.timezone(dt.timedelta(hours=14)))
assert S14 > max(rs1) and ts_(S14) == Sts   # 文字列では最後の起動の始めより後、時刻では同じ S
deletion_case("1b 印に S（同じ時刻を +14:00 で）：S の起動の時点の削除", H1, t1, a1, put_marker(H1, S14), pts1)

# =====================================================================================================
# 2. DEV:R3・A18:R3・A19:R3・A20:R3（印の始めに控え ANCHOR-EXTRA を求め、終わりの控えのある始めは使わない）
# 場面：強制終了の無いふつうの日。
#   (a) 一日の後で、印に「台帳を書けた最後の追加の起動」の始め LST（正常に終わり、終わりの控えがある）を書き、LST の起動の時点を消す。
#   (b) 印に控えの無い始め X（LST より後、どの起動の始めでもない）を書き、X の 20 秒後の時刻だけを持つ取得の記録のファイルを足す（記録の追加）。
print("2. 正常に終わった起動・控えの無い始めを印に置く", flush=True)
H2, t2_, a2 = build_day()
ent2 = ledger(H2, t2_); rs2 = [e["run_start"] for e in ent2 if e.get("type") == "fetchlog" and e.get("extra_only") and e.get("run_start")]
LST = max(rs2, key=ts_); Lts = ts_(LST)
assert f"ANCHOR-EXTRA-DONE {DATE} start={LST}" in a2, "前提：最後の追加の起動は正常に終わっている"
rc2, l2 = check(t2_, a2)
expect(f"2-0 改変なしの日は食い違いなし（終了{rc2}）", not bads(l2), bads(l2)[:3])
pts2 = [p for p in all_points(H2, t2_) if Lts <= ts_(p[3]) < edge(Lts)]
assert pts2, ("前提：最後の追加の起動が取った時点がある", LST)
deletion_case("2a 印に正常に終わった最後の起動の始め：その起動の時点の削除", H2, t2_, a2, put_marker(H2, LST), pts2)
anc_ts = {ts_(x) for x in re.findall(rf"(?m)^ANCHOR-EXTRA {DATE} start=(\S+)$", a2)}
X = edge(Lts) + 600 + 10; assert X not in anc_ts and X > Lts
t3 = clone(t2_); put_marker(H2, iso(X))(t3); rc_b, l_b = check(t3, a2); nm = forge_chunk(H2, t3, X + 20); rc, l = check(t3, a2); shutil.rmtree(t3, ignore_errors=True)
new = [x for x in bads(l) if x not in set(bads(l_b)) and "記録の追加" in x and nm in x]
expect(f"2b 印に控えの無い始め {iso(X)[11:19]}：その幅の中の時刻の記録ファイルの追加は新しい食い違い（終了{rc}、改変前 終了{rc_b}）", rc == 1 and new, (rc, bads(l)[:3]))

# =====================================================================================================
# 3. DEV:T4・A20:S2・DEV:U5（強制終了の幅は、始めからその分の境目まで）、DEV:V8（台帳のページは extra_only の行の回にだけ結びつける）
# 場面：その日の最後の追加の起動 K が、台帳を書いた後・追加の時点のファイルを書く前に強制終了された（実際に止める。KIL4 と同じ）。
#   後の追加の起動は無いので、印だけが残る。確認の道具は判定不能（終了2）。
print("3. その日の最後の追加の起動が強制終了された日", flush=True)
hit3 = []
def kill_extra_write(H):
    w0 = H.prerace._write
    def wk(Sx, rel, obj):
        if rel.startswith("extra/") and not hit3: hit3.append(rel); raise Kill()
        return w0(Sx, rel, obj)
    H.daily.prerace._write = wk
    def undo(): H.daily.prerace._write = w0
    return undo
# 止めた後は追加の起動をしない（その日の最後の追加の起動）
H3 = load(); H3.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; H3.site.latency = 0.3; vary(H3); p3 = H3.site.page
def pg3(c):
    H3.site.results = H3.clock.t >= T("10:12:00"); return p3(c)
H3.site.page = pg3
t4 = pathlib.Path(tempfile.mkdtemp(prefix="d_", dir=str(WORK))); (t4 / "raw").mkdir(); a3 = ""; t = T("09:00:00")
while t < T("10:45:00"):
    a3 += run_at(H3, t, t4)
    if not hit3:
        undo = kill_extra_write(H3)
        try: H3.extra_stage(t4, 5.0)
        except Kill: pass  # noqa: E701
        undo()
    a3 += anchors_now(H3, t4)
    if (t4 / "done").exists(): break
    t = (int(H3.clock.t) // 60 + 1) * 60
mk3 = H3.Store(t4 / "data").read(MK, None)
assert hit3 and mk3 and len(mk3.get("starts") or []) == 1, (hit3, mk3)
K = mk3["starts"][0]; Kts = ts_(K); sk = int(Kts) % 60
ent3 = ledger(H3, t4)
assert any(e.get("type") == "fetchlog" and e.get("run_start") == K for e in ent3) and f"ANCHOR-EXTRA-DONE {DATE} start={K}" not in a3, "前提：K の起動は台帳を書いた後に止まった"
assert 1 <= sk <= 55, ("前提：K の秒が 1〜55（分の境目の前後を作るため）", K)
rc3, l3 = check(t4, a3)
expect(f"3-0 強制終了の日（K={K[11:19]}）は食い違いなし・判定不能（終了{rc3}）", rc3 == 2 and not bads(l3), (rc3, bads(l3)[:3]))
def add_case(label, prep, when):
    t5 = clone(t4); prep(t5); rc_b, l_b = check(t5, a3); nm = forge_chunk(H3, t5, when); rc, l = check(t5, a3); shutil.rmtree(t5, ignore_errors=True)
    new = [x for x in bads(l) if x not in set(bads(l_b)) and "記録の追加" in x and nm in x]
    expect(f"{label}（{iso(when)[11:19]}、終了{rc}、改変前 終了{rc_b}）", rc == 1 and bool(new), (rc, bads(l)[:2], [x for x in l if "判定できない" in x][:2]))
nop = lambda t5: None
# 3a（T4・S2）：K の分の境目の5秒後（次の分。K から 70 秒以内）だけの時刻の記録ファイルを足す
add_case("3a 強制終了の分の境目の後・始めから70秒以内の時刻だけの記録ファイルの追加は食い違い", nop, edge(Kts) + 5)
# 3a'（対照）：境目の前（K の分の中）の時刻だけの記録ファイルは、書きかけとして判定不能に回る（幅を狭めすぎていないこと）
t5 = clone(t4); nm0 = forge_chunk(H3, t5, edge(Kts) - 1); rc0, l0 = check(t5, a3); shutil.rmtree(t5, ignore_errors=True)
expect(f"3a' 強制終了の分の境目の1秒前の時刻だけの記録ファイルは判定不能に回る（終了{rc0}）", rc0 == 2 and not bads(l0), (rc0, bads(l0)[:2]))
# 3b（U5）：印の K を、同じ時刻の、分が秒でずれた時差の書き方（K がその書き方で分のちょうど始めになる）に書き直す（印は台帳で守られない）。
#   境目は時差の書き方に依らずエポック秒で決まる（第19回の監査 指摘5）ので、K の分の境目の後（K+59秒）の時刻だけの記録ファイルの追加は食い違い
off = dt.timezone(dt.timedelta(hours=9, seconds=60 - sk)); Koff = iso(Kts, off)
assert ts_(Koff) == Kts and dt.datetime.fromisoformat(Koff).second == 0, Koff
add_case(f"3b 印の K を時差 {Koff[19:]} で書いても、境目の後の時刻（K+59秒）だけの記録ファイルの追加は食い違い", put_marker(H3, Koff), Kts + 59)
# 3c（V8）：控え（ANCHOR）が台帳の途中までしか集まっていない日（最後の保存の控えが欠けた：判定不能の理由に出る）に、
#   控えより後ろの本体の回の取得の記録の行に run_start=K を書き足し（extra_only は無し）、連鎖を計算し直す。本体の回の時点を消すと食い違い
#   （本体の回のページは、どの強制終了でも判定不能に回さない。第20回の監査 指摘3）
lv3 = H3.Store(t4 / "data").read(L)
cand = sorted([(ts_(v["at"]), rid, m) for rid, r in lv3["races"].items() for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit() and ts_(v["at"]) > Kts + 120], key=lambda x: x[0])
assert cand, "前提：K の後の本体の回の単複の時点がある"
at_, rid_, m_ = cand[0]
pi = max(i for i, e in enumerate(ent3) if e.get("type") == "page" and e.get("rid") == rid_ and e.get("kind") == "pw151ou" and e.get("done") and at_ - 5 <= ts_(e["done"]) <= at_ + 1)
fi = next(i for i in range(pi + 1, len(ent3)) if ent3[i].get("type") == "fetchlog")
assert not ent3[fi].get("extra_only") and not ent3[fi].get("run_start"), ent3[fi]
cut = "".join(l + "\n" for l in a3.splitlines() if not (m_a := re.match(rf"ANCHOR {DATE} n=(\d+) ", l)) or int(m_a[1]) <= pi)
def forge_run_start(t5):
    D5 = H3.Store(t5 / "data"); ch = H3.prerace._chunks(D5, "ledger", DATE); rows = []
    for f in ch: rows.append((f.name, D5.read(f"ledger/{DATE}/{f.name}")))
    allr = [e for _, c in rows for e in c]; allr[fi]["run_start"] = K
    prev = allr[fi - 1]["h"]
    for e in allr[fi:]:
        e["prev"] = prev; e["h"] = H3.prerace._link(prev, e); prev = e["h"]
    for nm_, c in rows: H3.prerace._write(D5, f"ledger/{DATE}/{nm_}", c)
t5 = clone(t4); forge_run_start(t5); rc_v, l_v = check(t5, cut); shutil.rmtree(t5, ignore_errors=True)
assert not [x for x in bads(l_v) if "連鎖" in x or "外の控え" in x], ("前提：控えの範囲の外の書き換えは台帳の照合で見つからない", bads(l_v)[:3])
assert any("最後の控えは" in x for x in l_v if "判定できない" in x), "前提：控えが途中までなのは判定不能の理由に出る"
deletion_case(f"3c 控えの外の本体の回の行に run_start=K を書き足した日：本体の回の時点（{rid_} {m_}分前）の削除", H3, t4, cut, forge_run_start, [("tf", rid_, m_, iso(at_))])

print(f"合格 {len(ok)}、失敗 {len(fails)}")
shutil.rmtree(WORK, ignore_errors=True)
assert not fails, fails
print("結果：全項目合格")
