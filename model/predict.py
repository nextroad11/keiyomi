"""開催日の予想と記録（1分ごとに daily.py のあとで呼ばれる）。

- 最新の締切前オッズで、各馬の AI 確率・1番人気が飛ぶ確率・3連単1万円以上の確率・3連複/3連単の買い目を計算。
- 記録用の買い目：3連複・3連単のオッズが「5分前」以降に取れた最初の時点で固定する（あとから変えない）。
  5分前が取れなかったレースは10分前のものを使い、その旨を残す。実際には買わない。
- 結果が出たら、固定した買い目を実際の払戻で採点して paper/records.json に足す。

保存先（data ブランチ、暗号化）: pred/YYYYMMDD.json、pred/index.json、paper/records.json
使い方（GitHub Actions 内）: APP_PASS=... python model/predict.py --data data --odds odds
"""
from __future__ import annotations

import argparse
import os
import base64
import datetime as dt
import json
import pickle
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scraper"))
import exotic as X  # noqa: E402
import features as F  # noqa: E402
import odds_codec  # noqa: E402
import prod  # noqa: E402
import stage  # noqa: E402
import snapshot  # noqa: E402
import notify  # noqa: E402
from store import Store  # noqa: E402

JST = ZoneInfo("Asia/Tokyo")
FREEZE_AT = 5.5     # この分数以内のオッズで記録用の買い目を固定
FALLBACK_AT = 10.5  # 5分前が取れず発走した場合に使う時点


def feature_rows(D, live, model, cache_dir: Path) -> pd.DataFrame:
    date = live["date"]
    have = {rid for rid, r in live["races"].items() if r.get("card")}
    f = cache_dir / f"keiyomi_feat_{date}_{model['version'].replace(' ', '_').replace(':', '')}.pkl"
    if f.exists():
        cached = pickle.loads(f.read_bytes())
        if have <= set(cached["rid"].unique()):
            return cached
    dates = sorted(p.stem for p in (D.data / "enc" / "results").glob("*.json") if p.stem < date)
    hist = F.runners_frame(prod.load_results(D, dates))
    today = prod.today_frame(live)
    df = prod.build_features(hist, today, model["fig_end"])
    out = df[df["date"] == date].copy()
    f.write_bytes(pickle.dumps(out))
    print(f"特徴量を作りました（今日 {out.rid.nunique()}レース・{len(out)}頭）", flush=True)
    return out


def nobet_reason(pf, okf, of):
    """3連複の見送り理由（prod.RULES の条件を上から順に見る）"""
    r = prod.RULES["trio"]
    if pf is None or okf.sum() == 0:
        return "3連複オッズなし"
    ev = pf * of; a = okf & (ev >= r["th"])
    if not a.any():
        return f"期待値{r['th']:g}以上の組なし"
    b = a & (pf >= r["pmin"])
    if not b.any():
        return f"期待値{r['th']:g}以上は確率1%未満のみ"
    if not (b & (of >= r["omin"])).any():
        return f"期待値{r['th']:g}以上・確率1%以上はオッズ10倍未満のみ"
    return "買い"


def _b16(a) -> str:
    return base64.b64encode(np.asarray(a, dtype=np.float16).tobytes()).decode()


EXTRA_EX = ("15", "20")   # 発走前データの保存（config/collect.json）で増やせる3連系・2連系オッズの時点。予想には使わない（保存するだけ）


def legacy_ex(snaps: dict) -> dict:
    """追加の時点（15分前など）だけを外す。それ以外（30・10・5・3・1分前、「前日」など）はそのまま。
    設定なしでは追加の時点が無いので何も変わらない（独立監査 第5回 条件A、第6回 問題1：以前の版は「前日」なども捨てていた）"""
    return {k: v for k, v in (snaps or {}).items() if k not in EXTRA_EX}


def latest(snaps: dict):
    best = None
    for m, v in (snaps or {}).items():
        if v and (best is None or v["mins"] < best["mins"]):
            best = v
    return best


