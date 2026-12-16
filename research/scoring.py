"""採点の共通処理（仕様は research/SPEC_scoring.md。根拠は JRA 公式サイト「馬券のルール」）。
- 出走取消・競走除外の馬を含む買い目は返還（賭け金がそのまま戻る）
- 同着で払戻が複数ある券種は、当たった組それぞれにその組の払戻
- その券種の払戻が無い（競走不成立・開催中止・入線が足りない）ときは全額返還
- 的中者がいない場合（特払い）は、買った全員に100円につき70円（3連複・3連単。払戻率70%台の投票法）"""
SCRATCH = ("取消", "除外")
TOKUBARAI = 70   # 円（100円あたり）


def scratched(race) -> set:
    return {x["no"] for x in race["runners"] if x.get("pos") is None and x.get("pos_text") in SCRATCH}


def pays(race, kind) -> dict:
    """{組の文字列: 100円あたりの払戻}。3連複は馬番の小さい順 'a-b-c'、3連単は着順 'a-b-c'"""
    return {r["combo"].replace(" ", ""): r["yen"] for r in (race.get("pay") or {}).get(kind, [])}


def key(combo, kind) -> str:
    c = sorted(combo) if kind == "3連複" else list(combo)
    return "-".join(str(int(x)) for x in c)


def settle(bets, race, kind):
    """bets: [(組（馬番のタプル）, 賭け金)] → [(戻り, 返還かどうか)]
    特払いは、払戻の組の文字列に「特払」を含む行があるとき（データでの表れ方は未確認。2016-12〜2026-11 の記録に該当なし）。"""
    p = pays(race, kind); sc = scratched(race); out = []
    toku = any("特払" in k for k in p)
    for combo, stake in bets:
        if any(int(h) in sc for h in combo) or not p:
            out.append((stake, True))
        elif toku:
            out.append((TOKUBARAI * stake / 100, False))
        else:
            out.append((p.get(key(combo, kind), 0) * stake / 100, False))
    return out
