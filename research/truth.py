"""正解データの定義を1か所にまとめる（第6回指示書 第7項、research/SPEC_dq.md）。研究環境だけ。
学習（上位3頭の順）・予測の評価（対数損失）・市場基準・採点（払戻）が、すべてこの関数の結果を正解に使う。

レースの状態（status）：
- "確定"：その券種の公式の払戻がある。正解はその払戻の組（同着なら複数。失格・降着の後の確定した着順）
- "発売なし"：その券種をそのレースでは売らない（枠連は登録8頭以下、複勝は出走4頭以下）。買い目にしない
- "返還（不成立）"：払戻が無く、記録から不成立と分かる（出走した馬はいるのに、着順の付いた馬がその券種に必要な数に届かない）
- "判定不能（結果なし）"：払戻が無く、出走馬の記録も無い（取得の失敗・記録の欠け）。返還とはしない（払戻が無いことだけを理由に返還にしない）
- "判定不能（払戻なし）"：着順の付いた馬が足りているのに、払戻が無い（記録の欠け）
- "判定不能（着順と払戻の食い違い）"：払戻の組に、記録では着順の無い馬（失格など）が入っている。記録どうしが食い違い、公式の結果を確かめられないので、
  学習・評価・採点のどれにも使わない（実データでは 20201107-05-04 の1レース：払戻は 3-5-6・単勝3、着順の記録では3番が失格）
着順と払戻の不一致（mismatch）：上位3頭の着順と3連単の払戻の組が違い、同着でもなく、払戻の馬はどれも着順がある（降着など）。
  正解は公式の払戻の組（JRA：払戻は確定した着順で決まり、確定の後は変わらない）。学習の上位3頭の順も払戻の組に置き換える。"""
from __future__ import annotations

NEED = {"単勝": 1, "複勝": 1, "枠連": 2, "馬連": 2, "ワイド": 2, "馬単": 2, "3連複": 3, "3連単": 3}
SCRATCH = ("取消", "除外")


def pays(race, kind) -> dict:
    return {r["combo"].replace(" ", ""): r["yen"] for r in (race.get("pay") or {}).get(kind, [])}


def finishers(race) -> list:
    return sorted((h for h in race.get("runners") or [] if h.get("pos") is not None), key=lambda h: (h["pos"], h["no"]))


def conflict(race) -> bool:
    """払戻の組（3連単・3連複・単勝）に、記録では着順の無い馬（失格・中止・取消・除外）が入っている：記録どうしが食い違い、公式の結果を確かめられない"""
    nopos = {h["no"] for h in race.get("runners") or [] if h.get("pos") is None}
    for k in ("3連単", "3連複", "単勝"):
        for c in pays(race, k):
            if any(int(x) in nopos for x in c.split("-") if x.isdigit()):
                return True
    return False


def status(race, kind="3連単") -> str:
    if pays(race, kind) and conflict(race):
        return "判定不能（着順と払戻の食い違い）"
    if pays(race, kind):
        return "確定"
    rs = race.get("runners") or []
    if not rs:
        return "判定不能（結果なし）"
    started = [h for h in rs if h.get("pos_text") not in SCRATCH]
    # 発売しない券種（JRA の決まり）：枠連は登録8頭以下（1枠1頭で馬連と同じ）、複勝は出走4頭以下
    if (kind == "枠連" and len(rs) <= 8) or (kind == "複勝" and len(started) <= 4):
        return "発売なし"
    if started and len(finishers(race)) < NEED.get(kind, 3):
        return "返還（不成立）"
    return "判定不能（払戻なし）"


def truth(race) -> dict:
    """{"status": 3連単の状態, "status_trio", "tri": [組], "trio": [組], "top3": 学習に使う上位3頭の馬番の順 or None,
        "deadheat": bool, "mismatch": bool, "replaced": bool（学習の上位3頭を払戻で置き換えたか）}"""
    st, stf = status(race, "3連単"), status(race, "3連複")
    tri, trio = list(pays(race, "3連単")), list(pays(race, "3連複"))
    fin = finishers(race); by_pos = [h["no"] for h in fin[:3]]
    out = {"status": st, "status_trio": stf, "tri": tri, "trio": trio, "top3": None, "deadheat": len(tri) > 1 or len(trio) > 1, "mismatch": False, "replaced": False}
    if st != "確定":
        return out
    if len(tri) == 1:
        order = [int(x) for x in tri[0].split("-")]
        out["mismatch"] = by_pos != order
        out["top3"] = order; out["replaced"] = out["mismatch"]
    else:   # 同着：着順のまま（同着の扱いは尤度の側で、当たりの組の和）
        out["top3"] = by_pos
    return out


def apply_to_frame(df, byid):
    """学習用の表（1行1頭、列 rid・no・pos）の上位3頭の順を、公式の払戻の組に置き換える（不一致のレースだけ）。
    戻り値：(新しい表, 置き換えたレースの一覧)。4着以下は着順のまま。払戻の組に入った馬の元の着順の位置へ、払戻の順で入れ直す"""
    import numpy as np
    df = df.copy(); changed = []
    bad = {rid for rid in df["rid"].unique() if byid.get(rid) is not None and status(byid[rid]).startswith("判定不能")}
    if bad:   # 判定不能のレースは、学習・評価に使わない（着順を全部空にする。表から行は消さない）
        df.loc[df["rid"].isin(bad), "pos"] = np.nan; changed += [{"rid": rid, "excluded": status(byid[rid])} for rid in sorted(bad)]
    targets = {rid for rid in df["rid"].unique() if byid.get(rid) is not None and truth(byid[rid])["replaced"]}
    for rid, g in df[df["rid"].isin(targets)].groupby("rid", sort=False):
        r = byid.get(rid); t = truth(r)
        order = t["top3"]; idx = g.index
        if not set(order) <= set(g["no"].astype(int)): continue
        # 払戻の3頭に1〜3着を付け、残りの完走馬は元の着順の順で4着から付け直す
        rest = g[~g["no"].astype(int).isin(order) & g["pos"].notna()].sort_values("pos")
        newpos = {no: i + 1 for i, no in enumerate(order)}
        for k, (_, row) in enumerate(rest.iterrows()):
            newpos[int(row["no"])] = 4 + k
        before = g.set_index(g["no"].astype(int))["pos"].to_dict()
        df.loc[idx, "pos"] = [newpos.get(int(no), np.nan) if not np.isnan(p) else p for no, p in zip(g["no"], g["pos"].astype(float))]
        changed.append({"rid": rid, "pay_order": order, "pos_top3_before": [no for no, p in sorted(before.items(), key=lambda x: (np.inf if x[1] != x[1] else x[1]))][:3]})
    return df, changed


def settle(bets, race, kind):
    """採点：bets [(組, 賭け金)] → [(戻り or None, 状態)]。
    取消・除外の馬を含む組は返還。払戻が無いときは status に従う（返還（不成立）だけ返還。判定不能は None＝採点しない）"""
    from scoring import TOKUBARAI, key, scratched
    p = pays(race, kind); sc = scratched(race); st = status(race, kind); out = []
    toku = any("特払" in k for k in p)
    for combo, stake in bets:
        if any(int(h) in sc for h in combo):
            out.append((stake, "返還（取消・除外）"))
        elif st == "返還（不成立）":
            out.append((stake, st))
        elif st.startswith("判定不能") or st == "発売なし":
            out.append((None, st))
        elif toku:
            out.append((TOKUBARAI * stake / 100, "特払い"))
        else:
            out.append((p.get(key(combo, kind), 0) * stake / 100, "確定"))
    return out
