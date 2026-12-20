"""発走前データの保存の確認（手動）。ログは公開なので、件数と判定だけを出す（オッズ・予想の中身は出さない）。
使い方：APP_PASS=… python scripts/check_prerace.py YYYYMMDD [実行ログを集めたファイル] [元データのフォルダ]
終了コード：0＝正常（照合できた範囲で食い違いなし）、1＝異常（食い違いあり）、2＝判定不能（照合できない項目がある）。
どれもデータの真正性の断定ではない。0 は改変が無いことの証明ではなく、1 は改変の証明ではなく、2 を「問題なし」と扱わない。"""
import os, sys, pathlib, collections
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "scraper"))
import prerace, snapshot, jra, odds_codec, json, datetime as dt  # noqa: E402
from store import Store  # noqa: E402


def main(argv, root=ROOT, out=print) -> int:
    date = argv[1]; logf = argv[2] if len(argv) > 2 else None; rawd = argv[3] if len(argv) > 3 else None
    D = Store(root / "data"); O = Store(root / "odds") if (root / "odds").is_dir() else None
    R = Store(pathlib.Path(rawd)) if rawd and (pathlib.Path(rawd) / "enc" / "raw" / date).is_dir() else None
    text = pathlib.Path(logf).read_text(encoding="utf-8", errors="replace") if logf and pathlib.Path(logf).exists() else ""
    anch = prerace.parse_anchors(text, date)
    live = D.read(f"live/{date}.json", None); ent = prerace.read_ledger(D, date, []); fl = prerace.read_fetchlog(D, date, [])
    exl = O.read(f"live/{date}.json", {"races": {}}) if O else {"races": {}}
    # 追加の時点（15分前など）は別のファイル odds/extra/{date}.json にある。照合のために合わせる（同じ時点の名前が両方にあれば食い違い）
    exx = O.read(f"extra/{date}.json", {"races": {}}) if O else {"races": {}}
    dupx = [(rid, m) for rid, v in exx.get("races", {}).items() for m in v if m in (exl["races"].get(rid) or {})]
    # 追加の時点（30・10・5・3・1分前 以外の数字）が、予想が読むこれまでのファイルにあれば食い違い（第10回の監査 E3）
    misplaced = [(rid, m) for rid, v in exl.get("races", {}).items() for m in v if str(m).isdigit() and int(m) not in (30, 10, 5, 3, 1)]
    for rid, v in exx.get("races", {}).items():
        exl["races"].setdefault(rid, {}).update({m: x for m, x in v.items() if m not in (exl["races"].get(rid) or {})})
    if not live:
        out(f"{date}: 予定のデータがありません"); return 2
    cant = []   # 判定できない理由
    bad0 = []   # 食い違い（台帳の形）
    ev, notes = fl["events"], fl["notes"]; pages = [e for e in (ent or []) if e["type"] == "page"]
    out(f"{date}: 予定 {len(live['races'])}レース、台帳 {len(ent or [])}行、アクセス {len(ev)}回（成功 {sum(bool(e.get('ok')) for e in ev)}、失敗 {sum(not e.get('ok') for e in ev)}、やり直し {sum((e.get('try') or 1) > 1 for e in ev)}）")
    if ent:
        out(f"台帳の先頭ハッシュ: {ent[-1].get('h')}（通知で届いた値と見比べる）")
    out("ページの種類ごとの件数: " + str(dict(collections.Counter(prerace.KINDS.get(e.get("kind"), e.get("kind")) for e in pages))))
    out(f"元データの大きさ（暗号化前の合計）: {sum(e.get('bytes', 0) for e in pages)} バイト、ファイルあり {sum(1 for e in pages if e.get('file'))} 件")
    tfm = [30, 20, 15, 10, 5, 3, 1]; exm = [30, 20, 15, 10, 5, 3, 1]
    cov = prerace.coverage(live, exl, tfm, exm)
    out(f"取れた時点（レース数）単複: {cov['tf']}"); out(f"取れた時点（レース数）3連系・2連系: {cov['ex']}")
    hd = collections.Counter(); st = collections.Counter()
    for r in live["races"].values():
        for v in (r.get("tf") or {}).values():
            if v:
                hd["時点の数"] += 1
                for k in ("post", "weather", "going"): hd[k] += k in (v.get("hdr") or {})
                for txt in (v.get("status") or {}).values(): st["取消・除外" if ("取消" in txt or "除外" in txt) else "そのほかの文字"] += 1
    out(f"その時点のページから読めた項目（時点の数）: {dict(hd)}  単勝の欄が数字でなかった数: {dict(st)}")
    out("取れなかった時点・失敗の記録: " + str(dict(collections.Counter(n["type"] + ":" + str(n.get("what")) for n in notes))))
    out("失敗の内訳: " + str(dict(collections.Counter(str(e.get("status")) + "/" + str(e.get("err")) for e in ev if not e.get("ok")))))
    if not ent:
        cant.append("台帳が無い・0行（保存を入れる前の開催日か、全部の削除。外の控えがあれば下に食い違いとして出る）")
    elif ent[0].get("type") != "schedule":
        # 取得のコードは、台帳を作るとき必ず最初の行に予定レースの一覧を書く（prerace.flush）。そうでなければ改変（第8回の監査 C13）
        bad0.append("台帳の最初の行が予定レースの一覧でない（予定の行を消して計算し直した改変）")
    runs = os.environ.get("RUNS")
    if runs is not None and int(runs or 0) == 0:
        cant.append("その開催日の取得の実行が1つも見つからない：控えを集められない")
    if not anch["anchors"]:
        cant.append("外の控え（ANCHOR の行）が1つも集まっていない：末尾の削除・全部の削除・計算し直しは判定できない")
    if ent and anch["anchors"] and max(n for n, _ in anch["anchors"]) != len(ent):
        cant.append(f"最後の控えは {max(n for n, _ in anch['anchors'])} 行目まで、台帳は {len(ent)} 行：控えより後ろの行は判定できない（最後の保存の控えが集まっていない）")
    unread_runs = int(os.environ.get("UNREAD_RUNS", "0") or 0)
    if unread_runs:
        cant.append(f"実行ログを読めなかった実行が {unread_runs} 回ある：その分の控えが欠けている（その時間：{os.environ.get('UNREAD_SPANS') or '渡されていない'}）")
    if not anch["schedules"]:
        cant.append("予定の控え（ANCHOR-SCHEDULE の行）が無い：予定の差し替えは判定できない")
    # 台帳ができる前に書かれた取得の記録（before_ledger）：そのとき実行ログに出した控え（ANCHOR-PRE）と台帳の行のハッシュを照合する（第6回指示書 第3項）
    # 控え（ANCHOR-PRE）に出た朝の記録のファイルは、台帳ができたとき台帳に入っているはず（台帳ができる前に消すと、ここで見つかる。第16回の監査 問題2）
    in_ledger = {e.get("file") for e in ent or [] if e.get("type") == "fetchlog"}
    # 控え（ANCHOR-PRE）は2種類：取得の回が保存の前に出すもの（src=run）と、保存の後に出すもの。data に置かれた（保存された）記録だけが外から書き換えられるので、
    # 保存の後の控えの値は、必ずどれかの取得の回の控えにあり（その回が書いた値）、1つだけで、台帳の行と合うこと。保存の前の控えにしか無い値は、保存されないまま
    # ランナーが落ちた回のものでありうるので、2つあっても異常にしない（第18回の監査 指摘4。書き換えは保存の後の控えで見つかる）
    for l_ in (anch.get("malformed") or [])[:5]:
        bad0.append(f"形の崩れた控えの行がある（data から来た文字で崩れた・偽の行）：{l_[:120]}")
    spans0 = _unread_spans()
    def rec_in_spans(f_):   # その記録の中の時刻が全部、ログを読めない実行の時間の中にあるか（その記録を書いた回のログが読めない、と言える場合だけ判定不能にする。第20回の監査 指摘2）
        c_ = _read_quiet(D, f"fetchlog/{date}/{f_}") or {}
        ts_ = [x.get("t") for x in (c_.get("events") or []) + (c_.get("notes") or []) if isinstance(x, dict) and x.get("t")]
        try:
            return bool(ts_) and bool(spans0) and all(any(a_ <= dt.datetime.fromisoformat(x).timestamp() <= b_ for a_, b_ in spans0) for x in ts_)
        except Exception:  # noqa: BLE001
            return False
    pr_run = anch.get("pre_run") or {}; pr_post = anch.get("pre_post") or {}
    untrusted = set()   # 外の控えで確かめられない台帳の前の記録：その notes は、時点が無い理由に使わない（第20回の監査 指摘1）
    for f_ in sorted((anch.get("pre") or {})):
        if ent and f_ not in in_ledger:
            bad0.append(f"台帳の前の取得の記録 {f_} は控え（ANCHOR-PRE）にあるのに、台帳に無い（台帳ができる前の削除）")
        P_, R_ = pr_post.get(f_, set()), pr_run.get(f_, set())
        if len(P_) > 1:
            bad0.append(f"台帳の前の取得の記録 {f_} の保存の後の控え（ANCHOR-PRE）が {len(P_)} 通りある（保存された後の書き換え）"); untrusted.add(f_)
        elif P_ and not P_ <= R_:   # 取得の回の控えが1つも無く、記録の時刻がログを読めない実行の時間の中にあるときだけ判定不能（第19回・第20回の監査）
            sp_ = not R_ and rec_in_spans(f_); untrusted.add(f_)
            (cant if sp_ else bad0).append(f"台帳の前の取得の記録 {f_} の保存の後の控え（ANCHOR-PRE）の値が、どの取得の回の控えにも無い（保存された後の書き換え）" + ("。ただし記録の時刻がログを読めない実行の時間の中なので判定できない" if sp_ else ""))
    for e in ent or []:
        if e.get("type") != "fetchlog" or e.get("file") not in (anch.get("pre") or {}):
            continue
        f_ = e["file"]; P_, R_ = pr_post.get(f_, set()), pr_run.get(f_, set())
        if P_ and e.get("sha256") not in P_:   # 保存された記録（控えあり）と、台帳の行（台帳の前の行でも、番号を使い回した後の行でも）が合わない（第17回の監査 問題4）
            bad0.append(f"台帳の前の取得の記録 {f_} の保存の後の控え（ANCHOR-PRE）と、同じ番号の台帳の行のハッシュが合わない（台帳ができる前の削除・書き換え）"); untrusted.add(f_)
        elif not P_ and e.get("before_ledger") and e.get("sha256") not in R_:
            bad0.append(f"台帳の前の取得の記録 {f_} が、取得の回の控え（ANCHOR-PRE）のどれとも合わない（台帳ができる前の書き換え）"); untrusted.add(f_)
    for e in ent or []:   # 控えが1つも無い台帳の前の記録：本物なら、書いた回のログに src=run の控えが必ず出る。ログを読めない実行の時間の中の記録だけ判定不能、ほかは足された記録として異常（第20回の監査 指摘1）
        if e.get("type") == "fetchlog" and e.get("before_ledger") and not (anch.get("pre") or {}).get(e.get("file")):
            untrusted.add(e.get("file"))
            if rec_in_spans(e.get("file")):
                cant.append(f"台帳の前の取得の記録 {e.get('file')} は外の控え（ANCHOR-PRE）が無い（記録の時刻がログを読めない実行の時間の中）：台帳ができる前の書き換え・追加は判定できない")
            else:
                bad0.append(f"台帳の前の取得の記録 {e.get('file')} は外の控え（ANCHOR-PRE）が無い：書いた回のログに控えが無い記録（台帳ができる前に足された記録）")
    anch = {**anch, "untrusted_pre": untrusted}
    if any(e.get("file") for e in pages) and R is None:
        cant.append("元データのフォルダが無い：元データの書き換え・削除は判定できない")
    bad = prerace.verify(D, R, date, anch, check_raw=R is not None)
    out(f"外の控え: 台帳 {len(anch['anchors'])}個、予定 {len(anch['schedules'])}個、予測時点の記録 {len(anch['snap'])}個  元データの照合: {'実施' if R else '未実施'}")
    frozen = [rid for rid, p in D.read(f"pred/{date}.json", {"races": {}})["races"].items() if "paper" in p]
    bad2 = snapshot.verify(D, date, expect_rids=frozen) + prerace.verify_snap_anchors(D, date, anch["snap"])
    ch = D.read(f"snap/{date}/chain.json", None)
    if ch and ch.get("entries") and not anch["snap"]:
        cant.append("予測時点の記録の控え（ANCHOR-SNAP の行）が無い：末尾の削除・計算し直しは判定できない")
    out(f"予測時点の記録：固定 {len(frozen)}レース、記録 {len((ch or {}).get('entries', []))}件")
    bad3, info3 = coverage_check(D, O, R, date, live, exl, ent or [], cant, anch)
    kc = [x for b_ in bad3 if isinstance(b_, tuple) for x in b_[1]]; bad3 = [b_ for b_ in bad3 if not isinstance(b_, tuple)]
    if kc:   # 強制終了された追加の起動の書きかけ：その起動の取得の記録のファイル（中の時刻がすべてその起動の分の中）と、その記録の成功の数までの「台帳に無い元データ」だけを判定不能に回す
        names = {nm for nm, _, _ in kc}; n_ok = sum(k for _, k, _ in kc); moved = []
        sigs = [x for _, _, sg in kc for x in sg]
        def orphans_match():
            """台帳に無い元データの1つ1つが、書きかけの記録の成功の1回（ページの種類とバイト数）に対応し、名前のハッシュが中身と合うか（第6回指示書 第3項「書きかけの上限の偽装」）"""
            if R is None: return False
            import hashlib as _h
            known = {e.get("file") for e in ent or [] if e.get("type") == "page" and e.get("file")}
            d_ = R.data / "enc" / "raw" / date
            files = [f"raw/{date}/{f.name}" for f in sorted(d_.glob("*.json"))] if d_.exists() else []
            left = list(sigs)
            for rel in files:
                if rel in known: continue
                try:
                    raw = prerace.read_raw(R, rel)
                except Exception:  # noqa: BLE001
                    return False
                stem = rel.rsplit("/", 1)[-1][:-5]; sha16, _, kind = stem.partition("_")
                if raw is None or _h.sha256(raw).hexdigest()[:16] != sha16 or (kind, len(raw)) not in left: return False
                left.remove((kind, len(raw)))
            return True
        for m in list(bad):
            if "記録の追加" in m and any(nm in m for nm in names):
                moved.append(m)
            elif "台帳に無い元データ" in m:
                import re as _re
                k = int((_re.search(r"台帳に無い元データが (\d+) 個", m) or [0, 0])[1])
                if 0 < k <= n_ok and orphans_match(): moved.append(m)
            elif "取得の記録の成功" in m and "台帳のページ" in m:   # 書きかけの記録ファイルの成功の分だけ多い場合に限る
                import re as _re
                g = _re.search(r"取得の記録の成功 (\d+) 回と、台帳のページ (\d+) 行", m)
                if g and 0 < int(g[1]) - int(g[2]) <= n_ok: moved.append(m)
        bad = [m for m in bad if m not in moved]
        for m in moved: cant.append(m + "（強制終了された追加の起動の書きかけ。改変かどうか判定できない）")
        info3.append(f"強制終了された追加の起動の書きかけ：取得の記録 {len(kc)}ファイル（成功 {n_ok}回）")
    for m in info3: out("  " + m)
    if dupx: bad0.append(f"追加の時点のファイルと、これまでの3連系のファイルに同じ時点がある：{dupx[:5]}")
    if misplaced: bad0.append(f"追加の時点が、予想の読むこれまでの3連系のファイル（odds/live）にある：{misplaced[:5]}")
    allbad = bad0 + bad + bad2 + bad3
    for m in allbad[:30]: out("  食い違い: " + m)
    for m in cant: out("  判定できない: " + m)
    # 判定は3つ：異常（食い違いあり、終了1）／判定不能（照合できない項目あり、終了2）／正常（照合できた範囲で食い違いなし、終了0）。
    # どれもデータの真正性の断定ではない（第5回指示書 第3項）
    if allbad:
        out(f"結果: 異常（食い違い {len(allbad)}件。改変と決める前に、取得の記録の run_error・extra_killed と実行ログを確かめる）"); return 1
    if cant:
        out(f"結果: 判定不能（{len(cant)}件の照合ができなかった）。問題なしとは言えない"); return 2
    out("結果: 正常（照合できた範囲で食い違いなし。改変が無いことの証明ではない）"); return 0


