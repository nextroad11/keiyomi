"""発走前データの保存（scraper/prerace.py と daily.py の組み込み）のテスト。
JRA にはアクセスしない。偽のサイトと仮想の時計（scripts/prerace_harness.py）を使う。ページの中身は架空で、実データとして扱わない。合言葉も試験用。
使い方：python3 scripts/test_prerace.py
確かめること
 1 通信の成功・失敗・やり直しが1回ごとに記録される。アクセスの間隔は1.1秒以上
 2 30・15・10・5・3・1分前の時点。取れなかった時点は空のまま（埋めない）で、理由が記録に残る。3連系を実際に取った時刻も残る
 3 取得したページの元データが、台帳のハッシュと一致して読み戻せる（暗号化されている）
 4 台帳だけで分かる改変：行の書き換え・途中の削除・元データの書き換え・削除・台帳に無い元データ・取得の記録の削除
 5 外の控えと照合して分かる改変：末尾の削除・全部の削除・連鎖ごとの計算し直し・予定の差し替え（控えが無いと分からないことも確かめる）
 6 確認用スクリプトの終了コード：問題なし0／食い違い1／判定できない2（控えなし・元データなしを「問題なし」と言わない）
 7 設定：collect.json が無い・prerace が入っていない・形が違う、のどれでも例外を出さず、これまでの時点で動く
 8 追加の時点（15分前）は、これまでの時点・結果の取得を遅らせない（混んだ分でも、これまでの保存内容が設定なしの場合と同じ）
 9 開催の無い日・前日の取得（--preview）では何も増えない。全レース終了後に何度呼ばれても通知は1回
10 保存の処理が失敗しても本体は止まらない（全部の失敗・台帳だけの失敗）。抜けた回は件数の照合で分かる
11 公開の実行ログに、オッズ・馬名・合言葉・取消の文字が出ない
12 開発用の控え（dev/）に台帳・取得の記録を書かない
"""
import os, sys, json, copy, shutil, tempfile, pathlib, io, contextlib
os.environ["APP_PASS"] = "test-only-not-real"; os.environ["KEIYOMI_DEV"] = "0"
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import prerace_harness as harness  # noqa: E402

DATE = harness.DATE; ok = []
FULL = {"prerace": True, "raw": True, "notify_anchor": True, "ex_marks": [30, 15, 10, 5, 3, 1]}


def src_with(cfg):
    """リポジトリの scraper・model・config を写し、config/collect.json を cfg（None なら無し、文字列ならそのまま）にした場所"""
    t = pathlib.Path(tempfile.mkdtemp(prefix="prerace_src_"))
    for d in ("scraper", "model", "config", "keys"):
        if (ROOT / d).is_dir(): shutil.copytree(ROOT / d, t / d, ignore=shutil.ignore_patterns("__pycache__", "experiments", "nar"))
    f = t / "config" / "collect.json"
    if cfg is None: f.unlink(missing_ok=True)
    else: f.write_text(cfg if isinstance(cfg, str) else json.dumps(cfg))
    return t


def load(cfg):
    H = harness.load(src_with(cfg)); H.sent = []
    import notify
    notify.send = lambda title, body, *a, **k: (H.sent.append((title, body)) or True)
    return H


def day(H, steps, tmp=None, raw=True):
    tmp = tmp or H.newtmp(); log = ""; ends = []
    for hms, kw in steps:
        for k, v in kw.items(): setattr(H.site, k, v)
        o, end = H.run(hms, tmp, raw=raw); log += o; ends.append(end)
        H.site.fail, H.site.boom, H.site.raise_on = set(), 0, None
    return tmp, log, ends