def combo_str(n_idx, nos, ordered):
    return ("→" if ordered else "-").join(str(nos[i]) for i in n_idx)


# 予想の根拠：どの項目がその馬の評価を上げた・下げたか（重み×その馬のレース内の偏差）
WHY = {"fig_last": "走破タイム", "fig_best": "走破タイム", "fig_mean": "走破タイム", "f3_last": "上がりの速さ", "f3_best": "上がりの速さ",
       "pos_last": "近走の着順", "pos_mean": "近走の着順", "front": "先行力", "days": "休み明け", "dist_chg": "距離の変更",
       "cls_chg": "クラスの変更", "surf_new": "芝・ダート替わり", "debut": "初出走", "runs_log": "出走経験", "jk_rate": "騎手の勝率",
       "weight": "斤量", "body_diff": "馬体重の増減", "age": "年齢", "female": "牝馬"}


def _version(r, model):
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "nexus"))
        from versions import version_for
        return version_for(str(r.get("date") or dt.datetime.now(JST).strftime("%Y%m%d")), model.get("version"))
    except Exception:  # noqa: BLE001
        return model.get("version")


def why_of(row, W3):
    """[(項目, 寄与)] を寄与の大きい順に、上げた2つ・下げた1つまで"""
    agg = {}
    for k, c in enumerate(F.FEATURES):
        v = float(row.get("z_" + c, 0) or 0) * float(W3[k + 1])
        agg[WHY[c]] = agg.get(WHY[c], 0.0) + v
    pos = sorted([(k, v) for k, v in agg.items() if v > 0.01], key=lambda x: -x[1])[:2]
    neg = sorted([(k, v) for k, v in agg.items() if v < -0.01], key=lambda x: x[1])[:1]
    return [[k, round(v, 3)] for k, v in pos + neg]


