# 検出できなかった変異（第12回の監査、対象 1c90b97e）

架空のデータ・偽のサイトでの監査用。変異は /tmp/audit17/work/a17/t17_mut.py の MUT（対象の写しを1か所だけ書き換える）。
テスト：fast＝test_prerace_check.py・test_prerace_extra.py・test_prerace_points.py・test_prerace_timing.py・test_save_shell.sh・test_predict_extra.py・test_snapshot.py、
full＝test_prerace.py（fast で見逃したものだけ）。テストの本文は変えない（test_prerace.py・test_prerace_extra.py に鍵の計算を1回にする細工だけを足す。第7〜11回と同じ）。
出力：/tmp/audit17/work/a17/out/mut_fast.out・mut_fast2.out・mut_full*.out。

作った変異 24個：今回の変更を外す・壊す P1〜P14、指示書の重大な不具合8種の代表 D1〜D8（D5 は D5b）、第11回の見逃しのうち関係する N14・D8f。
検出 14（P2・P4・P5・P6・P10・P11・D1・D2・D3・D4・D5b・D6 は fast、D7・D8 は fast で見逃し full で検出）、**見逃し 10**（下の表。P13 は影響が小さい）。
※第11回の見逃しのうち今回の差分に関係しないもの（N4・N5・N8・N10・X2・X4〜X6・X8・X11・X12・D5c・D6f・D6g・K7・K13）は、コードとテストが変わっていないので再実行せず第11回の結果（/tmp/audit17/prior_mutants_undetected.md）を引き継ぐ。N10 は行が変わったので P12 として作り直した。

| 変異 | 種類 | 内容 | fast | full |
|---|---|---|---|---|
| P1 | 今回の変更の戻し | 確認の道具の除外をレースを問わず前120秒に | 見逃し | 見逃し |
| P3 | 今回の変更の戻し | SystemExit（終了3）も run_error に記録 | 見逃し | 見逃し |
| P7 | 今回の変更を壊す | 台帳にある記録ファイルが無い（削除）を見ない | 見逃し | 見逃し |
| P8 | 今回の変更を壊す | 対象外の範囲を最後の fetchlog 行まで（ほぼ等価） | 見逃し | 見逃し |
| P9 | 今回の変更の戻し | ワークフローの ANCHOR を設定なしでも出す | 見逃し | 見逃し |
| P12 | 今回の変更を壊す | レースつきの除外の幅を±2時間に | 見逃し | 見逃し |
| P13 | 今回の変更を壊す | 台帳の fetchlog 行に saved を残さない | 見逃し | 見逃し |
| P14 | 今回の変更を壊す | 読めない記録ファイルを食い違いにしない | 見逃し | 見逃し |
| N14 | 第11回の見逃し | 確定の単複オッズの照合を頭数だけに | 見逃し | （第11回で見逃し） |
| D8f | 第11回の見逃し・8種（通信障害の欠損） | 追加の時点の missed を記録しない | 見逃し | （第11回で見逃し） |

## P1：戻し：確認の道具の除外をレースを問わず前120秒に

今回の修正（レースつきの除外）を元に戻す。fast 7本・test_prerace.py とも見逃し。ERR2 が例外の場面を実際には起こしていない（記録0件）ため。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -256,7 +256,7 @@
     errs = [(n.get("rid"), t(n["t"])) for n in fl_notes if n.get("t") and n.get("rid") and (n.get("type") == "run_error" or (n.get("type") == "failed" and "想定外" in str(n.get("what"))))]
     def noted(rid, when):
         return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes if n.get("t"))
-                or any(er == rid and 0 <= (x - when).total_seconds() <= 120 for er, x in errs))
+                or any(0 <= (x - when).total_seconds() <= 120 for er, x in errs))
     tf_at = {}; ex_at = {}; ex_span = {}
     for rid, r in races.items():
         tf_at[rid] = [t(v["at"]) for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]
