"""第18回 監査人の変異。写し /tmp/audit23/work/mut/<名前> に置き換えを当て、テストを流す。使い方：python3 mut18.py <テスト> <名前>…"""
import sys, shutil, subprocess, pathlib, os, time
SRC = pathlib.Path("/tmp/audit23/pr"); MUT = pathlib.Path("/tmp/audit23/work/mut")
M = {
 # 確認の道具：印の始めの「最後の追加の起動以後」を文字列で比べる（第17回 問題1 の修正を戻す。控えの絞り込みは残す）
 "R1": [("scripts/check_prerace.py",
   'rs_ = [t(e["run_start"]).timestamp() for e in ent if e.get("type") == "fetchlog" and e.get("extra_only") and e.get("run_start")]\n        last_run = max(rs_) if rs_ else None',
   'last_run = max(((e.get("run_start") or "") for e in ent if e.get("type") == "fetchlog" and e.get("extra_only")), default="") or None'),
  ("scripts/check_prerace.py", "(last_run is None or t(x).timestamp() >= last_run)", "(last_run is None or x >= last_run)")],
 # 取得：印から記録に移す始めを文字列で比べる（修正を戻す）
 "R2": [("scraper/daily.py",
   'pend = [x for x in pend if x is None or (isinstance(x, str) and _ts(x) is not None and (lo_ is None or _ts(x) >= lo_) and hi_ is not None and _ts(x) <= hi_)][-60:]',
   'pend = [x for x in pend if x is None or (isinstance(x, str) and x >= last_ and x <= ctx["start"])][-60:]')],
 # 確認の道具：印の始めに控え（ANCHOR-EXTRA）を求めない
 "R3": [("scripts/check_prerace.py", "if isinstance(x, str) and ok_start(x) and (last_run", "if isinstance(x, str) and (last_run")],
 # 確認の道具：記録（extra_killed）の始めに控えを求めない
 "R4": [("scripts/check_prerace.py", 'kills = [t(n["start"]) for n in kn if ok_start(n["start"])]', 'kills = [t(n["start"]) for n in kn]')],
 # 取得：記録に移す始めの上限を 5 に戻す
 "R5": [("scraper/daily.py", "and _ts(x) <= hi_)][-60:]", "and _ts(x) <= hi_)][-5:]")],
 # 取得：ANCHOR-EXTRA を、取得の後（止められたら出ない所）に出す
 "R6": [("scraper/daily.py", '''            print(f"ANCHOR-EXTRA {date} start={ctx['start']}", flush=True)
            try:
                _extra_only(ctx, cl, D, O, live, date, a.until)''', '''            try:
                _extra_only(ctx, cl, D, O, live, date, a.until)
                print(f"ANCHOR-EXTRA {date} start={ctx['start']}", flush=True)''')],
 # 確認の道具：台帳の後の行の ANCHOR-PRE 照合を外す
 "R7": [("scripts/check_prerace.py", 'if e.get("type") == "fetchlog" and not e.get("before_ledger") and e.get("file") in (anch.get("pre") or {})', 'if False')],
 # 控え：ANCHOR-EXTRA の日付を見ない
 "R8": [("scraper/prerace.py", 'extra = {x for d, x in EXTRA_RE.findall(text) if d == date}', 'extra = {x for d, x in EXTRA_RE.findall(text)}')],
 # 確認の道具：印の始めの「最後の追加の起動以後」を外す（控えは求める）
 "R9": [("scripts/check_prerace.py", "ok_start(x) and (last_run is None or t(x).timestamp() >= last_run)", "ok_start(x)")],
 # 確認の道具：印の始めは「最後の追加の起動より後」だけ（等しいものを外す。監査人の推奨の向きだが、本物の強制終了の場面を試すテストがあるか）
 "R10": [("scripts/check_prerace.py", "t(x).timestamp() >= last_run)", "t(x).timestamp() > last_run)")],
 # Y6 再び（控えが2つ以上でもよい）
 "Q8": [("scraper/store.py", "Store.ATOMIC = _atomic_from_config()", "Store.ATOMIC = False")],
 "Q9": [("scraper/prerace.py", '"saved": now.isoformat(timespec="milliseconds"), **({"extra_only": True, "run_start": run_start} if extra_only else {})})', '"saved": now.isoformat(timespec="milliseconds")})')],
 "Y6": [("scripts/check_prerace.py", 'elif e.get("sha256") not in hs or len(hs) > 1:', 'elif e.get("sha256") not in hs:')],
}
TESTS = {"check": "scripts/test_prerace_check.py", "extra": "scripts/test_prerace_extra.py", "full": "scripts/test_prerace.py"}
def prep(name):
    d = MUT / name; shutil.rmtree(d, ignore_errors=True); shutil.copytree(SRC, d, ignore=shutil.ignore_patterns("__pycache__"))
    for f, a, b in M[name]:
        p = d / f; s = p.read_text(); assert s.count(a) == 1, (name, f, s.count(a), a[:60]); p.write_text(s.replace(a, b))
    return d
if __name__ == "__main__":
    test = sys.argv[1]
    for name in sys.argv[2:]:
        d = prep(name) if name != "M0" else SRC; t0 = time.time()
        env = dict(os.environ, APP_PASS="test-only-not-real", KEIYOMI_DEV="0", TMPDIR="/tmp/audit23/work/tmp")
        try:
            p = subprocess.run(["nice", "-n", "10", sys.executable, TESTS[test]], cwd=d, env=env, capture_output=True, text=True, timeout=2400); rc = p.returncode; out = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            rc = "timeout"; out = ""
        last = [l for l in out.splitlines() if l.strip()][-3:]
        (pathlib.Path("/tmp/audit23/work/out") / f"mut_{test}_{name}.txt").write_text(out)
        print(f"{name} {test}: {'見逃し（合格）' if rc == 0 else '検出（rc=' + str(rc) + '）'} {time.time() - t0:.0f}s ｜ {' / '.join(x[:160] for x in last)}", flush=True)
        if name != "M0": shutil.rmtree(d, ignore_errors=True)