TF_LOWER = (30, 20, 15, 10, 5, 3, 1)   # 単複の時点（daily.TF_MARKS と同じ）
EX_LOWER = (30, 10, 5, 3, 1)           # 3連系のこれまでの時点（追加の時点 15 などは、その下の時点で下限を決める）
MAX_RUN = 300   # 回の始めから受け取りまでの最大の秒数（1回は50秒の目安だが、遅い通信・やり直しを見込んで広めに）


def _read_quiet(D, rel):
    try:
        return D.read(rel, None)
    except Exception:  # noqa: BLE001
        return None


def _norm(x):
    return json.loads(json.dumps(x, ensure_ascii=False, sort_keys=True))


def _unread_spans():
    """動いたのにログを読めない実行の時間（ワークフローが UNREAD_SPANS に「始め/終わり」を空白で並べて渡す）。形の崩れた値は使わない"""
    spans = []
    for sp in (os.environ.get("UNREAD_SPANS") or "").split():
        try:
            a_, b_ = sp.split("/"); spans.append((dt.datetime.fromisoformat(a_.replace("Z", "+00:00")).timestamp(), dt.datetime.fromisoformat(b_.replace("Z", "+00:00")).timestamp()))
        except Exception:  # noqa: BLE001
            pass
    return spans


def coverage_check(D, O, R, date, live, exl, ent, cant, anch=None):
    """予定レースと保存件数の照合、読み取り結果と元データの照合、発走後に受け取ったページの数（第3回指示書 第2項の7・2・3）。
    戻り値：(食い違い, 表示する行)。元データが無いときは照合できない項目を cant に足す"""
    bad, info = [], []
    sched = [rid for rid, _ in (ent[0]["races"] if ent and ent[0].get("type") == "schedule" else [])]
    if not sched:
        return bad, info
    races = live.get("races", {})
    res = D.read(f"results/{date}.json", {"races": {}})["races"]; exd = O.read(f"exotic/{date}.json", {"races": {}})["races"] if O else {}
    prd = O.read(f"pairs/{date}.json", {"races": {}})["races"] if O else {}
    miss_live = [r for r in sched if r not in races]
    done = [r for r in sched if (races.get(r) or {}).get("result")]
    no_res = [r for r in done if r not in res]; no_ex = [r for r in done if not (exd.get(r) or {}).get("n_trio")]; no_pr = [r for r in done if r not in prd]
    not_done = [r for r in sched if r in races and not races[r].get("result")]
    if miss_live: bad.append(f"予定のレースが live に無い：{miss_live[:5]}（{len(miss_live)}レース）")
    if no_res: bad.append(f"結果を取ったことになっているのに、結果のファイルに無い：{no_res[:5]}")
    if no_ex: bad.append(f"結果を取ったことになっているのに、確定の3連系オッズが無い・空：{no_ex[:5]}")
    if no_pr: bad.append(f"結果を取ったことになっているのに、確定の枠連〜馬単オッズが無い：{no_pr[:5]}")
    extra = [r for r in res if r not in sched]
    if extra: bad.append(f"予定に無いレースの結果がある：{extra[:5]}")
    info.append(f"予定 {len(sched)}レース：結果あり {len(done)}、結果がまだ {len(not_done)}")
    # 結果のレースの名前・場・レースID（付け替えの検出。第9回の監査 D3c）
    for rid, x in res.items():
        r = races.get(rid) or {}
        for k in ("id", "jcd", "venue", "kai", "day", "rno"):
            if k in r and k in x and x[k] != r[k]:
                bad.append(f"{rid} 結果の {k} が予定のレース（live）と違う：{r[k]} → {x[k]}")
        if x.get("id") not in (None, rid) or (x.get("jcd") and rid.split("-")[1] != x["jcd"]):
            bad.append(f"{rid} 結果のレースIDが合わない：{x.get('id')}・{x.get('jcd')}")
    if not_done: cant.append(f"結果を取っていないレースが {len(not_done)} ある（取得の途中なら当然。終わった日なら取り損ね）")
    # 発走後に受け取ったページの数（中身はこれまでどおり保存されている。研究で使うときは外す）
    ap_tf = sum(1 for r in races.values() for v in (r.get("tf") or {}).values() if v and v.get("after_post"))
    ap_ex = sum(1 for v in (exl or {}).get("races", {}).values() for x in v.values() if x and x.get("after_post"))
    info.append(f"発走予定時刻より後に受け取ったページで保存された時点（印つき）：単複 {ap_tf}、3連系 {ap_ex}")
    # 読み取り結果と元データの照合：保存された各時点の値を、その時刻に取った元のページから読み直して比べる
    if R is None:
        cant.append("元データが無いので、保存された値と元のページの照合はできない")
        return bad, info
    allpages = [e for e in ent if e.get("type") == "page"]
    pages = [e for e in allpages if e.get("file")]
    by, nofile = {}, {}
    for e in pages: by.setdefault((e.get("rid"), e["kind"]), []).append(e)
    for e in allpages:
        if not e.get("file"): nofile.setdefault((e.get("rid"), e["kind"]), []).append(e)
    t = lambda s: dt.datetime.fromisoformat(s)
    day0 = dt.datetime.strptime(date, "%Y%m%d").replace(tzinfo=prerace.JST)
    sched_post = {rid: p for rid, p in (ent[0]["races"] if ent and ent[0].get("type") == "schedule" else [])}

    def posts(rid, r):   # 発走予定時刻：予定の一覧（台帳の最初の行）の値。取得のコードは live の発走予定時刻を書き換えないので、違えば食い違い（下）
        x = sched_post.get(rid) or r.get("post")
        return {dt.datetime.strptime(date + x, "%Y%m%d%H:%M").replace(tzinfo=prerace.JST)} if x else set()
    for rid, r in races.items():
        if rid in sched_post and r.get("post") != sched_post[rid]:
            bad.append(f"{rid} 発走予定時刻が予定の一覧（台帳の最初の行）と違う：{sched_post[rid]} → {r.get('post')}")

    def stamp_bad(rid, r, m, v, what):
        """時点の名前・取得時刻・残り分数の整合（第7回の監査 問題B）。食い違いの文言、または None"""
        if not str(m).isdigit():
            if m != "前日": return f"{rid} {what} 「{m}」：知らない時点の名前"
            if t(v["at"]) >= day0: return f"{rid} {what} 前日：取得時刻が開催日の前ではない"
            # 前日の取得は、残り分数と取得時刻を同じ時刻から作る（daily._preview_odds）。0.1分に丸めた分の余裕だけ許す
            mins = v.get("mins"); ps = posts(rid, r)
            if not isinstance(mins, (int, float)) or not ps or not any(abs((pt - t(v["at"])).total_seconds() - mins * 60) <= 10 for pt in ps):
                return f"{rid} {what} 前日：取得時刻・残り分数・発走予定時刻が合わない"
            return None
        mins = v.get("mins")
        # 時点の名前は、残り分数以上の時点のうち最も小さいもの。だから残り分数は「1つ下の時点」より大きく、名前以下（0.1分に丸めた分の余裕）
        low = max([x for x in (TF_LOWER if what == "単複" else EX_LOWER) if x < int(m)], default=0)
        if not isinstance(mins, (int, float)) or mins > int(m) + 0.05 or mins <= low - 0.05 or mins < 0:
            return f"{rid} {what} {m}分前：残り分数（{mins}）が時点の名前と合わない"
        # mins は回の始めの残り分数、at は受け取った時刻。at は回の始め〜数分後のどこか
        d = [(pt - t(v["at"])).total_seconds() - mins * 60 for pt in posts(rid, r)]
        if not d or not any(-MAX_RUN <= x <= 10 for x in d):
            return f"{rid} {what} {m}分前：取得時刻・残り分数・発走予定時刻が合わない"
        return None
    # 台帳が記録していた時間の範囲（この外の時点は、台帳に元のページが無くて当然：前日の取得、開催中に設定を切った後・入れる前など）
    lo = min((t(e["t"]) for e in pages), default=None); hi = max((t(e["done"]) for e in pages if e.get("done")), default=None)
    n_ok = n_ng = n_none = n_out = n_nolink = 0
    used_tf, used_ex = {}, {}   # 元のページ → それを使った時点（同じページを2つの時点に使っていれば写した改変）
    late = []   # 台帳の記録が終わった後の時点（開催中に設定を切った日など）。照合できないので「判定できない」に数える

    def outside(at):
        return lo is None or at < lo - dt.timedelta(seconds=5) or at > hi + dt.timedelta(seconds=5)
    for rid, r in races.items():
        pp = sched_post.get(rid) or r.get("post")   # 発走後の印も予定の一覧の発走予定時刻で照合する
        post = dt.datetime.strptime(date + pp, "%Y%m%d%H:%M").replace(tzinfo=prerace.JST) if pp else None
        for m, v in (r.get("tf") or {}).items():
            if not v: continue
            sb = stamp_bad(rid, r, m, v, "単複")
            if sb: bad.append(sb); continue
            if not str(m).isdigit(): n_out += 1; continue      # 前日の取得は台帳の対象外
            at = t(v["at"])
            # その時点のページ：受け取った時刻が at の5秒前〜1秒後のもの（at は受け取った直後の時刻を秒に切り捨てた値）
            cand = [e for e in by.get((rid, "pw151ou"), []) if e.get("done") and at - dt.timedelta(seconds=5) <= t(e["done"]) <= at + dt.timedelta(seconds=1)]
            if not cand:
                if [e for e in nofile.get((rid, "pw151ou"), []) if e.get("done") and at - dt.timedelta(seconds=5) <= t(e["done"]) <= at + dt.timedelta(seconds=1)]:
                    cant.append(f"{rid} 単複 {m}分前：台帳にはあるが、元データの書き込みに失敗したページ"); continue
                if outside(at):
                    n_out += 1
                    if hi is not None and at > hi: late.append(f"{rid} 単複 {m}分前")
                else: n_none += 1; bad.append(f"{rid} 単複 {m}分前：その時刻の元のページが台帳に無い（台帳の保存の失敗・ページの削除）")
                continue
            e = max(cand, key=lambda x: x["done"])
            if e["sha256"] + e["t"] in used_tf: bad.append(f"{rid} 単複 {m}分前：同じ元のページが別の時点（{used_tf[e['sha256'] + e['t']]}）にも使われている"); continue
            used_tf[e["sha256"] + e["t"]] = f"{rid} {m}分前"
            if post and "after_post" not in v: bad.append(f"{rid} 単複 {m}分前：発走後の印（after_post）の鍵が無い")
            raw = prerace.read_raw(R, e["file"])
            got = _norm({str(k): x for k, x in jra.parse_odds_tf(raw.decode("cp932", errors="replace")).items()})
            if got != _norm(v.get("odds")): n_ng += 1; bad.append(f"{rid} 単複 {m}分前：保存された値が元のページと合わない")
            else: n_ok += 1
            if post and "after_post" in v and bool(v["after_post"]) != (t(e["done"]) >= post):
                bad.append(f"{rid} 単複 {m}分前：発走後の印が元のページの受け取り時刻と合わない")
    for rid, v in (exl or {}).get("races", {}).items():
        r = races.get(rid) or {}
        pp = sched_post.get(rid) or r.get("post")   # 発走後の印も予定の一覧の発走予定時刻で照合する
        post = dt.datetime.strptime(date + pp, "%Y%m%d%H:%M").replace(tzinfo=prerace.JST) if pp else None
        for m, x in v.items():
            if not x: continue
            sb = stamp_bad(rid, r, m, x, "3連系")
            if sb: bad.append(sb); continue
            f = x.get("fetched")
            if not str(m).isdigit(): n_out += 1; continue
            empty = x.get("trio") == odds_codec.pack(x["nos"], {}, False) and x.get("tri") == odds_codec.pack(x["nos"], {}, True)
            if f is not None and not f.get("first") and f.get("pages") == 0 and empty:
                n_nolink += 1; continue                         # 3連系・2連系へのリンクが1つも無く、空で保存された（これまでの動き）
            if not f or not f.get("first"):
                if not outside(t(x["at"])): n_none += 1; bad.append(f"{rid} 3連系 {m}分前：取った時刻の記録が無い")
                else:
                    n_out += 1
                    if hi is not None and t(x["at"]) > hi: late.append(f"{rid} 3連系 {m}分前")
                continue
            for kind, key, ordered, parse in (("pw157ou", "trio", False, jra.parse_odds_trio), ("pw158ou", "tri", True, jra.parse_odds_trifecta)):
                cand = [e for e in by.get((rid, kind), []) if f["first"] <= e["t"] <= f["last"]]
                if not cand and x[key] == odds_codec.pack(x["nos"], {}, ordered):
                    continue                                    # リンクが無く、空で保存された（これまでの動き）
                if not cand and [e for e in nofile.get((rid, kind), []) if f["first"] <= e["t"] <= f["last"]]:
                    cant.append(f"{rid} 3連系 {m}分前 {key}：台帳にはあるが、元データの書き込みに失敗したページ"); continue
                if len(cand) != 1: n_none += 1; bad.append(f"{rid} 3連系 {m}分前 {key}：元のページが台帳に {len(cand)} 個"); continue
                kx = cand[0]["sha256"] + cand[0]["t"]
                if kx in used_ex: bad.append(f"{rid} 3連系 {m}分前 {key}：同じ元のページが別の時点（{used_ex[kx]}）にも使われている"); continue
                used_ex[kx] = f"{rid} {m}分前"
                raw = prerace.read_raw(R, cand[0]["file"]); got = odds_codec.pack(x["nos"], parse(raw.decode("cp932", errors="replace")), ordered)
                if got != x[key]: n_ng += 1; bad.append(f"{rid} 3連系 {m}分前 {key}：保存された値が元のページと合わない")
                else: n_ok += 1
            if post and "after_post" not in x: bad.append(f"{rid} 3連系 {m}分前：発走後の印（after_post）の鍵が無い")
            grp = [t(e["done"]) for e in pages if e.get("rid") == rid and e["kind"] in ("pw153ou", "pw154ou", "pw155ou", "pw156ou", "pw157ou", "pw158ou") and f["first"] <= e["t"] <= f["last"] and e.get("done")]
            if post and grp and "after_post" in x and bool(x["after_post"]) != (max(grp) >= post):
                bad.append(f"{rid} 3連系 {m}分前：発走後の印が元のページの受け取り時刻と合わない")
    if late:
        cant.append(f"台帳の記録が終わった後に保存された時点が {len(late)} ある（開催中に設定を切った日なら当然。そうでなければ改変を疑う）：{late[:5]}")
    # 時点の削除（第9回の監査 V3〜V5）：台帳にある発走前の単複・3連複のページが、どの時点にも使われていなければ食い違い。
    # 使われ方：単複のページは、その回の単複の時点（at が受信の直後）か追加の時点（別の起動）。3連系だけが期限の回は、前の回の取得の失敗の後にしか無いので記録がある。
    #   3連複のページは、3連系の時点の fetched の範囲内。
    # 取れなかった記録（failed がそのレースに90秒以内）、発走予定以後のページ（結果の段・発走をまたぐ取得）は除く
    # 除外・判定不能の根拠に使う記録は、台帳にハッシュがある取得の記録のファイルのものだけ（台帳に無いファイルの記録は、足された改変でありうる。第13回の監査 A）
    listed = {e["file"] for e in ent if e.get("type") == "fetchlog"}
    untr = (anch or {}).get("untrusted_pre") or set()   # 外の控えで確かめられない台帳の前の記録の notes は使わない（第20回の監査 指摘1）
    fl_notes = [n for f in prerace._chunks(D, "fetchlog", date) if f.name in listed and f.name not in untr for n in (_read_quiet(D, f"fetchlog/{date}/{f.name}") or {}).get("notes", [])]
    unlisted = [f.name for f in prerace._chunks(D, "fetchlog", date) if f.name not in listed]
    # 取得の記録の書き直しに失敗した回：書き直しで足すはずだった記録（原因）は台帳の行に入っている（台帳で守られる）
    for e in ent:
        if e.get("type") == "fetchlog" and e.get("rewrite_failed"):
            fl_notes += [n for n in e.get("notes_not_written") or [] if isinstance(n, dict)]
            print(f"  参考: 取得の記録 {e.get('file')} の書き直しに失敗した回がある（{e.get('rewrite_failed')}）。原因の記録 {len(e.get('notes_not_written') or [])} 件は台帳の行に残っている")
    n_rwf = sum(1 for n in fl_notes if n.get("type") == "raw_write_failed")
    if n_rwf: info.append(f"元データの書き込みの失敗 {n_rwf} 回（そのページは台帳にハッシュだけ残り、元データは無い）")
    # 想定外の例外で終わった回：記録（run_error・「追加の時点（想定外）」の failed）にあるレースの、その記録の前120秒のページだけを除く（第11回の監査：レースを問わず除くと削除を隠せる）
    # 想定外の例外・中断で終わった回（run_error）：その回でページを取ったレース（rids）の、その回の始め〜記録の時刻のページだけを除く（第12回の監査 問題1）。
    # 「追加の時点（想定外）」の failed は、そのレースの前120秒。
    errs = []
    for n in fl_notes:
        if not n.get("t"): continue
        if n.get("type") == "run_error":
            rs = set(n.get("rids") or ([n["rid"]] if n.get("rid") else []))
            lo_ = t(n["start"]) if n.get("start") else t(n["t"]) - dt.timedelta(seconds=120)
            errs.append((rs, lo_, t(n["t"])))
        elif n.get("type") == "failed" and "想定外" in str(n.get("what")) and n.get("rid"):
            errs.append(({n["rid"]}, t(n["t"]) - dt.timedelta(seconds=120), t(n["t"])))
    def noted(rid, when):
        return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes if n.get("t"))
                or any(rid in rs and lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs))
    # 強制終了された追加の起動（次の起動が記録した extra_killed、または残った「実行中」の印）：その起動自身の回のページ（台帳でページの後に続く取得の記録の行が extra_only で run_start が始めと同じ）は「判定できない」。始めからその分の境目までの幅は、台帳に無い記録ファイル（書きかけ）の見分けにだけ使う
    # 強制終了の起動として使うのは、実行ログに始めの控え（ANCHOR-EXTRA）があり、終わりの控え（ANCHOR-EXTRA-DONE）が無い始めだけ
    # （印も記録も偽れる：第17回の監査。正常に終わった本物の起動の始めを使い回させない：第18回の監査 指摘1）
    anchored = set(); done_ = set()
    for x in (anch or {}).get("extra") or ():
        try: anchored.add(t(x).timestamp())
        except Exception: pass  # noqa: E701
    for x in (anch or {}).get("extra_done") or ():
        try: done_.add(t(x).timestamp())
        except Exception: pass  # noqa: E701
    anchored -= done_
    # その日の実行ログが欠けている（読めない・取り消された実行がある）ときは、控えの無い記録も使い、判定不能の理由に出す（本物の強制終了を誤報にしない。第18回の監査 指摘3）
    # 欠けとして扱うのは、動いたのにログを読めない実行（UNREAD_SPANS：その実行の始め/終わり）の時間の中の始めだけ（取り消されて一度も動いていない実行は数えない。第19回の監査 指摘1）
    spans = _unread_spans()
    def ok_start(x, note=False):
        try:
            ts_ = t(x).timestamp()
        except Exception:
            return False
        return ts_ in anchored or (note and ts_ not in done_ and any(a_ <= ts_ <= b_ for a_, b_ in spans))
    kn = [n for n in fl_notes if n.get("type") == "extra_killed" and n.get("start")]
    kills = [t(n["start"]) for n in kn if ok_start(n["start"], True)]
    nog = [n for n in kn if ok_start(n["start"], True) and not ok_start(n["start"])]
    if nog:
        cant.append(f"強制終了の記録 {len(nog)} 件は、ログを読めない実行の時間の中の始めなので、控え（ANCHOR-EXTRA）が無くても使った（実行ログが欠けた日）：その起動の分の時点は判定できない")
    if len(kills) < len(kn):
        info.append(f"強制終了の記録 {len(kn) - len(kills)} 件は、実行ログの控え（始めの ANCHOR-EXTRA が無い、または終わりの ANCHOR-EXTRA-DONE がある）に合わないので使わない（偽造か、ログの欠け）")
    try:   # 残った「実行中」の印（その日の最後の追加の起動が強制終了された場合）。印は台帳で守られないので、その起動の分のページにだけ使う
        mk = D.read(f"extra_running/{date}.json", None)
        # 印には、まだ記録に残せていない起動の始めが入る（強制終了が続いた場合）。印は台帳で守られないので、使うのは
        # 「記録を台帳に書けた最後の追加の起動（台帳の extra_only の行の run_start）」以後に始まった起動だけ、新しい方から5つまで（偽の印でその日の削除を判定不能に下げさせない。第16回の監査 問題1）
        rs_ = [t(e["run_start"]).timestamp() for e in ent if e.get("type") == "fetchlog" and e.get("extra_only") and e.get("run_start")]
        last_run = max(rs_) if rs_ else None
        for x in (mk or {}).get("starts") or ([mk["start"]] if (mk or {}).get("start") else []):
            if isinstance(x, str) and ok_start(x) and (last_run is None or t(x).timestamp() >= last_run):   # 時刻で比べる（文字列では比べない）
                kills.append(t(x))
    except Exception:  # noqa: BLE001
        pass
    # 台帳に無い取得の記録のファイルのうち、中の時刻がすべて強制終了の起動の分に入るものだけを「書き込みの途中で止まった」とみなす
    # 強制終了の起動の幅は、その起動の始めから、その分の境目まで（ワークフローは境目の2秒前に止める。次の分の本体の回のページは入れない。第18回の監査 指摘1）
    def _edge(k): return dt.datetime.fromtimestamp((int(k.timestamp()) // 60 + 1) * 60, prerace.JST)   # 時差の書き方に依らず、エポック秒で分の境目を求める（第19回の監査 指摘5）
    def in_kill(ts): return any(k <= t(ts) < _edge(k) for k in kills)
    kill_chunks = []
    for nm in unlisted:
        c = _read_quiet(D, f"fetchlog/{date}/{nm}") or {}
        ts = [e.get("t") for e in c.get("events", []) if e.get("t")] + [n.get("t") for n in c.get("notes", []) if n.get("t")]
        if ts and all(in_kill(x) for x in ts):
            oks = [e for e in c.get("events", []) if e.get("ok")]
            kill_chunks.append((nm, len(oks), [(prerace.kind_of(e.get("cname") or ""), e.get("bytes")) for e in oks]))
    # 台帳のページを、その後に続く取得の記録の行（その回）に結びつける。強制終了の起動のページとみなすのは、その起動自身の回（extra_only・run_start が始めと同じ）のページだけ
    # （本体の回のページは、どの強制終了でも判定不能に回さない。第20回の監査 指摘3）
    kill_ts = {k.timestamp() for k in kills}; run_of = {}; buf_ = []
    for e_ in ent:
        if e_.get("type") == "page":
            buf_.append(e_.get("i"))
        elif e_.get("type") == "fetchlog":
            rs_ = None
            if e_.get("extra_only") and e_.get("run_start"):
                try: rs_ = t(e_["run_start"]).timestamp()
                except Exception: rs_ = None  # noqa: E701
            for i_ in buf_: run_of[i_] = rs_
            buf_ = []
    def killed(e_):
        return run_of.get(e_.get("i")) in kill_ts
    tf_at = {}; ex_at = {}; ex_span = {}
    for rid, r in races.items():
        tf_at[rid] = [t(v["at"]) for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]
    for rid, v in (exl or {}).get("races", {}).items():
        ex_at[rid] = [t(x["at"]) for m, x in v.items() if x and str(m).isdigit() and int(m) not in EX_LOWER]   # 追加の時点（別の起動で単複のページを取り直す）だけ
        ex_span[rid] = [(x["fetched"]["first"], x["fetched"]["last"]) for m, x in v.items() if x and str(m).isdigit() and (x.get("fetched") or {}).get("first")]
    n_unused = 0
    for (rid, kind), es in by.items():
        if kind not in ("pw151ou", "pw157ou") or rid not in races: continue
        pp = sched_post.get(rid) or races[rid].get("post")
        if not pp: continue
        post_ = dt.datetime.strptime(date + pp, "%Y%m%d%H:%M").replace(tzinfo=prerace.JST)
        for e in es:
            dn = t(e["done"]) if e.get("done") else None
            if dn is None or dn >= post_: continue
            if kind == "pw151ou":
                used = any(dn - dt.timedelta(seconds=1) <= a <= dn + dt.timedelta(seconds=1) for a in tf_at.get(rid, []) + ex_at.get(rid, []))
            else:
                used = any(f <= e["t"] <= l for f, l in ex_span.get(rid, []))
            if not used and not noted(rid, dn) and killed(e):
                cant.append(f"{rid} {'単複' if kind == 'pw151ou' else '3連複'}：強制終了された追加の起動のページ（{e['t'][11:19]}）が時点に使われていない（書き込みの途中で止まったため。改変かどうか判定できない）")
            elif not used and not noted(rid, dn):
                n_unused += 1; bad.append(f"{rid} {'単複' if kind == 'pw151ou' else '3連複'}：台帳にある発走前のページ（{e['t'][11:19]}）が、どの時点にも使われていない（時点の削除。ただし、その分の実行ログに「追加の時点を打ち切り」があれば、書き込みの途中で打ち切られた可能性が先）")
    # 結果の中身（着順・馬・払戻など）を、結果のページ（元データ）から読み直して照合する
    for rid, x in res.items():
        sd = [e for e in by.get((rid, "pw01sde"), []) if e.get("done")]
        if not sd:
            if [e for e in nofile.get((rid, "pw01sde"), [])]: cant.append(f"{rid} 結果：元データの書き込みに失敗したページ")
            else: cant.append(f"{rid} 結果：元のページが台帳に無い（設定を切った後に取った結果なら当然。そうでなければ削除を疑う）")
            continue
        e = max(sd, key=lambda y: y["done"]); got = jra.parse_result(prerace.read_raw(R, e["file"]).decode("cp932", errors="replace"))
        diff = [k for k, v in got.items() if k not in ("id", "jcd", "venue", "kai", "day", "date", "rno") and _norm(x.get(k)) != _norm(v)]
        if diff: n_ng += 1; bad.append(f"{rid} 結果：保存された値が元のページと合わない（{', '.join(diff[:4])}）")
        else: n_ok += 1
        # 確定の単複オッズ（odds_final）：結果の段で取った単複のページ（結果のページの後の最初の単複のページ）から読み直す（第10回の監査 R3）
        tfp = [y for y in by.get((rid, "pw151ou"), []) if y.get("done") and y["t"] >= e["t"]]
        if tfp:
            y = min(tfp, key=lambda z: z["t"]); fin = _norm({str(k): v for k, v in jra.parse_odds_tf(prerace.read_raw(R, y["file"]).decode("cp932", errors="replace")).items()} or None)
            if fin != _norm(x.get("odds_final")): n_ng += 1; bad.append(f"{rid} 確定の単複オッズ：保存された値が元のページと合わない")
            else: n_ok += 1
    info.append(f"保存された値と元のページの照合：一致 {n_ok}、不一致 {n_ng}、元のページが見つからない {n_none}、3連系へのリンクが無く空 {n_nolink}、台帳の記録の範囲の外（前日・設定を切った後など。照合の対象外）{n_out}")
    bad.append(("__kills__", kill_chunks))   # main で、台帳との照合の食い違いのうち、強制終了の起動のものだけを「判定できない」に回すのに使う
    return bad, info


if __name__ == "__main__":
    try:
        rc = main(sys.argv)
    except Exception as e:  # noqa: BLE001  形の崩れた記録などで途中で止まった：照合を終えていないので、異常として扱う（判定不能にすると改変を下げる道になる。第14回の監査 問題2）
        print(f"結果: 異常（確認の道具が途中で止まった：{type(e).__name__}: {e}。記録の形が崩れている＝改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 1
    sys.exit(rc)
