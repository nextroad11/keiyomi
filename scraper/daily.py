"""開催日の取得（1回呼ぶごとに「いまやること」だけをやって終わる。1分おきに呼ばれる前提）。

1. 朝：出馬表の開催選択 → 今日の各場のレース一覧 → 各レースの出馬表（前走4回分・オッズ・人気）。
2. 締切前：発走の 30・20・15・10・5・3・1 分前に単勝・複勝オッズ（馬体重つき）。
   枠連・馬連・ワイド・馬単・3連複・3連単は 30・10・5・3・1 分前。遅れて取れなかった時点は「取得不可」として空けておく（あとから埋めない）。
3. 発走後：結果・払戻、確定の単複・3連複・3連単オッズ。

保存先
- data ブランチ enc/live/YYYYMMDD.json   … 予定・出馬表・単複オッズの時系列
- data ブランチ enc/results/YYYYMMDD.json … 結果（過去データと同じ形）
- odds ブランチ enc/live/YYYYMMDD.json   … 3連複・3連単の締切前オッズ
- odds ブランチ enc/exotic/YYYYMMDD.json … 確定の3連複・3連単（過去データと同じ形）
- odds ブランチ enc/pairs/YYYYMMDD.json  … 確定の枠連・馬連・ワイド・馬単
今日の分が全部終わったら（または開催が無い日は）、--done-flag のファイルを作って知らせる。

使い方（GitHub Actions 内）: APP_PASS=... python scraper/daily.py --data data --odds odds --done-flag /tmp/daily_done
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
import jra  # noqa: E402
import odds_codec  # noqa: E402
import prerace  # noqa: E402
from store import Store  # noqa: E402

JST = ZoneInfo("Asia/Tokyo")
ENTRY = ("/JRADB/accessD.html", "pw01dli00/F3")  # 出馬表 開催選択（固定）
TF_MARKS = [30, 20, 15, 10, 5, 3, 1]
EX_MARKS = [30, 10, 5, 3, 1]


LEGACY_EX = tuple(EX_MARKS)   # これまでの時点。追加の時点（15分前など）は、これまでの取得が全部済んで時間が残ったときだけ取る


def _cfg(path=None) -> dict:
    """config/collect.json を読む。発走前データの保存（prerace）が入っているときだけ有効。
    ファイルが無い・読めない・形が違う・prerace が入っていない場合は空を返す＝これまでと同じ動き。どんな中身でも例外は出さない。
    ex_marks（3連系・2連系オッズを取る分前）は、これまでの時点 30・10・5・3・1 に 20・15 を足す形だけを受け付ける（違えばこれまでの時点）。"""
    try:
        c = json.loads((Path(path) if path else Path(__file__).resolve().parent.parent / "config" / "collect.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(c, dict) or c.get("prerace") is not True:
        return {}
    out = {"prerace": True, "raw": c.get("raw", True) is True, "notify_anchor": c.get("notify_anchor", False) is True, "ex_marks": list(LEGACY_EX)}
    m = c.get("ex_marks")
    if m is not None:
        if isinstance(m, list) and all(isinstance(x, int) and not isinstance(x, bool) for x in m) and set(LEGACY_EX) <= set(m) <= set(LEGACY_EX) | {20, 15}:
            out["ex_marks"] = sorted(set(m), reverse=True)
        else:
            print("config/collect.json の ex_marks が受け付けられない形です。これまでの時点で続けます")
    return out


CFG = _cfg()
EX_MARKS = list(CFG.get("ex_marks") or LEGACY_EX)
RESULT_AFTER = 12  # 発走から何分後に結果を見にいくか
BUDGET = 50  # 1回で使う秒数の目安（次の分にはみ出さない）
EXTRA_START = 20    # 追加の時点：この秒数を過ぎていたら、そのレースの分は始めない
EXTRA_PAGE = 35     # 追加の時点：この秒数を過ぎていたら、次のページは取らない（その時点は保存しない）。この後に予想と保存の時間が要るので、早めに切り上げる
EXTRA_TIMEOUT = 8   # 追加の時点：1ページの通信の待ち時間（秒）。やり直しはしない
# 第4回指示書 第3項（条件Bの解消）：追加の時点は、これまでの取得（次の分の回）を遅らせない範囲でだけ取る。
# 次の分の境目から、直近の予想と保存にかかった時間（いちばん長いもの）と余裕を引いた時刻を締め切りにする。
TIMING = os.environ.get("KEIYOMI_TIMING", "/tmp/keiyomi_timing.jsonl")   # ワークフローが1回ごとの所要時間を書く（設定ありのときだけ読む）
POST_DEFAULT = 30   # 予想と保存の時間がまだ分からないときの見込み（秒）
POST_RECENT = 10    # 直近何回ぶんの最長を見込みにするか
EXTRA_MARGIN = 5    # 締め切りの余裕（秒）


def _timing(path=None) -> list:
    """ワークフローが書いた1回ごとの所要時間（新しい順ではなく書いた順）。読めなければ空"""
    try:
        return [json.loads(x) for x in Path(path or TIMING).read_text().splitlines() if x.strip()][-50:]
    except Exception:  # noqa: BLE001
        return []


def _post_est(tm) -> float:
    xs = [float(x.get("predict", 0)) + float(x.get("save", 0)) for x in tm[-POST_RECENT:] if "predict" in x]
    return max(xs) if xs else POST_DEFAULT


def _extra_deadline(t0, tm) -> float:
    """追加の時点の締め切り（エポック秒）。この後に予想と保存が入っても、次の分の回が遅れない時刻"""
    return (int(t0) // 60 + 1) * 60 - _post_est(tm) - EXTRA_MARGIN


def _delay_note(ctx, t0, races, date, tm):
    """前の回から1分を超えて空いた（分が飛んだ）とき、発生時刻・原因の内訳・対象レース・影響範囲を取得の記録に残す"""
    if not tm or "start" not in tm[-1]:
        return
    last = tm[-1]; prev = float(last["start"])
    gap = int(t0) // 60 - int(prev) // 60
    if gap < 2 or t0 - prev > 600:   # 1分ごとの回なら gap は1。10分以上空いたのは別の実行（再起動など）として扱わない
        return
    lo, hi = (int(prev) // 60 + 1) * 60, (int(t0) // 60) * 60   # 回が無かった分（lo 以上 hi 未満）
    hit = []
    for rid, r in races.items():
        if not r.get("post"): continue
        pt = dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST).timestamp()
        ms = [m for m in sorted(set(TF_MARKS) | set(LEGACY_EX)) if lo <= pt - m * 60 < hi]
        if ms or lo <= pt + RESULT_AFTER * 60 < hi: hit.append({"rid": rid, "marks": ms})
    _note(ctx, "delay", prev_start=dt.datetime.fromtimestamp(prev, JST).isoformat(timespec="seconds"),
          start=dt.datetime.fromtimestamp(t0, JST).isoformat(timespec="seconds"), skipped_minutes=gap - 1,
          cause={k: last.get(k) for k in ("daily", "extra", "predict", "save", "raw_push") if k in last}, races=hit)


def now_jst() -> dt.datetime:
    return dt.datetime.now(JST)


def main():
    """本体（_run）を動かし、終わったら（途中で止まっても）この回の取得の記録・元データ・台帳を保存する。
    保存に失敗しても本体の結果は変えない。"""
    ctx = {"notes": []}
    try:
        _run(ctx)
    finally:
        if CFG.get("prerace") and ctx.get("cl") is not None and not ctx.get("preview"):
            try:
                R = Store(Path(ctx["raw"])) if ctx.get("raw") and Path(ctx["raw"]).is_dir() else None
                st = prerace.flush(ctx["D"], R, ctx["date"], ctx["cl"], ctx.get("live"), ctx["notes"], save_raw=bool(CFG.get("raw", True)), now=now_jst())
            except Exception as e:  # noqa: BLE001  例外の中身（アドレスなど）は公開ログに出さない
                st = None; print("発走前データの保存に失敗（本体は続ける）", type(e).__name__)
            if st and st["n"] and ctx.get("all_done") and CFG.get("notify_anchor"):
                try:   # 全レース終了時に1回だけ、台帳の行数と先頭ハッシュをスマホへ（同じ内容は2度送らない）
                    rel = f"ledger/{ctx['date']}/notified.json"
                    if (ctx["D"].read(rel, None) or {}).get("head") != st["head"]:
                        import notify
                        if notify.send("記録の控え", f"{ctx['date']} 取得の台帳 {st['n']}行\n先頭ハッシュ {st['head']}", 2, "lock"):
                            prerace._write(ctx["D"], rel, {"head": st["head"], "n": st["n"]})
                except Exception as e:  # noqa: BLE001
                    print("記録の控えを通知できず", type(e).__name__)


def _span(cl, i0, p0=None) -> dict:
    """cl.events の i0 番目以降（＝3連系・2連系のページ）を取った時刻の範囲（first・last は要求を出した時刻、done は最後に受け取った時刻）と、取れたページ数"""
    ev = cl.events[i0:]; pg = cl.pages[p0:] if p0 is not None else []
    return {"first": ev[0]["t"] if ev else None, "last": ev[-1]["t"] if ev else None, "done": max((x["done"] for x in pg), default=None), "pages": sum(1 for e in ev if e["ok"])}


def _note(ctx, typ, **kw):
    ctx["notes"].append({"t": now_jst().isoformat(timespec="seconds"), "type": typ, **kw})


def _run(ctx):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--odds", default="odds")
    ap.add_argument("--raw", default=None, help="元の取得データを置くフォルダ（無ければハッシュだけ台帳に残す）")
    ap.add_argument("--done-flag", default="/tmp/daily_done")
    ap.add_argument("--date", default=None, help="テスト用 YYYYMMDD")
    ap.add_argument("--preview", action="store_true", help="前日の夜：翌日の出馬表と前日発売のオッズだけ取る")
    a = ap.parse_args()
    t0 = time.time()
    now = now_jst()
    date = a.date or (now + dt.timedelta(days=1 if a.preview else 0)).strftime("%Y%m%d")
    D, O = Store(Path(a.data)), Store(Path(a.odds))
    cl = jra.Client(record=True) if CFG.get("prerace") and not a.preview else jra.Client()
    ctx.update(cl=cl, D=D, date=date, raw=a.raw, preview=a.preview)
    live = D.read(f"live/{date}.json", None)

    # 1. 予定（朝に1回。読めていなければ読み直す）
    if live is None or not live.get("races"):
        top = cl.get(*ENTRY)
        lists = [c for c in jra.links(top, "pw01drl") if c.split("/")[0].endswith(date)]
        if not lists:
            print(f"{date} は開催がありません")
            Path(a.done_flag).write_text("no race")
            return
        live = {"date": date, "lists": lists, "races": {}, "loaded_at": now.isoformat()}
        for lc in lists:
            rl = cl.get("/JRADB/accessD.html", lc)
            for row in _race_rows(rl):
                k = jra.race_key(row["card"])
                if not k or k["date"] != date:
                    continue
                live["races"][k["id"]] = {**k, "post": row["post"], "card_cname": row["card"], "odds_cname": row["odds"],
                                         "list_cname": lc, "card": None, "tf": {}, "ex": [], "result": False}
        print(f"{date}: {len(live['lists'])}場 {len(live['races'])}レース")
        D.write(f"live/{date}.json", live)

    races = live["races"]
    ctx["live"] = live
    tm = _timing() if CFG.get("prerace") else []   # 設定なしでは読まない（これまでと同じ動き）
    if CFG.get("prerace"):
        _delay_note(ctx, t0, races, date, tm)
    # 出馬表（未取得のものを、発走の早い順に）
    for rid, r in sorted(races.items(), key=lambda kv: kv[1]["post"] or "99"):
        if time.time() - t0 > BUDGET:
            break
        stale = r["card"] is not None and not a.preview and r.get("card_day", date) != now.strftime("%Y%m%d")
        if r["card"] is None or stale or (a.preview and not r["odds_cname"] and _ago(r.get("card_at")) >= PREVIEW_EVERY):
            try:
                html = cl.get("/JRADB/accessD.html", r["card_cname"])
                r["card"] = jra.parse_card(html); r["card_day"] = now.strftime("%Y%m%d"); r["card_at"] = now.isoformat(timespec="seconds")
                odds = [c for c in jra.links(html, "pw151ou") if (jra.race_key(c) or {}).get("id") == rid]
                r["odds_cname"] = odds[0] if odds else r["odds_cname"]
            except RuntimeError as e:
                print("出馬表を取得できず", rid, e)
                _note(ctx, "failed", rid=rid, what="出馬表")

    # 2. 締切前のオッズ
    ex_live = None; deferred = []; tf_pages = {}   # tf_pages：この回に取った単複のページ（追加の時点でリンクを読むのに使い回す）
    if a.preview:
        _preview_odds(cl, O, date, races, t0)
        D.write(f"live/{date}.json", live)
        print(f"アクセス {cl.count}回 {time.time()-t0:.0f}秒")
        return
    for rid, r in sorted(races.items(), key=lambda kv: kv[1]["post"] or "99"):
        if time.time() - t0 > BUDGET or not r["post"]:
            continue
        post = dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST)
        mins = (post - now).total_seconds() / 60
        if mins <= 0:
            continue
        due_tf = [m for m in TF_MARKS if mins <= m and str(m) not in r["tf"]]
        due_ex = [m for m in EX_MARKS if mins <= m and m not in r["ex"]]
        if due_ex and not set(due_ex) & set(LEGACY_EX):
            # 追加の時点（15分前など）だけが期限：これまでの取得（全レースの時点・結果）を先に済ませ、時間が残れば最後に取る
            deferred.append(rid); due_ex = []
        if not due_tf and not due_ex:
            continue
        if not r["odds_cname"]:
            continue
        try:
            html = cl.get("/JRADB/accessO.html", r["odds_cname"])
            got = now_jst(); stamp = got.isoformat(timespec="seconds")   # got：単複のページを受け取った直後の時刻
            if CFG.get("prerace"):   # 設定なしでは何も持たない（メモリもこれまでと同じ）
                tf_pages[rid] = html
            if due_tf:
                r["tf"][str(min(due_tf))] = {"at": stamp, "mins": round(mins, 1), "odds": {str(k): v for k, v in jra.parse_odds_tf(html).items()}}
                if CFG.get("prerace"):
                    # 発走予定時刻を過ぎてから受け取ったページか（これまでの動きでは、回の始めに発走前なら「1分前」などとして保存される。中身は変えず、印だけ付ける）
                    r["tf"][str(min(due_tf))]["after_post"] = got >= post   # 受け取った直後の時刻で判定（読み取りの後の時刻ではない）
                    try:   # その時点でページから読めた発走時刻・天候・馬場状態と、取消・除外の表示（読めなければ入れない）
                        r["tf"][str(min(due_tf))].update(jra.parse_odds_tf_extra(html))
                    except Exception as e:  # noqa: BLE001
                        _note(ctx, "failed", rid=rid, what="見出し・取消除外の読み取り", err=type(e).__name__)
                for m in due_tf:
                    r["tf"].setdefault(str(m), None)  # 取れなかった時点
                if len(due_tf) > 1:
                    _note(ctx, "missed", rid=rid, what="単複", marks=sorted(set(due_tf) - {min(due_tf)}), mins=round(mins, 1))
            if due_ex:
                c7, c8 = _exotic_links(html, rid)
                if not c7 or not c8:
                    print("  3連複・3連単へのリンクが見つかりません（この時点は取得不可）", rid)
                i0 = len(cl.events); p0 = len(cl.pages)
                trio = jra.parse_odds_trio(cl.get("/JRADB/accessO.html", c7)) if c7 else {}
                tri = jra.parse_odds_trifecta(cl.get("/JRADB/accessO.html", c8)) if c8 else {}
                nos = sorted(no for x in (r["card"] or {}).get("runners", []) if (no := x.get("no")))
                pairs = _fetch_pairs(cl, html, rid, nos)
                if ex_live is None:
                    ex_live = O.read(f"live/{date}.json", {"races": {}})
                lab = min(m for m in due_ex if m in LEGACY_EX)   # 保存する名前は、これまでの時点の中で決める（追加の時点が期限でも、これまでと同じ名前になる）
                ex_live["races"].setdefault(rid, {})[str(lab)] = {
                    "at": stamp, "mins": round(mins, 1), "nos": nos,
                    "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": pairs}
                if CFG.get("prerace"):   # at・mins は単複のページを取った時点の値。3連系・2連系のページを実際に取った時刻をここに残す
                    ex_live["races"][rid][str(lab)]["fetched"] = _span(cl, i0, p0)
                    done = [pg["done"] for pg in cl.pages[p0:]]   # 3連系・2連系のページを受け取った時刻
                    ex_live["races"][rid][str(lab)]["after_post"] = bool(done) and dt.datetime.fromisoformat(max(done)) >= post   # どれかを発走予定時刻より後に受け取った
                r["ex"] += due_ex
                if len(due_ex) > 1:
                    _note(ctx, "missed", rid=rid, what="3連系・2連系", marks=sorted(set(due_ex) - {lab}), mins=round(mins, 1))
            print(f"{rid} 発走{mins:.0f}分前 単複{'○' if due_tf else '-'} 3連{'○' if due_ex else '-'}")
        except RuntimeError as e:
            print("オッズを取得できず", rid, e)
            _note(ctx, "failed", rid=rid, what="オッズ", due_tf=due_tf, due_ex=due_ex, mins=round(mins, 1))

    # 3. 結果と確定オッズ
    res_day = ex_day = pr_day = None
    live.pop("_res", None)
    for rid, r in sorted(races.items(), key=lambda kv: kv[1]["post"] or "99"):
        if r["result"] or not r["post"] or time.time() - t0 > BUDGET:
            continue
        post = dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST)
        if (now - post).total_seconds() / 60 < RESULT_AFTER:
            continue
        try:
            rl = cl.get("/JRADB/accessD.html", r["list_cname"])
            sde = [c for c in jra.links(rl, "pw01sde") if (jra.race_key(c) or {}).get("id") == rid]
            if not sde:  # 出馬表の一覧に結果へのリンクが無ければ、レース結果の一覧から探す
                if "_res" not in live:
                    live["_res"] = {}
                    top = cl.get("/JRADB/accessS.html", "pw01sli00/AF")
                    for lc in jra.links(top, "pw01srl"):
                        if lc.split("/")[0].endswith(date):
                            for c in jra.links(cl.get("/JRADB/accessS.html", lc), "pw01sde"):
                                k = jra.race_key(c)
                                if k:
                                    live["_res"][k["id"]] = c
                sde = [live["_res"][rid]] if rid in live["_res"] else []
            if not sde:
                continue  # まだ確定していない
            race = jra.parse_result(cl.get("/JRADB/accessS.html", sde[0]))
            if incomplete(race, r):
                print(f"{rid} 結果が速報（{len(race.get('runners', []))}頭だけ）。あとで取り直す")
                continue
            race.update({k: r[k] for k in ("id", "jcd", "venue", "kai", "day")})
            race.setdefault("date", date); race["rno"] = race.get("rno") or r["rno"]
            tf_html = cl.get("/JRADB/accessO.html", race.get("odds_cname") or r["odds_cname"])
            race["odds_final"] = {str(k): v for k, v in jra.parse_odds_tf(tf_html).items()} or None
            c7, c8 = _exotic_links(tf_html, rid)
            trio = jra.parse_odds_trio(cl.get("/JRADB/accessO.html", c7)) if c7 else {}
            tri = jra.parse_odds_trifecta(cl.get("/JRADB/accessO.html", c8)) if c8 else {}
            nos = sorted({x["no"] for x in race["runners"]})
            pairs = _fetch_pairs(cl, tf_html, rid, nos)
            if res_day is None:
                res_day = D.read(f"results/{date}.json", {"races": {}})
                ex_day = O.read(f"exotic/{date}.json", {"races": {}})
                pr_day = O.read(f"pairs/{date}.json", {"races": {}})
            res_day["races"][rid] = race
            pr_day["races"][rid] = {"nos": nos, **pairs}
            ex_day["races"][rid] = {"nos": nos, "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True),
                                    "n_trio": len(trio), "n_tri": len(tri)}
            r["result"] = True
            print(f"{rid} 結果・確定オッズ ○")
        except RuntimeError as e:
            print("結果を取得できず", rid, e)
            _note(ctx, "failed", rid=rid, what="結果")

    # 2b. 追加の時点（15分前など）。これまでの取得（時点・結果）が全部済んだ後で、時間が残っているときだけ取る。
    #     ここで何が起きても本体の保存（この下）は必ず行う。やり直しはしない。1分をはみ出さないよう、始める条件とページごとの条件を置く。
    t2b = time.time(); dl = min(t0 + EXTRA_PAGE, _extra_deadline(t0, tm)) if deferred else 0
    if deferred and time.time() > min(t0 + EXTRA_START, dl - EXTRA_TIMEOUT):
        _note(ctx, "extra_skipped", races=deferred, reason="持ち時間なし", post_est=round(_post_est(tm), 1),
              deadline=dt.datetime.fromtimestamp(dl, JST).isoformat(timespec="seconds"))
        deferred = []
    try:
        for rid in deferred:
            r = races[rid]
            if time.time() > min(t0 + EXTRA_START, dl - EXTRA_TIMEOUT):
                _note(ctx, "extra_skipped", rid=rid, reason="持ち時間なし", post_est=round(_post_est(tm), 1)); continue
            if not r["odds_cname"] or not r["post"]:
                continue
            n2 = now_jst(); mins2 = (dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST) - n2).total_seconds() / 60
            due = [m for m in EX_MARKS if mins2 <= m and m not in r["ex"]]
            if not due or set(due) & set(LEGACY_EX) or mins2 <= 0:
                continue
            i0 = len(cl.events); p0 = len(cl.pages)
            try:
                def one(cname):
                    left = dl - time.time()
                    if left < 2:
                        raise TimeoutError("持ち時間切れ")
                    return cl.get("/JRADB/accessO.html", cname, tries=1, timeout=min(EXTRA_TIMEOUT, left))
                page = tf_pages.get(rid) or one(r["odds_cname"])
                c7, c8 = _exotic_links(page, rid)
                if not c7 or not c8:   # 空のまま「取れた」ことにしない。このレースだけ飛ばし、ほかのレースは続ける
                    _note(ctx, "failed", rid=rid, what="オッズ（追加の時点）", mins=round(mins2, 1), err="リンクなし")
                    continue
                trio = jra.parse_odds_trio(one(c7))
                tri = jra.parse_odds_trifecta(one(c8))
                nos = sorted(no for x in (r["card"] or {}).get("runners", []) if (no := x.get("no")))
                pairs = {}
                for kind, pre in PAIR_PAGES.items():
                    c = [x for x in jra.links(page, pre) if (jra.race_key(x) or {}).get("id") == rid]
                    if c:
                        pairs[kind] = odds_codec.pack_pairs(nos, jra.parse_odds_pairs(one(c[0])), kind)
            except (RuntimeError, TimeoutError) as e:
                # 取れなかった：この時点は保存しない（途中までの分も捨てる）。次の分にまだ期限内なら取り直す。この回はここで打ち切る
                _note(ctx, "failed", rid=rid, what="オッズ（追加の時点）", mins=round(mins2, 1), err=type(e).__name__)
                break
            if ex_live is None:
                ex_live = O.read(f"live/{date}.json", {"races": {}})
            ex_live["races"].setdefault(rid, {})[str(min(due))] = {
                "at": n2.isoformat(timespec="seconds"), "mins": round(mins2, 1), "nos": nos,
                "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "pairs": pairs, "fetched": _span(cl, i0, p0),
                "after_post": any(dt.datetime.fromisoformat(pg["done"]) >= dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST) for pg in cl.pages[p0:])}
            r["ex"] += due
            if len(due) > 1:
                _note(ctx, "missed", rid=rid, what="3連系・2連系", marks=sorted(set(due) - {min(due)}), mins=round(mins2, 1))
            print(f"{rid} 発走{mins2:.0f}分前 追加の時点 3連○")
    except Exception as e:  # noqa: BLE001  追加の時点で何が起きても、これまでの保存は止めない
        print("追加の時点の取得に失敗（本体は続ける）", type(e).__name__)
        _note(ctx, "failed", what="追加の時点（想定外）", err=type(e).__name__)

    if CFG.get("prerace"):
        try:   # この回で追加の時点にかかった秒数（次の回の遅れの原因の記録に使う）
            Path(TIMING + ".extra").write_text(json.dumps({"start": t0, "extra": round(time.time() - t2b, 2) if deferred else 0}))
        except Exception:  # noqa: BLE001
            pass
    D.write(f"live/{date}.json", live)
    if ex_live is not None:
        O.write(f"live/{date}.json", ex_live, gz=True)
    if res_day is not None:
        D.write(f"results/{date}.json", res_day)
        O.write(f"exotic/{date}.json", ex_day, gz=True)
        O.write(f"pairs/{date}.json", pr_day, gz=True)
    if races and all(r["result"] for r in races.values()):
        Path(a.done_flag).write_text("all done")
        ctx["all_done"] = True
        print(f"{date}: 全{len(races)}レースの結果まで取り終えました")
    print(f"アクセス {cl.count}回 {time.time()-t0:.0f}秒")
    if cl.count >= 3 and cl.ok == 0:
        sys.exit(3)   # この回は1つも取れなかった（JRAに届かない）。ワークフローが続けば別の実行機に切り替える


PREVIEW_EVERY = 30  # 前日発売のオッズを取り直す間隔（分）


def _ago(stamp) -> float:
    """その時刻から何分たったか（無ければとても大きい数）"""
    return 1e9 if not stamp else (now_jst() - dt.datetime.fromisoformat(stamp)).total_seconds() / 60


def _preview_odds(cl, O, date, races, t0):
    """前日の夜：前日発売のオッズを「前日」という時点として残す（発走何分前かも記録。当日の時点とは別枠）。
    買い目の確定（5分前）には使わない。予想を早めに見るためだけ。"""
    ex_live = O.read(f"live/{date}.json", {"races": {}})
    changed = False
    for rid, r in sorted(races.items(), key=lambda kv: kv[1]["post"] or "99"):
        if time.time() - t0 > BUDGET or not r["post"] or not r["odds_cname"]:
            continue
        if _ago((r["tf"].get("前日") or {}).get("at")) < PREVIEW_EVERY:
            continue
        post = dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST)
        try:
            html = cl.get("/JRADB/accessO.html", r["odds_cname"])
            tf = jra.parse_odds_tf(html)
            if not tf:
                continue  # まだ発売前
            now = now_jst(); stamp = now.isoformat(timespec="seconds"); mins = round((post - now).total_seconds() / 60, 1)
            r["tf"]["前日"] = {"at": stamp, "mins": mins, "odds": {str(k): v for k, v in tf.items()}}
            c7, c8 = _exotic_links(html, rid)
            trio = jra.parse_odds_trio(cl.get("/JRADB/accessO.html", c7)) if c7 else {}
            tri = jra.parse_odds_trifecta(cl.get("/JRADB/accessO.html", c8)) if c8 else {}
            if trio or tri:
                nos = sorted(no for x in (r["card"] or {}).get("runners", []) if (no := x.get("no")))
                ex_live["races"].setdefault(rid, {})["前日"] = {
                    "at": stamp, "mins": mins, "nos": nos, "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True)}
                changed = True
            print(f"{rid} 前日発売 単複○ 3連{'○' if trio or tri else '-'}")
        except RuntimeError as e:
            print("前日のオッズを取得できず", rid, e)
    if changed:
        O.write(f"live/{date}.json", ex_live, gz=True)


def _race_rows(html: str):
    from bs4 import BeautifulSoup
    s = BeautifulSoup(html, "html.parser")
    tb = s.find("table")
    for tr in (tb.find_all("tr")[1:] if tb else []):
        card = jra.links(str(tr.find("td", class_="syutsuba") or tr), "pw01dde")
        odds = jra.links(str(tr.find("td", class_="odds") or ""), "pw151ou")
        t = jra._t(tr.find("td", class_="time"))
        import re
        m = re.search(r"(\d+)時(\d+)分", t)
        if card:
            yield {"card": card[0], "odds": odds[0] if odds else None, "post": f"{int(m[1]):02d}:{int(m[2]):02d}" if m else None}


PAIR_PAGES = {"waku": "pw153ou", "umaren": "pw154ou", "wide": "pw155ou", "umatan": "pw156ou"}


def incomplete(race: dict, r: dict) -> bool:
    """レース直後の結果ページは「速報」で上位5頭だけのことがある。出馬表の頭数より大きく少なければ、まだ保存しない"""
    want = len([x for x in ((r.get("card") or {}).get("runners") or []) if x.get("no") is not None])
    got = len(race.get("runners") or [])
    return want > 5 and got < want - 2


def _fetch_pairs(cl, tf_html: str, rid: str, nos: list[int]) -> dict:
    """枠連・馬連・ワイド・馬単のオッズ（取れなかった券種は入れない＝取得不可）"""
    out = {}
    for kind, pre in PAIR_PAGES.items():
        c = [x for x in jra.links(tf_html, pre) if (jra.race_key(x) or {}).get("id") == rid]
        if not c:
            continue
        try:
            out[kind] = odds_codec.pack_pairs(nos, jra.parse_odds_pairs(cl.get("/JRADB/accessO.html", c[0])), kind)
        except RuntimeError as e:
            print("  取得できず", rid, kind, e)
    return out


def _exotic_links(tf_html: str, rid: str):
    c7 = [c for c in jra.links(tf_html, "pw157ou") if (jra.race_key(c) or {}).get("id") == rid]
    c8 = [c for c in jra.links(tf_html, "pw158ou") if (jra.race_key(c) or {}).get("id") == rid]
    return (c7[0] if c7 else None), (c8[0] if c8 else None)


if __name__ == "__main__":
    main()
