"""第19回 監査人の変異。写し /tmp/audit24/work/mut/<名前> に置き換えを当て、テストを流す。
使い方：python3 mut19.py <テスト> <名前>…   （prep だけ：python3 mut19.py prep <名前>）"""
import sys, shutil, subprocess, pathlib, os, time
SRC = pathlib.Path("/tmp/audit24/pr"); MUT = pathlib.Path("/tmp/audit24/work/mut"); OUT = pathlib.Path("/tmp/audit24/work/out")
DONE_LINE = '''        if ctx.get("anchor_date"):   # 後始末（記録・台帳・追加の時点のファイル）と印の片づけまで終えた控え。確認の道具は、始めの控えがあって終わりの控えが無い起動だけを強制終了の起動として使う（第18回の監査 指摘1）
            emit_anchor(f"ANCHOR-EXTRA-DONE {ctx['anchor_date']} start={ctx['start']}")
'''
M = {
 # 確認：終わりの控え（DONE）を見ない
 "S1": [("scripts/check_prerace.py", "    anchored -= done_\n", "    pass\n")],
 # 確認：幅を「始めから70秒」に戻す（その分の境目までにしない）
 "S2": [("scripts/check_prerace.py", "def _edge(k): return k.replace(second=0, microsecond=0) + dt.timedelta(seconds=60)", "def _edge(k): return k + dt.timedelta(seconds=70)")],
 # 取得：DONE を後始末の前（記録・台帳を書く前）に出す
 "S3": [("scraper/daily.py", DONE_LINE, ""),
        ("scraper/daily.py", '    st = None\n    if CFG.get("prerace") and ctx.get("cl") is not None and not ctx.get("preview"):',
         '    st = None\n    if ctx.get("anchor_date"): emit_anchor(f"ANCHOR-EXTRA-DONE {ctx[\'anchor_date\']} start={ctx[\'start\']}")\n    if CFG.get("prerace") and ctx.get("cl") is not None and not ctx.get("preview"):')],
 # 取得：記録・台帳の保存に失敗しても（st が None でも）DONE を出す
 "S4": [("scraper/daily.py", DONE_LINE, ""),
        ("scraper/daily.py", "    return st\n\n\nclass Cancelled", '    if ctx.get("anchor_date"): emit_anchor(f"ANCHOR-EXTRA-DONE {ctx[\'anchor_date\']} start={ctx[\'start\']}")\n    return st\n\n\nclass Cancelled')],
 # 確認：ログが欠けた日、終わりの控えのある始めも使う
 "S5": [("scripts/check_prerace.py", "(note and logs_gap > 0 and ts_ not in done_)", "(note and logs_gap > 0)")],
 # 見張り：\r で行の始めとみなさない
 "S7": [("scraper/store.py", 're.split(r"(\\r\\n|\\r|\\n)", x)', 're.split(r"(\\n)", x)')],
 # 見張り：前の空白を許さない（lstrip しない）
 "S8": [("scraper/store.py", "part.lstrip().startswith(\"ANCHOR\")", "part.startswith(\"ANCHOR\")")],
 # 見張り：何もしない
 "S9": [("scraper/store.py", 'part = "・" + part', "part = part")],
 # 読み取り：ANCHOR-EXTRA を行の途中でも読む
 "S10": [("scraper/prerace.py", 'EXTRA_RE = re.compile(r"(?m)^ANCHOR-EXTRA (\\d{8}) start=(\\S+)[ \\t]*$")', 'EXTRA_RE = re.compile(r"ANCHOR-EXTRA (\\d{8}) start=(\\S+)")')],
 # 読み取り：ANCHOR-EXTRA-DONE を行の途中でも読む（偽の DONE は誤報の向き）
 "S11": [("scraper/prerace.py", 'DONE_RE = re.compile(r"(?m)^ANCHOR-EXTRA-DONE (\\d{8}) start=(\\S+)[ \\t]*$")', 'DONE_RE = re.compile(r"ANCHOR-EXTRA-DONE (\\d{8}) start=(\\S+)")')],
 # 確認：保存の後の控えの値が取得の回の控えにあることを見ない
 "S12": [("scripts/check_prerace.py", "        elif P_ and not P_ <= R_:", "        elif False:")],
 # 読み取り：src=run を区別しない（全部を取得の回の控えとする）
 "S13": [("scraper/prerace.py", "(pre_run if src else pre_post)", "(pre_run)")],
 # 確認：保存の後の控えが2つ以上でもよい
 "S15": [("scripts/check_prerace.py", "        if len(P_) > 1:", "        if len(P_) > 2:")],
 # 確認：ログが欠けた日でも控えの無い記録を使わない（AN3 の向き）
 "S17": [("scripts/check_prerace.py", 'kills = [t(n["start"]) for n in kn if ok_start(n["start"], True)]', 'kills = [t(n["start"]) for n in kn if ok_start(n["start"])]')],
 # 控え：emit_anchor が改行を空白に替えない（ANCHOR-SCHEDULE の行のレースID に改行を入れると、見張りを通らない行の始めの控えが作れる）
 "S18": [("scraper/store.py", 'line = str(line).replace("\\r", " ").replace("\\n", " ")', "line = str(line)")],
 # 確認：ANCHOR-PRE の「台帳の前の行で、保存の後の控えが無いなら取得の回の控えと合う」を見ない
 "S19": [("scripts/check_prerace.py", '        elif not P_ and e.get("before_ledger") and e.get("sha256") not in R_:', "        elif False:")],
}

import importlib.util as _iu
_sp = _iu.spec_from_file_location("mut18", __import__("os").path.join(__import__("os").path.dirname(__file__), "a18_mut18.py")); _m18 = _iu.module_from_spec(_sp); _sp.loader.exec_module(_m18)
for _k in ("R1", "R2", "R3", "R5", "R8"): M[_k] = _m18.M[_k]   # 第18回の見逃し変異を、今の版に当て直す
TESTS = {"check": "scripts/test_prerace_check.py", "extra": "scripts/test_prerace_extra.py", "full": "scripts/test_prerace.py"}
def prep(name):
    d = MUT / name; shutil.rmtree(d, ignore_errors=True); shutil.copytree(SRC, d, ignore=shutil.ignore_patterns("__pycache__"))
    for f, a, b in M[name]:
        p = d / f; s = p.read_text(); assert s.count(a) == 1, (name, f, s.count(a), a[:60]); p.write_text(s.replace(a, b))
    return d
if __name__ == "__main__":
    test = sys.argv[1]
    for name in sys.argv[2:]:
        if test == "prep": print(prep(name)); continue
        d = prep(name) if name != "M0" else SRC; t0 = time.time()
        env = dict(os.environ, APP_PASS="test-only-not-real", KEIYOMI_DEV="0", TMPDIR="/tmp/audit24/work/tmp")
        try:
            p = subprocess.run(["nice", "-n", "10", sys.executable, TESTS[test]], cwd=d, env=env, capture_output=True, text=True, timeout=2400); rc = p.returncode; out = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            rc = "timeout"; out = ""
        last = [l for l in out.splitlines() if l.strip()][-3:]
        (OUT / f"mut_{test}_{name}.txt").write_text(out)
        print(f"{name} {test}: {'見逃し（合格）' if rc == 0 else '検出（rc=' + str(rc) + '）'} {time.time() - t0:.0f}s ｜ {' / '.join(x[:160] for x in last)}", flush=True)
        if name != "M0": shutil.rmtree(d, ignore_errors=True)