```

## P3：戻し：SystemExit（終了3）も run_error に記録する

今回の修正（SystemExit を記録しない）を元に戻す。fast・full とも見逃し。ERR2 の「終了3の回」が実際には起きていない（ERR2 の日の run_error・failed の記録が0件）ため、assert が空振りする。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -174,7 +174,7 @@
     ctx = {"notes": []}
     try:
         _run(ctx)
-    except Exception as e:
+    except BaseException as e:
         # 想定外の例外：その回のそのレースで取ったページが時点に使われていないのは改変ではないと分かるよう、レースIDつきで記録に残す（第10回の監査 問題1）。
         # JRA に届かない回（sys.exit(3)）は SystemExit なので記録しない（ページを1つも取れていない。第11回の監査）
         if CFG.get("prerace"):
```

## P7：照合：台帳にある取得の記録のファイルが無い（削除）を見ない

記録ファイルの削除の判定を外す。fast・full とも見逃し。TM25 の期待する文字「記録の削除」が成功回数の食い違いの文（…・記録の削除）にも入っているため、別の照合で合格してしまう。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -263,7 +263,7 @@
                 bad.append(f"取得の記録 {f.name} が台帳に無い（記録の追加）")
         have = {f.name for f in _chunks(D, "fetchlog", date)}
         for nm in fls:
-            if nm not in have: bad.append(f"台帳にある取得の記録 {nm} が無い（記録の削除）")
+            if False: bad.append(f"台帳にある取得の記録 {nm} が無い（記録の削除）")
     fl = read_fetchlog(D, date, unread2 := []); n_ok = sum(1 for e in fl["events"] if e.get("ok")); n_pg = sum(1 for e in ent if e.get("type") == "page")
     if n_ok != n_pg:
         bad.append(f"取得の記録の成功 {n_ok} 回と、台帳のページ {n_pg} 行が合わない（保存の失敗で抜けた回・予定が読める前に取れたページ・記録の削除）")
```

## P8：照合：最初の fetchlog 行より前のファイルの扱いを、全ファイルの対象外に広げる（追加を見ない範囲を最後の行まで）

対象外の範囲を最後の fetchlog 行まで広げる。fast・full とも見逃し。ふだんの日は番号が連続するのでほぼ等価だが、台帳の保存に失敗した日の取り残しの記録ファイルを守らなくなる（境目の判定を試すテストが無い）。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -250,7 +250,7 @@
     # 取得の記録のファイルと、台帳にあるそのハッシュの照合（台帳ができる前の記録＝最初の行より前の番号のファイルは対象外）
     fls = {e["file"]: e["sha256"] for e in ent if e.get("type") == "fetchlog"}
     if fls:
-        first = min(fls)
+        first = max(fls)
         for f in _chunks(D, "fetchlog", date):
             if f.name in fls:
                 try:
```

## P9：戻し：ワークフローの ANCHOR を設定なしでも出す

ワークフローの ANCHOR を設定なしでも出す（第11回の問題6に戻す）。fast（save_shell を含む）・full とも見逃し（full の1回目は FileNotFoundError（timing.jsonl）で落ちたが、アサーションではなく、もう1回で見逃し。基準 M0 も同じ条件で合格。1回目は環境の揺れと判断＝推測）。save_shell は ANCHOR の行を見ない。

```diff
--- a/.github/workflows/daily.yml
+++ b/.github/workflows/daily.yml
@@ -66,7 +66,7 @@
               b=$(git -C $d branch --show-current)
               for i in 1 2 3 4; do
                 # data の保存が成功したら、その状態の台帳・予測時点の記録の行数と先頭ハッシュを実行ログに控える（中身は出さない）
-                git -C $d push -q -u origin "$b" && { [ "$d" = data ] && [ -f config/collect.json ] && [ -f scraper/prerace.py ] && python scraper/prerace.py anchor data || true; break; }
+                git -C $d push -q -u origin "$b" && { [ "$d" = data ] && [ -f scraper/prerace.py ] && python scraper/prerace.py anchor data || true; break; }
                 git -C $d rebase --abort 2>/dev/null
                 # ぶつかったら当日の取得（こちら）を優先して重ねる
                 git -C $d pull -q --rebase -X theirs origin "$b" || { git -C $d rebase --abort 2>/dev/null; git -C $d pull -q --no-rebase -X ours origin "$b"; }
```

## P12：確認の道具：レースつきの除外の幅を2時間に

