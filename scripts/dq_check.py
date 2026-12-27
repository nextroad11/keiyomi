"""軽量なデータ品質検査（DQ チェッカー）：開催日ごとに、取るはずのデータが揃っているかと、壊れていないかを数える。
方針転換の指示書（2026-12-27）第4節。確認の道具 v9 の代わり（改ざんの検出はしない。揃い具合と構造の異常を見るだけ）。

見ること（開催日ごと・レースごと）
  1 出馬表：予定の全レースに出走馬がいる
  2 発走前オッズ：単複と3連系の締切5分前の時点がある（取れなかった時点は欠けとして数える）
  3 発走後受信（after_post）：時点の取得時刻が発走時刻より後になっている数
  4 結果：予定の全レースに結果がある。結果の頭数が出馬表（取消・除外を除く）より少なく5頭以下＝速報だけの疑い。1〜3着がそろう
  5 確定オッズ：単勝の確定オッズと、確定の3連複・3連単（組の数が頭数と合う）がある
  6 払戻率の範囲：単勝の確定オッズの逆数の和（1.15〜1.35）と、確定3連複の逆数の和（1.17〜1.40）が範囲の外＝読み取りの破損の疑い
  7 固定予想：締切5分前で買い目を固定した記録（pred の paper）がある。遅れの印
出力は件数とレースIDだけ（オッズや払戻の値は出さない）。終了コード 0＝問題なし、1＝構造の異常あり、2＝ファイルが無い日がある。

使い方（合言葉 APP_PASS が要る。GitHub Actions の中で）：
  python scripts/dq_check.py --data data --odds odds --from 20261124 --to 20261227
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
from store import Store  # noqa: E402

SCRATCH = ("取消", "除外")
WIN_SUM = (1.15, 1.35)    # 単勝の確定オッズの逆数の和の範囲。2016-12〜2026-11 の 34,346レースで 0.1%〜99.9% が 1.174〜1.312
TRIO_SUM = (1.17, 1.40)   # 確定3連複の逆数の和の範囲。同じ期間の 33,125レースで 0.1%〜99.9% が 1.179〜1.363


def _t(s):
    try:
        return dt.datetime.fromisoformat(s)
    except Exception:  # noqa: BLE001
        return None


def _post(date, hm):
    try:
        return dt.datetime.strptime(date + hm, "%Y%m%d%H:%M").replace(tzinfo=dt.timezone(dt.timedelta(hours=9)))
    except Exception:  # noqa: BLE001
        return None


def _nfin(race):
    return sum(1 for x in race.get("runners", []) if x.get("pos") is not None)


def check_day(D, O, date):
    live = D.read(f"live/{date}.json", None)
    if not live or not live.get("races"):
        return {"date": date, "missing": "予定（live）が無い"}
    res = (D.read(f"results/{date}.json", {"races": {}}) or {}).get("races", {})
    exl = (O.read(f"live/{date}.json", {"races": {}}) or {}).get("races", {})
    exf = (O.read(f"exotic/{date}.json", {"races": {}}) or {}).get("races", {})
    pred = (D.read(f"pred/{date}.json", {"races": {}}) or {}).get("races", {})
    C = {k: [] for k in ("出馬表なし", "単複5分前なし", "3連系5分前なし", "発走後受信", "結果なし", "速報だけの疑い", "1〜3着がそろわない",
                         "確定単勝なし", "確定3連系なし", "確定3連系の組の数が合わない", "単勝の払戻率が範囲外", "3連複の払戻率が範囲外",
                         "固定予想なし", "固定予想が遅れ")}
    for rid, r in sorted(live["races"].items()):
        post = _post(date, r.get("post") or "")
        card = (r.get("card") or {}).get("runners") or r.get("runners") or []
        starters = [x for x in card if (x.get("pos_text") or x.get("note") or "") not in SCRATCH]
        if len(card) < 2:
            C["出馬表なし"].append(rid)
        tf5 = (r.get("tf") or {}).get("5"); ex5 = (exl.get(rid) or {}).get(5) or (exl.get(rid) or {}).get("5")
        if not tf5:
            C["単複5分前なし"].append(rid)
        if not ex5:
            C["3連系5分前なし"].append(rid)
        for v in list((r.get("tf") or {}).values()) + list((exl.get(rid) or {}).values()):
            at = _t((v or {}).get("at") or "")
            if at and post and at > post:
                C["発走後受信"].append(rid); break
        rr = res.get(rid)
        if not rr:
            C["結果なし"].append(rid)
        else:
            n_res = len(rr.get("runners", []))
            if n_res <= 5 and len(starters) > n_res:
                C["速報だけの疑い"].append(rid)
            if sorted(p for p in (x.get("pos") for x in rr.get("runners", [])) if p in (1, 2, 3))[:3] != [1, 2, 3] and _nfin(rr) >= 3:
                C["1〜3着がそろわない"].append(rid)
            of = rr.get("odds_final") or {}
            wins = [v.get("win") for v in of.values() if (v or {}).get("win")]
            if not wins:
                C["確定単勝なし"].append(rid)
            elif not (WIN_SUM[0] <= sum(1 / w for w in wins) <= WIN_SUM[1]):
                C["単勝の払戻率が範囲外"].append(rid)
        fx = exf.get(rid)
        if not fx:
            if rr:
                C["確定3連系なし"].append(rid)
        else:
            n = len(fx.get("nos", []))
            try:
                tri = len(base64.b64decode(fx["tri"])) // 4; trio = base64.b64decode(fx["trio"])
                if tri != n * (n - 1) * (n - 2):
                    C["確定3連系の組の数が合わない"].append(rid)
                vals = [int.from_bytes(trio[i:i + 4], "little") / 10 for i in range(0, len(trio), 4)]
                s = sum(1 / v for v in vals if v > 0)
                if not (TRIO_SUM[0] <= s <= TRIO_SUM[1]):
                    C["3連複の払戻率が範囲外"].append(rid)
            except Exception:  # noqa: BLE001
                C["確定3連系の組の数が合わない"].append(rid)
        p = (pred.get(rid) or {}).get("paper")
        if rr and not p:
            C["固定予想なし"].append(rid)
        elif p and p.get("late"):
            C["固定予想が遅れ"].append(rid)
    return {"date": date, "races": len(live["races"]), "counts": {k: len(v) for k, v in C.items()}, "examples": {k: v[:5] for k, v in C.items() if v}}


STRUCT = ("出馬表なし", "速報だけの疑い", "1〜3着がそろわない", "確定3連系の組の数が合わない", "単勝の払戻率が範囲外", "3連複の払戻率が範囲外", "発走後受信")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data"); ap.add_argument("--odds", default="odds")
    ap.add_argument("--from", dest="d0", required=True); ap.add_argument("--to", dest="d1", required=True)
    a = ap.parse_args()
    D, O = Store(Path(a.data)), Store(Path(a.odds))
    dates = sorted(p.stem for p in (Path(a.data) / "enc" / "live").glob("*.json") if a.d0 <= p.stem <= a.d1)
    out = [check_day(D, O, d) for d in dates]
    rc = 0
    for x in out:
        if "missing" in x:
            print(x["date"], x["missing"]); rc = max(rc, 2); continue
        bad = {k: v for k, v in x["counts"].items() if v}
        print(x["date"], f"{x['races']}レース", "問題なし" if not bad else "、".join(f"{k} {v}" for k, v in bad.items()))
        for k, v in x["examples"].items():
            print("   例", k, " ".join(v))
        if any(x["counts"][k] for k in STRUCT):
            rc = max(rc, 1)
    print(json.dumps({"dates": len(dates), "rc": rc}, ensure_ascii=False))
    print("結果:", {0: "問題なし", 1: "構造の異常あり", 2: "ファイルが無い日あり"}[rc], "（揃い具合と構造だけを見ている。改ざんの検出はしない）")
    sys.exit(rc)


if __name__ == "__main__":
    main()
