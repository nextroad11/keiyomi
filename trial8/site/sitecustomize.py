# 第8回 A（G2）：trial7 の偽のサイトに、要求ごとの記録（FAKEJRA_REQLOG）を足したもの。元：第7回指示書 第3項 GitHub 実環境試験・第4項 取得の安定化 用（第6回の負荷試験の写し）：本番のワークフローのループをそのまま動かし、JRA への通信を偽のサイトに差し替える（実時間）。JRA にはアクセスしない。
# 試験の実行機（prerace-trial）の sitecustomize.py を写し、ページを本番に近い大きさ・頭数・組数にした。
# 出走馬は架空（trial7/gen_synth.py の cards_synth.json。実在の馬は含まない）。オッズは架空（乱数）。ページの大きさは推定（下の SIZE）。
import builtins, os, sys, json, time, random, itertools, atexit, datetime as dt
_T0 = time.time()
if os.environ.get("LT_TIMING"):   # 起動ごとの所要時間（python の起動から終わりまで）。SIGKILL では終わりが書かれない
    _argv = " ".join(sys.argv[:3])
    def _end():
        try:
            with open(os.environ["LT_TIMING"], "a") as f: f.write(json.dumps({"argv": sys.argv, "start": _T0, "end": time.time()}, ensure_ascii=False) + "\n")
        except Exception: pass
    atexit.register(_end)
    try:
        with open(os.environ["LT_TIMING"], "a") as f: f.write(json.dumps({"argv": sys.argv, "start": _T0, "begin": True}, ensure_ascii=False) + "\n")
    except Exception: pass