def anchors_after_push(H, tmp):
    """ワークフローが保存（push）の後に出す控えの行"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): H.prerace.print_anchors(str(tmp / "data"), DATE)
    return buf.getvalue()


RACES = {("06", 1): "10:05", ("06", 2): "10:35", ("05", 1): "10:05", ("05", 2): None}
TL = [("09:00:00", {}), ("09:36:00", {}), ("09:51:00", {}), ("09:56:00", {"fail": {"pw151ou"}}), ("10:01:00", {"boom": 1}), ("10:03:00", {}), ("10:04:30", {}),
      ("10:06:00", {}), ("10:20:00", {"results": True}), ("10:21:00", {}), ("10:36:00", {}), ("10:50:00", {})]

# ---------- 1〜3、9（通知）、11：全部入りの設定で1日
H = load(FULL); H.site.races = dict(RACES); H.site.races.pop(("05", 2))
tmp = H.newtmp(); log = ""; anc = ""
for hms, kw in TL:
    _, o, _ = day(H, [(hms, kw)], tmp); log += o; anc += anchors_after_push(H, tmp)
for hms in ("10:51:00", "10:52:00", "10:53:00"):   # 全レース終了後に取得が起動し直された
    _, o, _ = day(H, [(hms, {})], tmp); log += o
P = H.prerace; D, O, R = H.Store(tmp / "data"), H.Store(tmp / "odds"), H.Store(tmp / "raw")
live = D.read(f"live/{DATE}.json"); exl = O.read(f"live/{DATE}.json"); fl = P.read_fetchlog(D, DATE); ent = P.read_ledger(D, DATE)
assert all(r["result"] for r in live["races"].values()), "全レースの結果まで進んでいない"
ev = fl["events"]; b503 = [e for e in ev if e["status"] == 503]; exc = [e for e in ev if e["err"] == "ConnectionError"]
assert len(b503) == 6 and [e["try"] for e in b503] == [1, 2, 3, 1, 2, 3] and len(exc) == 1 and ev[ev.index(exc[0]) + 1]["ok"] and ev[ev.index(exc[0]) + 1]["try"] == 2, (len(b503), len(exc))
ts = sorted(t for t, _ in H.site.requests); gaps = [b - a for a, b in zip(ts, ts[1:]) if b - a < 30]
assert min(gaps) >= 1.1 - 1e-6, min(gaps)
ok.append(f"1 通信の記録：アクセス {len(ev)}回（成功 {sum(e['ok'] for e in ev)}、503 が6回（2レース×3回の試行）、通信の例外1回→やり直しで成功）。アクセスの間隔の最小 {min(gaps):.2f}秒")

rid1 = f"{DATE}-06-01"; r1 = live["races"][rid1]; e1 = exl["races"][rid1]
assert [m for m in ("30", "15", "5", "3", "1") if r1["tf"].get(m)] == ["30", "15", "5", "3", "1"] and r1["tf"]["20"] is None and r1["tf"]["10"] is None
assert set(e1) == {"30", "15", "5", "3", "1"}, sorted(e1)
t30 = r1["tf"]["30"]; assert t30["hdr"] == {"post": "10:05", "weather": "晴", "surface": "芝", "going": "良"} and t30["status"] == {"5": "取消"} and t30["odds"]["5"]["win"] is None
for m, v in e1.items():
    f = v["fetched"]; assert f["pages"] == 6 and f["first"] <= f["last"] and f["first"][:19] >= v["at"][:19], (m, v["at"], f)
notes = fl["notes"]
assert any(n["type"] == "failed" and n["what"] == "オッズ" and 10 in n["due_tf"] for n in notes) and any(n["type"] == "missed" and n["what"] == "単複" for n in notes)
ok.append("2 時点：30・15・5・3・1分前を取得。20分前（遅れ）・10分前（通信障害）は空のままで理由が残る。各時点に発走時刻・天候・馬場・取消の表示、3連系には実際に取った時刻の範囲")

pages = [e for e in ent if e["type"] == "page"]
assert ent[0]["type"] == "schedule" and len(ent[0]["races"]) == 3 and len(pages) == sum(e["ok"] for e in ev)
for e in pages:
    raw = P.read_raw(R, e["file"]); assert raw is not None and P.hashlib.sha256(raw).hexdigest() == e["sha256"] and len(raw) == e["bytes"] and raw.decode("cp932") == H.site.page(e["cname"]) or e["kind"] in ("pw01drl", "pw01sde", "pw151ou"), e["kind"]
assert all(P.hashlib.sha256(P.read_raw(R, e["file"])).hexdigest() == e["sha256"] for e in pages)
assert "試験馬" not in "".join(f.read_text() for f in list((tmp / "raw").rglob("*.json")) + list((tmp / "data" / "enc" / "ledger").rglob("*.json")))
assert all(e["rid"] is None for e in pages if e["kind"] in ("pw01dli", "pw01drl")) and all(e["rid"] for e in pages if e["kind"] == "pw151ou")
A = P.parse_anchors(log + anc, DATE)
assert len(A["schedules"]) == 1 and A["anchors"][-1] == (len(ent), ent[-1]["h"]) and len(A["anchors"]) >= 8
assert P.verify(D, R, DATE, A) == [], P.verify(D, R, DATE, A)
ok.append(f"3 元データ：{len(pages)}ページすべて台帳のハッシュと一致して読み戻せる。台帳 {len(ent)}行（追記のファイル {len(P._chunks(D, 'ledger', DATE))}個）、控え {len(A['anchors'])}個。検査は問題なし")
assert len(H.sent) == 1 and ent[-1]["h"] in H.sent[0][1], H.sent
for word in ("7777", "8888", "9999", "試験馬", "test-only-not-real", "取消", "晴"):
    assert word not in log + anc, word
ok.append("11 公開の実行ログ：オッズ・馬名・合言葉・取消の文字・天候は出ない（出るのは控えの行と従来の行だけ）")


def clone():
    t2 = pathlib.Path(tempfile.mkdtemp(prefix="prerace_")); shutil.copytree(tmp / "data", t2 / "data"); shutil.copytree(tmp / "raw", t2 / "raw"); shutil.copytree(tmp / "odds", t2 / "odds")
    return t2, H.Store(t2 / "data"), H.Store(t2 / "raw")


def rewrite(D2, ent2):
    """台帳を書き換える攻撃：行を差し替え、連鎖と head.json を計算し直して、1つのファイルにまとめて置く"""
    prev = ""
    for i, e in enumerate(ent2): e["i"] = i; e["prev"] = prev; e["h"] = P._link(prev, e); prev = e["h"]
    d = D2.data / "enc" / "ledger" / DATE; shutil.rmtree(d); P._write(D2, f"ledger/{DATE}/00000.json", ent2)
    P._write(D2, f"ledger/{DATE}/head.json", {"n": len(ent2), "head": prev})


def raw_edit(D2, R2, ent2, kind="pw151ou"):
    k = next(i for i, e in enumerate(ent2) if e.get("kind") == kind); old = P.read_raw(R2, ent2[k]["file"]); new = old.replace(b"7778", b"1111"); assert new != old
    return k, new


# ---------- 4：台帳だけで分かる改変
def has(bad, word): return any(word in b for b in bad)
t2, D2, R2 = clone(); f = P._chunks(D2, "ledger", DATE)[2]; c = D2.read(f"ledger/{DATE}/{f.name}"); c[0]["bytes"] += 1; P._write(D2, f"ledger/{DATE}/{f.name}", c)
assert has(P.verify(D2, R2, DATE), "連鎖が切れている")
t2, D2, R2 = clone(); P._chunks(D2, "ledger", DATE)[3].unlink(); assert has(P.verify(D2, R2, DATE), "連鎖が切れている")
t2, D2, R2 = clone(); k, new = raw_edit(D2, R2, ent); P.write_raw(R2, ent[k]["file"], new); assert has(P.verify(D2, R2, DATE), "元データが書き換えられている")
t2, D2, R2 = clone(); (R2.data / "enc" / pages[2]["file"]).unlink(); assert has(P.verify(D2, R2, DATE), "元データのファイルが無い")
t2, D2, R2 = clone(); P.write_raw(R2, f"raw/{DATE}/0000000000000000_pw151ou.json", b"x"); assert has(P.verify(D2, R2, DATE), "台帳に無い元データ")
t2, D2, R2 = clone(); P._chunks(D2, "fetchlog", DATE)[1].unlink(); assert has(P.verify(D2, R2, DATE), "取得の記録の成功")
t2, D2, R2 = clone(); P._write(D2, f"ledger/{DATE}/head.json", {"n": 3, "head": "x"}); assert has(P.verify(D2, R2, DATE), "head.json")
ok.append("4 台帳だけで検知：行の書き換え、途中の削除、元データの書き換え・削除、台帳に無い元データ、取得の記録の削除、head.json の書き換え")

# ---------- 5：外の控えと照合して分かる改変
t2, D2, R2 = clone(); rewrite(D2, copy.deepcopy(ent[:-9]))
b0 = P.verify(D2, R2, DATE, check_raw=False); assert not has(b0, "末尾") and has(P.verify(D2, R2, DATE, A, check_raw=False), "末尾の削除")
t2, D2, R2 = clone(); shutil.rmtree(D2.data / "enc" / "ledger" / DATE); assert not has(P.verify(D2, R2, DATE), "全部") and has(P.verify(D2, R2, DATE, A), "全部の削除")
t2, D2, R2 = clone(); e2 = copy.deepcopy(ent); k, new = raw_edit(D2, R2, e2)
e2[k]["sha256"] = P.hashlib.sha256(new).hexdigest(); e2[k]["bytes"] = len(new); e2[k]["file"] = f"raw/{DATE}/{e2[k]['sha256'][:16]}_pw151ou.json"; P.write_raw(R2, e2[k]["file"], new); rewrite(D2, e2)
assert P.verify(D2, R2, DATE) == [] and has(P.verify(D2, R2, DATE, A), "計算し直した")
t2c = t2   # 6 で使う（計算し直しの改変）
t2, D2, R2 = clone(); e2 = copy.deepcopy(ent); e2[0]["races"] = e2[0]["races"][:1]; e2[0]["sha256"] = P.hashlib.sha256(P._canon(e2[0]["races"])).hexdigest(); rewrite(D2, e2)
assert has(P.verify(D2, R2, DATE, A), "予定レースの一覧が外の控えと合わない")
assert P.parse_anchors("2099-12-31T01:00:00.000Z \x1b[36;1m" + anc.splitlines()[0] + "\x1b[0m\r\n", DATE)["anchors"] == [A["anchors"][0]]
ok.append("5 外の控えとの照合で検知：末尾の削除、全部の削除、連鎖ごとの計算し直し、予定の差し替え（控えが無いと検知できないことも確認）。色の制御文字つきの行も読める")

# ---------- 6：確認用スクリプトの終了コード
sys.path.insert(0, str(ROOT / "scripts"))
import importlib.util
spec = importlib.util.spec_from_file_location("check_prerace", ROOT / "scripts" / "check_prerace.py"); CK = importlib.util.module_from_spec(spec); spec.loader.exec_module(CK)


def check(root, logtext, raw=True):
    lf = root / "log.txt"; lf.write_text(logtext); lines = []
    return CK.main(["x", DATE, str(lf)] + ([str(root / "raw")] if raw else []), root=root, out=lines.append), "\n".join(lines)
rc_ok, txt_ok = check(tmp, log + anc); assert rc_ok == 0 and "照合できた範囲で問題なし" in txt_ok, txt_ok
rc, txt = check(t2c, log + anc); assert rc == 1 and "計算し直した" in txt
rc, txt = check(t2c, ""); assert rc == 2 and "判定できない" in txt and "問題なし" not in txt.replace("問題なしとは言えない", "")
rc, txt = check(tmp, log + anc, raw=False); assert rc == 2 and "元データのフォルダが無い" in txt
rc, txt = check(tmp, log); assert rc == 2          # 予定の控えだけで、台帳の控えが無い
for word in ("7777", "8888", "9999", "試験馬", "test-only-not-real"): assert word not in txt_ok
ok.append("6 確認用スクリプト：問題なし→0、計算し直しの改変→1、控えなし・元データなし→2（判定できない。問題なしとは出さない）")

# ---------- 7：設定
import daily as _d
bads = ["", "{", "[]", "null", "3", '"x"', '{"prerace": false, "ex_marks": [30,15,10,5,3,1]}', '{"prerace": "yes"}', '{"ex_marks": [30,15,10,5,3,1]}']
for i, s in enumerate(bads):
    f = pathlib.Path(tempfile.mkdtemp()) / "c.json"; f.write_text(s); assert _d._cfg(f) == {}, (s, _d._cfg(f))
weird = ['{"prerace": true, "ex_marks": 15}', '{"prerace": true, "ex_marks": "15"}', '{"prerace": true, "ex_marks": [30,"x"]}', '{"prerace": true, "ex_marks": [15]}',
         '{"prerace": true, "ex_marks": [30,10,5,3,1,2]}', '{"prerace": true, "ex_marks": [true,30,10,5,3,1]}']
for s in weird:
    f = pathlib.Path(tempfile.mkdtemp()) / "c.json"; f.write_text(s)
    with contextlib.redirect_stdout(io.StringIO()): c = _d._cfg(f)
    assert c["prerace"] is True and c["ex_marks"] == [30, 10, 5, 3, 1], (s, c)
assert _d._cfg(pathlib.Path("/nonexistent/x.json")) == {}
f = pathlib.Path(tempfile.mkdtemp()) / "c.json"; f.write_text(json.dumps(FULL)); assert _d._cfg(f)["ex_marks"] == [30, 15, 10, 5, 3, 1]
ok.append(f"7 設定：無い・壊れている・prerace なし（{len(bads)}通り）は従来の動き。ex_marks の形が違う（{len(weird)}通り）は例外を出さず、これまでの時点")

# ---------- 8：追加の時点は、これまでの取得を遅らせない（混んだ分。通信が遅い場合）
BUSY = {("05", 1): "10:05", ("06", 1): "10:05", ("07", 1): "10:05", ("05", 2): "10:15", ("06", 2): "10:15", ("07", 2): "10:15"}
TL8 = [("09:00:00", {}), ("09:01:00", {}), ("09:36:00", {}), ("09:37:00", {}), ("09:46:00", {}), ("09:47:00", {}), ("09:51:00", {}), ("09:52:00", {}), ("09:56:00", {}), ("09:57:00", {}),
       ("10:00:00", {}), ("10:01:00", {}), ("10:02:00", {}), ("10:03:00", {}), ("10:04:00", {}), ("10:05:00", {}), ("10:06:00", {}), ("10:10:00", {}), ("10:11:00", {}), ("10:12:00", {}), ("10:13:00", {}), ("10:14:00", {})]
res = {}
for name, cfg in (("なし", None), ("あり", FULL)):
    Hx = load(cfg); Hx.site.races = dict(BUSY); Hx.site.latency = 2.0
    tx, lx, endx = day(Hx, TL8); lv = Hx.Store(tx / "data").read(f"live/{DATE}.json"); ex = Hx.Store(tx / "odds").read(f"live/{DATE}.json")
    for r in lv["races"].values():
        for v in r["tf"].values():
            if v: v.pop("hdr", None); v.pop("status", None)
        r["ex"] = [m for m in r["ex"] if m != 15]
    n15 = sum("15" in v for v in ex["races"].values())
    for v in ex["races"].values():
        v.pop("15", None)
        for m in v.values(): m.pop("fetched", None)
    res[name] = (lv, ex, endx, n15)
assert res["なし"][0] == res["あり"][0], "これまでの時点（単複）が変わった"
assert res["なし"][1] == res["あり"][1], "これまでの時点（3連系）が変わった"
assert res["なし"][2] == res["あり"][2] and res["なし"][3] == 0
ok.append(f"8 混んだ分（同じ発走時刻が3レース、通信1回2秒）：これまでの時点の保存内容は設定なしの場合と完全に同じ。15分前は時間が残った分だけ取得（6レース中 {res['あり'][3]}レース）")

# ---------- 9：開催の無い日・前日の取得
Hn = load(FULL); Hn.site.no_race = True; tn = Hn.newtmp()
for hms in ("09:00:00", "09:30:00", "10:00:00"): Hn.run(hms, tn)
assert not (tn / "data").exists() or not list((tn / "data").rglob("*.json")), list((tn / "data").rglob("*"))
assert not list((tn / "raw").rglob("*.json"))
Hp = load(FULL); tp = Hp.newtmp()
for hms in ("20:00:00", "20:31:00"): Hp.run(hms, tp, ["--preview"])
assert not (tp / "data" / "enc" / "ledger").exists() and not (tp / "data" / "enc" / "fetchlog").exists() and not list((tp / "raw").rglob("*.json"))
ok.append("9 開催の無い日（3回の起動）は何も書かない。前日の取得（--preview）は台帳の対象外。全レース終了後に3回起動し直しても通知は1回")

# ---------- 10：保存の処理が失敗しても本体は止まらない
Hf = load(FULL); Hf.site.races = {("06", 1): "10:05"}
orig = Hf.prerace.flush
def broken(*a, **k): raise OSError("試験用の保存失敗 https://example.invalid/secret-topic")
Hf.prerace.flush = broken; tf_, lf_, endf = day(Hf, TL[:3]); Hf.prerace.flush = orig
assert endf == ["ok"] * 3 and Hf.Store(tf_ / "data").read(f"live/{DATE}.json")["races"][rid1]["tf"]["30"] and "発走前データの保存に失敗（本体は続ける） OSError" in lf_ and "secret-topic" not in lf_
Hg = load(FULL); Hg.site.races = {("06", 1): "10:05"}; tg = Hg.newtmp(); day(Hg, TL[:2], tg)
w0 = Hg.prerace._write
def w_fail(S, rel, obj):
    if rel.startswith("ledger/") and not rel.endswith("head.json"): raise OSError("台帳だけ書けない")
    return w0(S, rel, obj)
Hg.prerace._write = w_fail; _, lg, endg = day(Hg, [TL[2]], tg); Hg.prerace._write = w0; day(Hg, TL[4:7], tg)
Dg, Rg = Hg.Store(tg / "data"), Hg.Store(tg / "raw"); bg = Hg.prerace.verify(Dg, Rg, DATE)
assert endg == ["ok"] and "発走前データの保存に失敗" in lg and Hg.Store(tg / "odds").read(f"live/{DATE}.json")["races"][rid1].get("15"), (endg, lg[-200:])
assert has(bg, "取得の記録の成功"), bg
td, _, _ = day(load(FULL), TL[:3], raw=False); Hd = harness.load(src_with(FULL))
ed = Hd.prerace.read_ledger(Hd.Store(td / "data"), DATE); assert all(e["file"] is None and e["sha256"] for e in ed if e["type"] == "page")
ok.append("10 保存の処理が例外で失敗しても取得は続く（例外の中身はログに出さない）。台帳だけ書けなかった回は、件数の照合で食い違いとして出る。元データの置き場が無ければハッシュだけ残る")

# ---------- 12：開発用の控え
os.environ["KEIYOMI_DEV"] = "1"
Hv = load(FULL); Hv.site.races = {("06", 1): "10:05"}; tv, _, _ = day(Hv, TL[:3]); os.environ["KEIYOMI_DEV"] = "0"
devs = sorted(str(p.relative_to(tv / "data" / "dev")) for p in (tv / "data" / "dev").rglob("*.json")) if (tv / "data" / "dev").exists() else []
assert not any(x.startswith(("ledger", "fetchlog")) for x in devs), devs
ok.append(f"12 開発用の控え（dev/）：台帳・取得の記録は書かない（従来の控え {len(devs)}個はそのまま）")

wf = (ROOT / ".github" / "workflows" / "daily.yml").read_text()
assert 'grep -q -- \'"--raw"\' scraper/daily.py' in wf and "python scraper/prerace.py anchor data" in wf
print("\n".join("合格 " + x for x in sorted(ok, key=lambda s: int(s.split()[0])))); print("結果：全項目合格")
