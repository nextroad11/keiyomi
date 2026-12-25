# 証拠一覧（evindex.py が自動で作る。手で書き換えない）

件数 40。照合が合わないもの 2。封の台帳 SEALS.log：40 行、連鎖の問題 0、末尾の行（いちばん新しい行）の SHA-256 `b5db1c23bf342cf416ea835626fd0e8b450a3417ea8d3e87390e6c5894db3878`。封があるのにフォルダが無いもの 0。外の写し（GitHub）と一致：先頭から 39 行（それより後ろの 1 行は、まだ外の基準が無い）。

「包みの終了コード」は evrun が包んだコマンドの終了コード（確認の道具の判定ではない）。「判定」は stdout.txt の最後の「結果:」の行。

| 種類 | 実行ID | ラベル | 状態 | 包みの終了コード | 判定 | 開始 | prerace のコミット | 封 | 照合 | 欠損・不一致 |
|---|---|---|---|---|---|---|---|---|---|---|
| runs | 20261222T232459-g0-check-start-fe78bd | g0-check-start | 成功 | 0 |  | 2026-12-22T23:24:59 | 28cddd4f | 封と合う | 照合一致 |  |
| runs | 20261222T232855-g0-record-740825 | g0-record | 成功 | 0 |  | 2026-12-22T23:28:55 | 28cddd4f | 封と合う | 照合一致 |  |
| runs | 20261222T232915-extcheck-init-2f9174 | extcheck-init | 成功 | 0 |  | 2026-12-22T23:29:15 | 28cddd4f | 封と合う | 照合一致 |  |
| runs | 20261222T232949-acc-by-minute-day2-9340ac | acc-by-minute-day2 | 成功 | 0 |  | 2026-12-22T23:29:49 | 28cddd4f | 封と合う | 照合一致 |  |
| runs | 20261222T233858-t5-regression-880623 | t5-regression | 成功 | 0 | 全項目合格 | 2026-12-22T23:38:58 | 3fe81e32 | 封と合う | 照合一致 |  |
| runs | 20261222T235308-g1-local-L1-faa56f | g1-local-L1 | 中断（SIGTERM を受けて止めた。終了コード -15） | -15 |  | 2026-12-22T23:53:08 | eef6bf9f | 封と合う | 欠損・不一致あり | 不一致:out_c8/py.jsonl |
| runs | 20261222T235633-note-g1-local-L1-invalid-1fc133 | note-g1-local-L1-invalid | 成功 | 0 |  | 2026-12-22T23:56:33 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T000047-g1-local-L2-a7b8ab | g1-local-L2 | 成功 | 0 |  | 2026-12-23T00:00:47 | eef6bf9f | 封と合う | 欠損・不一致あり | 不一致:out_old/res.jsonl; 一覧に無いファイル:out_old/run.json.tmp |
| runs | 20261223T002817-g1c-real-eef6bf9f-a3421f | g1c-real-eef6bf9f | 失敗 | 1 |  | 2026-12-23T00:28:17 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T002840-g1c-real-eef6bf9f-b-5c036f | g1c-real-eef6bf9f-b | 成功 | 0 |  | 2026-12-23T00:28:40 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T005622-g1-local-L2-old-summary-0f7bdc | g1-local-L2-old-summary | 成功 | 0 |  | 2026-12-23T00:56:22 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T005635-note-evidence-mistake-L2-8ede77 | note-evidence-mistake-L2 | 成功 | 0 |  | 2026-12-23T00:56:35 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T005645-note-evidence-mistake-L2b-d817af | note-evidence-mistake-L2b | 成功 | 0 |  | 2026-12-23T00:56:45 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T005725-g1-local-L3-f1b2b3 | g1-local-L3 | 成功 | 0 |  | 2026-12-23T00:57:25 | eef6bf9f | 封と合う | 照合一致 |  |
| runs | 20261223T013329-g1a-fetchonly-vs-both-90c243 | g1a-fetchonly-vs-both | 成功 | 0 |  | 2026-12-23T01:33:29 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T013330-d8-split-mut-Y-90521c | d8-split-mut-Y | 成功 | 0 |  | 2026-12-23T01:33:30 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T014753-g5-excluded7-66d3ed | g5-excluded7 | 失敗 | 1 |  | 2026-12-23T01:47:53 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T014942-g5-excluded7-b-27a9ed | g5-excluded7-b | 成功 | 0 |  | 2026-12-23T01:49:42 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T015141-g5-evidence-tamper-a9c854 | g5-evidence-tamper | 成功 | 0 | 判定不能（台帳の末尾の | 2026-12-23T01:51:41 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T022850-import-g6-c-2b9ff0 | import-g6-c | 成功 | 0 |  | 2026-12-23T02:28:50 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T022851-import-g3-group-c-ee6d55 | import-g3-group-c | 成功 | 0 |  | 2026-12-23T02:28:51 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T022912-g5-gh-restore-245c46 | g5-gh-restore | 失敗 | 1 |  | 2026-12-23T02:29:12 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T022934-g5-gh-restore-b-686eb6 | g5-gh-restore-b | 成功 | 0 | 合格 | 2026-12-23T02:29:34 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T025140-note-g3-cancel-069881 | note-g3-cancel | 成功 | 0 |  | 2026-12-23T02:51:40 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T025143-g4-repro-N4b-a32807 | g4-repro-N4b | 成功 | 0 | 元のページが台帳に無い（設定を切った後に | 2026-12-23T02:51:43 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T025143-import-g4-c-3610ee | import-g4-c | 成功 | 0 |  | 2026-12-23T02:51:43 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T025458-end-check-0300-0e354c | end-check-0300 | 成功 | 0 |  | 2026-12-23T02:54:58 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T040841-import-g7-b-9822c1 | import-g7-b | 成功 | 0 |  | 2026-12-23T04:08:41 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T144327-start-check-r8b-762b7e | start-check-r8b | 成功 | 0 |  | 2026-12-23T14:43:27 | 03cfc63a | 封と合う | 照合一致 |  |
| runs | 20261223T144733-spec-v9-fixed-207962 | spec-v9-fixed | 成功 | 0 |  | 2026-12-23T14:47:33 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261223T144734-note-g4-matrix-overwritten-735fdf | note-g4-matrix-overwritten | 成功 | 0 |  | 2026-12-23T14:47:34 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261223T144854-violation-g7-buffer204-62598d | violation-g7-buffer204 | 成功 | 0 |  | 2026-12-23T14:48:54 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261223T144906-g6-b-files-change-8b36fe | g6-b-files-change | 成功 | 0 |  | 2026-12-23T14:49:06 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261223T152956-import-research-c-80a227 | import-research-c | 成功 | 0 |  | 2026-12-23T15:29:56 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261223T152956-violation-g7-buffer204-correction-49953d | violation-g7-buffer204-correction | 成功 | 0 |  | 2026-12-23T15:29:56 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261223T202401-import-dev-v9-be2f76 | import-dev-v9 | 成功 | 0 |  | 2026-12-23T20:24:01 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261224T010556-import-audit-d9-8ad51a | import-audit-d9 | 成功 | 0 |  | 2026-12-24T01:05:56 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261224T010730-end-check-v9-audit-1bc5aa | end-check-v9-audit | 成功 | 0 |  | 2026-12-24T01:07:30 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261225T173930-g0-v91-baseline-eaf71a | g0-v91-baseline | 成功 | 0 |  | 2026-12-25T17:39:30 | b02a435d | 封と合う | 照合一致 |  |
| runs | 20261225T174403-g0-v91-full-93eb77 | g0-v91-full | 成功 | 0 | 問題あり | 2026-12-25T17:44:03 | b02a435d | 封と合う | 照合一致 |  |
