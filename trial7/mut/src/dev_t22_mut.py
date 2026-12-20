"""第21回の監査用（対象 89266cf2。第20回の修正を外す V を足した）。第20回の監査用（対象 23158edd。第19回の修正を外す U を足した）。第19回の監査用（対象 964d5a0b。第18回の監査の R、第18回の修正を外す T を足した）。第18回の監査用（対象 9c9e073f。第17回の印の修正の変異 Z・Q を今の文字列に直し、R を足した）
第12回（第11回の t16_mut.py を写して対象を 1c90b97e に。P1〜 は今回の変更を外す・壊す）
第11回（第10回の t15_mut.py を写して対象を b2d702c7 に。D4d・X2 は今の文字列に。N1〜 は今回の変更を外す・壊す変異を足した）：壊した版（変異）を作り、開発者のテスト8本で落ちるか。テストの本文は変えない（test_prerace.py・test_prerace_extra.py に、
合言葉から鍵を作る計算を1回にする細工だけを足す。第7〜9回の監査人と同じ）。第9回の t_mut.py を読んで、今の版の文字列で作り直した。
fast＝check・points・timing・save_shell・predict_extra・snapshot・extra（最初に落ちたところで止める）、full＝test_prerace.py（fast で見逃したものだけ）。
使い方：python3 t16_mut.py fast|full|both 名前... | ALL"""
import sys, pathlib, shutil, subprocess, os, time
A = pathlib.Path("/tmp/mut18"); PR = A / "pr"
HOOK = "\n    import crypt, store, functools\n    if not hasattr(crypt.data_key, 'cache_info'):\n        ck = functools.lru_cache(None)(crypt.data_key); crypt.data_key = ck; store.data_key = ck"
HOOKS = {"scripts/test_prerace.py": "    H = harness.load(src_with(cfg)); H.sent = []",
         "scripts/test_prerace_extra.py": "    H = harness.load(src_with(cfg))\n    import notify"}
FAST = ["scripts/test_prerace_check.py", "scripts/test_prerace_points.py", "scripts/test_prerace_timing.py", "scripts/test_save_shell.sh",
        "scripts/test_predict_extra.py", "scripts/test_snapshot.py", "scripts/test_prerace_extra.py"]
