"""予想の作り方の版（model_version）。

買い方や予想の作り方を変えたら、必ず VERSIONS に1行足し、RULES_HASH を更新する。
（test_nexus.py が model/prod.py と config/bet.json の今の中身と RULES_HASH を照らし合わせるので、
  更新を忘れるとテストが落ちる）
"""

# (この日から, 版, 内容)  日付は開催日 YYYYMMDD
VERSIONS = [
    ("20000101", "v1", "3連複：AI確率と市場の組み合わせ、期待値1以上・確率1%以上・オッズ10倍以上"),
    ("20261124", "v2", "3連単を追加（3連複の3頭から確率の高い順）"),
    ("20261127", "v3", "大穴（人気薄を1着にした3連単）を追加"),
    ("20261201", "v4", "3連単を着順ごとの重みのモデルに切り替え（3連複と切り離して5点まで）"),
    ("20261206", "v5", "大穴の本番買いをやめる（3連複・3連単のみ）"),
    ("20261219", "v6", "3連複の期待値の下限を1.1に。3連単は1点100円の均等・1レース500円まで"),
    ("20261219", "v7", "実際の購入を停止（記録だけ）。v6の条件は根拠の検証が誤りと判明し未確認。12/14までの条件を比較用に並行記録"),
]

# model/prod.py の RULES・PATTERNS と config/bet.json の types から作る確認用の値
RULES_HASH = "3384bfe337166499"  # v6（2026-12-19〜）


def version_for(date: str, trained: str | None) -> str:
    """date: YYYYMMDD、trained: 学習した日時（例 '2026-11-30 20:40'）"""
    v = VERSIONS[0][1]
    for start, ver, _ in VERSIONS:
        if date >= start:
            v = ver
    if trained:
        t = "".join(ch for ch in trained if ch.isdigit())[:12]
        if len(t) == 12:
            return f"{v}+m{t[:8]}T{t[8:]}"
    return v
