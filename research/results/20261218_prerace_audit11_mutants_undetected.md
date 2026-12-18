# 検出できなかった変異（第11回の監査、対象 b2d702c7）

架空のデータ・偽のサイトでの監査用。変異は /tmp/audit16/work/a16/t16_mut.py の MUT（1か所だけ書き換える）。テスト＝test_prerace_check.py・test_prerace_points.py・test_prerace_timing.py・test_save_shell.sh・test_predict_extra.py・test_snapshot.py・test_prerace_extra.py（fast）と test_prerace.py（full）。下の18個は**8本すべてで見逃し**（出力 a16/out/mut_fast1.out・mut_fast2.out・mut_full.out）。差分は対象の写し work/pr に対するもの。

| 変異 | 種類 | 内容 |
|---|---|---|
| N4 | 今回の変更 | 問題3の戻し：追加の時点のファイルを台帳より先に書く（_extra_only の中ですぐ書く） |
| N5 | 今回の変更 | 問題3の戻し：古い一時ファイルを消さない |
| N8 | 今回の変更 | ワークフロー：所要時間の行（TIMING）を設定なしでも実行ログに出す |
| N10 | 今回の変更 | 確認の道具：例外の回の除外の幅を2時間に（すり抜けが広がる） |
| N14 | 今回の変更 | 確認の道具：確定の単複オッズの照合を頭数だけにする（値の書き換え・入れ替えを見逃す） |
| X2 | 条件Bの仕組み | 追加の起動が data/live（これまでのファイル）にも書く |
| X4 | 条件Bの仕組み | 締め切りを見ない（分の残り時間が無くても始める） |
| X5 | 条件Bの仕組み | ページごとに締め切りを見ない（残り2秒未満でも次のページを取る） |
| X6 | 条件Bの仕組み | ページの待ち時間を締め切りで縮めない（いつも8秒） |
| X8 | 条件Bの仕組み | ワークフロー：締め切りを境目の8秒前でなく境目そのものに |
| X11 | 条件Bの仕組み | 追加の起動を設定なしでも動かす（daily.py の中の判定を外す） |
| X12 | 条件Bの仕組み | 予想（predict.py）が odds/extra も読んで使う |
| D5c | 8種・保存件数の欠落 | 保存件数の欠落：追加の時点の枠連〜馬単を保存しない |
| D6f | 8種・発走後情報 | 発走後情報の混入：追加の時点の発走後の印をいつも False |
| D6g | 8種・発走後情報 | 発走後情報の混入：研究用の取り出しが odds/extra を見ない（追加の時点を外さず別に使う形） |
| D8f | 8種・通信障害の欠損 | 通信障害による欠損：追加の時点の期限切れ（missed）を記録しない |
| K7 | 確認の道具 | 発走予定を live の値だけで照合（予定の一覧を使わない） |
| K13 | 確認の道具 | 同じ元ページの二重使用（単複）を見ない |

## N4：問題3の戻し：追加の時点のファイルを台帳より先に書く（_extra_only の中ですぐ書く）

今回の変更（問題3：書き込みの順）を戻す。全テスト（fast 7本＋test_prerace.py）で見逃し。KILL で書き込みの途中に止める場面をテストが持たない。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -161,7 +161,7 @@
             _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=sorted(set(due) - {min(due)}), mins=round(mins2, 1))
         print(f"{rid} 発走{mins2:.0f}分前 追加の時点 3連○")
     if changed:
-        ctx["pending_extra"] = (O, rel, ex)   # 書くのは main() の最後（台帳の後）
+        prerace._write(O, rel, ex)
 
 def now_jst() -> dt.datetime:
     return dt.datetime.now(JST)
