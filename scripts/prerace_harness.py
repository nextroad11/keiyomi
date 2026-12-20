"""テスト用の共通部品：偽の JRA サイト・仮想の時計・daily.main の呼び出し。JRA にはアクセスしない。中身は架空（実データとして扱わない）。
独立監査（2026-12-17、発走前データの保存）で監査役が作ったものを取り込んだ。
使い方：import prerace_harness as harness; H = harness.load(リポジトリの場所)
"""
import os, sys, io, json, types, tempfile, pathlib, contextlib, datetime as dt, importlib, traceback

os.environ.setdefault("APP_PASS", "test-only-not-real")
os.environ.setdefault("KEIYOMI_DEV", "0")
sys.dont_write_bytecode = True
JST = dt.timezone(dt.timedelta(hours=9))
DATE = "20991231"
PAD = "<!-- " + "x" * 2100 + " -->"


class Clock:
    """仮想の時計。time.time / time.sleep / now_jst / jra の datetime.now を全部これに合わせる"""
    def __init__(self): self.t = 0.0; self.sleeps = []
    def set(self, hms):
        self.t = dt.datetime.strptime(DATE + hms, "%Y%m%d%H:%M:%S").replace(tzinfo=JST).timestamp()
    def time(self): return self.t
    def sleep(self, s): self.sleeps.append(s); self.t += max(0, s)
    def now(self, tz=JST): return dt.datetime.fromtimestamp(self.t, tz)


class Site:
    """偽のサイト。races: {(jcd, rno): post or None}"""
    def __init__(self, clock, races=None, latency=0.3):
        self.clock, self.latency = clock, latency
        self.races = races if races is not None else {("06", 1): "10:05", ("06", 2): "10:35"}
        self.fail, self.boom, self.results, self.no_race = set(), 0, False, False
        self.requests = []          # (仮想時刻, cname)
        self.tf_header = True; self.weather_txt = True; self.cancel = {5: "取消"}
        self.raise_on = None        # この種類のページで requests 以外の例外
        self.big = {}               # kind -> 追加バイト数

    def key(self, jcd, rno): return f"{jcd}20990508{rno:02d}{DATE}"

    def find(self, cname):
        import re
        d = re.search(r"(\d{20,})Z?\d*/[0-9A-F]{2}$", cname).group(1)[-20:]
        return d[0:2], int(d[10:12])

    def page(self, cname):
        k = cname[:7]
        if k == "pw01dli":
            if self.no_race: return f"<a>pw01drl00062099050820991230/AA</a>{PAD}"
            return "".join(f"<a>pw01drl00{j}2099050820991231/AA</a>" for j in sorted({j for j, _ in self.races})) + PAD
        if k == "pw01drl":
            jcd = cname[9:11]
            rows = ""
            for (j, n), p in sorted(self.races.items()):
                if j != jcd: continue
                t = f"{int(p[:2])}時{int(p[3:])}分" if p else ""
                res = f"pw01sde01{self.key(j, n)}/EF" if self.results else ""
                rows += (f'<tr><td class="syutsuba">pw01dde01{self.key(j, n)}/AB</td><td class="odds">pw151ou10{self.key(j, n)}Z/CD</td>'
                         f'<td class="time">{t}</td><td>{res}</td></tr>')
            return f"<table><tr><th>R</th></tr>{rows}</table>{PAD}"
        jcd, rno = self.find(cname); p = self.races[(jcd, rno)] or "00:00"
        w = '<span class="txt">晴</span>' if self.weather_txt else ""
        hdr = (f'<div class="race_header"><div class="date">2099年12月31日</div><div class="time">{int(p[:2])}時{int(p[3:])}分</div>'
               f'<div class="weather">{w}</div><div class="baba"><ul><li><span class="cap">芝</span><span class="txt">良</span></li></ul></div></div>')
        pad = PAD + "y" * self.big.get(k, 0)
        if k == "pw01dde":
            rows = "".join(f'<tr><td class="waku"><img alt="{i}"></td><td class="num">{i}</td><td class="horse"><div class="name"><a href="x">試験馬{i}</a></div></td>'
                           f'<td class="jockey">牡3/鹿 55.0kg 試験騎手</td></tr>' for i in range(1, 6))
            return f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>pw151ou10{self.key(jcd, rno)}Z/CD{pad}'
        if k == "pw151ou":
            rows = "".join(f'<tr><td class="num">{i}</td><td class="odds_tan">{self.cancel.get(i, 7777.0 + i)}</td>'
                           f'<td class="odds_fuku"><span class="min">{1.1 + i / 10:.1f}</span><span class="max">{1.5 + i / 10:.1f}</span></td>'
                           f'<td class="h_weight">{470 + i}(+2)</td></tr>' for i in range(1, 6))
            lk = " ".join(f"pw15{d}ou10{self.key(jcd, rno)}Z/E{d}" for d in "345678")
            return f'{hdr if self.tf_header else ""}<table class="basic"><tr><th></th></tr>{rows}</table>{lk}{pad}'
        if k == "pw157ou": return f'<table class="basic fuku3"><caption>1-2</caption><tr><th scope="row">3</th><td>8888.3</td></tr><tr><th scope="row">4</th><td>45.6</td></tr></table>{pad}'
        if k == "pw158ou": return f'<ul><li><div class="p_line"><div class="num">1</div><div class="num">2</div></div> tan3 <table><tr><th scope="row">3</th><td>9999.9</td></tr></table></li></ul>{pad}'
        if k in ("pw153ou", "pw154ou", "pw155ou", "pw156ou"):
            cls = {"pw153ou": "waku", "pw154ou": "umaren", "pw155ou": "wide", "pw156ou": "umatan"}[k]
            cell = '<span class="min">1.5</span><span class="max">2.5</span>' if cls == "wide" else "5.5"
            return f'<table class="basic narrow-xy {cls}"><caption>1</caption><tr><th scope="row">2</th><td>{cell}</td></tr></table>{pad}'
        if k == "pw01sde":
            rows = "".join(f'<tr><td class="place">{i}</td><td class="waku"><img alt="{i}"></td><td class="num">{i}</td><td class="horse">試験馬{i}</td></tr>' for i in range(1, 6))
            return f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>pw151ou10{self.key(jcd, rno)}Z/CD{pad}'
        raise AssertionError(cname)


