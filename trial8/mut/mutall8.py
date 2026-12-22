#!/usr/bin/env python3
"""第7回指示書 第6項：最終候補そのものに全変異テストを流し直す。

- 変異の出どころを ID に付ける（ID の重なりを無くす）：
    DEV:<id>  開発担当の変異（/tmp/mut18/t22_mut.py の MUT、113個）
    A18:<id>  第18回の監査人（/tmp/audit23/work/mut18.py）
    A19:<id>  第19回（/tmp/audit24/work/mut19.py）
    A20:<id>  第20回（/tmp/audit25/work/mut20.py）
    A23:<id>  第21〜23回（/tmp/audit28/work/tools/mut23.py。第21・22回の変異を含む）
- 対象：BASE（a6d1611d のコミットから取り出した写し。git archive）。
- 結果は 1変異1行の JSON（EV7_RUN_DIR/results.jsonl）と、人が読む行（標準出力）。
  状態は 検出 / 見逃し / 時間切れ（判定できない） / 適用不可（変異の対象の文字列が今の版に無い）/ 基準の失敗。
  時間切れを検出に数えない（第6回までの道具は数えていた）。
- テストの順：変更したファイルに近いテストを先に、検出したらそこで止める（M0＝変異なしの基準は全部流す）。
  見逃しは、test_prerace.py（約20分）まで全部流した結果。
使い方：python3 mutall.py list | run <ID>… | run ALL [--worker i/n]
"""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(os.environ.get("MUT_BASE", "/tmp/mut18/pr"))   # a6d1611d の写し
WORK = Path(os.environ.get("TMPDIR", "/tmp")) / "mutall"
TESTS = ["scripts/test_collect_anchors.py", "scripts/test_prerace_check.py", "scripts/test_prerace_t5.py", "scripts/test_mut8_a.py", "scripts/test_mut8_b.py", "scripts/test_mut8_c.py",
         "scripts/test_split8.py", "scripts/test_split8_shell.sh", "scripts/test_split8_loop.sh",
         "scripts/test_prerace_points.py", "scripts/test_prerace_timing.py", "scripts/test_save_shell.sh",
         "scripts/test_predict_extra.py", "scripts/test_snapshot.py", "scripts/test_prerace_extra.py", "scripts/test_prerace.py"]
BASE_SHA = os.environ.get("MUT_BASE_SHA") or ((BASE / ".mut_base_sha").read_text().strip() if (BASE / ".mut_base_sha").exists() else "不明")   # 第8回：対象のコミットを固定の文字で書かない
ENV_FAIL = ("ModuleNotFoundError", "No space left", "MemoryError", "Killed", "Segmentation fault", "OSError: [Errno 28]")   # 環境の故障の印（検出に数えない）
_S = os.environ.get("MUT_SRC_DIR")
SRCS = {}
if _S:   # GitHub の実行機の上：試験用ブランチに写した同じファイル（SHA256SUMS で同じことを確かめる）
    SRCS = {"DEV": f"{_S}/dev_t22_mut.py", "A18": f"{_S}/a18_mut18.py", "A19": f"{_S}/a19_mut19.py", "A20": f"{_S}/a20_mut20.py", "A23": f"{_S}/a23_mut23.py", "D7": f"{_S}/d7_collect_mut.py", "D8": f"{_S}/d8_split_mut.py"}


def load_all():
    out = {"DEV:M0": ("変異なし（基準）", [])}
    for ns, path in SRCS.items():
        spec = importlib.util.spec_from_file_location(f"m_{ns}", path); m = importlib.util.module_from_spec(spec)
        argv = sys.argv; sys.argv = ["x"]
        try:
            spec.loader.exec_module(m)
        finally:
            sys.argv = argv
        if ns in ("DEV", "D7", "D8"):
            for k, (desc, edits) in m.MUT.items():
                if k != "M0": out[f"{ns}:{k}"] = (desc, list(edits))
        else:
            for k, edits in m.M.items():
                out[f"{ns}:{k}"] = ("（監査人の変異。内容は元の道具の注記と置き換え）", list(edits))
    return out


def prep(mid, edits):
    d = WORK / mid.replace(":", "_")
    if d.exists(): shutil.rmtree(d)   # 作業用の写し（証拠ではない。結果は results.jsonl）
    shutil.copytree(BASE, d, ignore=shutil.ignore_patterns("__pycache__"))
    for f, a, b in edits:
        p = d / f; s = p.read_text()
        if s.count(a) != 1:
            return d, f"適用不可（{f} に対象の文字列が {s.count(a)} 個）"
        p.write_text(s.replace(a, b, 1))
    return d, None


def order(edits):
    files = {f for f, _, _ in edits}; t = [x for x in TESTS if (BASE / x).exists()]   # その版に無いテストは流さない（a6d1611d には test_collect_anchors.py が無い）
    if "scripts/collect_anchors.py" in files: t.remove("scripts/test_collect_anchors.py"); t.insert(0, "scripts/test_collect_anchors.py")
    if files & {"scripts/split8.py", "scripts/pred8.sh", "scripts/save8.sh", ".github/workflows/daily.yml"}:
        for x in ("scripts/test_split8_loop.sh", "scripts/test_split8_shell.sh", "scripts/test_split8.py"): t.remove(x); t.insert(0, x)
    elif "scripts/save.sh" in files or any(f.endswith(".sh") for f in files): t.remove("scripts/test_save_shell.sh"); t.insert(0, "scripts/test_save_shell.sh")
    elif files & {"scraper/daily.py", "scraper/prerace.py"}: t.remove("scripts/test_prerace_extra.py"); t.insert(1, "scripts/test_prerace_extra.py")
    return t


