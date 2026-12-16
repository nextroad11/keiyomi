"""予測時点の記録（スナップショット）。発走5分前に買い目を固定した瞬間の入力と出力を、後から変えられない形で残す。

- 置き場所：data ブランチ enc/snap/<開催日>/<レースID>.json（暗号化）。レース結果は入れない（結果は results/ に別に保存される）。
- 上書き禁止：同じレースの記録が既にあれば書かない。
- 改変・削除の検知：enc/snap/<開催日>/chain.json に、各記録のハッシュと「前の記録までのハッシュ」をつないで追記する。
  記録を書き換える・消す・順番を変えると、verify() が食い違いを報告する。git の履歴にも残る。
- 取れなかった情報は埋めない。missing に「何が無かったか」を書く。確定オッズや後から取れた情報で補わない。
設計の説明：ops/SNAPSHOT.md
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os

JST = dt.timezone(dt.timedelta(hours=9))
SCHEMA = 1


def _canon(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def sha(obj) -> str:
    return hashlib.sha256(_canon(obj)).hexdigest()


def build(rid, date, r, tf, ex, feats, p, model, config, late=False, now=None) -> dict:
    """r: 出馬表つきのレース（live）、tf: 使った単勝・馬体重の取得分、ex: 使った3連系オッズの取得分、
    feats: 予想に使った馬ごとの特徴量（list of dict）、p: 予想の出力、model: 学習済みモデル、config: 買い方の設定"""
    card = r.get("card") or {}
    inputs = {
        "card": card,                                   # 出走表（取得できた形のまま。取消・除外の表示もここに入る）
        "post": r.get("post"),
        "win": tf,                                      # 単勝・複勝の下限・馬体重とその取得時刻（at）。無ければ None
        "exotic": ex,                                   # 3連単・3連複・ほかの券種のオッズと取得時刻（at）。無ければ None
        "baba": r.get("baba"),                          # 馬場情報（この時点で持っていれば）。無ければ None
    }
    missing = []
    if not card.get("runners"): missing.append("出走表")
    if not tf: missing.append("単勝オッズ・馬体重")
    elif not any((v or {}).get("body") for v in (tf.get("odds") or {}).values()): missing.append("馬体重")
    if not ex: missing.append("3連単・3連複オッズ")
    elif not ex.get("pairs"): missing.append("ほかの券種のオッズ")
    if inputs["baba"] is None: missing.append("馬場情報（この記録には入っていない）")
    if not feats: missing.append("特徴量")
    out_keys = ("horses", "trio", "tri", "pat", "others", "trio_top", "reason", "maxev", "man", "fav", "favout", "ver", "data", "probs")
    snap = {
        "schema": SCHEMA, "rid": rid, "date": date, "late": bool(late),
        "taken_at": (now or dt.datetime.now(JST)).isoformat(timespec="seconds"),
        "times": {"win_at": (tf or {}).get("at"), "win_mins": (tf or {}).get("mins"), "exotic_at": (ex or {}).get("at"), "exotic_mins": (ex or {}).get("mins")},
        "inputs": inputs, "features": feats or [],
        "outputs": {k: p.get(k) for k in out_keys if k in p},
        "model": {"version": model.get("version"), "fig_end": model.get("fig_end"), "train": model.get("train"),
                  "weights_sha256": sha({k: model.get(k) for k in ("W3", "WM", "BW", "ST")})},
        "code": {"commit": os.environ.get("GITHUB_SHA"), "run_id": os.environ.get("GITHUB_RUN_ID")},
        "config": config, "missing": missing,
    }
    snap["hash"] = {"inputs": sha(inputs), "features": sha(snap["features"]), "outputs": sha(snap["outputs"])}
    return snap


def save(store, snap) -> bool:
    """まだ記録が無いレースだけ書く。書いたら True。連鎖のファイルに1行足す。"""
    date, rid = snap["date"], snap["rid"]; rel = f"snap/{date}/{rid}.json"
    if (store.data / "enc" / rel).exists():
        return False
    chain = store.read(f"snap/{date}/chain.json", {"schema": SCHEMA, "date": date, "entries": []})
    if any(e["rid"] == rid for e in chain["entries"]):
        return False   # 連鎖には在るのにファイルが無い＝消された。書き直さず、verify で検知させる
    h = sha(snap); prev = chain["entries"][-1]["link"] if chain["entries"] else ""
    store.write(rel, snap, gz=True)
    chain["entries"].append({"rid": rid, "taken_at": snap["taken_at"], "sha256": h, "link": hashlib.sha256((prev + h).encode()).hexdigest()})
    store.write(f"snap/{date}/chain.json", chain)
    return True


def head(store, date) -> dict:
    """連鎖の先頭（最後の記録のつなぎのハッシュ）と件数。これを data ブランチの外（公開の実行ログ・通知など）に控えておく。"""
    chain = store.read(f"snap/{date}/chain.json", None) or {"entries": []}
    return {"date": date, "count": len(chain["entries"]), "head": chain["entries"][-1]["link"] if chain["entries"] else ""}


def verify(store, date, expect_head=None, expect_count=None, expect_rids=None) -> list:
    """食い違いの一覧（空なら問題なし）。書き換え・削除・連鎖の切れ・連鎖に無い記録を見つける。
    連鎖だけでは、末尾の削除・全部の削除・「書き換えて連鎖ごと計算し直す」改変は検知できない（外部監査 指摘2）。
    それらは、外に控えた先頭ハッシュ（expect_head = head() の結果）・件数・レースIDの一覧と照合して検知する。"""
    bad = []; chain = store.read(f"snap/{date}/chain.json", None)
    h = head(store, date)
    if expect_head is not None:
        eh = expect_head["head"] if isinstance(expect_head, dict) else expect_head
        if h["head"] != eh: bad.append("外に控えた先頭ハッシュと一致しない（削除・書き換え・計算し直し）")
        if isinstance(expect_head, dict) and expect_count is None: expect_count = expect_head.get("count")
    if expect_count is not None and h["count"] != expect_count:
        bad.append(f"件数が合わない（控え {expect_count}、いま {h['count']}）")
    if expect_rids is not None:
        have = {e["rid"] for e in (chain or {"entries": []})["entries"]}
        for rid in sorted(set(expect_rids) - have): bad.append(f"{rid}: 買い目を固定したのに記録が無い")
    d = store.data / "enc" / "snap" / date
    files = {f.stem for f in d.glob("*.json")} - {"chain"} if d.exists() else set()
    if chain is None:
        return bad + ([f"連鎖のファイルが無い（記録 {len(files)}件）"] if files else [])
    prev = ""; seen = set()
    for e in chain["entries"]:
        rid = e["rid"]; seen.add(rid)
        snap = store.read(f"snap/{date}/{rid}.json", None)
        if snap is None:
            bad.append(f"{rid}: 記録が消されている")
        else:
            h = sha(snap)
            if h != e["sha256"]: bad.append(f"{rid}: 記録が書き換えられている")
            for k in ("inputs", "features", "outputs"):
                if sha(snap[k]) != snap["hash"][k]: bad.append(f"{rid}: {k} のハッシュが合わない")
        link = hashlib.sha256((prev + e["sha256"]).encode()).hexdigest()
        if link != e["link"]: bad.append(f"{rid}: 連鎖が切れている（順番の変更・途中の削除）")
        prev = e["link"]
    for rid in sorted(files - seen):
        bad.append(f"{rid}: 連鎖に無い記録がある")
    return bad
