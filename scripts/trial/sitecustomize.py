# 本番のワークフローのループをそのまま動かす試験用：JRA への通信を偽のサイトに差し替える（実時間）。中身は架空。JRA にはアクセスしない。
# FAKEJRA_CTRL（JSON のファイル）で、通信の遅さ・失敗・待ち時間を無視する遅い応答（強制終了の場面）を、試験の途中で変えられる。
import builtins, os, sys, json, time, datetime as dt
if os.environ.get("FAKEJRA"):
    sys.path.insert(0, os.environ["FAKEJRA_HARNESS"])
    import prerace_harness as hz
    JST = hz.JST
    TODAY = dt.datetime.now(JST).strftime("%Y%m%d"); hz.DATE = TODAY
    class RC:
        @property
        def t(self): return time.time()
        def now(self, tz=JST): return dt.datetime.now(tz)
    site = hz.Site(RC(), races={tuple(k.split("-")[:1]) + (int(k.split("-")[1]),): v for k, v in json.loads(os.environ["FAKEJRA_RACES"]).items()}, latency=0.3)
    RES_AFTER = 3 * 60
    p0 = site.page
    def page(c):
        site.results = True
        h = p0(c)
        if c[:7] == "pw01drl":
            for (j, n), p in site.races.items():
                pt = dt.datetime.strptime(TODAY + p, "%Y%m%d%H:%M").replace(tzinfo=JST).timestamp()
                if time.time() < pt + RES_AFTER: h = h.replace(f"pw01sde01{site.key(j, n)}/EF", "")
        h = h.replace("20991231", TODAY).replace("2099年12月31日", dt.datetime.now(JST).strftime("%Y年%m月%d日").replace("年0", "年").replace("月0", "月"))
        return h + (f"<!-- {int(time.time())} -->" if c[:7] not in ("pw01drl", "pw01dli") else "")
    Resp = hz.Resp
    class FakeSession:
        def __init__(self): self.headers = {}
        def post(self, url, data=None, timeout=None):
            c = data["cname"]; k = c[:7]
            try:
                ctrl = json.load(open(os.environ.get("FAKEJRA_CTRL", "/nonexistent")))
            except Exception:
                ctrl = {}
            lat = float(ctrl.get("latency", 0.3)) + float((ctrl.get("slow_kinds") or {}).get(k, 0))
            if k in (ctrl.get("fail_kinds") or []) or "ALL" in (ctrl.get("fail_kinds") or []):
                time.sleep(min(lat, 1.0)); return Resp(503, b"busy")
            if timeout is not None and lat > timeout and not ctrl.get("ignore_timeout"):
                time.sleep(timeout); import requests; raise requests.Timeout("試験用の時間切れ")
            time.sleep(lat); return Resp(200, page(c).encode("cp932"))
        def get(self, *a, **k): return Resp(200, b"")
    _imp = builtins.__import__
    def imp(name, *a, **k):
        m = _imp(name, *a, **k)
        if name == "jra" and not getattr(m, "_faked", False):
            m.requests.Session = FakeSession; m._faked = True
        return m
    builtins.__import__ = imp
