# データの形（中身は同梱していません）

## 結果データ races.pkl（Python の list。1要素＝1レース。2016-12-03〜2026-11-23、34,519レース）
レース：`id`（'YYYYMMDD-場コード-レース番号'）、`date`（'YYYYMMDD'）、`jcd`（競馬場コード）、`venue`、`kai`、`day`、`rno`、`name`、`cls`（クラス名）、`rule`、`age`、`wcond`、`surface`（芝／ダート／障害）、`distance`（m）、`course_detail`、`weather`、`going`（馬場状態）、`post`（発走時刻）、`n`、`laps`（レースのラップ、list）、`last`、`corners`（コーナー通過順、dict）、`runners`、`pay`、`odds_final`、`card_cname`・`odds_cname`（取得用の内部の値）

`runners`（list。1要素＝1頭）：`no`（馬番）、`waku`（枠）、`name`、`hid`（馬のID）、`sexage`（例 '牡3'）、`weight`（斤量）、`jockey`、`jid`、`trainer`、`body`（馬体重）、`body_diff`（増減）、`pos`（着順。着順が付かない馬は None）、`pos_text`（'中止'・'取消'・'除外'・'失格' など）、`time`（走破タイム）、`margin`、`corner`（その馬の通過順 '3-3-2-1'）、`f3`（上がり3ハロン）、`pop`（人気順）

`pay`（dict。券種名 → list）：券種は '単勝'・'複勝'・'馬連'・'ワイド'・'馬単'・'3連複'・'3連単'（古い年は枠連なども）。1要素は `{combo: '1-2-3', yen: 100円あたりの払戻, pop: 人気}`。同着のときは同じ券種に複数行。払戻の記録そのものが無いレースが13ある（出走馬0頭の空の記録＝取得の欠落。2018-08〜2019-01）。

`odds_final`（dict。馬番の文字列 → `{win: 確定単勝オッズ, pmin: 複勝の下限, pmax: 複勝の上限, body, body_diff}`）。出走取消・競走除外の馬は、項目はあるが単勝オッズが空（1,743頭ぶん）。

## 確定オッズ ex.pkl（dict。レースID → 1レース分）
`nos`（オッズ表の馬番の list）、`n_tri`、`n_trio`、`tri`（3連単の全並びのオッズ。馬番の並びの辞書順、0.1倍単位の符号なし32ビット整数を並べて base64）、`trio`（3連複の全組、同じ形式）。値0は「オッズなし」（取消・除外の馬を含む組など）。

## 作業用の特徴量（feat3_*.pkl、pandas の表。1行＝1頭）
research/feats.py の build が作る。列：レース・馬の基本項目、`odds`（確定単勝）、`p_mkt`・`logp_mkt`（単勝オッズから出した人気の確率）、model/features.py の FEATURES 19項目（元の値）と、その `z_` 付き（レース内で標準化した値）、`pos`（着順。学習の目的変数と採点にだけ使う）。

## 検証の出力
- wf_bets.pkl：3連複の買い目（fold, rid, date, odds, p, ev, ret, combo）
- wf_races.pkl：レースごとの状態（買い／見送り／データ不足）、同着かどうか、3連複の当たりの組の対数損失（AI・オッズ）
- wf_meta.json：期間ごとの重みと、3着以内の並び・1着の対数損失（AI・単勝オッズ1係数）
- tri_points_bets.pkl：3連単の買い目（9通りの買い方）
出力のハッシュは research_branch/research/runs/*/manifest.txt にある。

## 本番のデータ（参考）
本番は GitHub Actions が JRA 公式サイトから出馬表・オッズ・結果を取得し、暗号化して保存する。発走5分前の出走表・オッズ・特徴量・確率は main_branch/model/snapshot.py の形で保存する（2026-12-17 追加、開催日での動作は未確認）。

## 発走前データの保存（反映候補。本番には未反映）で増えるもの
すべて APP_PASS から作る鍵で暗号化（AES-GCM）。中身は JSON（gzip）。

| 場所 | 中身 | 時刻の項目 |
|---|---|---|
| data: `enc/ledger/{日付}/00000.json…` | 台帳（追記だけの連番ファイル）。1行目は予定レースの一覧（type=schedule：[レースID, 発走予定時刻] と sha256）。以後は取得したページ1つごとに1行（type=page：path・cname・kind・rid・bytes・sha256・file＝元データの場所）。各行は前の行のハッシュ prev と自分のハッシュ h でつながる。取得の記録のファイルを書いたら、そのファイル名とハッシュの行（type=fetchlog：file・sha256・saved）も足す | t＝要求、done＝受信、saved＝台帳に書いた時刻 |
| data: `enc/fetchlog/{日付}/00000.json…` | 取得の記録：events（1回のアクセスごとの t・path・cname・try・status・bytes・ok・err・ms）と notes（failed・missed・extra_skipped・delay・raw_write_failed） | t |
| raw-{日付} ブランチ: `enc/raw/{日付}/{sha256の先16桁}_{kind}.json` | 取得したページのバイト列そのもの（gzip） | 台帳の行を参照 |
| data: `enc/live/{日付}.json` の各時点（tf） | これまでの項目に、hdr（見出しの発走時刻・天候・馬場）、status（取消・除外の文字）、after_post（発走予定時刻以後に受信した印）を追加 | at＝単複のページの受信直後（秒）、mins＝回の始めの残り分数 |
| odds: `enc/live/{日付}.json` の各時点 | これまでの項目に、fetched（first・last＝要求、done＝受信、pages）と after_post を追加 | at・mins は上と同じ意味 |
| odds: `enc/extra/{日付}.json` | 追加の時点（15分前）だけ。races[レースID]["15"]＝{at・mins・nos・trio・tri・pairs・fetched・after_post}、missed[レースID]＝取れなかった追加の時点 | 同上 |
| 実行ログ（公開） | ANCHOR-SCHEDULE（予定の一覧のハッシュと発走予定時刻）、ANCHOR（台帳の行数と先頭ハッシュ）、ANCHOR-SNAP（予測時点の記録） | ログの時刻 |

研究に使うときは scraper/prerace.py の prerace_points(live, odds_live, 日付, odds_extra) で、発走後に受信した時点などを外す。
