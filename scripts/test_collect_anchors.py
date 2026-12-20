"""scripts/collect_anchors.py のテスト（第7回指示書 第3項）。偽の gh（GitHub の実際の実行で確かめた形をまねたもの）で確かめる。
GitHub にはアクセスしない。場面：
 1 やり直した実行（試行1・2）：両方の試行の控えを集める（gh run view --log だけでは試行2しか取れない）
 2 待ちの間に取り消された実行（ジョブなし・ログ空）：読めない試行に数えない
 3 実行機の作業プロセスが落ちた実行（ログ "log not found"）：読めない試行に数え、時間はジョブの始め/終わり（実行の startedAt ではない）
 4 ジョブは動いたのにログが空：読めない試行に数える
 5 行の途中の偽の控え・BOM 付きの行・\\r：行の始めの控えだけ
"""
import json, os, subprocess, sys, tempfile, pathlib, textwrap

HERE = pathlib.Path(__file__).resolve().parent
ok = []
W = pathlib.Path(tempfile.mkdtemp(prefix="collect_"))
# 偽の gh：引数に応じて決めた答えを返す
data = {
    "list": [{"databaseId": 1, "attempt": 2, "conclusion": "success", "status": "completed"},
             {"databaseId": 2, "attempt": 1, "conclusion": "cancelled", "status": "completed"},
             {"databaseId": 3, "attempt": 1, "conclusion": "failure", "status": "completed"},
             {"databaseId": 4, "attempt": 1, "conclusion": "success", "status": "completed"}],
    "jobs": {"1/1": [{"started_at": "2099-12-31T00:04:25Z", "completed_at": "2099-12-31T00:10:36Z", "status": "completed"}],
             "1/2": [{"started_at": "2099-12-31T00:18:48Z", "completed_at": "2099-12-31T00:31:12Z", "status": "completed"}],
             "2/1": [],
             "3/1": [{"started_at": "2099-12-31T00:10:44Z", "completed_at": "2099-12-31T00:16:02Z", "status": "completed"}],
             "4/1": [{"started_at": "2099-12-31T01:00:00Z", "completed_at": "2099-12-31T01:05:00Z", "status": "completed"}]},
    "logs": {"1/1": "day\tstep\t\ufeff2099-12-31T00:05:00.1Z ANCHOR-EXTRA 20991231 start=2099-12-31T09:05:00+09:00\nday\tstep\t2099-12-31T00:05:01Z x ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:05:00+09:00\n",
             "1/2": "day\tstep\t2099-12-31T00:20:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T09:20:00+09:00\r\nday\tstep\t2099-12-31T00:20:01Z ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:20:00+09:00\n",
             "2/1": "", "3/1": None, "4/1": ""}}
(W / "data.json").write_text(json.dumps(data))
gh = W / "gh"
gh.write_text(textwrap.dedent(f"""\
    #!{sys.executable}
    import json, sys
    d = json.load(open({str(W / 'data.json')!r})); a = sys.argv[1:]
    if a[:2] == ["run", "list"]: print(json.dumps(d["list"])); sys.exit(0)
    if a[0] == "api":
        p = a[1].split("/"); k = p[5] + "/" + p[7]; print(json.dumps({{"jobs": d["jobs"][k]}})); sys.exit(0)
    if a[:2] == ["run", "view"]:
        k = a[2] + "/" + a[a.index("--attempt") + 1]; v = d["logs"][k]
        if v is None: sys.stderr.write("log not found: 999\\n"); sys.exit(1)
        sys.stdout.write(v); sys.exit(0)
    sys.exit(2)
    """))
gh.chmod(0o755)
env = {**os.environ, "PATH": f"{W}:{os.environ['PATH']}"}
out = W / "anc.txt"
p = subprocess.run([sys.executable, str(HERE / "collect_anchors.py"), "20991231", "daily.yml", str(out), "--repo", "x/y"], capture_output=True, text=True, env=env)
assert p.returncode == 0, p.stderr
anc = out.read_text().splitlines(); kv = dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l and l.split("=", 1)[0].isupper())
assert anc == ["ANCHOR-EXTRA 20991231 start=2099-12-31T09:05:00+09:00", "ANCHOR-EXTRA 20991231 start=2099-12-31T09:20:00+09:00",
               "ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:20:00+09:00"], anc
ok.append("1・5 やり直した実行の試行1・2の両方の控えを集め、行の途中の偽の控えは集めない（BOM・\\r の行も読む）")
assert kv["UNREAD_RUNS"] == "2" and kv["ATTEMPTS"] == "5" and kv["RUNS"] == "4", kv
ok.append("2 待ちの間に取り消された実行（ジョブなし）は読めない試行に数えない（読めない試行は 3 と 4 の2つ）")
sp = kv["UNREAD_SPANS"].split()
assert "2099-12-31T00:10:44Z/2099-12-31T00:16:02Z" in sp and "2099-12-31T01:00:00Z/2099-12-31T01:05:00Z" in sp and len(sp) == 2, sp
ok.append("3・4 ログが「log not found」・空の試行の時間は、ジョブの始め/終わり")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
