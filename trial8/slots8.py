"""第8回 G2：分枠ごとの集計（試験の1日分）。間隔のしきい値による代理の集計はしない。分母は予定の分枠（開始 t0 から stop_min 分）で固定。
出力（JSON）：
- 分枠：予定の数、開始した数、分枠未実行率（未開始÷予定）、有効保存の数、有効取得欠損率（有効保存なし÷予定）、連続欠損の最大（未開始・有効保存なしそれぞれ）、
  遅れて始まった分枠（境目から 5 秒より後）、1つの分枠に2回以上始まった回
- 段ごとの時間（取得・追加・予想・push）：中央値・95%・99%・最大
- 通信：アクセス数（本体・追加、ページの種類ごと）、やり直し（503・時間切れ）、全プロセスを合わせた要求の間隔の最小と 1.0 秒未満の数
- 時点ごとの取得率：予定の時点（試験の時間の中に来る単複・3連系・追加の時点）のうち、取れた数・発走後の受け取りの数
- 資源：CPU・空きメモリ
使い方：python3 slots8.py <出力先>"""
import json, os, sys, statistics as stt, datetime as dt, collections
from pathlib import Path
O = Path(sys.argv[1]); R = json.load(open(O / "run.json")); t0 = float(R["t0"]); N = int(R["stop_min"]); JST = dt.timezone(dt.timedelta(hours=9))
def jl(f):
    p = O / f
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []
def q(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs: return {"n": 0}
    pk = lambda p: xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]
    return {"n": len(xs), "中央値": round(stt.median(xs), 2), "95%": round(pk(.95), 2), "99%": round(pk(.99), 2), "最大": round(xs[-1], 2)}