def predict_race(rid, r, rows, ex_snaps, model):
    card = r.get("card") or {}
    tf = latest(r.get("tf"))
    odds_now = {int(k): v for k, v in (tf or {}).get("odds", {}).items()}
    g = rows[rows.rid == rid].copy()
    if not len(g):
        return None
    for i, x in g.iterrows():
        o = odds_now.get(int(x["no"]))
        if o:
            g.at[i, "odds"] = o.get("win"); g.at[i, "body"] = o.get("body"); g.at[i, "body_diff"] = o.get("body_diff")
    out = {"rid": rid, "post": r.get("post"), "venue": r.get("venue"), "rno": r.get("rno"), "name": card.get("name"),
           "surface": card.get("surface"), "distance": card.get("distance"), "going": card.get("going"), "cls": card.get("cls"),
           "n": len(card.get("runners", [])), "odds_at": tf["at"] if tf else None, "odds_mins": tf["mins"] if tf else None, "horses": []}
    names = {x["no"]: x for x in card.get("runners", []) if x.get("no") is not None}
    out["_snap"] = {"tf": tf, "ex": latest(legacy_ex(ex_snaps)), "feats": [], "probs": None}   # 予測時点の記録用（保存前に取り外す）
    gg = g[g["odds"].notna() & (g["odds"] > 1)]
    if len(gg) < 3:
        out["horses"] = [{"no": int(no), "name": x.get("name"), "jockey": x.get("jockey"), "odds": None} for no, x in sorted(names.items())]
        out["note"] = "単勝オッズが取得不可のため、AIの確率はまだ出せません"
        return out
    gg = prod.zscore_race(gg)
    try:
        cols = ["no", "odds", "p_mkt", "logp_mkt"] + [c for c in F.FEATURES if c in gg] + [z for z in prod.Z if z in gg]
        out["_snap"]["feats"] = [{k: (None if (isinstance(v, float) and v != v) else (v.item() if hasattr(v, "item") else v)) for k, v in rec.items()}
                                 for rec in gg[cols].to_dict("records")]
    except Exception as e:  # noqa: BLE001
        print("記録用の特徴量を作れず", e)
    s_ai, s_mk = prod.strengths(gg, model["W3"], model["WM"])
    nos = sorted(int(n) for n in gg["no"])
    idx = {int(no): i for i, no in enumerate(gg["no"])}
    sa = np.array([s_ai[idx[n]] for n in nos]); sm = np.array([s_mk[idx[n]] for n in nos])
    n = len(nos)
    pt = X.pl_tri(sa); P, C, M = X.perms(n)
    top3 = np.zeros(n)
    for j in range(3):
        np.add.at(top3, P[:, j], pt)
    top2 = np.zeros(n)
    for j in range(2):
        np.add.at(top2, P[:, j], pt)
    rank = np.argsort(-sa)
    marks = {nos[i]: prod.MARKS[k] for k, i in enumerate(rank[:5])}
    fav = int(gg.loc[gg["odds"].idxmin(), "no"])
    ptm = X.pl_tri(sm)
    for no, x in sorted(names.items()):
        i = nos.index(no) if no in nos else None
        o = odds_now.get(no, {})
        out["horses"].append({
            "no": int(no), "waku": x.get("waku"), "name": x.get("name"), "jockey": x.get("jockey"), "weight": x.get("weight"),
            "sexage": x.get("sexage"), "body": o.get("body"), "body_diff": o.get("body_diff"),
            "odds": o.get("win") if o else x.get("odds"), "mark": marks.get(no, ""),
            "ai": round(float(sa[i]), 4) if i is not None else None, "mkt": round(float(gg.loc[gg.no == no, "p_mkt"].iloc[0]), 4) if i is not None else None,
            "ai3": round(float(top3[i]), 4) if i is not None else None,
            "ai2": round(float(top2[i]), 4) if i is not None else None,
            "why": why_of(gg.loc[gg.no == no].iloc[0], model["W3"]) if i is not None else [],
            "debut": bool(gg.loc[gg.no == no, "debut"].iloc[0] == 1) if i is not None and "debut" in gg else None,
            "past": [(p or {}).get("pos_text") for p in (x.get("past") or [])],
        })
    out["data"] = {"odds_at": out.get("odds_at"), "n": n, "body": int(sum(1 for h in out["horses"] if h.get("body"))),
                   "debut": int(sum(1 for h in out["horses"] if h.get("debut")))}
    out["ver"] = _version(r, model)
    out["fav"] = fav
    out["favout"] = round(float(1 - top3[nos.index(fav)]), 4)
    ex = latest(legacy_ex(ex_snaps))
    if ex and sorted(ex["nos"]) == sorted(ex["nos"]):
        enos = sorted(ex["nos"])
        tri = odds_codec.unpack(enos, ex["tri"], True); trio = odds_codec.unpack(enos, ex["trio"], False)
        # 取消の馬を除いた並びに合わせる
        o_t = np.array([tri.get(tuple(nos[i] for i in p), 0.0) for p in P])
        o_f = np.array([trio.get(tuple(nos[i] for i in c), 0.0) for c in C])
        st = None
        if model.get("ST") and "t2" in model["BW"]:
            gs = gg.set_index(gg["no"].astype(int)).loc[nos]
            st = stage.tri_probs(gs[["logp_mkt"] + prod.Z].to_numpy(float), gs["logp_mkt"].to_numpy(float), model["ST"])
        probs, _ = prod.exotic_probs(sa, sm, o_t, o_f, model["BW"], stage=st)
        pk = prod.picks(n, probs, o_t, o_f)
        p_t, _ = probs["t"]; p_f, _ = probs["f"]
        try:
            out["_snap"]["probs"] = {"nos": nos, "win": [round(float(v), 6) for v in sa], "trio": _b16(p_f) if p_f is not None else None, "tri": _b16(p_t) if p_t is not None else None}
        except Exception as e:  # noqa: BLE001
            print("記録用の確率を作れず", e)
        out["ex_at"], out["ex_mins"] = ex["at"], ex["mins"]
        # ほかの券種（検証中）
        if ex.get("pairs") or odds_now:
            pr = {k: odds_codec.unpack_pairs(enos, v, k) for k, v in (ex.get("pairs") or {}).items()}
            wk = [names.get(no, {}).get("waku") for no in nos]
            out["others"] = prod.pair_picks(sa, sm, nos, wk, {k: v.get("win") for k, v in odds_now.items()},
                                            {k: v.get("pmin") for k, v in odds_now.items()}, pr)
        out["man"] = round(float(p_t[o_t >= 100].sum()), 4) if p_t is not None else None
        # 全レースの仮想予想（買い・見送りに関係なく記録。実際には買わない）
        okf = probs["f"][1]
        q_f, _ = X.market_prob(o_f)
        if p_f is not None:
            evf = np.where(okf, p_f * o_f, 0)
            top = np.argsort(-np.where(okf, p_f, -1))[:5]
            out["reason"] = nobet_reason(p_f, okf, o_f); out["maxev"] = round(float(evf.max()), 3)
            out["_virt"] = {"reason": nobet_reason(p_f, okf, o_f), "maxev": round(float(evf.max()), 3), "nos": nos,
                            "top": [{"c": combo_str(C[i], nos, False), "p": round(float(p_f[i]), 4), "q": round(float(q_f[i]), 4), "o": float(o_f[i])} for i in top],
                            "pf": _b16(p_f), "qf": _b16(q_f)}
        out["trio"] = [{"c": combo_str(C[i], nos, False), "p": round(float(p_f[i]), 4), "o": float(o_f[i]), "ev": round(float(p_f[i] * o_f[i]), 3)} for i in pk["trio"]]
        out["tri"] = [{"c": combo_str(P[i], nos, True), "p": round(float(p_t[i]), 5), "o": float(o_t[i]), "ev": round(float(p_t[i] * o_t[i]), 3)} for i in pk["tri"]]
        # 記録だけのパターン（本線・大穴）
        wodds = {int(k): (v or {}).get("win") for k, v in odds_now.items()}
        w1 = np.array([wodds.get(nos[i]) or float(gg.loc[gg.no == nos[i], "odds"].iloc[0]) for i in P[:, 0]], dtype=float)
        pp = prod.pattern_picks(n, probs, o_t, o_f, w1)
        out["pat"] = {
            "honsen": [{"c": combo_str(C[i], nos, False), "p": round(float(p_f[i]), 4), "o": float(o_f[i]), "y": prod.PATTERNS["honsen"]["unit"]} for i in pp.get("honsen", [])],
            "ana": [{"c": combo_str(P[i], nos, True), "p": round(float(p_t[i]), 5), "o": float(o_t[i]), "y": prod.PATTERNS["ana"]["unit"]} for i in pp.get("ana", [])]}
        # 比較用の記録（お金は賭けない）：12/14 までの3連複の条件。失敗しても本体の予想は止めない
        try:
            if p_f is not None:
                for name, r in prod.RULES_PAPER.items():
                    evp = p_f * o_f
                    idx = np.where(okf & (evp >= r["th"]) & (p_f >= r["pmin"]) & (o_f >= r["omin"]))[0]
                    idx = idx[np.argsort(-evp[idx])]
                    out["pat"][name] = [{"c": combo_str(C[i], nos, False), "p": round(float(p_f[i]), 4), "o": float(o_f[i]), "ev": round(float(evp[i]), 3), "y": 100} for i in idx]
        except Exception as e:  # noqa: BLE001
            print("比較用の記録に失敗", e)
        # 参考：AIの確率が高い3連複の上位（買い目ではない）
        if p_f is not None:
            top = np.argsort(-p_f)[:5]
            out["trio_top"] = [{"c": combo_str(C[i], nos, False), "p": round(float(p_f[i]), 4), "o": float(o_f[i]), "ev": round(float(p_f[i] * o_f[i]), 3)} for i in top]
    return out


