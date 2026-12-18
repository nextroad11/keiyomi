# 検出できなかった変異（第14回の監査、対象 4f0ebbe0）

架空のデータ・偽のサイトでの監査用。変異は /tmp/audit19/work/a19/t19_mut.py の MUT（開発者の /tmp/audit19/dev_t18_mut.py を写し、作業場所を /tmp/audit19/work に、監査人の新しい変異 V1〜V10 を足したもの。対象の写し /tmp/audit19/work/pr を書き換える）。
テスト：both＝fast（test_prerace_check・test_prerace_points・test_prerace_timing・test_save_shell・test_predict_extra・test_snapshot・test_prerace_extra、最初に落ちたところで止める）→ fast で見逃したら full（test_prerace.py）。テストの本文は変えない（test_prerace.py・test_prerace_extra.py に鍵の計算を1回にする細工だけ。第7〜13回と同じ）。基準 M0（変異なし）は8本すべて合格。
出力：/tmp/audit19/work/a19/out/mut_V.out・mut_R.out・mut_S.out。

当てた変異 27個（M0 を除く）：開発者の見逃し3個（P8r・P14・P14b）の当て直し、開発者が検出と主張した14個の当て直し（D6f・D7・D8・D2・D4・A2m・S14k・P14c・S5・S7・S14・S17・S18・S19）、監査人の新しい変異10個（V1〜V8・V10。V9 は欠番）。
検出 17（当て直し14個すべて＋V5・V6・V8）、**見逃し 10**（下の表）。

| 変異 | 種類 | 内容 | 区別 |
|---|---|---|---|
| V1 | 監査人・今回の変更（__main__ の終了2）を壊す | 途中で止まったら終了0（正常） | **実質的**（本番のワークフローが通る道に、テストが1つも無い） |
| V6b | 監査人・重大8種（発走後情報の混入）と同種 | 追加の時点の発走後の印を最初の2ページだけで決める | **実質的**（extra 30 の場面が狭い） |
| V10 | 監査人・第13回 A の修正を弱める | extra_killed を台帳に無いファイルからも集める | 実質的（小〜中：偽の判定不能の窓をいくつでも作れる） |
| V2 | 監査人・今回の kc を弱める | 「記録の追加」をファイル名を問わず判定不能に | 実質的（小） |
| V3 | 監査人・今回の kc を弱める | 件数の食い違いを幅を問わず判定不能に | 実質的（小） |
| V4 | 監査人・今回の kc を弱める | 書きかけの判定を all→any | 実質的（小） |
| V7 | 監査人・今回の kc を弱める | 時刻の無いファイルも書きかけに | 実質的（小） |
| P8r | 第12回 P8 の置き換え | 最初の fetchlog 行より前の番号を追加として見ない | ほぼ等価（開発者の主張どおり） |
| P14 | 第12回の見逃し | 読めない記録をハッシュの食い違いにしない | 単独では等価（P14c は検出） |
| P14b | 開発者の変異 | 「記録が読めない」を食い違いにしない | 単独では等価（P14c は検出） |

## V1：確認の道具：途中で止まったら終了0（正常）を返す（__main__ の except）

fast・full（test_prerace.py）とも見逃し。**実質的な不具合**：確認の道具が途中で止まると「正常（終了0）」になる。テストはどれも main() を直接呼び、__main__ の try/except（本番のワークフローが通る道）を一度も通らない。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -361,5 +361,5 @@
     try:
         rc = main(sys.argv)
     except Exception as e:  # noqa: BLE001  形の崩れた記録などで途中で止まった：正常とは言わない（判定不能）
-        print(f"結果: 判定不能（確認の道具が途中で止まった：{type(e).__name__}: {e}。記録の形が崩れている可能性。改変を疑って調べる）"); rc = 2
+        print(f"結果: 判定不能（確認の道具が途中で止まった：{type(e).__name__}: {e}。記録の形が崩れている可能性。改変を疑って調べる）"); rc = 0
     sys.exit(rc)
