# 検出できなかった変異（第13回の監査、対象 7a3d4852）

架空のデータ・偽のサイトでの監査用。変異は /tmp/audit18/work/a18/t18_mut.py の MUT（対象の写しを書き換える）。
テスト：fast＝test_prerace_check.py・test_prerace_extra.py・test_prerace_points.py・test_prerace_timing.py・test_save_shell.sh・test_predict_extra.py・test_snapshot.py（最初に落ちたところで止める）、
full＝test_prerace.py（下の11個はすべて full も動かして見逃し）。テストの本文は変えない（test_prerace.py・test_prerace_extra.py に鍵の計算を1回にする細工だけ。第7〜12回と同じ）。基準 M0（変異なし）は fast 7本合格。
出力：/tmp/audit18/work/a18/out/mut_fast.out・mut_full_*.out。

作った変異 45個：第12回の見逃し10個の当て直し（P1・P3・P7・P8r・P9・P12・P13・P14・N14・D8f。P8 は対象のコードが消えたので P8r）、開発者の P14b・P14c、
監査人の新しい変異 33個（今回の修正を外す・壊す S1〜S19、P1b、指示書の重大な不具合8種 D1〜D8 と同種の D3n・D3r・D4x・D5s・D6f）。
検出 34（D7・D8 は full だけで検出）、**見逃し 11**（下の表）。

| 変異 | 種類 | 内容 | 区別 |
|---|---|---|---|
| D6f | 重大8種・発走後情報の混入（既知） | 追加の時点の発走後の印をいつも False | **実質的な不具合**（8種の100%を満たさない原因） |
| S5 | 今回の修正を壊す | 設定なしでも SIGTERM の扱いを変える | 実質的（反映条件5を守るテストが無い） |
| S7 | 今回の修正を壊す | 台帳前の記録は最初の1ファイルだけ守る | 実質的（第12回の問題2の再発） |
| S14 | 今回の修正を壊す | 強制終了の判定不能の幅 70秒→2時間 | 実質的（確認の道具） |
| S17 | 確認の道具を弱める | 取得失敗の除外 ±90秒→±15分 | 実質的（削除が正常に） |
| S18 | 今回の修正を壊す | run_error の除外を記録の後10分まで | 実質的（削除が正常に） |
| S12 | 今回の修正を外す | 強制終了の日の判定不能への回しをしない | 実質的だが安全側（異常が増える） |
| S19 | 今回の修正を外す | 残った印を読まない | 実質的だが安全側（異常が増える） |
| P8r | 第12回 P8 の置き換え | 最初の fetchlog 行より前の番号を追加として見ない | ほぼ等価 |
| P14 | 第12回の見逃し | 読めない記録をハッシュの食い違いにしない | 等価（二重の守り） |
| P14b | 開発者の変異 | 「記録が読めない」を食い違いにしない | 等価（二重の守り） |

※第11回の見逃しのうち今回の差分に関係しないもの（N4・N5・N8・N10・X2・X4〜X6・X8・X11・X12・D5c・D6g・K7・K13）は再実行していない（コードとテストの該当箇所が変わっていないので第11・12回の結果＝見逃しを引き継ぐ。/tmp/audit18/prior_mutants_undetected.md が参照する第11回の一覧）。

## D6f：発走後情報の混入：追加の時点の発走後の印をいつも False

重大8種（発走後情報の混入）。fast・full（test_prerace.py）とも見逃し。第11回から一覧にある既知の変異で、今回も見逃し＝8種の既知の変異の検出率は100%でない。追加の時点（15分前）を発走後に受け取っても印が付かず、発走前の研究データに混ざりうる。**実質的な不具合**。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -156,7 +156,7 @@
         ex["races"].setdefault(rid, {})[str(min(due))] = {
             "at": got.isoformat(timespec="seconds"), "mins": round(mins2, 1), "nos": nos,
             "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": pairs, "fetched": fx,
-            "after_post": any(dt.datetime.fromisoformat(pg["done"]) >= post for pg in cl.pages[p0:])}
+            "after_post": False}
         changed = True
         if len(due) > 1:
             _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=sorted(set(due) - {min(due)}), mins=round(mins2, 1))