S = "scraper/store.py"; D = "scraper/daily.py"; P = "scraper/prerace.py"; C = "scripts/check_prerace.py"; W = ".github/workflows/daily.yml"; M = "model/predict.py"
MUT = {
 'Z3': ('第16回：控えにある朝の記録が台帳に無くても異常にしない', [(C, '        if ent and f_ not in in_ledger:', '        if False:')]),
 'Z4': ('第16回：取得の回ごとの ANCHOR-PRE を出さない', [('scraper/prerace.py', '            if lg0:   # 台帳ができる前の記録のハッシュを', '            if False:   # 台帳ができる前の記録のハッシュを')]),
 'S19': ('確認の道具：残った「実行中」の印のファイルを読まない', [(C, '            if isinstance(x, str) and ok_start(x) and (last_run is None or t(x).timestamp() >= last_run):   # 時刻で比べる（文字列では比べない）\n                kills.append(t(x))', '            if False:\n                kills.append(t(x))')]),
 'Q1': ('確認：印の始めの「最後の追加の起動以後」の絞り込みを外す', [(C, 'ok_start(x) and (last_run is None or t(x).timestamp() >= last_run):', 'ok_start(x):')]),
 'Q5': ('取得：記録に移す始めの「最後の追加の起動以後」の絞り込みを外す', [(D, '(lo_ is None or _ts(x) >= lo_) and ', '')]),
 'Q6': ('取得：記録に移す始めの上限60を外す', [(D, 'and _ts(x) <= hi_)][-60:]', 'and _ts(x) <= hi_)]')]),
 'Q8': ('Store：起動時に設定を読まない', [(S, 'Store.ATOMIC = _atomic_from_config()', 'Store.ATOMIC = False')]),
 'Q9': ('取得：台帳の行に extra_only・run_start を入れない', [(P, '"saved": now.isoformat(timespec="milliseconds"), **({"extra_only": True, "run_start": run_start} if extra_only else {})})', '"saved": now.isoformat(timespec="milliseconds")})')]),
 'Q11': ('取得：記録に移す始めの「今の起動以前」の条件を外す', [(D, ' and hi_ is not None and _ts(x) <= hi_)][-60:]', ')][-60:]')]),
 'Q13': ('取得：run_start に起動の始めではなく保存の時刻を入れる', [(D, 'extra_only=bool(ctx.get("extra_only")), run_start=ctx.get("start"))', 'extra_only=bool(ctx.get("extra_only")), run_start=now_jst().isoformat(timespec="seconds"))')]),
 'R1': ('第18回 R1：確認：印の始めを文字列で比べる', [(C, '(last_run is None or t(x).timestamp() >= last_run)', '(last_run is None or x >= max((e.get("run_start") or "") for e in ent if e.get("type") == "fetchlog" and e.get("extra_only")))')]),
 'R2': ('第18回 R2：取得：記録に移す始めを文字列で比べる', [(D, '(lo_ is None or _ts(x) >= lo_) and hi_ is not None and _ts(x) <= hi_)', '(not last_ or x >= last_) and x <= ctx["start"])')]),
 'R3': ('第18回 R3：確認：印の始めに控えを求めない', [(C, 'if isinstance(x, str) and ok_start(x) and (last_run', 'if isinstance(x, str) and (last_run')]),
 'R4': ('第18回 R4：確認：extra_killed に控えを求めない', [(C, '    kills = [t(n["start"]) for n in kn if ok_start(n["start"], True)]', '    kills = [t(n["start"]) for n in kn]')]),
 'R5': ('第18回 R5：取得：記録に移す上限を5に', [(D, 'and _ts(x) <= hi_)][-60:]', 'and _ts(x) <= hi_)][-5:]')]),
 'R6': ('第18回 R6：ANCHOR-EXTRA を出さない', [(D, """            emit_anchor(f"ANCHOR-EXTRA {date} start={ctx['start']}"); ctx["anchor_date"] = date""", """            ctx["anchor_date"] = date""")]),
 'R7': ('第18回 R7：台帳の後の行の ANCHOR-PRE 照合を外す', [(C, '        if P_ and e.get("sha256") not in P_:', '        if False:')]),
 'R8': ('第18回 R8：ANCHOR-EXTRA の日付を見ない', [(P, '    extra = {x for d, x in EXTRA_RE.findall(text) if d == date}', '    extra = {x for d, x in EXTRA_RE.findall(text)}')]),
 'T1': ('第18回の修正：終わりの控え（DONE）を出さない', [(D, """            emit_anchor(f"ANCHOR-EXTRA-DONE {ctx['anchor_date']} start={ctx['start']}")""", """            pass""")]),
 'T2': ('第18回の修正：確認の道具が終わりの控えを見ない', [(C, '    anchored -= done_\n', '')]),
 'T3': ('第18回の修正：終わりの控えを後始末の前に出す（記録が書けなくても出す）', [(D, """    if ctx.get("pending_extra") and st is not None:""", """    if ctx.get("anchor_date"): emit_anchor(f"ANCHOR-EXTRA-DONE {ctx['anchor_date']} start={ctx['start']}")\n    if ctx.get("pending_extra") and st is not None:"""), (D, """            emit_anchor(f"ANCHOR-EXTRA-DONE {ctx['anchor_date']} start={ctx['start']}")""", """            pass""")]),
 'T6': ('第18回の修正：出力の見張りを付けない', [(S, 'if Store.ATOMIC and os.environ.get("KEIYOMI_NO_GUARD") != "1":', 'if False:')]),
 'T7': ('第18回の修正：見張りが改行の後を見ない', [(S, '                out.append(part); self._bol = True; continue', '                out.append(part); continue')]),
 'T8': ('第18回の修正：見張りが \\r を区切りとしない', [(S, '        for part in re.split(r"(\\r\\n|\\r|\\n)", x):', '        for part in re.split(r"(\\n)", x):')]),
 'T10': ('第18回の修正：保存の後の控えが取得の回の控えにあることを見ない', [(C, "        elif P_ and not P_ <= R_:", "        elif False:")]),
 'T11': ('第18回の修正：保存の後の控えが2通りでもよい', [(C, "        if len(P_) > 1:", "        if False:")]),
 'T12': ('第18回の修正：台帳の前の行で、保存の後の控えが無いとき取得の回の控えと照合しない', [(C, '        elif not P_ and e.get("before_ledger") and e.get("sha256") not in R_:', '        elif False:')]),
 'T13': ('第18回の修正：保存の後と取得の回の控えを区別しない', [(P, '            pre.setdefault(f, set()).add(h); (pre_run if src else pre_post).setdefault(f, set()).add(h)', '            pre.setdefault(f, set()).add(h); pre_run.setdefault(f, set()).add(h); pre_post.setdefault(f, set()).add(h)')]),
 'T14': ('第18回の修正：取得の回の控えに src=run を付けない', [(P, 'hexdigest()} src=run")', 'hexdigest()}")')]),
 'S14k': ('確認の道具：書きかけとみなす記録ファイルの幅を2時間（今の文字列）', [(C, "    def in_kill(ts): return any(k <= t(ts) < _edge(k) for k in kills)", "    def in_kill(ts): return any(k <= t(ts) <= k + dt.timedelta(seconds=7200) for k in kills)")]),
 'T9': ('第18回の修正：ログが欠けた日に控えの無い記録を使わない', [(C, "        return ts_ in anchored or (note and ts_ not in done_ and any(a_ <= ts_ <= b_ for a_, b_ in spans))", "        return ts_ in anchored")]),
 'U1': ('第19回の修正：読めない実行の時間を見ず、読めない実行があれば控えの無い記録を使う', [(C, "        return ts_ in anchored or (note and ts_ not in done_ and any(a_ <= ts_ <= b_ for a_, b_ in spans))", "        return ts_ in anchored or (note and ts_ not in done_ and int(os.environ.get('UNREAD_RUNS', '0') or 0) > 0)")]),
 'U2': ('第19回の修正：欠けた日に終わりの控えのある始めも使う', [(C, "(note and ts_ not in done_ and any(", "(note and any(")]),
 'U3': ('第19回の修正：見張りが :: と ##[ を見ない', [(S, '_MARKED = ("ANCHOR", "::", "##[")', '_MARKED = ("ANCHOR",)')]),
 'U4': ('第19回の修正：見張りが制御文字を替えない', [(S, '                part = _CTRL.sub(lambda m_: "\\\\x%02x" % ord(m_.group()), part)', '                pass')]),
 'U5': ('第19回の修正：境目を時差の書き方のまま求める', [(C, '    def _edge(k): return dt.datetime.fromtimestamp((int(k.timestamp()) // 60 + 1) * 60, prerace.JST)', '    def _edge(k): return k.replace(second=0, microsecond=0) + dt.timedelta(seconds=60)')]),
 'U6': ('第19回の修正：ANCHOR を行の途中でも読む', [(P, 'ANCHOR_RE = re.compile(r"(?m)^ANCHOR (\\d{8}) n=(\\d+) head=([0-9a-f]{64})[ \\t]*$")', 'ANCHOR_RE = re.compile(r"ANCHOR (\\d{8}) n=(\\d+) head=([0-9a-f]{64})")')]),
 'U7': ('第19回の修正：ANCHOR-SCHEDULE を行の途中でも読む', [(P, 'SCHED_RE = re.compile(r"(?m)^ANCHOR-SCHEDULE', 'SCHED_RE = re.compile(r"ANCHOR-SCHEDULE')]),
 'U9': ('第19回の修正：emit_anchor が制御文字を残す', [(S, '    line = _CTRL.sub(" ", str(line).replace("\\r", " ").replace("\\n", " "))', '    line = str(line).replace("\\r", " ").replace("\\n", " ")')]),
 'T15': ('第18回の修正：emit_anchor が改行を残す', [(S, '    line = _CTRL.sub(" ", str(line).replace("\\r", " ").replace("\\n", " "))', '    line = _CTRL.sub(" ", str(line))')]),
 'S11': ('確認の道具：強制終了のページを見ない（今の文字列）', [(C, "        return run_of.get(e_.get(\"i\")) in kill_ts", "        return False")]),
 'S14': ('確認の道具：強制終了のページを、その起動の回に限らず幅（始め〜境目）で見る（第20回の修正を外す）', [(C, "        return run_of.get(e_.get(\"i\")) in kill_ts", "        return any(k <= t(e_[\"done\"]) < _edge(k) for k in kills) if e_.get(\"done\") else False")]),
 'V1': ('第20回の修正：控えの無い台帳の前の記録をいつも判定不能に', [(C, "            if rec_in_spans(e.get(\"file\")):", "            if True:")]),
 'V2': ('第20回の修正：確かめられない台帳の前の記録の notes も使う', [(C, " and f.name not in untr for n in", " for n in")]),
 'V3': ('第20回の修正：読めない実行の時間を見ず、読めない実行があれば判定不能（ANCHOR-PRE）', [(C, "        return bool(ts_) and bool(spans0) and all(any(a_ <= dt.datetime.fromisoformat(x).timestamp() <= b_ for a_, b_ in spans0) for x in ts_)", "        return int(os.environ.get('UNREAD_RUNS', '0') or 0) > 0")]),
 'V4': ('第20回の修正：見張りが行の途中の ##[ を替えない', [(S, '                part = part.replace("##[", "##・[")', '                pass')]),
 'V5': ('第20回の修正：見張りが途中まで（ANC・:）の断片に印を付けない', [(S, " and (st_.startswith(_MARKED) or any(m_.startswith(st_) for m_ in _MARKED)):", " and st_.startswith(_MARKED):")]),
 'V6': ('第20回の修正：空白だけの断片で行の始めの状態を消す', [(S, "            if st_:   # 空白だけの断片では、行の始めの状態を消さない", "            if part:   # 空白だけの断片では、行の始めの状態を消さない")]),
 'V7': ('第20回の修正：形の崩れた控えの行を見ない', [(C, '    for l_ in (anch.get("malformed") or [])[:5]:', '    for l_ in []:')]),
 'V8': ('第20回の修正：ページと回の結びつけで extra_only を見ない', [(C, '            if e_.get("extra_only") and e_.get("run_start"):', '            if e_.get("run_start"):')]),
 'T4': ('第18回の修正：書きかけの記録ファイルの幅を70秒に戻す', [(C, '    def in_kill(ts): return any(k <= t(ts) < _edge(k) for k in kills)', '    def in_kill(ts): return any(k <= t(ts) <= k + dt.timedelta(seconds=70) for k in kills)')]),
 'A1m': ('確認の道具：台帳に無い記録ファイルの notes も使う（今の文字列）', [(C, 'if f.name in listed and f.name not in untr for n in', 'if f.name not in untr for n in')]),
 'W3b': ('第15回 W3b：書き直さず、先に書いた中身のハッシュを台帳に', [(P, '        lg = save_log(pre[0] if pre else None)', '        lg = pre or save_log()')]),
 'W9': ('第15回 W9：元データの書き込みの失敗を記録しない', [(P, '                notes.append({"t": now.isoformat(timespec="seconds"), "type": "raw_write_failed", "err": type(e).__name__}); rel = None', '                rel = None')]),
 'W6': ('第15回 W6：先の書き込みに失敗したら止まる', [(P, '        except Exception:  # noqa: BLE001  先の書き込みに失敗しても、後で書く\n            pre = None', '        except Exception:  # noqa: BLE001  先の書き込みに失敗しても、後で書く\n            raise')]),
 'W5': ('第15回 W5：台帳を作る回は先の書き込みをしない', [(P, '    if R is not None and save_raw and pages:', '    if R is not None and save_raw and pages and n0 > 0:')]),
 'W8': ('第15回 W8：書きかけの判定で notes の時刻を見ない', [(C, '        ts = [e.get("t") for e in c.get("events", []) if e.get("t")] + [n.get("t") for n in c.get("notes", []) if n.get("t")]', '        ts = [e.get("t") for e in c.get("events", []) if e.get("t")]')]),
 'V3': ('第14回 V3：件数の食い違いを幅を問わず判定不能に', [(C, '                if g and 0 < int(g[1]) - int(g[2]) <= n_ok: moved.append(m)', '                if g: moved.append(m)')]),
 'W11': ('第15回 W11：止まったら終了0', [(C, '改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 1', '改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 0')]),
 'X1': ('第6回：印に自分の始めだけを書く（前の起動の始めを捨てる）', [(D, '{"starts": [x for x in pend if x] + [ctx["start"]]}', '{"starts": [ctx["start"]]}')]),
 'X2': ('第6回：記録が書けなくても印を消す', [(D, '    if ctx.get("running_mark") and st is not None:', '    if ctx.get("running_mark"):')]),
 'X3': ('第6回：後始末の間の取り消しを後回しにしない', [(D, '        late = _defer_signals() if CFG.get("prerace") else None', '        late = None')]),
 'X4': ('第6回：設定ありでも一時ファイルを経ずに書く', [(D, '    Store.ATOMIC = bool(CFG.get("prerace"))', '    Store.ATOMIC = False')]),
 'X5': ('第6回：書き直しだけ失敗したときの台帳への退避をしない', [(P, '        if pre:   # 書き直しだけ失敗した', '        if False:   # 書き直しだけ失敗した')]),
 'X8': ('第6回：書きかけの元データを記録の成功に対応づけない', [(C, '                if 0 < k <= n_ok and orphans_match(): moved.append(m)', '                if 0 < k <= n_ok: moved.append(m)')]),
 'X9': ('第6回：書き直し失敗の台帳の行の記録を確認の道具が使わない', [(C, '            fl_notes += [n for n in e.get("notes_not_written") or [] if isinstance(n, dict)]', '            fl_notes += []')]),
 'X10': ('第6回：台帳の前の記録の控え（ANCHOR-PRE）を出さない', [(P, '    if not e:   # 台帳がまだ無い', '    if False:   # 台帳がまだ無い')]),
 'X11': ('第6回：本体の回で一時ファイルの残りを片づけない', [(D, '    if CFG.get("prerace") and not a.extra_only:   # 前の回が書き込みの途中で', '    if False:   # 前の回が書き込みの途中で')]),
 'X12': ('第6回：書きかけの元データの名前のハッシュを中身と照合しない', [(C, "if raw is None or _h.sha256(raw).hexdigest()[:16] != sha16 or (kind, len(raw)) not in left: return False", "if raw is None or (kind, len(raw)) not in left: return False")]),
 'V1d': ('確認の道具：途中で止まったら終了0（第14回 V1 を今のコードに）', [(C, '改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 1', '改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 0')]),
 'W1': ('取得の記録を元データより先に書かない（第14回 問題1 の修正を外す）', [(P, '    if R is not None and save_raw and pages:\n        try:\n            pre = save_log()', '    if False:\n        try:\n            pre = save_log()')]),
 'M0': ('変異なし（基準）', []),
 # ---- 第12回の見逃し10個を対象 7a3d4852 に当て直し（P8 は対象のコードが無くなったので、同じ意味の P8r を作った）
 'P1': ('戻し：確認の道具の run_error の除外をレースを問わず（回の始め〜記録の時刻）に（開発者の P1 と同じ）', [(C, "or any(rid in rs and lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs))", "or any(lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs))")]),
 'P1b': ('戻し：確認の道具の除外をレースを問わず記録の前120秒に（第12回の P1 の意味）', [(C, "or any(rid in rs and lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs))", "or any(0 <= (hi_ - when).total_seconds() <= 120 for rs, lo_, hi_ in errs))")]),
 'P3': ('戻し：SystemExit（終了3）も run_error に記録する', [(D, 'if CFG.get("prerace") and not isinstance(e, SystemExit):', 'if CFG.get("prerace"):')]),
 'P7': ('照合：台帳にある取得の記録のファイルが無い（削除）を見ない', [(P, "            if nm not in have: bad.append(", "            if False: bad.append(")]),
 'P8r': ('戻し：台帳の最初の fetchlog 行より前の番号のファイルは追加として見ない（第12回の対象外の範囲）', [(P, "            else:\n                bad.append(f\"取得の記録 {f.name} が台帳に無い", "            elif f.name > min(fls):\n                bad.append(f\"取得の記録 {f.name} が台帳に無い")]),
 'P9': ('戻し：ワークフローの ANCHOR を設定なしでも出す', [(W, '[ "$d" = data ] && [ -f config/collect.json ] && [ -f scraper/prerace.py ]', '[ "$d" = data ] && [ -f scraper/prerace.py ]')]),
 'P12': ('確認の道具：run_error の除外の幅を前後2時間に', [(C, "lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs", "lo_ - dt.timedelta(hours=2) <= when <= hi_ + dt.timedelta(hours=2) for rs, lo_, hi_ in errs")]),
 'P13': ('台帳の fetchlog 行の saved を残さない', [(P, '"sha256": hashlib.sha256(_canon(lg[1])).hexdigest(), "saved": now.isoformat(timespec="milliseconds"), **(', '"sha256": hashlib.sha256(_canon(lg[1])).hexdigest(), **(')]),
 'P14': ('照合：読めない取得の記録のファイルをハッシュの食い違いにしない', [(P, 'if obj is None or hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:', 'if obj is not None and hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:')]),
 'P14b': ('照合：「取得の記録のファイルが読めない」を食い違いにしない', [(P, "    if unread2:\n        bad.append", "    if False:\n        bad.append")]),
 'P14c': ('P14＋P14b（読めない記録ファイルをどちらでも見ない）', [(P, 'if obj is None or hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:', 'if obj is not None and hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:'), (P, "    if unread2:\n        bad.append", "    if False:\n        bad.append")]),
 'N14': ('確認の道具：確定の単複オッズの照合を頭数だけにする', [(C, '            if fin != _norm(x.get("odds_final")):', '            if len(fin or {}) != len(_norm(x.get("odds_final")) or {}):')]),
 'D8f': ('通信障害による欠損：追加の時点の期限切れ（missed）を記録しない', [(D, '            _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=due, mins=round(mins2, 1))\n', '')]),
 # ---- 監査人の新しい変異：今回の修正を外す・壊す（S）
 'S1': ('run_error の rids を、いまのレースだけに（その回でページを取った全レースにしない）', [(D, 'rids = sorted({x for x in [prerace.rid_of(pg.get("cname")) for pg in getattr(cl, "pages", [])] + [ctx.get("cur_rid")] if x})', 'rids = [ctx.get("cur_rid")] if ctx.get("cur_rid") else []')]),
 'S2': ('run_error に回の始め（start）を残さない', [(D, 'rids=rids, start=ctx.get("start"), err=', 'rids=rids, start=None, err=')]),
 'S3': ('例外の捕まえ方を Exception に戻す（中断・取り消しを記録しない）', [(D, "    except BaseException as e:\n        # 想定外の例外・中断", "    except Exception as e:\n        # 想定外の例外・中断")]),
 'S4': ('SIGTERM の扱いを入れない（取り消しで後始末しない）', [(D, '    if CFG.get("prerace"):\n        _on_sigterm()\n', '')]),
 'S5': ('設定なしでも SIGTERM の扱いを変える（本番と違う動き）', [(D, '    if CFG.get("prerace"):\n        _on_sigterm()\n', '    _on_sigterm()\n')]),
 'S6': ('台帳を作るとき、台帳の前の取得の記録のハッシュを入れない', [(P, '        for f in _chunks(D, "fetchlog", date):\n            try:\n                old = D.read(f"fetchlog/{date}/{f.name}", None)', '        for f in []:\n            try:\n                old = D.read(f"fetchlog/{date}/{f.name}", None)')]),
 'S7': ('台帳の前の取得の記録：行を足すのは最初のファイルだけ', [(P, '        for f in _chunks(D, "fetchlog", date):\n            try:\n                old = D.read(f"fetchlog/{date}/{f.name}", None)', '        for f in _chunks(D, "fetchlog", date)[:1]:\n            try:\n                old = D.read(f"fetchlog/{date}/{f.name}", None)')]),
 'S8': ('「実行中」の印を置かない', [(D, 'prerace._write(D, rel_m, {"starts": [x for x in pend if x] + [ctx["start"]]}); ctx["running_mark"] = str(mark)', 'ctx["running_mark"] = None')]),
 'S9': ('追加の起動が最後まで終わっても印を消さない', [(D, '        Path(ctx["running_mark"]).unlink(missing_ok=True)', '        pass')]),
 'S10': ('印が残っていても extra_killed を記録しない', [(D, '                _note(ctx, "extra_killed", start=old)', '                pass')]),
 'S12': ('確認の道具：強制終了の日の「台帳に無い元データ・記録の追加」を判定不能に回さない', [(C, "    if kc:   # 強制終了", "    if False:   # 強制終了")]),
 'S13': ('確認の道具：run_error の rids を使わず rid だけ', [(C, 'rs = set(n.get("rids") or ([n["rid"]] if n.get("rid") else []))', 'rs = set([n["rid"]] if n.get("rid") else [])')]),
 'A2m': ('確認の道具：書きかけの判定で、元データの数の上限（成功の数）を見ない（開発者が追加）', [(C, "n_ok = sum(k for _, k, _ in kc)", "n_ok = 10**9")]),
 'S15': ('確認の道具：異常（食い違いあり）を終了2（判定不能）で返す', [(C, "確かめる）\"); return 1", "確かめる）\"); return 2")]),
 'S16': ('確認の道具：判定不能（照合できない項目）を正常（終了0）で返す', [(C, "問題なしとは言えない\"); return 2", "問題なしとは言えない\"); return 0")]),
 'S17': ('確認の道具：取得失敗（failed）の除外の幅を±90秒→±15分', [(C, 'abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes', 'abs((t(n["t"]) - when).total_seconds()) <= 900 for n in fl_notes')]),
 'S18': ('確認の道具：run_error の除外を記録の時刻の後10分まで広げる', [(C, "            errs.append((rs, lo_, t(n[\"t\"])))", "            errs.append((rs, lo_, t(n[\"t\"]) + dt.timedelta(seconds=600)))")]),
 # ---- 監査人の新しい変異：指示書の重大な不具合8種（D）
 'D1': ('発走前と確定の入れ替え（確定の単複を1分前に、1分前を確定に）', [(D, '            race["odds_final"] = {str(k): v for k, v in jra.parse_odds_tf(tf_html).items()} or None', '            _f = {str(k): v for k, v in jra.parse_odds_tf(tf_html).items()} or None; _p = (r["tf"].get("1") or {}).get("odds"); race["odds_final"] = _p or _f\n            if r["tf"].get("1") and _f: r["tf"]["1"]["odds"] = _f')]),
 'D2': ('時刻の改変：単複の at を1分前にずらす', [(D, 'got = now_jst(); stamp = got.isoformat(timespec="seconds")', 'got = now_jst(); stamp = (got - dt.timedelta(seconds=60)).isoformat(timespec="seconds")')]),
 'D3': ('レースIDの付け替え：3連系の発走前の時点を、いちばん若いレースIDに保存', [(D, '                ex_live["races"].setdefault(rid, {})[str(lab)] = {', '                ex_live["races"].setdefault(sorted(races)[0], {})[str(lab)] = {')]),
 'D3n': ('レース名の付け替え：結果のレース名を書き換える', [(D, '            race.setdefault("date", date); race["rno"] = race.get("rno") or r["rno"]', '            race.setdefault("date", date); race["rno"] = race.get("rno") or r["rno"]; race["name"] = "付け替え" + str(race.get("name"))')]),
 'D3r': ('レース番号の付け替え：結果の rno を1つずらす', [(D, '            race.setdefault("date", date); race["rno"] = race.get("rno") or r["rno"]', '            race.setdefault("date", date); race["rno"] = (race.get("rno") or r["rno"]) % 12 + 1')]),
 'D4': ('保存ファイルの削除：元データを書かない（台帳にはファイル名を残す）', [(P, '                    write_raw(R, rel, raw)', '                    pass')]),
 'D4x': ('保存ファイルの削除：追加の時点のファイル（odds/extra）を書かない', [(D, "        O_, rel_, ex_ = ctx[\"pending_extra\"]\n        prerace._write(O_, rel_, ex_)", "        O_, rel_, ex_ = ctx[\"pending_extra\"]")]),
 'D5b': ('保存件数の欠落：単複5分前を取ったのに保存しない', [(D, '            if due_tf:\n                r["tf"][str(min(due_tf))] = {', '            if due_tf and min(due_tf) != 5:\n                r["tf"][str(min(due_tf))] = {')]),
 'D5s': ('保存件数の欠落：台帳の予定レースの一覧から最後のレースを落とす', [(P, '    sched = schedule_of(live)\n', '    sched = schedule_of(live)[:-1]\n')]),
 'D6': ('発走後情報の混入：単複の発走後の印をいつも False', [(D, '["after_post"] = got >= post', '["after_post"] = False')]),
 'D6f': ('発走後情報の混入：追加の時点の発走後の印をいつも False', [(D, '"after_post": any(dt.datetime.fromisoformat(pg["done"]) >= post for pg in cl.pages[p0:])}', '"after_post": False}')]),
 'D7': ('外部ハッシュとの不一致を見ない（控えの行のハッシュ）', [(P, '        elif n >= 1 and ent[n - 1]["h"] != h:', '        elif False:')]),
 'D8': ('通信障害による欠損：オッズの取得失敗を記録しない', [(D, '            _note(ctx, "failed", rid=rid, what="オッズ", due_tf=due_tf, due_ex=due_ex, mins=round(mins, 1))', '            pass')]),
}


