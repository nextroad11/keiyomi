"""第8回 G2：場面のファイル（trial8/scen/<ID>.json）に開始時刻 t0 と第8回の候補の SHA を入れて、trial8/trigger/<ID>-<n>.json に置く。
置いたファイルは1つずつ commit・push する（1回の push で1つの場面が動く）。開始時刻は日本時間の分の境目。
使い方：python3 trial8/trigger8.py <ID> <開始 HH:MM（日本時間・今日）> <c8 の完全 SHA>"""
import datetime as dt, json, sys
from pathlib import Path
sid, hm, sha = sys.argv[1], sys.argv[2], sys.argv[3]; JST = dt.timezone(dt.timedelta(hours=9))
assert len(sha) == 40
base = json.load(open(Path(__file__).parent / "scen" / f"{sid}.json"))
d = dt.datetime.now(JST).date(); t = dt.datetime.combine(d, dt.time(int(hm[:2]), int(hm[3:]))).replace(tzinfo=JST)
assert t.timestamp() > dt.datetime.now(JST).timestamp() + 600, "開始は10分以上先に（実行機の準備の時間）"
base.update(t0=int(t.timestamp()), c8_sha=sha, start_jst=t.isoformat())
tr = Path(__file__).parent / "trigger"; tr.mkdir(exist_ok=True)
n = 1
while (tr / f"{sid}-{n}.json").exists(): n += 1
f = tr / f"{sid}-{n}.json"; f.write_text(json.dumps(base, ensure_ascii=False, indent=1)); print(f)