```

## N5：問題3の戻し：古い一時ファイルを消さない

今回の変更（問題3：一時ファイルの掃除）を外す。全テストで見逃し。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -231,7 +231,7 @@
         if CFG.get("prerace") and live and live.get("races") and set(EX_MARKS) - set(LEGACY_EX):
             ctx["live"] = live; ctx["extra_only"] = True
             for f in list(Path(a.odds).rglob("*.tmp")) + list(Path(a.data).rglob("*.tmp")) + (list(Path(a.raw).rglob("*.tmp")) if a.raw else []):
-                f.unlink(missing_ok=True)   # 前の起動が書き込みの途中で打ち切られて残った一時ファイル
+                pass   # 前の起動が書き込みの途中で打ち切られて残った一時ファイル
             try:
                 _extra_only(ctx, cl, D, O, live, date, a.until)
             except Exception as e:  # noqa: BLE001  別の起動なので、これまでの取得には影響しない。記録だけ残す
```

## N8：ワークフロー：所要時間の行（TIMING）を設定なしでも実行ログに出す

設定なしでも TIMING 行を実行ログに出す（設定なしのログが本番と違う）。全テストで見逃し（save_shell は TIMING を見ない）。

```diff
--- a/.github/workflows/daily.yml
+++ b/.github/workflows/daily.yml
@@ -108,7 +108,7 @@
             # 1回ごとの所要時間（取得・予想・保存・追加）。分が飛んだときの遅れの記録に使う（/tmp だけ。保存はしない）
             python -c "import json;print(json.dumps({'start':$t1,'daily':round($t2-$t1,2),'predict':round($t3-$t2,2),'save':round($t4-$t3,2),'extra':round($t5-$t4,2),'raw_deferred':$rawdef}))" >> /tmp/keiyomi_timing.jsonl 2>/dev/null || true
             # 設定ありのときだけ、所要時間の1行を実行ログにも出す（12/19 の確認：通信・保存・予想の時間と遅れ。秒数だけで中身は出さない）
-            if [ -f config/collect.json ]; then tail -1 /tmp/keiyomi_timing.jsonl 2>/dev/null | sed 's/^/TIMING /'; fi
+            if true; then tail -1 /tmp/keiyomi_timing.jsonl 2>/dev/null | sed 's/^/TIMING /'; fi
             [ -f /tmp/daily_done ] && break
             sec=$(date +%S); sleep $((60 - 10#$sec))   # 10# がないと 08・09 秒が8進数とみなされて止まる
           done
```

## N10：確認の道具：例外の回の除外の幅を2時間に（すり抜けが広がる）

確認の道具の run_error による除外を±2時間に広げる。全テストで見逃し（除外が広すぎることを試す場面が無い。第7.3節の穴と同じ型）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -255,7 +255,7 @@
     errs = [t(n["t"]) for n in fl_notes if n.get("t") and (n.get("type") == "run_error" or (n.get("type") == "failed" and "想定外" in str(n.get("what"))))]
     def noted(rid, when):
         return (any(n.get("rid") == rid and n.get("type") == "failed" and abs((t(n["t"]) - when).total_seconds()) <= 90 for n in fl_notes if n.get("t"))
-                or any(0 <= (x - when).total_seconds() <= 120 for x in errs))   # その回が想定外の例外で終わった（記録 run_error）
+                or any(-7200 <= (x - when).total_seconds() <= 7200 for x in errs))   # その回が想定外の例外で終わった（記録 run_error）
     tf_at = {}; ex_at = {}; ex_span = {}
     for rid, r in races.items():
         tf_at[rid] = [t(v["at"]) for m, v in (r.get("tf") or {}).items() if v and str(m).isdigit()]