def prep(name, tests):
    d = A / "mut" / name; shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(PR, d, ignore=shutil.ignore_patterns("__pycache__", "experiments", "nar", "docs", "nexus"))
    for f, a_, b in MUT[name][1]:
        t = (d / f).read_text(); assert t.count(a_) == 1, (name, a_[:70], t.count(a_)); (d / f).write_text(t.replace(a_, b))
    for tf in tests:
        if tf in HOOKS:
            s = (PR / tf).read_text(); assert s.count(HOOKS[tf]) == 1, tf; (d / tf).write_text(s.replace(HOOKS[tf], HOOKS[tf] + HOOK))
    return d


def run(mode, name, stop=True):
    files = {f for f, _, _ in MUT[name][1]}
    fast = list(FAST)
    if W in files: fast.remove("scripts/test_save_shell.sh"); fast.insert(0, "scripts/test_save_shell.sh")
    elif files & {D, P}: fast.remove("scripts/test_prerace_extra.py"); fast.insert(1, "scripts/test_prerace_extra.py")
    tests = fast if mode == "fast" else ["scripts/test_prerace.py"] if mode == "full" else FAST + ["scripts/test_prerace.py"]
    d = prep(name, tests); res = {}
    for tf in tests:
        env = {**os.environ, "APP_PASS": "test-only-not-real", "KEIYOMI_DEV": "0", "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(d / "tmp")}
        (d / "tmp").mkdir(exist_ok=True); t0 = time.time()
        # save_shell は /tmp の合図のファイルを使うので、同時に2つ動かさない
        cmd = ["flock", str(A / "tmp" / "saveshell.lock"), "bash", str(d / tf)] if tf.endswith(".sh") else [sys.executable, str(d / tf)]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(d), timeout=3000); rc = p.returncode
            last = ((p.stderr.strip() or p.stdout.strip()).splitlines() or [""])[-1][:200]
        except subprocess.TimeoutExpired:
            rc, last = -9, "時間切れ"
        res[tf.split("/")[1][5:].rsplit(".", 1)[0]] = ("検出" if rc else "見逃し", round(time.time() - t0), last if rc else "")
        shutil.rmtree(d / "tmp", ignore_errors=True)
        if rc and stop and name != "M0": break
    det = any(v[0] == "検出" for v in res.values())
    print(f"{mode} {name} {MUT[name][0]}\n    → {'検出' if det else '★見逃し'}  " + "  ".join(f"{k}:{v[0]}({v[1]}s){' ' + v[2] if v[2] else ''}" for k, v in res.items()), flush=True)
    shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    mode = sys.argv[1]
    names = list(MUT) if sys.argv[2:] == ["ALL"] else sys.argv[2:]
    if mode == "check":
        for k in names: prep(k, []); shutil.rmtree(A / "mut" / k); print("ok", k)
    else:
        for k in names: run(mode, k)
