# 第15回の監査で見逃された変異（対象 171bab57）

テストはどれも変えていません。fast は test_prerace_check・extra・points・timing・save_shell・predict_extra・snapshot、full は test_prerace.py です（鍵の計算を1回にする細工だけを足しています。第14回と同じやり方）。道具は /tmp/audit20/work/a20/t20_mut.py、出力は a20/out/mut_fast.out・mut_fast2.out・mut_full.out にあります。

| 変異 | fast | full | 分類 | 重さ・意味 |
|---|---|---|---|---|
| W3b | 見逃し | 見逃し | **見逃し**（実害あり） | 書き直しをやめても検出されない。raw_write_failed が記録から消える。開発者が書き直す理由として挙げた点が、テストされていない |
| W9 | 見逃し | 未実行（テストに raw_write_failed の語が無いことを grep で確かめた） | **見逃し** | raw_write_failed をそもそも記録しなくても、どのテストも落ちない |
| W6 | 見逃し | 見逃し | **見逃し**（今のコードは正しい） | 先の書き込みに失敗したとき、元データと台帳を書かずに止まる後退。取得の記録の先の書き込みだけを失敗させるテストが無い（自作の t20_flush の prefail では、今のコードが正しく動くことを確かめた） |
| W5 | 見逃し | 見逃し | **実質等価**（推測） | 台帳を作る回（n0=0）だけ先の書き込みをしない。追加の起動が台帳を作る回になることはふつう無い |
| W8 | 見逃し | 見逃し | **見逃し**（低） | 書きかけの判定で、notes の時刻を見ない。台帳に無いファイルの notes は除外に使われないので、効き目は小さい |
| V3 | 見逃し | 見逃し | **見逃し**（低。開発者も記載） | 件数の食い違いを、幅を問わず判定不能に回す |
| W11 | 見逃し | — | **見逃し**（低） | 確認の道具を、try が数でない行でも止まらないようにし、さらに止まったら終了0 にする。CLI のテストは、道具が実際に止まったことを確かめていない。止まる場所が1か所に依存しているので、そこを直すと「止まったら終了0」に戻しても気づかない |

### W3b：flush：書き直さず、台帳には先に書いたときの中身の写しのハッシュ（ハッシュは合うが raw_write_failed が記録から消える）
```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -180,7 +180,7 @@
     pre = None
     if R is not None and save_raw and pages:
         try:
-            pre = save_log()
+            pre = save_log(); pre = pre and (pre[0], json.loads(json.dumps(pre[1])))
         except Exception:  # noqa: BLE001  先の書き込みに失敗しても、後で書く
             pre = None
     for pg in pages:
@@ -197,7 +197,7 @@
     # 取得の記録を先に書く。片方が書けなくても、もう片方は書く（どちらかに残れば、成功回数と台帳の行数の食い違いとして後で分かる）
     err = None
     try:
-        lg = save_log(pre[0] if pre else None)
+        lg = pre or save_log()
         if lg:   # 取得の記録のファイルのハッシュも台帳に入れる（記録の行を足す・消す改変を台帳の連鎖で見つける。第11回の監査）
             add({"type": "fetchlog", "file": lg[0], "sha256": hashlib.sha256(_canon(lg[1])).hexdigest(), "saved": now.isoformat(timespec="milliseconds")})
     except Exception as e:  # noqa: BLE001
```

### W9：flush：元データの書き込みの失敗（raw_write_failed）を記録しない
```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -191,7 +191,7 @@
                 if not (R.data / "enc" / rel).exists():
                     write_raw(R, rel, raw)
             except Exception as e:  # noqa: BLE001  元データが書けなくても、ハッシュは台帳に残す
-                notes.append({"t": now.isoformat(timespec="seconds"), "type": "raw_write_failed", "err": type(e).__name__}); rel = None
+                rel = None
         add({"type": "page", "t": pg["t"], "done": pg.get("done"), "path": pg["path"], "cname": pg["cname"], "kind": k, "rid": rid_of(pg["cname"]),
              "bytes": len(raw), "sha256": sha, "file": rel, "saved": now.isoformat(timespec="milliseconds")})   # t：要求を出した時刻、done：受け取った時刻、saved：台帳に書いた時刻
     # 取得の記録を先に書く。片方が書けなくても、もう片方は書く（どちらかに残れば、成功回数と台帳の行数の食い違いとして後で分かる）
```

