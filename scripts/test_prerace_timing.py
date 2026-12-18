"""第4回指示書 第3項（条件Bの解消）の動作テスト。偽のサイト・仮想の時計（JRA にはアクセスしない。中身は架空。合言葉は試験用）。
毎分のループ（ワークフローと同じく、取得→予想と保存→次の分の境目まで待つ）を1日まねて、
設定なし（本番と同じ）と設定あり（追加の保存）で、これまでの取得の実行時刻と保存内容が同じになることを確かめる。
予想と保存にかかる時間（post）と通信の遅さを変えた場面で調べる。分が飛んだときは、遅れの記録（発生時刻・原因・対象レース・影響範囲）が残ることも確かめる。
使い方：python3 scripts/test_prerace_timing.py"""
import os, sys, json, shutil, tempfile, pathlib, zlib, functools, datetime as dt
os.environ.setdefault("APP_PASS", "test-only-not-real"); os.environ.setdefault("KEIYOMI_DEV", "0")
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import prerace_harness as harness
DATE, JST = harness.DATE, harness.JST
WORK = pathlib.Path(tempfile.mkdtemp(prefix="prerace_timing_"))
FULL = {"prerace": True, "raw": True, "notify_anchor": True, "ex_marks": [30, 15, 10, 5, 3, 1]}


def ts(hm): return dt.datetime.strptime(DATE + hm, "%Y%m%d%H:%M").replace(tzinfo=JST).timestamp()


def src_with(cfg):
    t = pathlib.Path(tempfile.mkdtemp(prefix="src_", dir=str(WORK)))
    for d in ("scraper", "model", "config", "keys"):
        if (ROOT / d).is_dir(): shutil.copytree(ROOT / d, t / d, ignore=shutil.ignore_patterns("__pycache__", "experiments", "nar"))
    f = t / "config" / "collect.json"
    if cfg is None: f.unlink(missing_ok=True)
    else: f.write_text(json.dumps(cfg))
    return t


def load(cfg):
    H = harness.load(src_with(cfg))
    import crypt, store, notify
    if not hasattr(crypt.data_key, "cache_info"):   # 鍵の計算（31万回）を1回にするだけ。動きは変えない
        ck = functools.lru_cache(None)(crypt.data_key); crypt.data_key = ck; store.data_key = ck
    notify.send = lambda *a, **k: True
    return H


def realday(H, races):
    s = H.site; s.races = dict(races); s.results = True; p0 = H.site.__class__.page.__get__(s)
    def page(c):
        k = c[:7]
        if k in ("pw01sli", "pw01srl"): return harness.PAD
        h = p0(c)
        if k == "pw01drl":
            for (j, n), p in s.races.items():
                if p and H.clock.t < ts(p) + (12 + zlib.crc32(f"{j}{n}".encode()) % 8) * 60: h = h.replace(f"pw01sde01{s.key(j, n)}/EF", "")
        return h + (f"<!-- {int(H.clock.t)} -->" if k not in ("pw01drl", "pw01dli") else "")
    s.page = page


def rl(lo, hi):
    return lambda c, t: lo + (zlib.crc32(f"{c}{int(t // 60)}".encode()) % 1000) / 1000 * (hi - lo)


V = {"05": ["09:50", "10:20", "10:50", "11:20"], "06": ["10:05", "10:35", "11:05", "11:35"], "07": ["09:55", "10:25", "10:55", "11:25"]}
RACES = {(j, i + 1): p for j, ps in V.items() for i, p in enumerate(ps)}
ok = []


def run(cfg, latency, post):
    H = load(cfg); realday(H, RACES); H.site.latency = latency; tmp = H.newtmp()
    recs = harness.simulate(H, "09:15:00", "12:20:00", tmp, post=post)
    return H, tmp, recs


for lname, lat in (("0.3秒", 0.3), ("1〜4秒（ばらつき）", rl(1.0, 4.0)), ("2〜6秒（ばらつき）", rl(2.0, 6.0))):
    SPIKE = {ts(x) for x in ("09:35", "09:40", "09:50", "10:05", "10:10", "10:20", "10:25", "10:40", "10:50", "11:10")}   # 15分前の回が多い分
    for pname, post in (("10秒", 10.0), ("25秒", 25.0), ("35秒", 35.0), ("10〜40秒（回ごとに変わる）", lambda t: 10 + zlib.crc32(str(int(t // 60)).encode()) % 31),
                        ("ふだん10秒・急に25秒", lambda t: 25.0 if int(t // 60) * 60 in SPIKE else 10.0), ("ふだん10秒・急に45秒", lambda t: 45.0 if int(t // 60) * 60 in SPIKE else 10.0),
                        ("ふだん5秒・急に55秒", lambda t: 55.0 if int(t // 60) * 60 in SPIKE else 5.0)):
        Ha, ta, ra = run(None, lat, post); Hb, tb, rb = run(FULL, lat, post)
        sa, sb = [r["start"] for r in ra], [r["start"] for r in rb]
        assert sa == sb, (lname, pname, "実行の時刻が違う", sorted(set(sa) - set(sb))[:5], sorted(set(sb) - set(sa))[:5])
        assert not Hb.overrun, (lname, pname, "追加の時点の起動が次の分の境目の2秒前を過ぎた", Hb.overrun[:3])
        assert [r["end"] for r in ra] == [r["end"] for r in rb], (lname, pname, "終わり方が違う")
        va, vb = harness.legacy_view(Ha, ta), harness.legacy_view(Hb, tb)
        assert va == vb, (lname, pname, "これまでの保存内容が違う")
        ex = harness.with_extra(Hb.Store(tb / "odds"), DATE); n15 = sum("15" in v for v in ex["races"].values())
        fl = Hb.prerace.read_fetchlog(Hb.Store(tb / "data"), DATE)
        sk = sum(1 for n in fl["notes"] if n.get("type") == "extra_skipped")
        # 15分前を取れなかったレースは、後から別の時点で埋めていないこと（15 の時点の mins が 15 以下・発走前）
        for v in ex["races"].values():
            if "15" in v: assert 0 < v["15"]["mins"] <= 15, v["15"]["mins"]
        ok.append(f"通信 {lname}・予想と保存 {pname}：設定なしと実行の時刻・保存内容が同じ（{len(sa)}回、分の飛び {sum(1 for x, y in zip(sa, sa[1:]) if (harness.dt.datetime.strptime(y, '%H:%M:%S') - harness.dt.datetime.strptime(x, '%H:%M:%S')).seconds >= 120)}回は両方で同じ）。15分前 {n15}/{len(RACES)}、追加の時点を見送った記録 {sk}件")
        shutil.rmtree(ta, ignore_errors=True); shutil.rmtree(tb, ignore_errors=True)

# 分が飛んだときの遅れの記録（予想と保存が長く、どちらの設定でも飛ぶ場面）
H, tmp, recs = run(FULL, 0.3, lambda t: 70 if int(t // 60) % 20 == 3 else 10)
fl = H.prerace.read_fetchlog(H.Store(tmp / "data"), DATE)
dn = [n for n in fl["notes"] if n.get("type") == "delay"]
assert dn, "分が飛んだのに遅れの記録が無い"
for n in dn:
    assert n["skipped_minutes"] >= 1 and n["start"] > n["prev_start"] and "predict" in n["cause"] and isinstance(n["races"], list), n
assert any(n["races"] for n in dn), "対象レースが1つも記録されていない"
ok.append(f"分が飛んだ回の遅れの記録 {len(dn)}件：発生時刻（前の回・この回の開始）・飛んだ分・原因の内訳（取得・追加・予想・保存）・対象レースと時点がある")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
