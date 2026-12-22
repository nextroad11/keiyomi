# trial8-gh（第8回の試験の道具だけ。製品のコードは入れない）

- trial8/run_day8.sh：ある版のループを、偽のサイト・架空データで実時間に動かす（GitHub の実行機・手元）。
- trial8/preflight8.py：各日の前の機械確認。trial8/slots8.py：分枠ごとの集計。trial8/trigger8.py：場面のファイルに開始時刻を入れる。
- trial8/scen/：固定した8つの場面（S1〜S8、乱数の種 8001〜8008）。trial8/trigger/：push すると動く場面のファイル。
- .github/workflows/trial8.yml：3群（旧版 795a4c94・第7回 28cddd4f・第8回の候補）を同時に動かす。
- 本番の main・data・odds・raw には書かない。JRA にはアクセスしない。Secrets は使わない。成果物（artifact）は上げない。