def score(paper, race_res):
    pay = race_res.get("pay", {})
    def hit(kind, picks):
        rows = pay.get(kind, [])
        won = {r["combo"].replace(" ", "") for r in rows}
        y = 0
        for pk in picks:
            key = pk["c"].replace("→", "-")
            for r in rows:
                if r["combo"].replace(" ", "") == key:
                    y += r["yen"]
        return y
    t = {"trio": {"pts": len(paper["trio"]), "ret": hit("3連複", paper["trio"])},
         "tri": {"pts": len(paper["tri"]), "ret": hit("3連単", paper["tri"])}}
    t["others"] = {k: {"pts": len(v), "ret": hit(k, v)} for k, v in (paper.get("others") or {}).items()}
    # 実際の金額での成績（本番の賭け方）
    def money(kind, picks):
        rows = {r["combo"].replace(" ", ""): r["yen"] for r in pay.get(kind, [])}
        cost = sum(x.get("y", 0) for x in picks)
        ret = sum(rows.get(x["c"].replace("→", "-"), 0) * x.get("y", 0) / 100 for x in picks)
        return {"cost": cost, "ret": round(ret)}
    t["money"] = {"trio": money("3連複", paper["trio"]), "tri": money("3連単", paper["tri"]), "ana": money("3連単", paper.get("ana", []))}
    t["pat"] = {"honsen": money("3連複", (paper.get("pat") or {}).get("honsen", [])), "ana": money("3連単", (paper.get("pat") or {}).get("ana", []))}
    for name in prod.RULES_PAPER:   # 比較用（3連複）。記録が無い古い買い目では付けない
        if name in (paper.get("pat") or {}):
            t["pat"][name] = dict(money("3連複", paper["pat"][name]), pts=len(paper["pat"][name]))
    t["trio_pay"] = (pay.get("3連複") or [{}])[0].get("yen"); t["tri_pay"] = (pay.get("3連単") or [{}])[0].get("yen")
    order = sorted([x for x in race_res.get("runners", []) if x.get("pos")], key=lambda x: x["pos"])[:3]
    t["top3"] = [x["no"] for x in order]
    return t