class Resp:
    def __init__(self, code, body): self.status_code, self.content, self.ok = code, body, code == 200


def load(src):
    """src の scraper を読み込み、偽の通信と仮想の時計に差し替える"""
    src = pathlib.Path(src)
    for m in ("jra", "daily", "prerace", "store", "crypt", "odds_codec", "notify", "snapshot"):
        sys.modules.pop(m, None)
    sys.path[:] = [p for p in sys.path if "/scraper" not in p and "/model" not in p]
    sys.path.insert(0, str(src / "scraper"))
    import time as _time
    os.environ["KEIYOMI_TIMING"] = str(pathlib.Path(tempfile.mkdtemp(prefix="timing_")) / "timing.jsonl")   # 1回ごとの所要時間（ワークフローが書くもの）。試験ごとに別にする
    clock = Clock(); site = Site(clock)
    real = (_time.time, _time.sleep)
    import jra, daily
    from store import Store
    try:
        import prerace
    except ImportError:
        prerace = None
    H = types.SimpleNamespace(src=src, clock=clock, site=site, jra=jra, daily=daily, Store=Store, prerace=prerace, real=real, DATE=DATE)
    H.timing = pathlib.Path(os.environ["KEIYOMI_TIMING"])
    # 時計の差し替え（jra と daily が使う time モジュールだけ。実時間の計測は H.real を使う）
    vt = types.SimpleNamespace(time=clock.time, sleep=clock.sleep)
    jra.time = vt; daily.time = vt
    daily.now_jst = lambda: clock.now()
    if hasattr(jra, "_dt"):
        class VDT(dt.datetime):
            @classmethod
            def now(cls, tz=None): return clock.now(tz or JST)
        jra._dt = types.SimpleNamespace(datetime=VDT, timezone=dt.timezone, timedelta=dt.timedelta)

    class FakeSession:
        def __init__(self): self.headers = {}
        def post(self, url, data=None, timeout=None):
            c = data["cname"]; site.requests.append((clock.t, c)); lat = site.latency(c, clock.t) if callable(site.latency) else site.latency   # latency は秒数、または (cname, 時刻) から秒数を返す関数
            if timeout is not None and lat > timeout:   # 待ち時間を超える応答は、待ち時間で打ち切られて例外（本物の requests と同じ）
                clock.t += timeout; raise jra.requests.Timeout("試験用の時間切れ")
            clock.t += lat
            if callable(getattr(site, "raise_when", None)) and site.raise_when(c): raise (getattr(site, "raise_exc", None) or ValueError)("監査用：想定外の例外")
            if site.raise_on and c[:7] == site.raise_on: raise (getattr(site, "raise_exc", None) or ValueError)("監査用：想定外の例外")   # raise_exc で例外の種類を選べる（中断など）
            if site.boom > 0:
                site.boom -= 1; raise jra.requests.ConnectionError("試験用の通信障害")
            if c[:7] in site.fail or "ALL" in site.fail: return Resp(503, b"busy")
            return Resp(200, site.page(c).encode("cp932"))
    jra.requests.Session = FakeSession

    def once(tmp, extra, raw, date):
        sys.argv = (["daily.py", "--data", str(tmp / "data"), "--odds", str(tmp / "odds"), "--done-flag", str(tmp / "done")]
                    + (["--date", DATE] if date else []) + (["--raw", str(tmp / "raw")] if raw and prerace else []) + list(extra))
        buf = io.StringIO(); end = "ok"
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try: daily.main()
            except SystemExit as e: end = f"SystemExit({e.code})"
            except BaseException as e: end = f"{type(e).__name__}: {e}"
        if "--extra-only" in extra:   # 追加の起動が実行ログに出す控え（ANCHOR-EXTRA）。ワークフローでは実行ログに残る。試験ではここに集め、控えの文字に足す
            H.xanc += [l + "\n" for l in buf.getvalue().splitlines() if l.startswith(("ANCHOR-EXTRA", "ANCHOR-PRE"))]
        return buf.getvalue(), end

    def run(hms, tmp, extra=(), raw=True, date=True):
        """daily.main を1回。戻り値 (標準出力, 終了の種類)。
        ワークフローと同じく、設定ありなら、予想と保存（H.post 秒）の後の分の残り時間（20秒以上）に追加の時点の起動（--extra-only）も行う。
        H.auto_extra=False のときは行わない（simulate が自分で行う）。追加の起動が境目の2秒前を過ぎたら H.overrun に記録（ワークフローでは打ち切られる）"""
        clock.set(hms)
        out, end = once(tmp, extra, raw, date)
        if H.auto_extra and "--preview" not in extra and "--extra-only" not in extra:
            o2 = extra_stage(tmp, H.post, raw, date); out += o2
        return out, end

    def extra_stage(tmp, post, raw=True, date=True):
        """ワークフローの「予想と保存の後」の段をまねる：post 秒進め、分の残りが20秒以上なら --extra-only を締め切り（境目の8秒前）つきで呼ぶ"""
        clock.t += post
        if not (getattr(daily, "CFG", {}).get("prerace") and hasattr(daily, "_extra_only")):
            return ""
        left = 60 - int(clock.t) % 60; bnd = (int(clock.t) // 60 + 1) * 60
        if left < 20:
            return ""
        o, e = once(tmp, ["--extra-only", "--until", str(int(clock.t) + left - 8)], raw, date)
        if clock.t > bnd - 2: H.overrun.append((clock.t, bnd))
        return o + ("" if e == "ok" else f"[追加の起動 {e}]")
    H.run = run; H.extra_stage = extra_stage; H.auto_extra = True; H.post = 0.0; H.overrun = []; H.xanc = []

    def newtmp():
        t = pathlib.Path(tempfile.mkdtemp(prefix="prerace_")); (t / "raw").mkdir(); return t
    H.newtmp = newtmp
    return H


def dump(root):
    """保存先の全ファイルを復号して {相対パス: 中身} にする（比較用）"""
    import gzip
    from crypt import decrypt_bytes, data_key, _pass
    key = data_key(_pass()); out = {}
    root = pathlib.Path(root)
    for f in sorted(root.rglob("*")):
        if f.is_file() and ".git" not in f.parts:
            rel = str(f.relative_to(root))
            try:
                raw = decrypt_bytes(key, json.loads(f.read_text()))
                if raw[:2] == b"\x1f\x8b": raw = gzip.decompress(raw)
                try: out[rel] = json.loads(raw)
                except Exception: out[rel] = f"<{len(raw)} bytes>"
            except Exception:
                out[rel] = "<not enc> " + f.read_text()[:60]
    return out



def simulate(H, start, end, tmp, inject=None, raw=True, post=0.0):
    """ワークフローの毎分のループをまねる：1回終わったら次の分の境目まで待つ（60秒を超えたら1分飛ぶ）。
    post：daily.py の後の処理（予想と保存）にかかる秒数の仮定。
    独立監査（第2回）の部品を取り込んだ。戻り値：各回の {start, dur, end, out, req}"""
    inject = inject or {}; recs = []
    H.clock.set(start); t = H.clock.t; H.clock.set(end); t_end = H.clock.t
    while t < t_end:
        s = dt.datetime.fromtimestamp(t, JST).strftime("%H:%M:%S")
        for k, v in inject.get(s[:5], {}).items(): setattr(H.site, k, v)
        n0 = len(H.site.requests)
        ae = H.auto_extra; H.auto_extra = False
        o, e = H.run(s, tmp, raw=raw); dur = H.clock.t - t; H.auto_extra = ae
        pv = post(t) if callable(post) else post   # post は秒数、または回の開始時刻から秒数を返す関数
        t4 = H.clock.t + pv
        o += H.extra_stage(tmp, pv, raw)   # 予想と保存の後、分の残り時間に追加の時点（ワークフローと同じ）
        # ワークフローと同じく、1回ごとの所要時間を書く（遅れの記録が読む）
        with open(H.timing, "a") as f: f.write(json.dumps({"start": t, "daily": round(dur, 2), "predict": pv, "save": 0, "extra": round(H.clock.t - t4, 2), "raw_deferred": 0}) + "\n")
        H.site.fail, H.site.boom, H.site.raise_on = set(), 0, None
        recs.append({"start": s, "dur": round(dur, 1), "end": e, "out": o, "req": len(H.site.requests) - n0})
        if (tmp / "done").exists(): break
        t = (int(H.clock.t) // 60 + 1) * 60
    return recs


def legacy_view(H, tmp, new_marks=(15,)):
    """これまでの保存内容だけ（設定ありで増える項目を外す）：(live, 3連系の live, そのほかのファイル)"""
    lv = H.Store(tmp / "data").read(f"live/{DATE}.json", None); ex = H.Store(tmp / "odds").read(f"live/{DATE}.json", {"races": {}})
    for r in (lv or {"races": {}})["races"].values():
        for v in r["tf"].values():
            if v: v.pop("hdr", None); v.pop("status", None); v.pop("after_post", None)
        r["ex"] = [m for m in r["ex"] if m not in new_marks]
    for v in ex["races"].values():
        for m in new_marks: v.pop(str(m), None)
        for m in v.values(): m.pop("fetched", None); m.pop("after_post", None)
    d = dump(tmp / "data"); o = dump(tmp / "odds")
    rest = {k: v for k, v in list(d.items()) + [("odds/" + k, v) for k, v in o.items()] if "live/" not in k and "ledger" not in k and "fetchlog" not in k and "extra/" not in k}
    return lv, ex, rest


def with_extra(S, date):
    """3連系のこれまでの時点（odds/live）と追加の時点（odds/extra）を合わせたもの（試験で見るため）"""
    a = S.read(f"live/{date}.json", {"races": {}}); b = S.read(f"extra/{date}.json", {"races": {}})
    for rid, v in b.get("races", {}).items(): a["races"].setdefault(rid, {}).update(v)
    return a