```

## N14：確認の道具：確定の単複オッズの照合を頭数だけにする（値の書き換え・入れ替えを見逃す）

確定の単複オッズの照合を頭数だけにする。全テストで見逃し（R3 は1頭消すだけで、値の入れ替えを試していない）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -292,7 +292,7 @@
         tfp = [y for y in by.get((rid, "pw151ou"), []) if y.get("done") and y["t"] >= e["t"]]
         if tfp:
             y = min(tfp, key=lambda z: z["t"]); fin = _norm({str(k): v for k, v in jra.parse_odds_tf(prerace.read_raw(R, y["file"]).decode("cp932", errors="replace")).items()} or None)
-            if fin != _norm(x.get("odds_final")): n_ng += 1; bad.append(f"{rid} 確定の単複オッズ：保存された値が元のページと合わない")
+            if len(fin or {}) != len(_norm(x.get("odds_final")) or {}): n_ng += 1; bad.append(f"{rid} 確定の単複オッズ：保存された値が元のページと合わない")
             else: n_ok += 1
     info.append(f"保存された値と元のページの照合：一致 {n_ok}、不一致 {n_ng}、元のページが見つからない {n_none}、3連系へのリンクが無く空 {n_nolink}、台帳の記録の範囲の外（前日・設定を切った後など。照合の対象外）{n_out}")
     return bad, info
```

## X2：追加の起動が data/live（これまでのファイル）にも書く

第10回から見逃し続き。全テストで見逃し。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -161,7 +161,9 @@
             _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=sorted(set(due) - {min(due)}), mins=round(mins2, 1))
         print(f"{rid} 発走{mins2:.0f}分前 追加の時点 3連○")
     if changed:
-        ctx["pending_extra"] = (O, rel, ex)   # 書くのは main() の最後（台帳の後）
+        ctx["pending_extra"] = (O, rel, ex)
+        for _r in ex["races"]: races.get(_r, {}).setdefault("ex", []).append(15)
+        D.write(f"live/{date}.json", live)   # 書くのは main() の最後（台帳の後）
 
 def now_jst() -> dt.datetime:
     return dt.datetime.now(JST)
```

## X4：締め切りを見ない（分の残り時間が無くても始める）

第10回から見逃し続き（daily.py 側の締め切り。本番はワークフローの強制終了が守るが、テストは守られていない）。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -125,7 +125,7 @@
             _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=due, mins=round(mins2, 1))
             ex.setdefault("missed", {}).setdefault(rid, []).extend(str(m) for m in due); changed = True
             continue
-        if until - time.time() < EXTRA_TIMEOUT:
+        if False:
             _note(ctx, "extra_skipped", rid=rid, reason="分の残り時間なし", marks=due, mins=round(mins2, 1)); break
         if not cl.count:   # 別の起動なので、直前の起動の最後のアクセスから1秒以上あける（JRA へのアクセスは1秒に1回まで）
             time.sleep(1.1)
```

## X5：ページごとに締め切りを見ない（残り2秒未満でも次のページを取る）

同上。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -133,7 +133,7 @@
         try:
             def one(cname):
                 left = until - time.time()
-                if left < 2:
+                if False:
                     raise TimeoutError("持ち時間切れ")
                 return cl.get("/JRADB/accessO.html", cname, tries=1, timeout=min(EXTRA_TIMEOUT, left))
             page = one(r["odds_cname"])
```

## X6：ページの待ち時間を締め切りで縮めない（いつも8秒）

同上。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -135,7 +135,7 @@
                 left = until - time.time()
                 if left < 2:
                     raise TimeoutError("持ち時間切れ")
-                return cl.get("/JRADB/accessO.html", cname, tries=1, timeout=min(EXTRA_TIMEOUT, left))
+                return cl.get("/JRADB/accessO.html", cname, tries=1, timeout=EXTRA_TIMEOUT)
             page = one(r["odds_cname"])
             got = now_jst()   # at：単複のページ（3連系へのリンクを読むページ）を受け取った直後の時刻（これまでの時点と同じ意味）
             c7, c8 = _exotic_links(page, rid)
```

## X8：ワークフロー：締め切りを境目の8秒前でなく境目そのものに

ワークフローの --until を境目そのものに。test_save_shell は --until に数字があることしか見ない。全テストで見逃し。