def virt_score(v, race_res):
    """仮想予想の採点：AIの1番手の3連複（100円）と、当たった組に付けていた確率（AI・人気）"""
    order = sorted([x for x in race_res.get("runners", []) if x.get("pos")], key=lambda x: x["pos"])[:3]
    top3 = tuple(sorted(x["no"] for x in order))
    pay = (race_res.get("pay", {}).get("3連複") or [{}])[0].get("yen", 0)
    out = {"top3": list(top3), "trio_pay": pay}
    if not v.get("top") or len(top3) < 3:
        return out
    c1 = tuple(int(t) for t in v["top"][0]["c"].split("-"))
    out["top1_hit"] = c1 == top3; out["top1_ret"] = pay if c1 == top3 else 0
    nos = v.get("nos")
    if nos and all(t in nos for t in top3):
        _, C, _ = X.perms(len(nos))
        j = np.where((C == sorted(nos.index(t) for t in top3)).all(1))[0]
        if len(j):
            pf = np.frombuffer(base64.b64decode(v["pf"]), dtype=np.float16); qf = np.frombuffer(base64.b64decode(v["qf"]), dtype=np.float16)
            out["p_win"] = float(pf[j[0]]); out["q_win"] = float(qf[j[0]])
    return out


def _send(kind, p, q):
    """買い目の通知。本文は 3連複・3連単の組と金額、合計、当たった場合の払戻の目安"""
    lines, tot = [], 0
    for key, name in (("trio", "3連複"), ("tri", "3連単"), ("ana", "3連単・大穴")):
        xs = [x for x in q.get(key, []) if x.get("y")]
        if not xs:
            continue
        lines.append(f"【{name}】{len(xs)}点")
        for x in xs:
            lines.append(f"{x['c']}  {x['y']:,}円（{x['o']:.1f}倍）"); tot += x["y"]
    if prod.REAL_BUY:
        head = "予告（まだ変わります）" if kind == "pre" else "確定・購入してください"
    else:
        head = "予告（記録だけ）" if kind == "pre" else "確定（記録だけ・購入停止中）"
    title = f"{p.get('venue','')}{p.get('rno','')}R {p.get('post','')} {head}"
    body = ("" if prod.REAL_BUY else "※購入停止中。仮想購入として記録します。\n") + f"合計 {tot:,}円\n" + "\n".join(lines)
    try:
        notify.send(title, body, 5 if kind == "fix" else 3)
    except Exception as e:  # noqa: BLE001
        print("通知できず", e)


