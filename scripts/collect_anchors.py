"""実行ログから控え（ANCHOR…）を集める（prerace-check.yml から呼ぶ）。第7回指示書 第3項の GitHub 実環境試験で分かったことを入れた版。

GitHub で確かめたこと（試験用ブランチ trial7-gh の実行。証拠は ev7/runs/*gh-run-*）：
- `gh run view <id> --log` は**最後の試行のログだけ**を返す。やり直し（re-run）した実行の1回目のログは `--attempt 1` でしか取れない
  → 試行ごとに集める。
- 実行の startedAt は、待ち行列の時間を含み、やり直すと最後の試行の始めに変わる → ログを読めない試行の時間は、
  その試行のジョブの started_at〜completed_at（jobs の API）で決める。
- 待ちの間に取り消された実行にはジョブが無く、ログは空（動いていない）→ 欠けとして数えない。
- 実行機の作業プロセスが落ちた実行は `--log` が「log not found」で失敗する → 読めない試行として数え、時間を渡す。
- ログが空なのに、その試行のジョブが動いていた場合も、読めない試行として数える。

- （第7回の独立監査 所見 2-A・3-3）見張りを通らない出力（シェルの git の出力など）から `##[add-mask]` が出されると、それより後の控えが
  `***` に隠れる。隠された控えらしい行（時刻の直後が `***`）や add-mask の行がある試行は、読めない試行と同じに数える（判定不能の側）。
- （第7回の独立監査 所見 1-B）既定では main の実行だけを集める（別のブランチの daily.yml の実行から偽の控えを入れさせない）。試験は --branch で替える。

使い方: python scripts/collect_anchors.py <開催日 YYYYMMDD> <ワークフローのファイル名> <出力の控えのファイル> [--repo owner/name] [--branch 名前（既定 main）]
標準出力の最後に `UNREAD_RUNS=…`・`UNREAD_SPANS=…`・`RUNS=…`・`ATTEMPTS=…` を出す（ワークフローが $GITHUB_ENV に足す）。
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys

LINE = re.compile(rb"^[^\t]*\t[^\t]*\t\S+ (ANCHOR[-A-Z]* .*)$")   # 行の始め（時刻の直後）の控えだけ（第18回の監査）
BODY = re.compile(rb"^[^\t]*\t[^\t]*\t\S+ (.*)$")
ANSI = re.compile(rb"\x1b\[[0-9;]*m")
MPRE = re.compile(rb"(?:A(?:N(?:C(?:H(?:O(?:R)?)?)?)?)?)?\*\*\*")   # 行の始め（時刻の直後）が「ANCHOR の頭の部分＋***」


def is_masked(l):
    """控えが隠された印（第7回の独立監査 所見 2-A、再監査 所見1）：時刻の直後が *** か ANCHOR の頭の部分＋***（A***-EXTRA など）、
    または ANCHOR と *** の両方を含む行（ANCHOR-EXTRA *** start=… など）。本番の daily のログにある url="***github.com…" の行は数えない"""
    m = BODY.match(l)
    if not m:
        return False
    b = ANSI.sub(b"", m.group(1))
    return bool(MPRE.match(b)) or (b"ANCHOR" in b and b"***" in b)
ADDMASK = re.compile(rb"add-mask", re.I)


def gh(args, binary=False):
    p = subprocess.run(["gh", *args], capture_output=True)
    return p.returncode, (p.stdout if binary else p.stdout.decode("utf-8", "replace")), p.stderr.decode("utf-8", "replace")


def job_spans(ran):
    """読めない試行の時間：その試行のジョブの始め/終わり。ジョブの一覧も取れなければ none/今（確認の道具は使わない値。読めない試行の数で判定不能にする）"""
    out = []
    for j in (ran or [{}]):
        s = j.get("started_at") or "none"; e = j.get("completed_at") or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append(f"{s}/{e}")
    return out


def main(argv):
    day, wf, out = argv[1], argv[2], argv[3]
    repo = argv[argv.index("--repo") + 1] if "--repo" in argv else os.environ.get("GITHUB_REPOSITORY", "")
    branch = argv[argv.index("--branch") + 1] if "--branch" in argv else "main"
    d = dt.date(int(day[:4]), int(day[4:6]), int(day[6:]))
    lo = f"{(d - dt.timedelta(days=1)).isoformat()}T15:00:00Z"; hi = f"{d.isoformat()}T14:59:59Z"
    rc, txt, err = gh(["run", "list", "-R", repo, "-w", wf, "--created", f"{lo}..{hi}", "-b", branch, "-L", "1000", "--json", "databaseId,attempt,conclusion,status,event,headBranch"])
    if rc != 0:
        print("実行の一覧を取れない:", err.strip()[:200]); print("UNREAD_RUNS=1"); print("UNREAD_SPANS="); print("RUNS=0"); return 2
    runs = json.loads(txt or "[]")
    EVENTS = {"schedule", "workflow_dispatch", "push"}   # daily.yml が動くきっかけ（予約・起動係・main への push）。フォークからの PR などは集めない（再監査 所見3）
    other = [r for r in runs if r.get("event") not in EVENTS or r.get("headBranch") != branch]
    runs = [r for r in runs if r not in other]
    if other:
        print(f"集めない実行（きっかけ・ブランチが違う）: {' '.join(str(r['databaseId']) + ':' + str(r.get('event')) for r in other)}")
    if "--runs" in argv:   # 試験用：決めた実行だけ（同じ日に別の試験用ブランチの実行がある場合）
        keep = {int(x) for x in argv[argv.index("--runs") + 1].split(",")}; runs = [r for r in runs if r["databaseId"] in keep]
    anchors = []; unread = 0; spans = []; n_att = 0; never = 0; masked = 0
    for r in runs:
        rid = r["databaseId"]
        for a in range(1, int(r.get("attempt") or 1) + 1):
            n_att += 1
            rcj, tj, _ = gh(["api", f"repos/{repo}/actions/runs/{rid}/attempts/{a}/jobs"])
            jobs = (json.loads(tj).get("jobs") if rcj == 0 and tj else None)
            ran = [j for j in (jobs or []) if j.get("started_at") and j.get("status") != "queued"]
            if jobs is not None and not ran:
                never += 1; continue   # ジョブが動いていない（待ちの間の取り消しなど）
            rcl, lg, el = gh(["run", "view", str(rid), "-R", repo, "--log", "--attempt", str(a)], binary=True)
            lines = [l.rstrip(b"\r") for l in lg.split(b"\n")] if rcl == 0 else []
            got = [m.group(1).decode("utf-8", "replace") for m in (LINE.match(l) for l in lines) if m]
            hid = sum(1 for l in lines if is_masked(l) or ADDMASK.search(l))
            if hid:
                masked += 1; anchors += got
                print(f"控えが隠された疑いのある試行: 実行 {rid} 試行 {a}（*** で始まる行・add-mask の行 {hid}）")
                spans += job_spans(ran)
                unread += 1   # 読めない試行と同じに数える（判定不能の側。正常にはしない）
            elif rcl == 0 and lg.strip():
                anchors += got
            else:
                unread += 1
                spans += job_spans(ran)
                print(f"読めない試行: 実行 {rid} 試行 {a}（{(el.strip() or '空のログ')[:80]}）")
    with open(out, "w", encoding="utf-8") as f:
        f.write("".join(x + "\n" for x in anchors))
    print(f"その日の実行 {len(runs)} 回（ブランチ {branch}）・試行 {n_att} 回（読めない試行 {unread}。うち控えが隠された疑い {masked}、動いていない試行 {never}）、控えの行数 {len(anchors)}")
    print(f"ログを読めない試行の時間（ジョブの始め/終わり）: {' '.join(spans) or 'なし'}")
    print(f"UNREAD_RUNS={unread}"); print(f"UNREAD_SPANS={' '.join(spans)}"); print(f"RUNS={len(runs)}"); print(f"ATTEMPTS={n_att}"); print(f"MASKED_RUNS={masked}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