if os.environ.get("FAKEJRA"):
    sys.path.insert(0, os.environ["FAKEJRA_HARNESS"])
    import prerace_harness as hz
    JST = hz.JST
    TODAY = dt.datetime.now(JST).strftime("%Y%m%d"); hz.DATE = TODAY
    CARDS = json.load(open(os.environ["LT_CARDS"]))
    SIZE = {"pw01dde": 150_000, "pw151ou": 70_000, "pw157ou": 250_000, "pw158ou": 600_000, "pw153ou": 40_000, "pw154ou": 80_000, "pw155ou": 90_000, "pw156ou": 140_000, "pw01sde": 120_000}
    class RC:
        @property
        def t(self): return time.time()
        def now(self, tz=JST): return dt.datetime.now(tz)
    RACES = json.loads(os.environ["FAKEJRA_RACES"])
    site = hz.Site(RC(), races={tuple(k.split("-")[:1]) + (int(k.split("-")[1]),): v for k, v in RACES.items()}, latency=0.3)
    ORDER = sorted(site.races)   # (場, R) の順 → CARDS の順
    def card_of(j, n): return CARDS[ORDER.index((j, n)) % len(CARDS)]
    RES_AFTER = 3 * 60
    # 第4項：比べる2つの版で同じ値・同じ遅れ・同じ失敗になるよう、乱数は「試験の開始（FAKEJRA_T0）からの分」と要求の中身で決める
    T0S = float(os.environ.get("FAKEJRA_T0", "0") or 0)
    def mi(): return int((time.time() - T0S) // 60) if T0S else int(time.time() // 60)
    def rnd(j, n, salt):
        return random.Random(f"{j}-{n}-{salt}-{mi()}")   # 分ごとに値が変わる
    def pad(k, body):
        # 本物のページに近い圧縮率（HTML の繰り返しに数字が混じる）にするため、表の行の形の詰め物にする（同じ文字の繰り返しだと圧縮で消えてしまう）
        need = SIZE.get(k, 0) - len(body)
        if need <= 0: return body
        r_ = random.Random(f"{k}-{len(body)}-{int(time.time() // 60)}"); parts = []; n_ = 0
        while n_ < need:
            x = f'<tr><td class="num">{r_.randint(1, 18)}</td><td class="odds">{r_.uniform(1, 9999):.1f}</td><td class="pop">{r_.randint(1, 999)}</td></tr>'
            parts.append(x); n_ += len(x)
        return body + "<table class=\"pad\">" + "".join(parts) + "</table>"
    p0 = site.page
    def page(c):
        site.results = True
        k = c[:7]
        if k in ("pw01dli", "pw01drl"):
            h = p0(c)
            if k == "pw01drl":
                for (j, n), p in site.races.items():
                    pt = dt.datetime.strptime(TODAY + p, "%Y%m%d%H:%M").replace(tzinfo=JST).timestamp()
                    if time.time() < pt + RES_AFTER: h = h.replace(f"pw01sde01{site.key(j, n)}/EF", "")
            return h.replace("20991231", TODAY)
        j, n = site.find(c); p = site.races[(j, n)]; cd = card_of(j, n); N = len(cd); nos = [h["no"] for h in cd]
        hdr = (f'<div class="race_header"><div class="date">{dt.datetime.now(JST).strftime("%Y年%m月%d日").replace("年0", "年").replace("月0", "月")}</div><div class="time">{int(p[:2])}時{int(p[3:])}分</div>'
               f'<div class="weather"><span class="txt">晴</span></div><div class="baba"><ul><li><span class="cap">芝</span><span class="txt">良</span></li></ul></div></div>')
        r = rnd(j, n, k)
        if k == "pw01dde":
            rows = "".join(f'<tr><td class="waku"><img alt="{h["waku"]}"></td><td class="num">{h["no"]}</td><td class="horse"><div class="name"><a href="/JRADB/accessU.html?CNAME=pw01dud10{h["hid"]}/00">{h["name"]}</a></div><div class="odds_line"><span class="num">{r.uniform(1.5, 300):.1f}</span><span class="pop_rank">{i + 1}</span></div>'
                           f'<div class="trainer">{h.get("trainer") or ""}(美浦)</div></td><td class="jockey">{h["sexage"]}/鹿 {h["weight"]}kg {h["jockey"]}</td></tr>' for i, h in enumerate(cd))
            body = f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>pw151ou10{site.key(j, n)}Z/CD'
        elif k == "pw151ou":
            rows = "".join(f'<tr><td class="num">{i}</td><td class="odds_tan">{r.uniform(1.5, 300):.1f}</td><td class="odds_fuku"><span class="min">{r.uniform(1.1, 5):.1f}</span><span class="max">{r.uniform(5, 30):.1f}</span></td>'
                           f'<td class="h_weight">{r.randint(420, 540)}(+{r.randint(0, 8)})</td></tr>' for i in nos)
            lk = " ".join(f"pw15{d}ou10{site.key(j, n)}Z/E{d}" for d in "345678")
            body = f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>{lk}'
        elif k == "pw157ou":
            body = "".join(f'<table class="basic fuku3"><caption>{a}-{b}</caption>' + "".join(f'<tr><th scope="row">{c_}</th><td>{r.uniform(3, 9000):.1f}</td></tr>' for c_ in nos if c_ > b) + "</table>"
                           for a, b in itertools.combinations(nos, 2))
        elif k == "pw158ou":
            body = "<ul>" + "".join(f'<li><div class="p_line"><div class="num">{a}</div><div class="num">{b}</div></div> tan3 <table>' + "".join(f'<tr><th scope="row">{c_}</th><td>{r.uniform(10, 90000):.1f}</td></tr>' for c_ in nos if c_ not in (a, b)) + "</table></li>"
                                    for a, b in itertools.permutations(nos, 2)) + "</ul>"
        elif k in ("pw153ou", "pw154ou", "pw155ou", "pw156ou"):
            cls = {"pw153ou": "waku", "pw154ou": "umaren", "pw155ou": "wide", "pw156ou": "umatan"}[k]
            keys = range(1, 9) if cls == "waku" else nos
            def cell(): return f'<span class="min">{r.uniform(1.1, 50):.1f}</span><span class="max">{r.uniform(50, 300):.1f}</span>' if cls == "wide" else f"{r.uniform(2, 3000):.1f}"
            body = "".join(f'<table class="basic narrow-xy {cls}"><caption>{a}</caption>' + "".join(f'<tr><th scope="row">{b}</th><td>{cell()}</td></tr>' for b in keys if (b != a if cls == "umatan" else b > a)) + "</table>" for a in keys)
        elif k == "pw01sde":
            order = list(nos); r.shuffle(order)
            rows = "".join(f'<tr><td class="place">{i + 1}</td><td class="waku"><img alt="1"></td><td class="num">{no}</td><td class="horse">{cd[nos.index(no)]["name"]}</td></tr>' for i, no in enumerate(order))
            body = f'{hdr}<table class="basic"><tr><th></th></tr>{rows}</table>pw151ou10{site.key(j, n)}Z/CD'
        else:
            body = p0(c)
        return pad(k, body)
    Resp = hz.Resp
    _seq = {}
    class FakeSession:
        def __init__(self): self.headers = {}
        def post(self, url, data=None, timeout=None):
            c = data["cname"]; k = c[:7]; _tq = time.time()
            def _log(st, lat_):   # 第8回：要求ごとの記録（要求の時刻・受信の時刻・ページの種類・状態・待ち）。URL の種別ごとの集計に使う
                if os.environ.get("FAKEJRA_REQLOG"):
                    try:
                        with open(os.environ["FAKEJRA_REQLOG"], "a") as f_:
                            f_.write(json.dumps({"pid": os.getpid(), "argv": " ".join(sys.argv[1:])[:160], "kind": k, "cname": c[:40], "req": _tq, "resp": time.time(), "st": st, "lat": round(lat_, 3), "min": mi()}) + "\n")
                    except Exception: pass
            try:
                ctrl = json.load(open(os.environ.get("FAKEJRA_CTRL", "/nonexistent")))
            except Exception:
                ctrl = {}
            rq = random.Random(f"{c}-{mi()}-{_seq.setdefault(c, 0)}"); _seq[c] += 1   # 同じ分・同じページの何回目か で決める（やり直しの回ごとに違う値）
            lat = float(ctrl.get("latency", 0.3)) + float((ctrl.get("slow_kinds") or {}).get(k, 0)) + rq.expovariate(1 / float(ctrl.get("jitter", 0.2)))
            if k in (ctrl.get("fail_kinds") or []) or "ALL" in (ctrl.get("fail_kinds") or []) or rq.random() < float(ctrl.get("fail_rate", 0)):
                time.sleep(min(lat, 1.0)); _log(503, lat); return Resp(503, b"busy")
            if timeout is not None and lat > timeout and not ctrl.get("ignore_timeout"):
                time.sleep(timeout); _log("timeout", lat); import requests; raise requests.Timeout("試験用の時間切れ")
            body = page(c).encode("cp932", "replace"); time.sleep(lat); _log(200, lat); return Resp(200, body)
        def get(self, *a, **k): return Resp(200, b"")
    _imp = builtins.__import__
    def imp(name, *a, **k):
        m = _imp(name, *a, **k)
        if name == "jra" and not getattr(m, "_faked", False):
            m.requests.Session = FakeSession; m._faked = True
        return m
    builtins.__import__ = imp