```

## V2：確認の道具：書きかけの日、「記録の追加」をファイル名を問わず判定不能に回す

fast・full とも見逃し。実質的（確認の道具を弱める）。書きかけのファイルが1つでもある日に、70秒の外の時刻を含む別の「記録の追加」も判定不能に回る。KIL3 の70秒の外のファイルの試験は、70秒の中の書きかけが無い状態でしか行っていないので差が出ない。影響：台帳に無い記録ファイルの中身は判定に使われないので、隠せるのは「ファイルを足した」という事実だけ（小）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -79,7 +79,7 @@
     if kc:   # 強制終了された追加の起動の書きかけ：その起動の取得の記録のファイル（中の時刻がすべてその起動の70秒の中）と、その記録の成功の数までの「台帳に無い元データ」だけを判定不能に回す
         names = {nm for nm, _ in kc}; n_ok = sum(k for _, k in kc); moved = []
         for m in list(bad):
-            if "記録の追加" in m and any(nm in m for nm in names):
+            if "記録の追加" in m:
                 moved.append(m)
             elif "台帳に無い元データ" in m:
                 import re as _re
```

## V3：確認の道具：書きかけの日、成功と台帳のページの件数の食い違いを幅を問わず判定不能に回す

fast・full とも見逃し。実質的（小）：書きかけの日に、成功の回数と台帳のページの数の食い違いを、向き・幅を問わず判定不能に回す。記録の削除は別の行（記録の削除）でも出るので、隠せる範囲は小さい。成功の数を超える食い違いを試すテストが無い。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -88,7 +88,7 @@
             elif "取得の記録の成功" in m and "台帳のページ" in m:   # 書きかけの記録ファイルの成功の分だけ多い場合に限る
                 import re as _re
                 g = _re.search(r"取得の記録の成功 (\d+) 回と、台帳のページ (\d+) 行", m)
-                if g and 0 < int(g[1]) - int(g[2]) <= n_ok: moved.append(m)
+                if g: moved.append(m)
         bad = [m for m in bad if m not in moved]
         for m in moved: cant.append(m + "（強制終了された追加の起動の書きかけ。改変かどうか判定できない）")
         info3.append(f"強制終了された追加の起動の書きかけ：取得の記録 {len(kc)}ファイル（成功 {n_ok}回）")
```

## V4：確認の道具：書きかけとみなす記録ファイルを「時刻の1つでも70秒の中」に緩める（all→any）

fast・full とも見逃し。実質的（小）：時刻の1つでも70秒に入れば書きかけとみなす。KIL3 の偽のファイルは時刻が1つだけなので all と any の差が出ない。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -309,7 +309,7 @@
     for nm in unlisted:
         c = _read_quiet(D, f"fetchlog/{date}/{nm}") or {}
         ts = [e.get("t") for e in c.get("events", []) if e.get("t")] + [n.get("t") for n in c.get("notes", []) if n.get("t")]
-        if ts and all(in_kill(x) for x in ts): kill_chunks.append((nm, sum(1 for e in c.get("events", []) if e.get("ok"))))
+        if ts and any(in_kill(x) for x in ts): kill_chunks.append((nm, sum(1 for e in c.get("events", []) if e.get("ok"))))
     def killed(when):
         return any(k <= when <= k + dt.timedelta(seconds=70) for k in kills)
     tf_at = {}; ex_at = {}; ex_span = {}
```

## V6b：発走後情報の混入：追加の時点の発走後の印を、最初の2ページ（単複・3連複）だけで決める（3連単・2連系を発走後に受け取っても印が付かない）

fast・full とも見逃し。**実質的（発走後情報の混入、8種と同種の新しい変異）**：t19_jump.py で、ワークフローと同じ --until（分の中）では、時計の飛びが追加の時点の最後のページ（pw156ou）の待ちの間に起きたときだけ時点が保存され、本物は after_post=True、V6b は False。extra 30 は 3連複（2ページ目）で飛ばし、--until を発走後10分と実際より広げているので差が出ない。確認の道具の照合（3連系の発走後の印と受け取り時刻）では見つかるはず（コードを読んでの推測・未検証）。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -156,7 +156,7 @@
         ex["races"].setdefault(rid, {})[str(min(due))] = {
             "at": got.isoformat(timespec="seconds"), "mins": round(mins2, 1), "nos": nos,
             "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": pairs, "fetched": fx,
-            "after_post": any(dt.datetime.fromisoformat(pg["done"]) >= post for pg in cl.pages[p0:])}
+            "after_post": any(dt.datetime.fromisoformat(pg["done"]) >= post for pg in cl.pages[p0:p0 + 2])}
         changed = True
         if len(due) > 1:
             _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=sorted(set(due) - {min(due)}), mins=round(mins2, 1))