```diff
--- a/.github/workflows/daily.yml
+++ b/.github/workflows/daily.yml
@@ -102,7 +102,7 @@
             # 締め切りは次の分の境目の8秒前。超えそうなら止め、境目の2秒前には必ず打ち切る（次の分の取得は、これまでどおり境目に始まる）
             left=$((60 - 10#$(date +%S)))
             if [ -f config/collect.json ] && grep -q -- '"--extra-only"' scraper/daily.py && [ $left -ge 20 ]; then
-              timeout -s KILL $((left - 2)) python scraper/daily.py --data data --odds odds $rawarg --extra-only --until $(( $(date +%s) + left - 8 )) || echo "追加の時点を打ち切り（次の分の取得を優先）"
+              timeout -s KILL $((left - 2)) python scraper/daily.py --data data --odds odds $rawarg --extra-only --until $(( $(date +%s) + left )) || echo "追加の時点を打ち切り（次の分の取得を優先）"
             fi
             t5=$(date +%s.%N)
             # 1回ごとの所要時間（取得・予想・保存・追加）。分が飛んだときの遅れの記録に使う（/tmp だけ。保存はしない）
```

## X11：追加の起動を設定なしでも動かす（daily.py の中の判定を外す）

第10回から見逃し続き。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -228,7 +228,7 @@
     ctx.update(cl=cl, D=D, date=date, raw=a.raw, preview=a.preview)
     live = D.read(f"live/{date}.json", None)
     if a.extra_only:   # 設定なし・予定が無い日は何もしない
-        if CFG.get("prerace") and live and live.get("races") and set(EX_MARKS) - set(LEGACY_EX):
+        if live and live.get("races") and set(EX_MARKS or [15]) | {15}:
             ctx["live"] = live; ctx["extra_only"] = True
             for f in list(Path(a.odds).rglob("*.tmp")) + list(Path(a.data).rglob("*.tmp")) + (list(Path(a.raw).rglob("*.tmp")) if a.raw else []):
                 f.unlink(missing_ok=True)   # 前の起動が書き込みの途中で打ち切られて残った一時ファイル
```

## X12：予想（predict.py）が odds/extra も読んで使う

第10回から見逃し続き（予想が odds/extra を読む）。

```diff
--- a/model/predict.py
+++ b/model/predict.py
@@ -356,6 +356,7 @@
         print(f"{date} の予定がありません"); return
     rows = feature_rows(D, live, model, Path(a.cache))
     exl = O.read(f"live/{date}.json", {"races": {}})["races"]
+    for _r, _v in O.read(f"extra/{date}.json", {"races": {}})["races"].items(): exl.setdefault(_r, {}).update({("10" if _k == "15" else _k): _x for _k, _x in _v.items()})
     res = D.read(f"results/{date}.json", {"races": {}})["races"]
     exf = O.read(f"exotic/{date}.json", {"races": {}})["races"]
     old = D.read(f"pred/{date}.json", {"date": date, "races": {}})
```

## D5c：保存件数の欠落：追加の時点の枠連〜馬単を保存しない

指示書の8種（保存件数の欠落）。第10回から見逃し続き。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -154,7 +154,7 @@
         fx = _span(cl, i0, p0)
         ex["races"].setdefault(rid, {})[str(min(due))] = {
             "at": got.isoformat(timespec="seconds"), "mins": round(mins2, 1), "nos": nos,
-            "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": pairs, "fetched": fx,
+            "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": {}, "fetched": fx,
             "after_post": any(dt.datetime.fromisoformat(pg["done"]) >= post for pg in cl.pages[p0:])}
         changed = True
         if len(due) > 1:
```

## D6f：発走後情報の混入：追加の時点の発走後の印をいつも False

