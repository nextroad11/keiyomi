"""第8回 G2：各日の本試験の前の機械確認（予行）。1つでも外れたら終了 1（本試験をしない）。結果は preflight.json に残す。
確かめること：開始時刻が日本時間の稼働時間の中（08:30〜14:30 に始まり、終わりが 17:00 より前）、全出走表がある、期待するレース数、
偽のサイトの部品のハッシュ、乱数の種、取得先が偽のサイトだけ（python から外に届かない・jra の requests が偽物に替わる）。
使い方：python3 preflight8.py <場面> <出力先> <コードの場所> <t0> <RACES の JSON>"""
import datetime as dt, hashlib, json, os, subprocess, sys
from pathlib import Path
scen, out, code, t0, races = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4]), json.loads(sys.argv[5])
S = json.load(open(scen)); JST = dt.timezone(dt.timedelta(hours=9)); hz = Path(__file__).resolve().parent
res = {"scen": os.path.basename(scen), "t0": t0, "code": str(code), "checks": []}
def chk(name, ok, detail=""):
    res["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
st = dt.datetime.fromtimestamp(t0, JST); en = dt.datetime.fromtimestamp(t0 + 60 * float(S.get("stop_min", 120)), JST)
anytime = os.environ.get("T8_ALLOW_ANYTIME") == "1"   # 手元の G1 の試験だけ（GitHub の G2 では使わない。使ったら記録に残る）
res["allow_anytime"] = anytime
chk("開始が 08:30〜14:30（日本時間）" + ("（手元の試験：外れても止めない）" if anytime else ""), anytime or dt.time(8, 30) <= st.time() <= dt.time(14, 30), st.isoformat())
chk("終わりが同じ日の 17:00 より前" + ("（手元の試験：17:00 は外れても止めない）" if anytime else ""), en.date() == st.date() and (anytime or en.time() < dt.time(17, 0)), en.isoformat())
last = max(races.values()) if races else "00:00"; first = min(races.values()) if races else "00:00"
chk("レースの予定が日付をまたがない", last >= first and dt.datetime.fromtimestamp(t0 + 60 * (float(S.get("first_min", 30)) + float(S.get("gap_min", 2)) * len(races) + 15), JST).date() == st.date(), f"{first}〜{last}")
chk("期待するレース数", len(races) == int(S.get("races", 12)), f"{len(races)} / {S.get('races')}")
cards = code / "data" / "cards_synth.json"
try:
    C = json.load(open(cards)); chk("全出走表がある（架空の出走表の数 ≥ レース数）", len(C) >= len(races), f"{len(C)} 件")
except Exception as e:  # noqa: BLE001
    chk("全出走表がある", False, f"{type(e).__name__}: {cards}")
h = hashlib.sha256()
for f in sorted([hz / "site" / "sitecustomize.py", hz / "harness" / "prerace_harness.py"]):
    h.update(f.read_bytes())
res["site_sha256"] = h.hexdigest(); chk("偽のサイトのハッシュを記録", True, res["site_sha256"])
res["seed"] = S.get("seed"); chk("乱数の種がある", S.get("seed") is not None, S.get("seed"))
chk("架空データの印（README_SYNTHETIC.md）", (code / "data" / "README_SYNTHETIC.md").exists())
env = dict(os.environ)
p = subprocess.run(["python", "-c", "import urllib.request,sys\ntry:\n urllib.request.urlopen('https://example.com',timeout=5); print('届いた')\nexcept Exception as e: print('届かない',type(e).__name__)"],
                   capture_output=True, text=True, env=env, cwd=str(code), timeout=60)
chk("python から外へ届かない（届かない代理）", "届かない" in p.stdout, p.stdout.strip() + p.stderr[-200:])
p = subprocess.run(["python", "-c", "import sys;sys.path.insert(0,'scraper');import jra;print(type(jra.requests.Session()).__name__)"],
                   capture_output=True, text=True, env=env, cwd=str(code), timeout=60)
chk("jra の通信が偽のサイトに替わる", p.stdout.strip() == "FakeSession", p.stdout.strip() + p.stderr[-200:])
res["ok"] = all(c["ok"] for c in res["checks"])
(out / "preflight.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
for c in res["checks"]:
    print(("○" if c["ok"] else "×"), c["name"], c["detail"])
sys.exit(0 if res["ok"] else 1)
