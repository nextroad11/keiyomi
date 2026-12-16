"""採点の共通処理（仕様は research/SPEC_scoring.md）。
- 出走取消・競走除外の馬を含む買い目は返還（賭け金がそのまま戻る）
- 同着で払戻が複数ある券種は、当たった組それぞれにその組の払戻
- その券種の払戻が無い（競走不成立・全返還）ときは全額返還"""
SCRATCH = ("取消", "除外")


def scratched(race) -> set:
    return {x["no"] for x in race["runners"] if x.get("pos") is None and x.get("pos_text") in SCRATCH}


def pays(race, kind) -> dict:
    """{組の文字列: 100円あたりの払戻}。3連複は馬番の小さい順 'a-b-c'、3連単は着順 'a-b-c'"""
    return {r["combo"].replace(" ", ""): r["yen"] for r in (race.get("pay") or {}).get(kind, [])}


def key(combo, kind) -> str:
    c = sorted(combo) if kind == "3連複" else list(combo)
    return "-".join(str(int(x)) for x in c)


def settle(bets, race, kind):
    """bets: [(組（馬番のタプル）, 賭け金)] → [(戻り, 返還かどうか)]"""
    p = pays(race, kind); sc = scratched(race); out = []
    for combo, stake in bets:
        if not p or any(int(h) in sc for h in combo):
            out.append((stake, True))
        else:
            out.append((p.get(key(combo, kind), 0) * stake / 100, False))
    return out
