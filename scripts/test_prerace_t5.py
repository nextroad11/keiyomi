"""第8回 G3：変異 A23:T5 の回帰テスト（独立監査 第21回の攻撃 atk20g「every span_all」を取り込んだ）。
攻撃：読めない実行の時間が一日全部の日に、毎分「実行中」の印へ偽の始め（その分の 00 秒＝本体の回より前、控えなし）を置く。
確認の道具が、印の時刻から分の境目までを「強制終了されたページ」として扱うと、本体の回の時点の削除が判定不能に下がる（A23:T5）。
確かめること：その日の時点を1つずつ消した 24 通りすべてで、
  (1) 終了 1（異常）であること
  (2) 消した時点（レースID・時点）に対応する、改変なしの日には無い新しい「食い違い」の行が出ること（もともとの rc だけでは数えない）
偽のサイト・仮想の時計。JRA にはアクセスしない。中身は架空。合言葉は試験用。
使い方：python3 scripts/test_prerace_t5.py"""
import os, sys, io, json, shutil, pathlib, tempfile, contextlib, importlib.util, datetime as dt, functools
os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0")
SRC = pathlib.Path(__file__).resolve().parent.parent; WORK = pathlib.Path(tempfile.mkdtemp(prefix="prerace_t5_"))
sys.path.insert(0, str(SRC / "scripts"))
import prerace_harness as harness
DATE = harness.DATE; JST = harness.JST
L = f"live/{DATE}.json"; XF = f"extra/{DATE}.json"
def T(hms): return dt.datetime.strptime(DATE + hms, "%Y%m%d%H:%M:%S").replace(tzinfo=JST).timestamp()
def iso(ts): return dt.datetime.fromtimestamp(ts, JST).isoformat(timespec="seconds")
def uz(ts): return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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
def run_at(H, ts, tmp, extra=()):
    H.clock.t = ts
    sys.argv = ["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--done-flag", str(tmp / "done"), "--date", DATE, "--raw", str(tmp / "raw"), *extra]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try: H.daily.main()
        except BaseException: pass  # noqa: E701
    a = io.StringIO()
    with contextlib.redirect_stdout(a): H.prerace.print_anchors(str(tmp / "data"), DATE)
    x = "".join(H.xanc); H.xanc.clear()
    return buf.getvalue(), a.getvalue() + x
spec = importlib.util.spec_from_file_location("check_prerace", SRC / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)
def check(root, anc):
    lf = root / "log.txt"; lf.write_text(anc); lines = []
    with contextlib.redirect_stdout(io.StringIO()):
        rc = CK.main(["x", DATE, str(lf), str(root / "raw")], root=root, out=lines.append)
    return rc, lines
def clone(tmp):
    t2 = pathlib.Path(tempfile.mkdtemp(prefix="c_", dir=str(WORK)))
    for d in ("data", "odds", "raw"):
        if (tmp / d).exists(): shutil.copytree(tmp / d, t2 / d)
    return t2
def all_points(D, O):
    lv = D.read(L); xx = O.read(XF, {"races": {}}); out = []
    for rid, r in lv["races"].items():
        for m, v in (r.get("tf") or {}).items():
            if v and str(m).isdigit(): out.append(("tf", rid, m, v["at"]))
    for rid, r in xx["races"].items():
        for m, v in r.items():
            if v and str(m).isdigit(): out.append(("ex", rid, m, v["at"]))
    return out
def delete_points(Hx, t2, pts):
    D = Hx.Store(t2 / "data"); O = Hx.Store(t2 / "odds"); lv = D.read(L); xx = O.read(XF, {"races": {}})
    for k, rid, m, at in pts:
        if k == "tf": lv["races"][rid]["tf"].pop(m, None)
        else: xx["races"][rid].pop(m, None)
    D.write(L, lv); Hx.prerace._write(O, XF, xx)

Hx = load(); Hx.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hx.site.latency = 0.3; vary(Hx); px = Hx.site.page
def pg(c):
    Hx.site.results = Hx.clock.t >= T("10:12:00"); return px(c)