```

## S5：設定なしでも SIGTERM の扱いを変える（本番と違う動き）

今回の修正を壊す。設定なしでも SIGTERM の扱いを変える（本番と違う終わり方：-15 ではなく後始末して終了1）。fast・full とも見逃し。反映条件5（設定なしで本番と同じ）を守るテストが無い。**実質的**。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -172,8 +172,7 @@
     """本体（_run）を動かし、終わったら（途中で止まっても）この回の取得の記録・元データ・台帳を保存する。
     保存に失敗しても本体の結果は変えない。"""
     ctx = {"notes": []}
-    if CFG.get("prerace"):
-        _on_sigterm()
+    _on_sigterm()
     try:
         _run(ctx)
     except BaseException as e:
```

## S7：台帳の前の取得の記録：行を足すのは最初のファイルだけ

今回の修正を壊す。台帳を作るとき、台帳の前の記録ファイルのうち最初の1つだけをハッシュで守る。fast・full とも見逃し（PRE1 は最初のファイルしか試さない）。予定が読めない朝が2分以上続くと2つ目以降が守られない＝第12回の問題2の再発。**実質的**。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -162,7 +162,7 @@
         add({"type": "schedule", "t": now.isoformat(timespec="seconds"), "loaded_at": (live or {}).get("loaded_at"), "races": sched,
              "sha256": hashlib.sha256(_canon(sched)).hexdigest()})
         # 台帳ができる前に書かれた取得の記録（予定が読めない朝の失敗など）も、ここでハッシュを台帳に入れて守る（第12回の監査 問題2）
-        for f in _chunks(D, "fetchlog", date):
+        for f in _chunks(D, "fetchlog", date)[:1]:
             try:
                 old = D.read(f"fetchlog/{date}/{f.name}", None)
             except Exception:  # noqa: BLE001
```

## S12：確認の道具：強制終了の日の「台帳に無い元データ・記録の追加」を判定不能に回さない

今回の修正を外す。強制終了の日に「台帳に無い元データ・記録の追加」を判定不能に回さない（異常のまま）。fast・full とも見逃し（KIL1 は台帳に無いファイルを作らない止め方）。誤報が増える**安全側**の違い。第6節の問題A を塞ぐ方向でもある。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -76,7 +76,7 @@
     out(f"予測時点の記録：固定 {len(frozen)}レース、記録 {len((ch or {}).get('entries', []))}件")
     bad3, info3 = coverage_check(D, O, R, date, live, exl, ent or [], cant)
     kills = [x for b_ in bad3 if isinstance(b_, tuple) for x in b_[1]]; bad3 = [b_ for b_ in bad3 if not isinstance(b_, tuple)]
-    if kills:   # 強制終了された追加の起動がある日：書き込みの途中で止まると、元データ・取得の記録が台帳に入らないまま残る。改変とは区別できないので「判定できない」に
+    if False:   # 強制終了された追加の起動がある日：書き込みの途中で止まると、元データ・取得の記録が台帳に入らないまま残る。改変とは区別できないので「判定できない」に
         moved = [m for m in bad if "台帳に無い元データ" in m or "記録の追加" in m]
         bad = [m for m in bad if m not in moved]
         for m in moved: cant.append(m + "（強制終了された追加の起動がある日のため、改変かどうか判定できない）")
```

## S14：確認の道具：強制終了の判定不能の幅を70秒→2時間

今回の修正を壊す。強制終了の判定不能の幅を70秒→2時間。fast・full とも見逃し。判定不能に隠せる時点の範囲が広がる。**実質的**（確認の道具）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -283,7 +283,7 @@
     except Exception:  # noqa: BLE001
         pass
     def killed(when):