def run(mid, desc, edits, outf):
    t0 = time.time(); d, err = prep(mid, edits)
    import difflib
    patch = []
    for f, a, b in edits:
        src_ = (BASE / f).read_text() if (BASE / f).exists() else ""
        patch += list(difflib.unified_diff(src_.splitlines(), src_.replace(a, b, 1).splitlines(), f"a/{f}", f"b/{f}", lineterm="", n=1))
    rec = {"id": mid, "base": BASE_SHA, "desc": desc, "edits": [{"file": f, "old_sha256": hashlib.sha256(a.encode()).hexdigest()[:16], "old": a[:300], "new": b[:300]} for f, a, b in edits],
           "patch": "\n".join(patch)[:6000], "tests_selected": order(edits) if not err else [], "tests": []}
    rec["applied"] = (not err) and all(b in (d / f).read_text() for f, a, b in edits if b)   # 当てたあとの写しに新しい文字列が入っているか
    if err:
        rec.update(result="適用不可", note=err)
    else:
        det = False; tout = False
        for tf in order(edits):
            env = {**os.environ, "APP_PASS": "test-only-not-real", "KEIYOMI_DEV": "0", "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(d / "tmp")}
            (d / "tmp").mkdir(exist_ok=True); s0 = time.time()
            cmd = ["flock", str(WORK / "saveshell.lock"), "bash", str(d / tf)] if tf.endswith(".sh") else [sys.executable, str(d / tf)]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(d), timeout=3000); rc = p.returncode
                tail = ((p.stderr.strip() or p.stdout.strip()).splitlines() or [""])[-3:]
            except subprocess.TimeoutExpired:
                rc, tail = None, ["時間切れ（3000秒）"]
            lg = Path(os.environ.get("EV8_RUN_DIR") or os.environ.get("EV7_RUN_DIR", ".")) / "logs"; lg.mkdir(parents=True, exist_ok=True)   # 出力を全部残す（整えた結果とは別の生の記録）
            (lg / f"{mid.replace(':', '_')}__{Path(tf).name}.log").write_text(f"$ {' '.join(cmd)}\nrc={rc}\n--- stdout\n{p.stdout if rc is not None else ''}\n--- stderr\n{p.stderr if rc is not None else ''}\n")
            envf = rc not in (None, 0) and any(m in "\n".join(((p.stderr or "") + (p.stdout or "")).splitlines()[-40:]) for m in ENV_FAIL)
            st = "時間切れ" if rc is None else ("環境の故障" if envf else ("検出" if rc else "合格"))
            rec["tests"].append({"test": tf, "status": st, "rc": rc, "sec": round(time.time() - s0), "tail": tail if st != "合格" else []})
            if st in ("時間切れ", "環境の故障"): tout = True
            if st == "検出":
                det = True
                if mid != "DEV:M0": break
        if mid == "DEV:M0":
            rec["result"] = "基準の合格" if not det and not tout else "基準の失敗"
        else:
            rec["result"] = "検出" if det else ("時間切れ・環境の故障（判定できない）" if tout else "見逃し")
        rec["detected_by"] = next((x["test"] for x in rec["tests"] if x["status"] == "検出"), None)
    rec["sec"] = round(time.time() - t0)
    shutil.rmtree(d, ignore_errors=True)
    with open(outf, "a") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"{mid}\t{rec['result']}\t{rec.get('detected_by') or ''}\t{rec['sec']}s\t{desc[:60]}", flush=True)


def main():
    M = load_all()
    if sys.argv[1] == "list":
        for k, (desc, e) in M.items(): print(k, len(e), desc[:70])
        print(len(M)); return
    ids = list(M) if sys.argv[2:3] == ["ALL"] else [x for x in sys.argv[2:] if not x.startswith("--")]
    if "--worker" in sys.argv:
        i, n = map(int, sys.argv[sys.argv.index("--worker") + 1].split("/")); ids = ids[i::n]
    WORK.mkdir(parents=True, exist_ok=True)
    outf = Path(os.environ.get("EV8_RUN_DIR") or os.environ.get("EV7_RUN_DIR", ".")) / "results.jsonl"
    if "--worker" in sys.argv:   # 第8回：担当ごとに、まず変異なし（基準）を同じ実行機で流す。合格しなければ、この担当の変異の結果は全部無効
        run("DEV:M0", *M["DEV:M0"], outf)
        last = [json.loads(l) for l in open(outf) if l.strip()][-1]
        if last.get("result") != "基準の合格":
            with open(outf, "a") as f:
                for k in ids: f.write(json.dumps({"id": k, "base": BASE_SHA, "result": "無効（この担当の基準が失敗）"}, ensure_ascii=False) + "\n")
            print("基準が失敗したので、この担当の変異は流さない（無効）"); return
    for k in ids:
        if k == "DEV:M0" and "--worker" in sys.argv: continue
        run(k, *M[k], outf)


if __name__ == "__main__":
    main()