Hx.site.page = pg
tx = pathlib.Path(tempfile.mkdtemp(prefix="d_", dir=str(WORK))); (tx / "raw").mkdir()
a = ""; t = T("09:00:00"); forged = 0
while t < T("10:45:00"):
    o, x_ = run_at(Hx, t, tx, extra=("--date", DATE))
    a += x_ + "".join(l + "\n" for l in o.splitlines() if l.startswith("ANCHOR-PRE"))
    fs = iso((int(t) // 60) * 60)   # その分の 00 秒（本体の回の始めより前）。控えは無い
    Hx.prerace._write(Hx.Store(tx / "data"), f"extra_running/{DATE}.json", {"starts": [fs]}); forged += 1
    Hx.extra_stage(tx, 5.0)
    if (tx / "done").exists(): break
    t = (int(Hx.clock.t) // 60 + 1) * 60
a += "".join(Hx.xanc); Hx.xanc.clear()
_b = io.StringIO()
with contextlib.redirect_stdout(_b): Hx.prerace.print_anchors(str(tx / "data"), DATE)
a += _b.getvalue()
D = Hx.Store(tx / "data"); O = Hx.Store(tx / "odds")
pts = all_points(D, O)
os.environ.update({"UNREAD_RUNS": "1", "UNREAD_SPANS": f"{uz(T('08:59:00'))}/{uz(T('10:50:00'))}"})
rc0, l0 = check(tx, a); base = set(l for l in l0 if "食い違い:" in l)
print(f"偽の印 {forged} 回、時点 {len(pts)} 個、改変なし rc={rc0}、改変なしの食い違い {len(base)} 行")
assert len(pts) == 24, len(pts)
bad = []
for p in pts:
    t2 = clone(tx); delete_points(Hx, t2, [p]); rc, l = check(t2, a); shutil.rmtree(t2, ignore_errors=True)
    new = [x for x in l if "食い違い:" in x and x not in base]
    hit = [x for x in new if p[1] in x]
    if rc != 1 or not hit: bad.append((p[0], p[1], p[2], rc, len(new), new[:2]))
for b in bad: print("  検出できない:", b)
assert not bad, f"{len(bad)} / {len(pts)} 通りで、消した時点に対応する新しい食い違いが出ない（A23:T5 の回帰）"
print(f"24/24：消した時点に対応する新しい食い違いが出て、終了1")

# --- 2. 残った「実行中」の印の幅（A23:T5 そのもの）------------------------------------------------------
# A23:T5 は、残った印（extra_running）の始めから分の境目までを、本体の回のページにも当てる変異。
# 第8回の再現では、1 の攻撃（印は次の追加の起動で記録に移る）ではこの変異の影響が出なかった。印が残るのは、その日の最後の
# 追加の起動の後だけで、使える印は控え（ANCHOR-EXTRA）と同じ始めに限られるため。ここでは、その後の本体の回のページと
# 同じ分に、控えのある（強制終了された）追加の起動の始めがあるという状態を直接作り、決まり「本体の回のページは、どの強制終了でも
# 判定不能に回さない」を確かめる。実際のワークフローでは、追加の起動は同じ分の本体の回の後に始まるので、この並びは起こらない見込み（推測）。
for k_ in ("UNREAD_RUNS", "UNREAD_SPANS"): os.environ.pop(k_, None)
Hy = load(); Hy.site.races = {("06", 1): "10:00", ("06", 2): "10:20", ("05", 1): "10:00"}; Hy.site.latency = 0.3; vary(Hy); py_ = Hy.site.page
def pg2(c):
    Hy.site.results = Hy.clock.t >= T("10:12:00"); return py_(c)
Hy.site.page = pg2
ty = pathlib.Path(tempfile.mkdtemp(prefix="e_", dir=str(WORK))); (ty / "raw").mkdir()
b_ = ""; t = T("09:00:00")
while t < T("10:45:00"):
    o, x_ = run_at(Hy, t, ty, extra=("--date", DATE))
    b_ += x_ + "".join(l + "\n" for l in o.splitlines() if l.startswith("ANCHOR-PRE"))
    if t < T("10:12:00"): Hy.extra_stage(ty, 5.0)   # 10:12 より後は追加の起動をしない（その後の本体の回のページを作る）
    if (ty / "done").exists(): break
    t = (int(Hy.clock.t) // 60 + 1) * 60
b_ += "".join(Hy.xanc); Hy.xanc.clear()
_b = io.StringIO()
with contextlib.redirect_stdout(_b): Hy.prerace.print_anchors(str(ty / "data"), DATE)
b_ += _b.getvalue()
Dy = Hy.Store(ty / "data"); Oy = Hy.Store(ty / "odds")
late = [p for p in all_points(Dy, Oy) if p[0] == "tf" and T("10:13:00") <= dt.datetime.fromisoformat(p[3]).timestamp() < T("10:44:00")]
assert late, "10:13 より後の単複の時点が無い（場面の作り方を見直す）"
rc1, l1 = check(ty, b_); base1 = set(x for x in l1 if "食い違い:" in x)
bad2 = []
for p in late:
    S = iso((int(dt.datetime.fromisoformat(p[3]).timestamp()) // 60) * 60)   # その時点のページと同じ分の 00 秒
    t2 = clone(ty); Hy.prerace._write(Hy.Store(t2 / "data"), f"extra_running/{DATE}.json", {"starts": [S]})
    anc = b_ + f"ANCHOR-EXTRA {DATE} start={S}\n"
    rc_k, l_k = check(t2, anc); base_k = set(x for x in l_k if "食い違い:" in x)   # 印だけ（改変なし）
    delete_points(Hy, t2, [p]); rc, l = check(t2, anc); shutil.rmtree(t2, ignore_errors=True)
    new = [x for x in l if "食い違い:" in x and x not in base_k and p[1] in x]
    if rc != 1 or not new: bad2.append((p[1], p[2], p[3][11:19], rc_k, rc, len(new)))
for b in bad2: print("  残った印で隠れた:", b)
assert not bad2, f"{len(bad2)} / {len(late)} 通りで、残った印の幅に入った本体の回の時点の削除が隠れた（A23:T5）"
print(f"{len(late)}/{len(late)}：残った印と同じ分の、本体の回の時点を消すと、対応する新しい食い違いが出て終了1")
print("結果：全項目合格")
shutil.rmtree(WORK, ignore_errors=True)
