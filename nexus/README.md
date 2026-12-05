# NEXUS 用の問い合わせ口（読み取り専用）

GET だけ。購入・投票・送金の口はありません。

| 口 | 中身 |
|---|---|
| `GET /nexus/v1/status` | app, version, status（ok / degraded / down）, updated_at |
| `GET /nexus/v1/predictions?date=YYYY-MM-DD` | 発走5分前に確定した買い目（3連複・3連単。見送りのレースは出ない） |
| `GET /nexus/v1/results?from=YYYY-MM-DD&to=YYYY-MM-DD` | 予想と同じ id で、着順・的中・100円あたりの払戻（期間は62日まで） |
| `GET /nexus/v1/meta` | 競技・場・作り方の概要・版の履歴・データの出典 |

- 認証：`Authorization: Bearer <NEXUS_LINK_TOKEN>`。無い・違う → 401
- 日時は UTC の ISO 8601、金額は円の整数、エラーは `{"error":{"code","message"}}`
- `confidence` は「買い目のどれかが当たる」とAIが見積もった確率（%）。多くは 1〜10
- `payout_per_100_yen` はそのレースのその券種の当たり組の払戻（100円あたり）
- `model_version` は `v<買い方の版>+m<学習日時>`。買い方を変えたら `versions.py` に1行足す
  （テストが model/prod.py・config/bet.json の変化を見張っていて、版を上げ忘れると落ちる）

## 動かし方

環境変数（コードや GitHub には書かない）:

- `NEXUS_LINK_TOKEN` … NEXUS と共有するトークン
- `APP_PASS` … data ブランチの暗号を解く合言葉（アプリと同じもの）
- `PORT` … 待ち受けの番号（Railway などは自動で入る）

```
docker build -f nexus/Dockerfile -t keiyomi-nexus .
python -m unittest nexus/test_nexus.py -v
```

データは data ブランチの `enc/` を raw.githubusercontent.com から読んで、その場で復号します（60秒だけ覚える）。