確認の道具のレースつきの除外の幅を±2時間に（第11回 N10 と同じ型）。fast・full とも見逃し。除外が広すぎることを試す場面が無い。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -256,7 +256,7 @@
     errs = [(n.get("rid"), t(n["t"])) for n in fl_notes if n.get("t") and n.get("rid") and (n.get("type") == "run_error" or (n.get("type") == "failed" and "想定外" in str(n.get("what"))))]
     def noted(rid, when):
         return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes if n.get("t"))
-                or any(er == rid and 0 <= (x - when).total_seconds() <= 120 for er, x in errs))
+                or any(er == rid and -7200 <= (x - when).total_seconds() <= 7200 for er, x in errs))
     tf_at = {}; ex_at = {}; ex_span = {}
     for rid, r in races.items():
         tf_at[rid] = [t(v["at"]) for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]
```

## P13：台帳の fetchlog 行の saved を残さない（ハッシュとファイル名だけ）

台帳の fetchlog 行に保存時刻 saved を残さない。fast・full とも見逃し（影響は小さい）。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -183,7 +183,7 @@
     try:
         lg = save_log()
         if lg:   # 取得の記録のファイルのハッシュも台帳に入れる（記録の行を足す・消す改変を台帳の連鎖で見つける。第11回の監査）
-            add({"type": "fetchlog", "file": lg[0], "sha256": hashlib.sha256(_canon(lg[1])).hexdigest(), "saved": now.isoformat(timespec="milliseconds")})
+            add({"type": "fetchlog", "file": lg[0], "sha256": hashlib.sha256(_canon(lg[1])).hexdigest()})
     except Exception as e:  # noqa: BLE001
         err = e
     if new:
```

## P14：照合：読めない取得の記録のファイルを食い違いにしない

読めない（壊れた）取得の記録ファイルを食い違いにしない。fast・full とも見逃し。壊れたファイルを試す場面が無い（read_fetchlog も読めないファイルを黙って飛ばす）。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -257,7 +257,7 @@
                     obj = D.read(f"fetchlog/{date}/{f.name}", None)
                 except Exception:  # noqa: BLE001
                     obj = None
-                if obj is None or hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:
+                if obj is not None and hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:
                     bad.append(f"取得の記録 {f.name} が台帳のハッシュと合わない（記録の書き換え）")
             elif f.name > first:
                 bad.append(f"取得の記録 {f.name} が台帳に無い（記録の追加）")
```

## N14：確認の道具：確定の単複オッズの照合を頭数だけにする（値の書き換え・入れ替えを見逃す）

第11回の見逃し（確定の単複オッズの照合を頭数だけ）。今回も fast で見逃し（full は第11回で見逃し、引き継ぎ）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -293,7 +293,7 @@
         tfp = [y for y in by.get((rid, "pw151ou"), []) if y.get("done") and y["t"] >= e["t"]]
         if tfp:
             y = min(tfp, key=lambda z: z["t"]); fin = _norm({str(k): v for k, v in jra.parse_odds_tf(prerace.read_raw(R, y["file"]).decode("cp932", errors="replace")).items()} or None)
-            if fin != _norm(x.get("odds_final")): n_ng += 1; bad.append(f"{rid} 確定の単複オッズ：保存された値が元のページと合わない")
+            if len(fin or {}) != len(_norm(x.get("odds_final")) or {}): n_ng += 1; bad.append(f"{rid} 確定の単複オッズ：保存された値が元のページと合わない")
             else: n_ok += 1
     info.append(f"保存された値と元のページの照合：一致 {n_ok}、不一致 {n_ng}、元のページが見つからない {n_none}、3連系へのリンクが無く空 {n_nolink}、台帳の記録の範囲の外（前日・設定を切った後など。照合の対象外）{n_out}")
     return bad, info
```

## D8f：通信障害による欠損：追加の時点の期限切れ（missed）を記録しない

第11回の見逃し（指示書8種・通信障害の欠損：追加の時点の missed を記録しない）。今回も fast で見逃し（full は第11回で見逃し、引き継ぎ）。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -123,7 +123,6 @@
         if not due:
             continue
         if nxt and mins2 <= max(nxt):   # これまでの時点の期限に入った：追加の時点は取らず（後から埋めない）、取れなかったことを記録
-            _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=due, mins=round(mins2, 1))
             ex.setdefault("missed", {}).setdefault(rid, []).extend(str(m) for m in due); changed = True
             continue
         if until - time.time() < EXTRA_TIMEOUT:
```
