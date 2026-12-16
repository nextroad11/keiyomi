"""グレード情報の元データを取る（GitHub Actions 内で実行。第2回指示書 第2条2・第7条）。
JRA 公式サイトの「重賞競走・オープン特別競走レーティング」の月ごとのページ（公開。GⅠ・GⅡ・GⅢ・L（リステッド）・表記なし＝オープン特別が載る）を、
1.1秒に1回までで取得し、ページのバイト列そのままを年ごとにまとめて研究用の公開鍵で封をして置く。読み取りは研究環境で行う（ここでは解釈しない）。
取れなかった月は埋めない（一覧に「取得できず」と残す）。ログには件数と大きさだけを出す。
使い方：python research/fetch_grades.py out/grades keys/research_pub.txt 2016 2026"""
import io, json, sys, tarfile, time, pathlib, hashlib, datetime
import requests
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scraper"))
from crypt import seal

out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); pub = pathlib.Path(sys.argv[2]).read_text().strip()
y0, y1 = int(sys.argv[3]), int(sys.argv[4]); UA = "keiyomi-bot/1.0 (personal race analysis; GitHub Actions; 1 req/sec)"
s = requests.Session(); s.headers.update({"User-Agent": UA, "Accept-Language": "ja"}); manifest = {"fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "years": {}}
last = 0.0
for y in range(y0, y1 + 1):
    buf = io.BytesIO(); got, miss = [], []
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for kind, url in [(f"rating_{m:02d}", f"https://www.jra.go.jp/datafile/ranking/jyusyo/{y}/{m:02d}.html") for m in range(1, 13)] + [("jyusyo", f"https://www.jra.go.jp/datafile/seiseki/replay/{y}/jyusyo.html")]:
            body = None
            for i in range(2):
                d = time.time() - last
                if d < 1.1: time.sleep(1.1 - d)
                last = time.time()
                try:
                    r = s.get(url, timeout=30)
                    if r.status_code == 200 and len(r.content) > 2000: body = r.content; break
                    status = r.status_code
                except requests.RequestException as e:
                    status = type(e).__name__
            if body is None:
                miss.append({"page": kind, "status": status}); continue
            ti = tarfile.TarInfo(f"{y}_{kind}.html"); ti.size = len(body); tf.addfile(ti, io.BytesIO(body)); got.append({"page": kind, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
    b = buf.getvalue(); (out / f"grades_{y}.json").write_text(json.dumps(seal(pub, b)), encoding="utf-8")
    manifest["years"][str(y)] = {"sha256": hashlib.sha256(b).hexdigest(), "got": got, "miss": miss}
    print(y, "取得", len(got), "ページ", sum(g["bytes"] for g in got), "バイト、取得できず", len(miss), [m["status"] for m in miss], flush=True)
(out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