-        return any(k <= when <= k + dt.timedelta(seconds=70) for k in kills)
+        return any(k <= when <= k + dt.timedelta(seconds=7200) for k in kills)
     tf_at = {}; ex_at = {}; ex_span = {}
     for rid, r in races.items():
         tf_at[rid] = [t(v["at"]) for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]
```

## S17：確認の道具：取得失敗（failed）の除外の幅を±90秒→±15分

確認の道具を弱める。取得失敗（failed）の前後の除外を±90秒→±15分。fast・full とも見逃し。失敗の近くの時点の削除が正常（終了0）になる範囲が広がる。**実質的**（確認の道具）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -273,7 +273,7 @@
         elif n.get("type") == "failed" and "想定外" in str(n.get("what")) and n.get("rid"):
             errs.append(({n["rid"]}, t(n["t"]) - dt.timedelta(seconds=120), t(n["t"])))
     def noted(rid, when):
-        return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes if n.get("t"))
+        return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 900 for n in fl_notes if n.get("t"))
                 or any(rid in rs and lo_ - dt.timedelta(seconds=1) <= when <= hi_ for rs, lo_, hi_ in errs))
     # 強制終了された追加の起動（次の起動が記録した extra_killed、または残った「実行中」の印）：その起動の始めから70秒のページは「判定できない」
     kills = [t(n["start"]) for n in fl_notes if n.get("type") == "extra_killed" and n.get("start")]
```

## S18：確認の道具：run_error の除外を記録の時刻の後10分まで広げる

今回の修正を壊す。run_error の除外を記録の時刻の後10分まで広げる。fast・full とも見逃し。例外の回の後10分のそのレースの時点の削除が正常（終了0）になる。**実質的**（確認の道具）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -269,7 +269,7 @@
         if n.get("type") == "run_error":
             rs = set(n.get("rids") or ([n["rid"]] if n.get("rid") else []))
             lo_ = t(n["start"]) if n.get("start") else t(n["t"]) - dt.timedelta(seconds=120)
-            errs.append((rs, lo_, t(n["t"])))
+            errs.append((rs, lo_, t(n["t"]) + dt.timedelta(seconds=600)))
         elif n.get("type") == "failed" and "想定外" in str(n.get("what")) and n.get("rid"):
             errs.append(({n["rid"]}, t(n["t"]) - dt.timedelta(seconds=120), t(n["t"])))
     def noted(rid, when):
```

## S19：確認の道具：残った「実行中」の印のファイルを読まない

今回の修正を外す。残った「実行中」の印を確認の道具が読まない。fast・full とも見逃し。その日の最後の追加の起動が強制終了された日に判定不能ではなく異常（誤報）になる。**安全側**（偽の印による格下げは防ぐ）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -279,7 +279,7 @@
     kills = [t(n["start"]) for n in fl_notes if n.get("type") == "extra_killed" and n.get("start")]
     try:
         mk = D.read(f"extra_running/{date}.json", None)
-        if mk and mk.get("start"): kills.append(t(mk["start"]))
+        pass
     except Exception:  # noqa: BLE001
         pass
     def killed(when):
```

## P8r：戻し：台帳の最初の fetchlog 行より前の番号のファイルは追加として見ない（第12回の対象外の範囲）

第12回の見逃し P8 の置き換え（P8 の対象のコード `first = min(fls)` は今回消えたので、同じ意味＝最初の fetchlog 行より前の番号を追加として見ない、に戻した）。fast・full とも見逃し。before_ledger の行が入るので通常は最小番号が 00000 で違いが出ない。違うのは台帳の保存に失敗した回の後に台帳ができた朝だけ。**ほぼ等価**。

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

第12回の見逃し。読めない記録ファイルをハッシュの食い違いにしない。fast・full とも見逃し。read_fetchlog の「読めない」（unread2）でも異常になるので判定は変わらない＝**等価**（開発者の主張どおり。両方外す P14c は CRP・CRP2 で検出）。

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

開発者の変異。「取得の記録のファイルが読めない」を食い違いにしない。fast・full とも見逃し。ハッシュの照合で異常になるので**等価**。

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
