"""scripts/collect_anchors.py のテスト（第7回指示書 第3項）。偽の gh（GitHub の実際の実行で確かめた形をまねたもの）で確かめる。
GitHub にはアクセスしない。場面：
 1 やり直した実行（試行1・2）：両方の試行の控えを集める（gh run view --log だけでは試行2しか取れない）
 2 待ちの間に取り消された実行（ジョブなし・ログ空）：読めない試行に数えない
 3 実行機の作業プロセスが落ちた実行（ログ "log not found"）：読めない試行に数え、時間はジョブの始め/終わり（実行の startedAt ではない）
 4 ジョブは動いたのにログが空：読めない試行に数える
 5 行の途中の偽の控え・BOM 付きの行・\\r：行の始めの控えだけ（控えのファイルに \\r を残さない）
 6 ジョブの一覧（API）を取れない試行：ログを読めれば控えを集め、読めなければ読めない試行に数えて時間を「none/今」にする
 7 待ち行列のままのジョブ（started_at なし）だけの試行：動いていない試行に数える
 8 ログの取得が失敗した試行の途中までの出力は、控えに使わない
 9 実行の一覧の範囲は、開催日の日本時間 0:00〜23:59:59（前日 15:00Z〜当日 14:59:59Z）
10 実行の一覧を取れない：終了コード 2、UNREAD_RUNS=1（判定に進ませない）
11 動いてから取り消され、ログも読めない試行：読めない試行に数える（第7回の独立監査の変異 A2）
12 時刻の後に空白が2つ以上ある行・中身にタブを含む行の偽の控えは集めない（同 A4・A6）
13 時刻の直後が *** の行（隠された控え）・add-mask の行がある試行：読めない試行に数え、控えが隠された疑いとして出す（同 所見 2-A）
14 一覧は main のブランチの実行だけ（同 所見 1-B。偽の gh は -b main でなければ空を返す）
15 控えの一部（A***）・控えの中（日付など）が隠された試行も隠された疑いに数える（再監査 所見1）
16 きっかけが schedule・workflow_dispatch・push で、ブランチが main の実行だけ（フォークからの PR などは集めない。再監査 所見3）
（第7回 開発担当の変異 D7:C1〜C12 で見逃した C2・C6・C8〜C12 を受けて 6〜10 と \\r の確かめを足した。11〜14 は独立監査の所見を受けて足した）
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
             {"databaseId": 4, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 5, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 6, "attempt": 1, "conclusion": "failure", "status": "completed"},
             {"databaseId": 7, "attempt": 1, "conclusion": "cancelled", "status": "completed"},
             {"databaseId": 8, "attempt": 1, "conclusion": "failure", "status": "completed"},
             {"databaseId": 9, "attempt": 1, "conclusion": "cancelled", "status": "completed"},
             {"databaseId": 10, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 11, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 12, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 13, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 14, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 15, "attempt": 1, "conclusion": "success", "status": "completed", "event": "pull_request", "headBranch": "main"},
             {"databaseId": 16, "attempt": 1, "conclusion": "success", "status": "completed", "event": "schedule", "headBranch": "x"},
             {"databaseId": 17, "attempt": 1, "conclusion": "success", "status": "completed", "_noevent": True},
             {"databaseId": 18, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 19, "attempt": 1, "conclusion": "success", "status": "completed"},
             {"databaseId": 20, "attempt": 1, "conclusion": "success", "status": "completed", "event": "push"},
             {"databaseId": 21, "attempt": 1, "conclusion": "success", "status": "completed", "event": "workflow_dispatch"}],
    "jobs": {"1/1": [{"started_at": "2099-12-31T00:04:25Z", "completed_at": "2099-12-31T00:10:36Z", "status": "completed"}],
             "1/2": [{"started_at": "2099-12-31T00:18:48Z", "completed_at": "2099-12-31T00:31:12Z", "status": "completed"}],
             "2/1": [],
             "3/1": [{"started_at": "2099-12-31T00:10:44Z", "completed_at": "2099-12-31T00:16:02Z", "status": "completed"}],
             "4/1": [{"started_at": "2099-12-31T01:00:00Z", "completed_at": "2099-12-31T01:05:00Z", "status": "completed"}],
             "5/1": None, "6/1": None,   # API の失敗
             "7/1": [{"started_at": None, "completed_at": None, "status": "queued"}],
             "8/1": [{"started_at": "2099-12-31T02:00:00Z", "completed_at": "2099-12-31T02:05:00Z", "status": "completed"}],
             "9/1": [{"started_at": "2099-12-31T03:00:00Z", "completed_at": "2099-12-31T03:04:00Z", "status": "completed", "conclusion": "cancelled"}],
             "10/1": [{"started_at": "2099-12-31T04:00:00Z", "completed_at": "2099-12-31T04:30:00Z", "status": "completed"}],
             "11/1": [{"started_at": "2099-12-31T05:00:00Z", "completed_at": "2099-12-31T05:30:00Z", "status": "completed"}],
             "12/1": [{"started_at": "2099-12-31T06:00:00Z", "completed_at": "2099-12-31T06:30:00Z", "status": "completed"}],
             "13/1": [{"started_at": "2099-12-31T07:00:00Z", "completed_at": "2099-12-31T07:30:00Z", "status": "completed"}],
             "14/1": [{"started_at": "2099-12-31T08:00:00Z", "completed_at": "2099-12-31T08:30:00Z", "status": "completed"}],
             "15/1": [{"started_at": "2099-12-31T09:00:00Z", "completed_at": "2099-12-31T09:30:00Z", "status": "completed"}],
             "16/1": [{"started_at": "2099-12-31T10:00:00Z", "completed_at": "2099-12-31T10:30:00Z", "status": "completed"}],
             "17/1": [{"started_at": "2099-12-31T11:00:00Z", "completed_at": "2099-12-31T11:30:00Z", "status": "completed"}],
             "18/1": [{"started_at": "2099-12-31T12:00:00Z", "completed_at": "2099-12-31T12:30:00Z", "status": "completed"}],
             "19/1": [{"started_at": "2099-12-31T13:00:00Z", "completed_at": "2099-12-31T13:30:00Z", "status": "completed"}],
             "20/1": [{"started_at": "2099-12-31T13:40:00Z", "completed_at": "2099-12-31T13:45:00Z", "status": "completed"}],
             "21/1": [{"started_at": "2099-12-31T13:50:00Z", "completed_at": "2099-12-31T13:55:00Z", "status": "completed"}]},
    "logs": {"1/1": "day\tstep\t\ufeff2099-12-31T00:05:00.1Z ANCHOR-EXTRA 20991231 start=2099-12-31T09:05:00+09:00\nday\tstep\t2099-12-31T00:05:01Z x ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:05:00+09:00\n",
             "1/2": "day\tstep\t2099-12-31T00:20:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T09:20:00+09:00\r\nday\tstep\t2099-12-31T00:20:01Z ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:20:00+09:00\n",
             "2/1": "", "3/1": None, "4/1": "",
             "5/1": "day\tstep\t2099-12-31T00:40:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T09:40:00+09:00\n", "6/1": None, "7/1": "",
             "8/1": ["day\tstep\t2099-12-31T02:01:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T11:01:00+09:00\nday\tstep\t2099-12-31T02:02:00Z *** x\n"],   # 途中まで出して失敗（失敗したログの中身は、控えにも隠された疑いの数にも使わない）
             "9/1": None,
             "10/1": "day\tstep\t2099-12-31T04:01:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T13:01:00+09:00\n"
                     "day\tstep\t2099-12-31T04:02:00Z  ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T13:01:00+09:00\n"   # 空白2つ（偽）
                     "day\tstep\t2099-12-31T04:03:00Z x\t2099-12-31T04:03:00Z ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T13:01:00+09:00\n"   # 中身にタブ（偽）
                     "day\tstep\t2099-12-31T04:04:00Z git: ##[add-mask]ANCHOR-EXTRA-DONE\n"
                     "day\tstep\t2099-12-31T04:05:00Z *** 20991231 start=2099-12-31T13:01:00+09:00\n",
             "11/1": "day\tstep\t2099-12-31T05:05:00Z *** 20991231 start=2099-12-31T14:01:00+09:00\n",   # *** の行だけ
             "12/1": "day\tstep\t2099-12-31T06:05:00Z warning: ##[ADD-MASK]x\n",   # add-mask の行だけ（大文字小文字を問わない）
             "13/1": "day\tstep\t2099-12-31T07:05:00Z A***tart=2099-12-31T16:01:00+09:00\n",   # 控えの一部が隠された（NCHOR-…s を隠した）
             "14/1": "day\tstep\t2099-12-31T08:05:00Z ANCHOR-EXTRA-DONE *** start=2099-12-31T17:01:00+09:00\n"
                     "day\tstep\t2099-12-31T08:06:00Z   token: ***\n"
                     "day\tstep\t2099-12-31T08:07:00Z \x1b[36;1murl=\"***github.com/x/y\"\x1b[0m\n",   # 控えの日付が隠された（checkout の token: ***・本番の daily の url="***github.com…" の行は数えない）
             "15/1": "day\tstep\t2099-12-31T09:05:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T18:01:00+09:00\n",   # フォークからの PR（集めない）
             "16/1": "day\tstep\t2099-12-31T10:05:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T19:01:00+09:00\n",   # 別のブランチ（集めない）
             "17/1": "day\tstep\t2099-12-31T11:05:00Z ANCHOR-EXTRA 20991231 start=2099-12-31T20:01:00+09:00\n",   # きっかけの欄が無い（集めない）
             "18/1": "day\tstep\t2099-12-31T12:05:00Z \x1b[36;1m*** 20991231 start=2099-12-31T21:01:00+09:00\x1b[0m\n",   # 色の符号のついた隠された控え
             "19/1": "day\tstep\t2099-12-31T13:05:00Z ANCH***-EXTRA-DONE 20991231 start=2099-12-31T22:01:00+09:00\n",   # ANCHOR の途中から隠された
             "20/1": "day\tstep\t2099-12-31T13:41:00Z ANCHOR-SNAP 20991231 n=1 head=ab\n",   # main への push で動いた実行（集める）
             "21/1": "day\tstep\t2099-12-31T13:51:00Z ANCHOR-SNAP 20991231 n=2 head=cd\n"}}   # 起動係（workflow_dispatch）で動いた実行（集める）
(W / "data.json").write_text(json.dumps(data))
gh = W / "gh"
gh.write_text(textwrap.dedent(f"""\
    #!{sys.executable}
    import json, os, sys
    d = json.load(open({str(W / 'data.json')!r})); a = sys.argv[1:]
    if a[:2] == ["run", "list"]:
        if os.environ.get("FAKE_LIST_FAIL"): sys.stderr.write("HTTP 502\\n"); sys.exit(1)
        # 実際の gh と同じく --created の範囲で絞る（範囲がずれると実行が欠ける）
        if a[a.index("--created") + 1] != "2099-12-30T15:00:00Z..2099-12-31T14:59:59Z": print("[]"); sys.exit(0)
        if "-b" not in a or a[a.index("-b") + 1] != "main": print("[]"); sys.exit(0)
        print(json.dumps([{{"headBranch": "main", **r}} if r.get("_noevent") else {{"event": "schedule", "headBranch": "main", **r}} for r in d["list"]])); sys.exit(0)   # 本物の gh と同じく event・headBranch を返す
    if a[0] == "api":
        p = a[1].split("/"); k = p[5] + "/" + p[7]
        if d["jobs"][k] is None: sys.stderr.write("HTTP 500\\n"); sys.exit(1)
        print(json.dumps({{"jobs": d["jobs"][k]}})); sys.exit(0)
    if a[:2] == ["run", "view"]:
        k = a[2] + "/" + a[a.index("--attempt") + 1]; v = d["logs"][k]
        if v is None: sys.stderr.write("log not found: 999\\n"); sys.exit(1)
        if isinstance(v, list): sys.stdout.write(v[0]); sys.stderr.write("stream error\\n"); sys.exit(1)
        sys.stdout.write(v); sys.exit(0)
    sys.exit(2)
    """))
gh.chmod(0o755)
env = {**os.environ, "PATH": f"{W}:{os.environ['PATH']}"}
out = W / "anc.txt"
p = subprocess.run([sys.executable, str(HERE / "collect_anchors.py"), "20991231", "daily.yml", str(out), "--repo", "x/y"], capture_output=True, text=True, env=env)
assert p.returncode == 0, p.stderr
raw = out.read_bytes(); assert b"\r" not in raw, raw
anc = raw.decode().split("\n")[:-1]; kv = dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l and l.split("=", 1)[0].isupper())
assert anc == ["ANCHOR-EXTRA 20991231 start=2099-12-31T09:05:00+09:00", "ANCHOR-EXTRA 20991231 start=2099-12-31T09:20:00+09:00",
               "ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:20:00+09:00",
               "ANCHOR-EXTRA 20991231 start=2099-12-31T09:40:00+09:00",
               "ANCHOR-EXTRA 20991231 start=2099-12-31T13:01:00+09:00",
               "ANCHOR-EXTRA-DONE *** start=2099-12-31T17:01:00+09:00",
               "ANCHOR-SNAP 20991231 n=1 head=ab", "ANCHOR-SNAP 20991231 n=2 head=cd"], anc
ok.append("12 時刻の後に空白が2つの行・中身にタブを含む行の偽の控えは集めない")
ok.append("1・5 やり直した実行の試行1・2の両方の控えを集め、行の途中の偽の控えは集めない（BOM・\\r の行も読み、控えのファイルに \\r を残さない）")
ok.append("6 ジョブの一覧を取れない試行でも、ログを読めれば控えを集める")
ok.append("8 ログの取得が失敗した試行（途中まで出力あり）の控えは使わない")
assert kv["UNREAD_RUNS"] == "12" and kv["ATTEMPTS"] == "19" and kv["RUNS"] == "18" and kv["MASKED_RUNS"] == "7", kv
assert all(f"控えが隠された疑いのある試行: 実行 {n} 試行 1" in p.stdout for n in (10, 11, 12, 13, 14, 18, 19)), p.stdout
assert "実行 14 試行 1（*** で始まる行・add-mask の行 1）" in p.stdout, p.stdout   # token: *** の行は数えない
assert "集めない実行（きっかけ・ブランチが違う）: 15:pull_request 16:schedule 17:None" in p.stdout, p.stdout
ok.append("15 控えの一部（A***・ANCH***）・日付が隠された試行も、隠された疑いに数える。checkout の「token: ***」の行は数えない")
ok.append("16 フォークからの PR・別のブランチ・きっかけの欄が無い実行は集めない。予約・起動係（workflow_dispatch）・main への push の実行は集める")
ok.append("11 動いてから取り消され、ログも読めない試行は読めない試行に数える")
ok.append("13 *** で始まる行・add-mask の行がある試行は読めない試行に数え、隠された疑いとして出す（両方ある試行・*** だけの試行・add-mask だけの試行）")
ok.append("14 一覧は main のブランチの実行だけ")
ok.append("2・7 待ちの間に取り消された実行（ジョブなし・待ち行列のままのジョブ）は読めない試行に数えない（読めない試行は 3・4・6・8・9〜14・18・19 の12）")
sp = kv["UNREAD_SPANS"].split()
assert "2099-12-31T00:10:44Z/2099-12-31T00:16:02Z" in sp and "2099-12-31T01:00:00Z/2099-12-31T01:05:00Z" in sp and "2099-12-31T02:00:00Z/2099-12-31T02:05:00Z" in sp and "2099-12-31T03:00:00Z/2099-12-31T03:04:00Z" in sp and "2099-12-31T04:00:00Z/2099-12-31T04:30:00Z" in sp and "2099-12-31T05:00:00Z/2099-12-31T05:30:00Z" in sp and "2099-12-31T06:00:00Z/2099-12-31T06:30:00Z" in sp and len(sp) == 12, sp
assert [x for x in sp if x.startswith("none/")] and len([x for x in sp if x.startswith("none/")]) == 1, sp
ok.append("3・4・6 ログが「log not found」・空の試行の時間は、ジョブの始め/終わり。ジョブの一覧も取れない試行は none/今（確認の道具は形の崩れた値として使わず、読めない試行の数で判定不能にする）")
ok.append("9 実行の一覧の範囲は開催日の日本時間の1日（偽の gh は範囲が違えば空を返す）")
p2 = subprocess.run([sys.executable, str(HERE / "collect_anchors.py"), "20991231", "daily.yml", str(W / "anc2.txt"), "--repo", "x/y"], capture_output=True, text=True, env={**env, "FAKE_LIST_FAIL": "1"})
kv2 = dict(l.split("=", 1) for l in p2.stdout.splitlines() if "=" in l and l.split("=", 1)[0].isupper())
assert p2.returncode == 2 and kv2.get("UNREAD_RUNS") == "1", (p2.returncode, p2.stdout)
ok.append("10 実行の一覧を取れないときは終了コード 2・UNREAD_RUNS=1")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