### W6：flush：先の書き込みに失敗したら、元データ・台帳を書かずに止まる
```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -182,7 +182,7 @@
         try:
             pre = save_log()
         except Exception:  # noqa: BLE001  先の書き込みに失敗しても、後で書く
-            pre = None
+            raise
     for pg in pages:
         raw = pg["raw"]; k = kind_of(pg["cname"]); sha = hashlib.sha256(raw).hexdigest()
         rel = f"raw/{date}/{sha[:16]}_{k}.json" if (R is not None and save_raw) else None
```

### W5：flush：先の書き込みを台帳がすでにある回だけに（n0 > 0）
```diff
--- a/scraper/prerace.py
+++ b/scraper/prerace.py
@@ -178,7 +178,7 @@
     # 元データを書く前に、この回の取得の記録を先に書いておく（元データを書いている途中で強制終了されても、書きかけの元データの数の上限が記録に残る。第14回の監査 問題1）。
     # 元データを書き終えたら、同じファイルに書き直す（元データの書き込みの失敗の記録を足すため）。台帳に入るのは書き直した後のハッシュ
     pre = None
-    if R is not None and save_raw and pages:
+    if R is not None and save_raw and pages and n0 > 0:
         try:
             pre = save_log()
         except Exception:  # noqa: BLE001  先の書き込みに失敗しても、後で書く
```

### W8：確認の道具：書きかけの判定で、記録の notes の時刻を見ない（events の時刻だけ）
```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -308,7 +308,7 @@
     kill_chunks = []
     for nm in unlisted:
         c = _read_quiet(D, f"fetchlog/{date}/{nm}") or {}
-        ts = [e.get("t") for e in c.get("events", []) if e.get("t")] + [n.get("t") for n in c.get("notes", []) if n.get("t")]
+        ts = [e.get("t") for e in c.get("events", []) if e.get("t")]
         if ts and all(in_kill(x) for x in ts): kill_chunks.append((nm, sum(1 for e in c.get("events", []) if e.get("ok"))))
     def killed(when):
         return any(k <= when <= k + dt.timedelta(seconds=70) for k in kills)
```

### V3：確認の道具：書きかけの日、成功と台帳のページの件数の食い違いを幅を問わず判定不能に回す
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

### W11：確認の道具：試行回数（try）が数でない行で止まらないようにし（それ自体は無害）、かつ止まったら終了0（V1）
```diff
--- a/scripts/check_prerace.py
+++ b/scripts/check_prerace.py
@@ -29,7 +29,7 @@
     cant = []   # 判定できない理由
     bad0 = []   # 食い違い（台帳の形）
     ev, notes = fl["events"], fl["notes"]; pages = [e for e in (ent or []) if e["type"] == "page"]
-    out(f"{date}: 予定 {len(live['races'])}レース、台帳 {len(ent or [])}行、アクセス {len(ev)}回（成功 {sum(bool(e.get('ok')) for e in ev)}、失敗 {sum(not e.get('ok') for e in ev)}、やり直し {sum((e.get('try') or 1) > 1 for e in ev)}）")
+    out(f"{date}: 予定 {len(live['races'])}レース、台帳 {len(ent or [])}行、アクセス {len(ev)}回（成功 {sum(bool(e.get('ok')) for e in ev)}、失敗 {sum(not e.get('ok') for e in ev)}、やり直し {sum(isinstance(e.get('try'), int) and e['try'] > 1 for e in ev)}）")
     if ent:
         out(f"台帳の先頭ハッシュ: {ent[-1].get('h')}（通知で届いた値と見比べる）")
     out("ページの種類ごとの件数: " + str(dict(collections.Counter(prerace.KINDS.get(e.get("kind"), e.get("kind")) for e in pages))))
@@ -361,5 +361,5 @@
     try:
         rc = main(sys.argv)
     except Exception as e:  # noqa: BLE001  形の崩れた記録などで途中で止まった：照合を終えていないので、異常として扱う（判定不能にすると改変を下げる道になる。第14回の監査 問題2）
-        print(f"結果: 異常（確認の道具が途中で止まった：{type(e).__name__}: {e}。記録の形が崩れている＝改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 1
+        print(f"結果: 異常（確認の道具が途中で止まった：{type(e).__name__}: {e}。記録の形が崩れている＝改変か書きかけ。取得の記録・実行ログを確かめる）"); rc = 0
     sys.exit(rc)
```