def _snap_save(D, rid, date, r, snapd, p, model, late):
    """予測時点の記録を残す（model/snapshot.py）。失敗しても予想・通知・保存は止めない。"""
    try:
        snapd = snapd or {}
        cfg = {"rules": prod.RULES, "rules_paper": prod.RULES_PAPER, "patterns": prod.PATTERNS, "scale": prod.SCALE, "types": prod.BET_TYPES,
               "real_buy": prod.REAL_BUY, "race_cap": prod.RACE_CAP, "day_cap": prod.DAY_CAP, "tri_race_cap": prod.TRI_RACE_CAP, "tri_unit": prod.TRI_UNIT, "freeze_at": FREEZE_AT}
        s = snapshot.build(rid, date, r, snapd.get("tf"), snapd.get("ex"), snapd.get("feats"), dict(p, probs=snapd.get("probs")), model, cfg, late=late)
        if snapshot.save(D, s):
            print(f"予測時点の記録 {rid} 欠け:{s['missing']}")
    except Exception as e:  # noqa: BLE001
        print("予測時点の記録に失敗", rid, e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--odds", default="odds")
    ap.add_argument("--date", default=None)
    ap.add_argument("--cache", default="/tmp")
    ap.add_argument("--redo-ref", action="store_true", help="結果を取り直したあと：確定オッズでの参考の買い目を作り直す")
    a = ap.parse_args()
    D, O = Store(Path(a.data)), Store(Path(a.odds))
    D.data = Path(a.data)
    date = a.date or dt.datetime.now(JST).strftime("%Y%m%d")
    model = D.read("model.json")
    if not model:
        print("model.json がまだありません（学習を先に）"); return
    live = D.read(f"live/{date}.json")
    if not live or not live.get("races"):
        print(f"{date} の予定がありません"); return
    rows = feature_rows(D, live, model, Path(a.cache))
    exl = O.read(f"live/{date}.json", {"races": {}})["races"]
    res = D.read(f"results/{date}.json", {"races": {}})["races"]
    exf = O.read(f"exotic/{date}.json", {"races": {}})["races"]
    old = D.read(f"pred/{date}.json", {"date": date, "races": {}})
    V = D.read(f"virt/{date}.json", {"date": date, "races": {}}); v_old = json.dumps(V, sort_keys=True)
    new = {"date": date, "model": model["version"], "scale": prod.SCALE, "races": {}}
    alerts = []; frozen_now = 0
    day_used, day_ev, cap, tri_used = 0, 0.0, prod.DAY_CAP, 0
    for rid, r in sorted(live["races"].items(), key=lambda kv: kv[1].get("post") or ""):
        prev = old["races"].get(rid, {})
        p = predict_race(rid, r, rows, exl.get(rid), model) or {"rid": rid, "post": r.get("post"), "venue": r.get("venue"), "rno": r.get("rno")}
        # 金額（本線の3連複と、試験運用の3連単）。決まっていない買い目は、いまの残り予算で仮に計算する
        if cap == prod.DAY_CAP and day_ev >= prod.BIG_EV:
            cap = prod.BIG_CAP
        room = cap - day_used - tri_used   # 3連複と3連単を合わせた1日の上限
        # 実際にお金を賭ける券種だけに金額を付ける（config/bet.json の types）。ほかは記録だけ（100円均等の参考成績）
        if "trio" in prod.BET_TYPES and p.get("trio"):
            for x, v in zip(p["trio"], prod.stakes(p["trio"], room)):
                x["y"] = v
        # 3連単：tri_unit があれば1点その金額の均等、無ければ期待値に応じた金額。1レースの上限と1日の残りまで
        if "tri" in prod.BET_TYPES and p.get("tri"):
            trio_now = sum(x.get("y", 0) for x in p.get("trio", []))
            tri_room = min(prod.TRI_RACE_CAP, prod.TRI_DAY_CAP - tri_used, room - trio_now)
            tri_st = prod.flat_stakes(len(p["tri"]), prod.TRI_UNIT, tri_room) if prod.TRI_UNIT else prod.stakes(p["tri"], tri_room)
            for x, v in zip(p["tri"], tri_st):
                if v:
                    x["y"] = v
                else:
                    x.pop("y", None)
        # 大穴（3連単・人気薄が1着）：本番。1点100円、1レースの上限まで、1日の上限（3連複・3連単と合わせて）の残りで
        if "ana" in prod.BET_TYPES and (p.get("pat") or {}).get("ana"):
            used_now = sum(x.get("y", 0) for x in p.get("trio", []) + p.get("tri", []))
            n = max(0, min(len(p["pat"]["ana"]), prod.ANA_RACE_CAP // 100, (room - used_now) // 100))
            p["ana"] = [dict(x, y=100) for x in p["pat"]["ana"][:n]]
        p["cap"] = cap
        virt = p.pop("_virt", None)
        snapd = p.pop("_snap", None)
        if "paper" in prev:
            p["paper"] = prev["paper"]
        elif p.get("ex_mins") is not None and p["ex_mins"] <= FREEZE_AT:
            p["paper"] = {"mins": p["ex_mins"], "at": p["ex_at"], "trio": p.get("trio", []), "tri": p.get("tri", []), "ana": p.get("ana", []), "others": p.get("others", {}), "pat": p.get("pat", {})}
            _snap_save(D, rid, date, r, snapd, p, model, late=False)
        elif rid in res and p.get("ex_mins") is not None and p["ex_mins"] <= 30.5:
            # 5分前が取れずに発走した：取れた中で一番遅い締切前のオッズで固定（何分前かを残す）
            p["paper"] = {"mins": p["ex_mins"], "at": p["ex_at"], "trio": p.get("trio", []), "tri": p.get("tri", []), "ana": p.get("ana", []), "others": p.get("others", {}), "pat": p.get("pat", {}), "late": True}
            _snap_save(D, rid, date, r, snapd, p, model, late=True)
        if "paper" in p and "paper" not in prev:
            frozen_now += 1
        # 仮想予想：記録用の買い目を固定したのと同じ時点で固定する
        if "paper" in p and rid not in V["races"]:
            V["races"][rid] = dict(virt or {"reason": "3連複オッズなし"}, mins=p["paper"]["mins"], late=p["paper"].get("late", False),
                                   bet=bool(p["paper"].get("trio")), venue=p.get("venue"), rno=p.get("rno"),
                                   approx="paper" in prev)  # 後から作った分は、固定時点ではなく最後のオッズでの計算
        if rid in res and rid not in V["races"]:
            V["races"][rid] = {"reason": "締切前のオッズが取れず", "bet": False, "venue": p.get("venue"), "rno": p.get("rno")}
        if rid in res and "score" not in V["races"].get(rid, {}):
            V["races"][rid]["score"] = virt_score(V["races"][rid], res[rid])
        # スマホへの通知：10分前ごろに予告（仮の買い目）、5分前に確定。買い目のあるレースだけ、それぞれ1回
        p["notified"] = list(prev.get("notified", []))
        picks = lambda q: [x for x in q.get("trio", []) + q.get("tri", []) + q.get("ana", []) if x.get("y")]
        if rid not in res:
            if "paper" in p and "paper" not in prev and not p["paper"].get("late") and "fix" not in p["notified"]:
                p["notified"].append("fix")
                if picks(p["paper"]):
                    alerts.append(("fix", p, p["paper"]))
            elif "paper" not in p and p.get("ex_mins") is not None and p["ex_mins"] <= 10.5 and "pre" not in p["notified"] and picks(p):
                p["notified"].append("pre"); alerts.append(("pre", p, p))
        if "paper" in p:
            for x in p["paper"].get("trio", []):
                day_used += x.get("y", 0); day_ev += x.get("y", 0) * (x["p"] * x["o"] - 1)
            tri_used += sum(x.get("y", 0) for x in p["paper"].get("tri", []) + p["paper"].get("ana", []))
        if rid in res:
            p["result"] = score(p.get("paper") or {"trio": [], "tri": []}, res[rid])
            if "paper" not in p:
                p["result"]["no_paper"] = True  # 締切前の3連オッズが取れなかった
                # 参考：確定オッズで計算した買い目（実際には選べなかったので記録には入れない）
                if "ref" in prev and not a.redo_ref:
                    p["ref"] = prev["ref"]
                elif rid in exf:
                    fin = res[rid].get("odds_final") or {}
                    r2 = dict(r); r2["tf"] = {"確定": {"mins": 0, "at": "確定", "odds": fin}}
                    v = exf[rid]
                    q = predict_race(rid, r2, rows, {"確定": {"mins": 0, "at": "確定", "nos": v["nos"], "tri": v["tri"], "trio": v["trio"]}}, model)
                    if q and "trio" in q:
                        ref = {"trio": q["trio"], "tri": q["tri"]}
                        p["ref"] = {**ref, "result": score(ref, res[rid])}
            # 発走後は、締切前の最後の予想のまま残す（確定オッズで計算し直さない）
            for k in ("horses", "trio", "tri", "trio_top", "others", "man", "favout", "odds_at", "odds_mins", "ex_at", "ex_mins", "fav"):
                if k in prev:
                    p[k] = prev[k]
        new["races"][rid] = p
    for kind, p, q in alerts:
        _send(kind, p, q)
    if alerts or frozen_now:
        # 買い目を確定した・通知を送った回は、5分ごとの保存を待たずにすぐ保存してもらう（アプリへの反映を早める）
        try:
            Path(os.environ.get("KEIYOMI_SAVE_NOW", "/tmp/keiyomi_save_now")).touch()
        except OSError:
            pass
    if json.dumps(V, sort_keys=True) != v_old:
        D.write(f"virt/{date}.json", V)
    if json.dumps(new, sort_keys=True) != json.dumps(old, sort_keys=True):
        D.write(f"pred/{date}.json", new)
        idx = D.read("pred/index.json", {"dates": []})
        if date not in idx["dates"]:
            idx["dates"] = sorted(idx["dates"] + [date]); D.write("pred/index.json", idx)
        # 記録（採点済みのものだけ）
        rec = D.read("paper/records.json", {"races": {}})
        changed = False
        for rid, p in new["races"].items():
            if "result" in p and "paper" in p:
                row = {"date": date, "rid": rid, "venue": p.get("venue"), "rno": p.get("rno"), "name": p.get("name"),
                       "mins": p["paper"]["mins"], "late": p["paper"].get("late", False), **p["result"]}
                if rec["races"].get(rid) != row:
                    rec["races"][rid] = row; changed = True
        if changed:
            D.write("paper/records.json", rec)
        print(f"{date}: 予想 {len(new['races'])}レース / 記録 {sum(1 for p in new['races'].values() if 'paper' in p)} / 採点 {sum(1 for p in new['races'].values() if 'result' in p)}")


if __name__ == "__main__":
    main()