指示書の8種（発走後情報の混入）。等価に近い（追加の時点は発走10分前より前にしか取らない）。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -155,7 +155,7 @@
         ex["races"].setdefault(rid, {})[str(min(due))] = {
             "at": got.isoformat(timespec="seconds"), "mins": round(mins2, 1), "nos": nos,
             "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": pairs, "fetched": fx,
-            "after_post": any(dt.datetime.fromisoformat(pg["done"]) >= post for pg in cl.pages[p0:])}
+            "after_post": False}
         changed = True
         if len(due) > 1:
             _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=sorted(set(due) - {min(due)}), mins=round(mins2, 1))
```

## D6g：発走後情報の混入：研究用の取り出しが odds/extra を見ない（追加の時点を外さず別に使う形）

指示書の8種（発走後情報の混入）。外す側の変化。テストが odds/extra を渡していない。

```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -329,7 +329,7 @@
         for m, v in (r.get("tf") or {}).items():
             if keep(rid, "単複", m, v, post): out["tf"].setdefault(rid, {})[m] = v
     merged = {}
-    for src in (ex_live, ex_extra):   # 追加の時点（odds/extra）も合わせて調べる
+    for src in (ex_live,):   # 追加の時点（odds/extra）も合わせて調べる
         for rid, v in ((src or {}).get("races") or {}).items():
             merged.setdefault(rid, {}).update(v)
     for rid, v in merged.items():
```

## D8f：通信障害による欠損：追加の時点の期限切れ（missed）を記録しない

指示書の8種（通信障害による欠損）。第10回から見逃し続き。

```diff
--- a/scraper/daily.py
+++ b/scraper/daily.py
@@ -122,7 +122,6 @@
         if not due:
             continue
         if nxt and mins2 <= max(nxt):   # これまでの時点の期限に入った：追加の時点は取らず（後から埋めない）、取れなかったことを記録
-            _note(ctx, "missed", rid=rid, what="3連系・2連系（追加の時点）", marks=due, mins=round(mins2, 1))
             ex.setdefault("missed", {}).setdefault(rid, []).extend(str(m) for m in due); changed = True
             continue
         if until - time.time() < EXTRA_TIMEOUT:
```

## K7：発走予定を live の値だけで照合（予定の一覧を使わない）

確認の道具。等価に近い（K7b の照合がある）。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -146,7 +146,7 @@
     sched_post = {rid: p for rid, p in (ent[0]["races"] if ent and ent[0].get("type") == "schedule" else [])}
 
     def posts(rid, r):   # 発走予定時刻：予定の一覧（台帳の最初の行）の値。取得のコードは live の発走予定時刻を書き換えないので、違えば食い違い（下）
-        x = sched_post.get(rid) or r.get("post")
+        x = r.get("post")
         return {dt.datetime.strptime(date + x, "%Y%m%d%H:%M").replace(tzinfo=prerace.JST)} if x else set()
     for rid, r in races.items():
         if rid in sched_post and r.get("post") != sched_post[rid]:
```

## K13：同じ元ページの二重使用（単複）を見ない

確認の道具。改変そのものは「時点の削除」で見つかる。

```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -200,7 +200,7 @@
                 else: n_none += 1; bad.append(f"{rid} 単複 {m}分前：その時刻の元のページが台帳に無い（台帳の保存の失敗・ページの削除）")
                 continue
             e = max(cand, key=lambda x: x["done"])
-            if e["sha256"] + e["t"] in used_tf: bad.append(f"{rid} 単複 {m}分前：同じ元のページが別の時点（{used_tf[e['sha256'] + e['t']]}）にも使われている"); continue
+            if False: bad.append(f"{rid} 単複 {m}分前：同じ元のページが別の時点（{used_tf[e['sha256'] + e['t']]}）にも使われている"); continue
             used_tf[e["sha256"] + e["t"]] = f"{rid} {m}分前"
             if post and "after_post" not in v: bad.append(f"{rid} 単複 {m}分前：発走後の印（after_post）の鍵が無い")
             raw = prerace.read_raw(R, e["file"])
```
