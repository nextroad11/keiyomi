"""第21回 監査人の変異（今回の変更に当てる）。写し /tmp/audit28/work/mut/<名前> に置き換えを当て、テストを流す。
使い方：python3 mut21.py <テスト> <名前>…   （prep だけ：python3 mut21.py prep <名前>）"""
import sys, shutil, subprocess, pathlib, os, time
SRC = pathlib.Path("/tmp/audit28/pr"); MUT = pathlib.Path("/tmp/audit28/work/mut"); OUT = pathlib.Path("/tmp/audit28/work/out")
CK = "scripts/check_prerace.py"; ST = "scraper/store.py"; PR = "scraper/prerace.py"
M = {
 # 指摘3：強制終了のページの見分けを、前の版の「始め〜分の境目の時刻」に戻す
 "T1": [(CK, "    def killed(e_):\n        return run_of.get(e_.get(\"i\")) in kill_ts", "    def killed(e_):\n        return any(k <= t(e_[\"done\"]) < _edge(k) for k in kills)")],
 # 指摘3：その起動の回に限らず、強制終了のどれかがあれば追加の起動のページは全部
 "T2": [(CK, "        return run_of.get(e_.get(\"i\")) in kill_ts", "        return bool(kill_ts) and run_of.get(e_.get(\"i\")) is not None")],
 # 指摘1：時間の中の、控えの無い台帳の前の記録の notes を使う（判定不能の側で untrusted に入れない）
 "U1": [(CK, "            untrusted.add(e.get(\"file\"))\n            if rec_in_spans(e.get(\"file\")):", "            if rec_in_spans(e.get(\"file\")):"),
        (CK, "                bad0.append(f\"台帳の前の取得の記録 {e.get('file')} は外の控え（ANCHOR-PRE）が無い：書いた回のログに控えが無い記録（台帳ができる前に足された記録）\")",
             "                bad0.append(f\"台帳の前の取得の記録 {e.get('file')} は外の控え（ANCHOR-PRE）が無い：書いた回のログに控えが無い記録（台帳ができる前に足された記録）\"); untrusted.add(e.get(\"file\"))")],
 # 指摘1：untrusted を全く使わない
 "U2": [(CK, "if f.name in listed and f.name not in untr for n in", "if f.name in listed for n in")],
 # 指摘2：記録の時刻の「全部」でなく「どれか」が時間の中なら判定不能
 "U3": [(CK, "bool(spans0) and all(any(a_ <= dt.datetime.fromisoformat(x).timestamp() <= b_ for a_, b_ in spans0) for x in ts_)", "bool(spans0) and any(any(a_ <= dt.datetime.fromisoformat(x).timestamp() <= b_ for a_, b_ in spans0) for x in ts_)")],
 # 指摘2：時刻を見ず、読めない実行の時間が1つでもあれば判定不能
 "U4": [(CK, "return bool(ts_) and bool(spans0) and all(", "return bool(spans0) or all(")],
 # 指摘1：P_ の側（保存の後の控えだけある記録）の notes を使う
 "U5": [(CK, "            sp_ = not R_ and rec_in_spans(f_); untrusted.add(f_)", "            sp_ = not R_ and rec_in_spans(f_)")],
 # 指摘7：形の崩れた控えの行を異常にしない
 "W1": [(CK, "        bad0.append(f\"形の崩れた控えの行がある（data から来た文字で崩れた・偽の行）：{l_[:120]}\")", "        cant.append(f\"形の崩れた控えの行がある（data から来た文字で崩れた・偽の行）：{l_[:120]}\")")],
 "W2": [(PR, "    return {\"malformed\": bad_lines,", "    return {\"malformed\": [],")],
 # 指摘4：見張りの変更
 "G1": [(ST, "                part = part.replace(\"##[\", \"##・[\")", "                pass")],
 "G2": [(ST, " or any(m_.startswith(st_) for m_ in _MARKED))", ")")],
 "G3": [(ST, "            if st_:   # 空白だけの断片では", "            if part:   # 空白だけの断片では")],
 # 指摘5：判定不能の行に時間を出さない
 "X1": [(CK, "（その時間：{os.environ.get('UNREAD_SPANS') or '渡されていない'}）", "")],
 # 第22回：今回の見張りの変更を前の形に戻す
 "G4": [(ST, "        if self._dirty:   # 空白だけを書いた行でも", "        if not self._bol:   # 空白だけを書いた行でも")],
 # 第22回：_dirty を空白だけの断片で立てない
 "G5": [(ST, "            if part:\n                self._dirty = True", "            if st_:\n                self._dirty = True")],
 # 第22回：改行で _dirty を戻さない（毎回改行が足される：出力が変わるだけ）
 "G6": [(ST, "out.append(part); self._bol = True; self._dirty = False; continue", "out.append(part); self._bol = True; continue")],
 # 第22回：T1 と T 正の合わせ（本体の回のページ＝run_of が None を、強制終了がある分の幅で判定不能に）
 "T3": [(CK, "        return run_of.get(e_.get(\"i\")) in kill_ts", "        return run_of.get(e_.get(\"i\")) in kill_ts or (run_of.get(e_.get(\"i\")) is None and any(k <= t(e_[\"done\"]) < _edge(k) for k in kills))")],
 # 第22回：始めの時刻を120秒の幅で合わせる（その起動自身の回でなく、近い起動の回も）
 "T4": [(CK, "        return run_of.get(e_.get(\"i\")) in kill_ts", "        return run_of.get(e_.get(\"i\")) is not None and any(abs(run_of.get(e_.get(\"i\")) - k_) <= 120 for k_ in kill_ts)")],
 # 第22回：印（extra_running）からの強制終了だけを幅で使う（記録からのものは起動の回）
 "T5": [(CK, "                kills.append(t(x))", "                kills.append(t(x)); kill_mk.append(t(x))"),
        (CK, "    def killed(e_):\n        return run_of.get(e_.get(\"i\")) in kill_ts", "    def killed(e_):\n        return run_of.get(e_.get(\"i\")) in kill_ts or any(k <= t(e_[\"done\"]) < _edge(k) for k in kill_mk)"),
        (CK, "    kn = [n for n in fl_notes if n.get(\"type\") == \"extra_killed\" and n.get(\"start\")]", "    kill_mk = []\n    kn = [n for n in fl_notes if n.get(\"type\") == \"extra_killed\" and n.get(\"start\")]")],
 # 第22回：U1 の別形：時間の中の記録を untrusted から外すのを、notes の種類 run_error に限らず「t が時間の中なら」使う…ではなく、rec_in_spans が notes の時刻だけ見る
 "U6": [(CK, "ts_ = [x.get(\"t\") for x in (c_.get(\"events\") or []) + (c_.get(\"notes\") or []) if", "ts_ = [x.get(\"t\") for x in (c_.get(\"notes\") or []) if")],
 # 第22回：untr を notes の除外に使うが、run_error だけは使う
 "U7": [(CK, "if f.name in listed and f.name not in untr for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", [])]", "if f.name in listed for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", []) if f.name not in untr or n.get(\"type\") == \"run_error\"]")],
 # 第22回：untr を notes の除外に使うが、failed だけは使う
 "U8": [(CK, "if f.name in listed and f.name not in untr for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", [])]", "if f.name in listed for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", []) if f.name not in untr or n.get(\"type\") == \"failed\"]")],
 # 第22回：形の崩れた控えの行を、ANCHOR-SCHEDULE のものだけ異常に
 "W3": [(CK, "    for l_ in (anch.get(\"malformed\") or [])[:5]:", "    for l_ in [x for x in (anch.get(\"malformed\") or []) if x.startswith(\"ANCHOR-SCHEDULE\")][:5]:")],
 # 第22回：形の崩れた控えの行を、ANCHOR- で始まるものだけ（ANCHOR 日付 の台帳の控えの崩れを見ない）
 "W4": [(PR, "re.match(r\"ANCHOR[-A-Z]* \" + re.escape(date)", "re.match(r\"ANCHOR-[A-Z]+ \" + re.escape(date)")],
 # 第23回：rec_in_spans が最初の時刻だけ見る／最後の時刻だけ見る
 "U3a": [(CK, "for x in ts_)\n", "for x in ts_[:1])\n")],
 "U3b": [(CK, "for x in ts_)\n", "for x in ts_[-1:])\n")],
 # 第23回：rec_in_spans が events の時刻だけ見る
 "U6b": [(CK, "ts_ = [x.get(\"t\") for x in (c_.get(\"events\") or []) + (c_.get(\"notes\") or []) if", "ts_ = [x.get(\"t\") for x in (c_.get(\"events\") or []) if")],
 # 第23回：控えの無い（読めない実行の時間の中の）強制終了の記録を、判定不能の行には出すが killed には使わない
 "K13": [(CK, "    kills = [t(n[\"start\"]) for n in kn if ok_start(n[\"start\"], True)]", "    kills = [t(n[\"start\"]) for n in kn if ok_start(n[\"start\"])]")],
 # 第23回：untrusted の failed の notes を、時刻が読めない実行の時間の中なら使う
 "U8b": [(CK, "if f.name in listed and f.name not in untr for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", [])]", "if f.name in listed for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", []) if f.name not in untr or (n.get(\"type\") == \"failed\" and n.get(\"t\") and any(a_ <= dt.datetime.fromisoformat(n[\"t\"]).timestamp() <= b_ for a_, b_ in _unread_spans()))]")],
 # 第23回：untrusted の notes のうち「想定外」の failed（errs の側）だけは使う
 "U8c": [(CK, "if f.name in listed and f.name not in untr for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", [])]", "if f.name in listed for n in (_read_quiet(D, f\"fetchlog/{date}/{f.name}\") or {}).get(\"notes\", []) if f.name not in untr or (n.get(\"type\") == \"failed\" and \"想定外\" in str(n.get(\"what\")))]")],
 # 第23回（テストの前提の確かめの効き目を見る）：控えの無い強制終了の記録の判定不能の行を出さない＋ AN3 のその確かめを外す
 "K13p": [(CK, "    if nog:\n        cant.append(", "    if False:\n        cant.append("), ("scripts/test_prerace_check.py", "rc_u == 2 and not [l for l in l_u if \"食い違い:\" in l] and any(\"実行ログが欠けた日\" in l for l in l_u)", "rc_u == 2 and not [l for l in l_u if \"食い違い:\" in l]")],
 # 第23回：3連複など（pw151ou 以外）の時点の削除の行の文を変える（終了1 のまま）
 "K12p": [(CK, "（時点の削除。ただし、その分の", "（{'時点の削除' if kind == 'pw151ou' else '時点の欠け'}。ただし、その分の")],
 # 第23回：K12p ＋ 前のテストの文の確かめ（want）を外す：KIL12 の新しい確かめが働くかを見る
 "K12q": [(CK, "（時点の削除。ただし、その分の", "（{'時点の削除' if kind == 'pw151ou' else '時点の欠け'}。ただし、その分の"), ("scripts/test_prerace_check.py", "assert rc == 1 and (want is None or any(want in l for l in bad)), (name, rc, bad[:3], lines[-4:])", "assert rc == 1, (name, rc, bad[:3], lines[-4:])")],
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
        if test == "prep": print(prep(name)); continue
        d = prep(name); t0 = time.time()
        env = dict(os.environ, APP_PASS="test-only-not-real", KEIYOMI_DEV="0", TMPDIR="/tmp/audit28/work/tmp", PYTHONDONTWRITEBYTECODE="1")
        try:
            p = subprocess.run(["nice", "-n", "10", sys.executable, TESTS[test]], cwd=d, env=env, capture_output=True, text=True, timeout=2400); rc = p.returncode; out = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            rc = "timeout"; out = ""
        last = [l for l in out.splitlines() if l.strip()][-3:]
        (OUT / f"mut23_{test}_{name}.txt").write_text(out)
        print(f"{name} {test}: {'見逃し（合格）' if rc == 0 else '検出（rc=' + str(rc) + '）'} {time.time() - t0:.0f}s ｜ {' / '.join(x[:160] for x in last)}", flush=True)
        shutil.rmtree(d, ignore_errors=True)
