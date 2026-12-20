"""第20回 監査人の変異。写し /tmp/audit25/work/mut/<名前> に置き換えを当て、テストを流す。
使い方：python3 mut19.py <テスト> <名前>…   （prep だけ：python3 mut19.py prep <名前>）"""
import sys, shutil, subprocess, pathlib, os, time
SRC = pathlib.Path("/tmp/audit25/pr"); MUT = pathlib.Path("/tmp/audit25/work/mut"); OUT = pathlib.Path("/tmp/audit25/work/out")
DONE_LINE = '''        if ctx.get("anchor_date"):   # 後始末（記録・台帳・追加の時点のファイル）と印の片づけまで終えた控え。確認の道具は、始めの控えがあって終わりの控えが無い起動だけを強制終了の起動として使う（第18回の監査 指摘1）
            emit_anchor(f"ANCHOR-EXTRA-DONE {ctx['anchor_date']} start={ctx['start']}")
'''
M = {
 "S2": [("scripts/check_prerace.py", "def _edge(k): return dt.datetime.fromtimestamp((int(k.timestamp()) // 60 + 1) * 60, prerace.JST)", "def _edge(k): return k + dt.timedelta(seconds=70)")],
 "S7": [("scraper/store.py", 're.split(r"(\\r\\n|\\r|\\n)", x)', 're.split(r"(\\n)", x)')],
 "S8": [("scraper/store.py", "part.lstrip().startswith(_MARKED)", "part.startswith(_MARKED)")],
 "S18": [("scraper/store.py", 'line = _CTRL.sub(" ", str(line).replace("\\r", " ").replace("\\n", " "))', 'line = _CTRL.sub(" ", str(line))')],
 "N1": [("scripts/check_prerace.py", "any(a_ <= ts_ <= b_ for a_, b_ in spans)", "any(ts_ <= b_ for a_, b_ in spans)")],
 "N2": [("scripts/check_prerace.py", "any(a_ <= ts_ <= b_ for a_, b_ in spans)", "any(a_ <= ts_ for a_, b_ in spans)")],
 "N11": [("scripts/check_prerace.py", "any(a_ <= ts_ <= b_ for a_, b_ in spans)", "int(os.environ.get('UNREAD_RUNS', '0') or 0) > 0")],
 "N10": [("scripts/check_prerace.py", "(note and ts_ not in done_ and any(", "(note and any(")],
 "N3": [("scripts/check_prerace.py", "(cant if (logs_gap0 and not R_) else bad0)", "(cant if logs_gap0 else bad0)")],
 "N4": [("scraper/store.py", '_MARKED = ("ANCHOR", "::", "##[")', '_MARKED = ("ANCHOR", "::")')],
 "N4b": [("scraper/store.py", '_MARKED = ("ANCHOR", "::", "##[")', '_MARKED = ("ANCHOR", "##[")')],
 "N5": [("scraper/store.py", 'part = _CTRL.sub(lambda m_: "\\\\x%02x" % ord(m_.group()), part)', "pass")],
 "N6": [("scraper/store.py", 'line = _CTRL.sub(" ", str(line).replace("\\r", " ").replace("\\n", " "))', 'line = str(line).replace("\\r", " ").replace("\\n", " ")')],
 "N7": [("scraper/prerace.py", 'text = "\\n".join(_TSP.sub("", l.rstrip("\\r")) for l in text.split("\\n"))', 'text = "\\n".join(l.rstrip("\\r") for l in text.split("\\n"))')],
 "N8": [("scraper/prerace.py", 'ANCHOR_RE = re.compile(r"(?m)^ANCHOR (\\d{8}) n=(\\d+) head=([0-9a-f]{64})[ \\t]*$")', 'ANCHOR_RE = re.compile(r"ANCHOR (\\d{8}) n=(\\d+) head=([0-9a-f]{64})")')],
 "N9": [("scraper/prerace.py", 'SCHED_RE = re.compile(r"(?m)^ANCHOR-SCHEDULE ', 'SCHED_RE = re.compile(r"ANCHOR-SCHEDULE ')],
}

import importlib.util as _iu
_sp = _iu.spec_from_file_location("mut18", __import__("os").path.join(__import__("os").path.dirname(__file__), "a18_mut18.py")); _m18 = _iu.module_from_spec(_sp); _sp.loader.exec_module(_m18)
for _k in ("R1", "R3"): M[_k] = _m18.M[_k]   # 第18回の見逃し変異を、今の版に当て直す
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
        env = dict(os.environ, APP_PASS="test-only-not-real", KEIYOMI_DEV="0", TMPDIR="/tmp/audit25/work/tmp")
        try:
            p = subprocess.run(["nice", "-n", "10", sys.executable, TESTS[test]], cwd=d, env=env, capture_output=True, text=True, timeout=2400); rc = p.returncode; out = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            rc = "timeout"; out = ""
        last = [l for l in out.splitlines() if l.strip()][-3:]
        (OUT / f"mut_{test}_{name}.txt").write_text(out)
        print(f"{name} {test}: {'見逃し（合格）' if rc == 0 else '検出（rc=' + str(rc) + '）'} {time.time() - t0:.0f}s ｜ {' / '.join(x[:160] for x in last)}", flush=True)
        if name != "M0": shutil.rmtree(d, ignore_errors=True)