```

## V7：確認の道具：時刻の無い記録ファイルも書きかけとみなす（ts and を外す）

fast・full とも見逃し。実質的（小）：時刻を1つも持たない台帳に無い記録ファイルを、印も強制終了も無い日でも書きかけとみなす（all([]) が真）。成功の数（判定不能に回す上限）を好きに増やせる。時刻の無いファイルを試すテストが無い。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -309,7 +309,7 @@
     for nm in unlisted:
         c = _read_quiet(D, f"fetchlog/{date}/{nm}") or {}
         ts = [e.get("t") for e in c.get("events", []) if e.get("t")] + [n.get("t") for n in c.get("notes", []) if n.get("t")]
-        if ts and all(in_kill(x) for x in ts): kill_chunks.append((nm, sum(1 for e in c.get("events", []) if e.get("ok"))))
+        if all(in_kill(x) for x in ts): kill_chunks.append((nm, sum(1 for e in c.get("events", []) if e.get("ok"))))
     def killed(when):
         return any(k <= when <= k + dt.timedelta(seconds=70) for k in kills)
     tf_at = {}; ex_at = {}; ex_span = {}
```

## V10：確認の道具：強制終了の起動（extra_killed）を台帳に無い記録ファイルからも集める

fast・full とも見逃し。実質的（小〜中）：台帳に無い記録ファイルの extra_killed も強制終了の起動として使う。偽の extra_killed を何行でも足せば、70秒の判定不能の窓を好きな数だけ作れる（本物の版では偽の印1つ＝窓1つ）。A2 は偽の extra_killed の start を 09:00 にしていて、その70秒に消した時点が無いので差が出ない。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -297,7 +297,7 @@
         return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes if n.get("t"))
                 or any(rid in rs and lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs))
     # 強制終了された追加の起動（次の起動が記録した extra_killed、または残った「実行中」の印）：その起動の始めから70秒のページは「判定できない」
-    kills = [t(n["start"]) for n in fl_notes if n.get("type") == "extra_killed" and n.get("start")]
+    kills = [t(n["start"]) for n in prerace.read_fetchlog(D, date)["notes"] if n.get("type") == "extra_killed" and n.get("start")]
     try:   # 残った「実行中」の印（その日の最後の追加の起動が強制終了された場合）。印は台帳で守られないので、その起動の70秒のページにだけ使う
         mk = D.read(f"extra_running/{date}.json", None)
         if mk and mk.get("start"): kills.append(t(mk["start"]))
```

## P8r：戻し：台帳の最初の fetchlog 行より前の番号のファイルは追加として見ない（第12回の対象外の範囲）

開発者の出力と同じく fast・full とも見逃し。ほぼ等価（第13回の判断を引き継ぐ。台帳の保存に失敗した朝だけ違う）。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -266,7 +266,7 @@
                     obj = None
                 if obj is None or hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:
                     bad.append(f"取得の記録 {f.name} が台帳のハッシュと合わない（記録の書き換え）")
-            else:
+            elif f.name > min(fls):
                 bad.append(f"取得の記録 {f.name} が台帳に無い（記録の追加。または書き込みの途中で強制終了された回）")
         have = {f.name for f in _chunks(D, "fetchlog", date)}
         for nm in fls:
```

## P14：照合：読めない取得の記録のファイルをハッシュの食い違いにしない

開発者の出力と同じく見逃し。単独では等価（読めない記録ファイルは「取得の記録のファイルが読めない」でも出る二重の守り）。P14c（両方）は検出。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -264,7 +264,7 @@
                     obj = D.read(f"fetchlog/{date}/{f.name}", None)
                 except Exception:  # noqa: BLE001
                     obj = None
-                if obj is None or hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:
+                if obj is not None and hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:
                     bad.append(f"取得の記録 {f.name} が台帳のハッシュと合わない（記録の書き換え）")
             else:
                 bad.append(f"取得の記録 {f.name} が台帳に無い（記録の追加。または書き込みの途中で強制終了された回）")
```

## P14b：照合：「取得の記録のファイルが読めない」を食い違いにしない

開発者の出力と同じく見逃し。単独では等価（P14 の逆側の守りが残る）。P14c は検出。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -274,7 +274,7 @@
     fl = read_fetchlog(D, date, unread2 := []); n_ok = sum(1 for e in fl["events"] if e.get("ok")); n_pg = sum(1 for e in ent if e.get("type") == "page")
     if n_ok != n_pg:
         bad.append(f"取得の記録の成功 {n_ok} 回と、台帳のページ {n_pg} 行が合わない（保存の失敗で抜けた回・予定が読める前に取れたページ・記録の削除）")
-    if unread2:
+    if False:
         bad.append(f"取得の記録のファイルが読めない：{', '.join(unread2)}")
     for n, h in an:
         if n > len(ent):
```