S = jl("slots.jsonl"); main = [x for x in S if x["kind"] == "daily"]; ext = [x for x in S if x["kind"] == "extra"]; pre = [x for x in S if x["kind"] == "predict"]
slot = lambda ts: int((ts - t0) // 60)
started = collections.defaultdict(list)
for x in main:
    m = slot(x["start"])
    if 0 <= m < N: started[m].append(x)
def valid(x): return x["rc"] == 0 and x["live_after"] != x["live_before"] and x["live_after"] != "0"
miss_start = [m for m in range(N) if not started[m]]
miss_valid = [m for m in range(N) if not any(valid(x) for x in started[m])]
def maxrun(ms):
    s = set(ms); best = cur = 0
    for m in range(N):
        cur = cur + 1 if m in s else 0; best = max(best, cur)
    return best
late = [m for m in range(N) if started[m] and min(x["start"] for x in started[m]) - (t0 + 60 * m) > 5]
dup = [m for m in range(N) if len(started[m]) > 1]
G = jl("git.jsonl"); push = [g["end"] - g["start"] for g in G if " push" in " " + g["git"] or g["git"].startswith("push") or "-C data push" in g["git"] or " push " in g["git"]]
RQ = jl("reqlog.jsonl"); RQ.sort(key=lambda r: r["req"])
gaps = [b["req"] - a["req"] for a, b in zip(RQ, RQ[1:])]
byk = collections.Counter((("追加" if "--extra-only" in r["argv"] else "本体"), r["kind"]) for r in RQ)
retry = collections.Counter(str(r["st"]) for r in RQ if r["st"] != 200)
inwin = [r for r in RQ if t0 <= r["req"] < t0 + 60 * N]
res = jl("res.jsonl")
def cpu(rs):
    out = []
    for a, b in zip(rs, rs[1:]):
        xa = list(map(int, a["cpu"].split())); xb = list(map(int, b["cpu"].split())); tot = sum(xb) - sum(xa); idle = (xb[3] + xb[4]) - (xa[3] + xa[4])
        if tot > 0: out.append(100 * (tot - idle) / tot)
    return out
out = {"t0": t0, "開始": dt.datetime.fromtimestamp(t0, JST).isoformat(), "予定の分枠": N,
       "開始した分枠": N - len(miss_start), "未開始の分枠": miss_start, "分枠未実行率": round(len(miss_start) / N, 4),
       "有効保存のある分枠": N - len(miss_valid), "有効保存なしの分枠": miss_valid, "有効取得欠損率": round(len(miss_valid) / N, 4),
       "連続欠損の最大（未開始）": maxrun(miss_start), "連続欠損の最大（有効保存なし）": maxrun(miss_valid),
       "遅れて始まった分枠（5秒超）": late, "2回以上始まった分枠": dup,
       "取得（本体）の時間": q([x["end"] - x["start"] for x in main]), "追加の時間": q([x["end"] - x["start"] for x in ext]),
       "予想の時間": q([x["end"] - x["start"] for x in pre]), "push の時間": q(push),
       "本体の終了コード": dict(collections.Counter(x["rc"] for x in main)), "予想の終了コード": dict(collections.Counter(x["rc"] for x in pre)),
       "アクセス数（試験の時間の中）": len(inwin), "アクセス数（種類ごと）": {f"{a}:{b}": n for (a, b), n in sorted(byk.items())},
       "やり直しの元（503・時間切れ）": dict(retry), "要求の間隔の最小（秒）": round(min(gaps), 3) if gaps else None,
       "要求の間隔が1.0秒未満の数": sum(1 for g in gaps if g < 1.0),
       "CPU 使用率（%）": q(cpu(res)), "空きメモリ（MB）": q([r["mem_avail_kb"] / 1024 for r in res]),
       "障害の記録": jl("faults.jsonl")}
# 時点ごとの取得率（コードの Store で読む。試験用の合言葉）
try:
    code = Path(os.environ.get("T8_CODE") or json.load(open(O / "preflight.json")).get("code", ""))
except Exception:  # noqa: BLE001
    code = None
try:
    os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0")
    code = code if code and code.exists() else Path(os.environ["T8_CODE"])
    sys.path.insert(0, str(code / "scraper")); from store import Store  # noqa: E402
    D = Store(code / "data"); Od = Store(code / "odds"); day = R["today"]
    live = D.read(f"live/{day}.json") or {"races": {}}; exl = (Od.read(f"live/{day}.json", {"races": {}}) or {}).get("races", {})
    try:
        import prerace  # noqa: F401
        xx = prerace._read(Od, f"extra/{day}.json", {"races": {}}).get("races", {})
    except Exception:  # noqa: BLE001
        xx = (Od.read(f"extra/{day}.json", {"races": {}}) or {}).get("races", {})
    TF = [30, 10, 5, 3, 1]; LEX = [30, 10, 5, 3, 1]; XEX = [20, 15]
    cnt = collections.Counter(); after = 0
    for rid, r in live.get("races", {}).items():
        if not r.get("post"): continue
        pt = dt.datetime.strptime(day + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST).timestamp()
        for m in TF:
            if t0 <= pt - 60 * m < t0 + 60 * N:
                cnt["単複 予定"] += 1; v = (r.get("tf") or {}).get(str(m)); cnt["単複 取得"] += bool(v); after += bool(v and v.get("after_post"))
        for m in LEX:
            if t0 <= pt - 60 * m < t0 + 60 * N:
                cnt["3連系 予定"] += 1; cnt["3連系 取得"] += bool((exl.get(rid) or {}).get(str(m)))
        for m in XEX:
            if t0 <= pt - 60 * m < t0 + 60 * N:
                cnt["追加の時点 予定"] += 1; cnt["追加の時点 取得"] += bool((xx.get(rid) or {}).get(str(m)))
    out["時点（予定・取得）"] = dict(cnt); out["発走後に受け取った単複の時点"] = after
except Exception as e:  # noqa: BLE001
    out["時点（予定・取得）"] = f"読めない：{type(e).__name__}: {e}"
print(json.dumps(out, ensure_ascii=False, indent=1))
